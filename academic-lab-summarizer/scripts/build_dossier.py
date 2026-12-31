"""Build and validate a single offline dossier from collected evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "academic-lab-summarizer"
SITE = ROOT / "lab-site-evidence-extraction"
PUB = ROOT / "lab-publication-profile"
SYN = ROOT / "lab-profile-synthesis"
EXAMPLES = {
    "lab_summary_input.json": PUB,
    "lab_pages.jsonl": SITE,
    "lab_site_evidence.jsonl": SITE,
    "publication_candidates.jsonl": PUB,
}


# Include documented inputs and worker products only. Leave neighboring files private.
ARTIFACTS = set(EXAMPLES) | {
    "lab_site_plan.json", "lab_site_audit.json", "publication_search_log.jsonl",
    "funding_records.jsonl", "discipline_context.json", "publication_search_plan.json",
    "publications.curated.json", "publication_evidence.jsonl", "publication_audit.json",
    "research_theme_profile.json", "position_signals.json", "lab_summary_assessment.json",
    "lab_profile.json", "report.md", "lab_summary_audit.json", "lab_summary_manifest.json",
}


def call(skill: Path, script: str, *args) -> None:
    folder = "scripts" if script.startswith(("select_", "validate_")) else "templates/scripts"
    path = skill / folder / (script + ".py")
    result = subprocess.run([sys.executable, str(path), *map(str, args)], capture_output=True, text=True)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise ValueError(f"{script} failed\n{detail}")
    if script == "select_disciplines":
        print(result.stdout, end="")


def snapshot(directory: Path) -> dict[str, str]:
    """Use the same set of files as the manifest, plus the manifest itself."""
    result = {}
    for item in directory.iterdir() if directory.exists() else ():
        if item.name in ARTIFACTS:
            if item.is_symlink() or not item.is_file():
                raise ValueError(f"Expected a regular artifact file at {item}")
            result[item.name] = hashlib.sha256(item.read_bytes()).hexdigest()
    return result


def check_inputs(directory: Path) -> None:
    for filename in EXAMPLES:
        if not (directory / filename).is_file():
            raise ValueError(f"Missing required input {filename}")
    identity = json.loads((directory / "lab_summary_input.json").read_text(encoding="utf-8-sig"))
    if not isinstance(identity, dict) or identity.get("lab_id") != directory.name:
        raise ValueError("lab_id must match the artifact directory name")
    # Reject foreign artifacts before any worker can overwrite their identifying fields.
    for path in directory.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and data.get("lab_id", directory.name) != directory.name:
            raise ValueError(f"Mismatched lab_id in {path.name}")
    for path in directory.glob("*.jsonl"):
        with path.open(encoding="utf-8-sig") as stream:
            for line in stream:
                if line.strip():
                    row = json.loads(line)
                    if not isinstance(row, dict) or row.get("lab_id", directory.name) != directory.name:
                        raise ValueError(f"Invalid row or mismatched lab_id in {path.name}")


def generate(directory: Path, finalize_only: bool) -> Path:
    args = ("--input", directory / "lab_summary_input.json", "--out", directory)
    if not finalize_only:
        call(MAIN, "select_disciplines", directory)
        # The site importer can add a default confidence. Preserve original
        # canonical rows, including whitespace and deliberately absent fields.
        source = directory / "lab_site_evidence.jsonl"
        observations = source.read_bytes()
        call(SITE, "run_lab_site_extraction", *args)
        if source.read_bytes() != observations and all(
            {"lab_id", "evidence_id"} <= json.loads(line).keys()
            for line in observations.decode("utf-8-sig").splitlines() if line.strip()
        ):
            source.write_bytes(observations)
        call(SITE, "audit_lab_site_evidence", directory)
        call(SITE, "validate_lab_site_artifacts", directory)
        call(PUB, "run_publication_profile", *args)
        call(PUB, "audit_publication_profile", directory)
        call(PUB, "validate_publication_profile_artifacts", directory)
        call(SYN, "run_lab_profile_synthesis", *args)
        call(SYN, "audit_lab_summary", directory)

    # The orchestrator reruns all three validators, including on reviewed outputs.
    call(MAIN, "run_academic_lab_summarizer", *args, "--skills-root", ROOT)
    call(MAIN, "validate_lab_summary_manifest", directory)
    call(SYN, "build_lab_summary_html", directory)
    reports = directory.parents[1] / "reports/lab-summaries"
    report, = (folder for folder in reports.iterdir() if (folder / "report_manifest.json").is_file())
    call(SYN, "validate_lab_summary_artifacts", "--report-package", report)
    return report


def build(directory: Path, *, example: bool = False, finalize_only: bool = False) -> Path:
    directory = directory.resolve()
    if directory.parent.name != "lab_summaries":
        raise ValueError("Expected <workspace>/lab_summaries/<lab_id>")
    if example:
        if directory.name != "example-lab-001" or (directory.exists() and any(directory.iterdir())):
            raise ValueError("--example needs an empty lab_summaries/example-lab-001 directory")
        directory.parent.mkdir(parents=True, exist_ok=True)
    elif not directory.is_dir():
        raise ValueError(f"Missing artifact directory {directory}")

    workspace = directory.parents[1]
    reports = workspace / "reports/lab-summaries"
    before = snapshot(directory)
    if finalize_only and "lab_summary_manifest.json" in before:
        previous = json.loads((directory / "lab_summary_manifest.json").read_text(encoding="utf-8-sig"))
        validated = previous.get("validated_files") or {}
        inputs = set(EXAMPLES) | {"publication_search_log.jsonl", "funding_records.jsonl"}
        if validated and any(before.get(key) != validated.get(key) for key in inputs):
            raise ValueError("Source observations changed. Run a full build without --finalize-only.")
    # Errors during collection, synthesis, validation or HTML generation leave the
    # user's last report, edits and source observations untouched.
    with tempfile.TemporaryDirectory(dir=workspace) as temporary:
        staged = Path(temporary) / "lab_summaries" / directory.name
        staged.mkdir(parents=True)
        if example:
            for filename, skill in EXAMPLES.items():
                base, _, ext = filename.rpartition(".")
                shutil.copyfile(skill / "examples" / f"{base}.sample.{ext}", staged / filename)
        else:
            for filename in before:
                shutil.copyfile(directory / filename, staged / filename)
        check_inputs(staged)
        # Reserve existing package names so fast consecutive builds get distinct IDs.
        for existing in reports.iterdir() if reports.is_dir() else ():
            (Path(temporary) / "reports/lab-summaries" / existing.name).mkdir(parents=True)

        package = generate(staged, finalize_only)
        target = reports / package.name
        after = snapshot(staged)
        if target.exists() or snapshot(directory) != before:
            raise ValueError("The workspace changed during the build. Retry using the updated files.")
        changed = [name for name in after if after[name] != before.get(name)]
        replaced = [name for name in changed if name in before and name != "lab_summary_manifest.json"]
        if replaced:
            # Includes any reviewed fields the deterministic workers could not carry forward.
            archive = directory / "review-backups" / package.name
            archive.mkdir(parents=True)
            for name in replaced:
                shutil.copy2(directory / name, archive / name)
            print(f"Previous versions saved in {archive}")

        directory.mkdir(parents=True, exist_ok=True)
        reports.mkdir(parents=True, exist_ok=True)
        for name in changed:
            (staged / name).replace(directory / name)
        package.rename(target)

    call(MAIN, "build_report_index", workspace)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path, help="<workspace>/lab_summaries/<lab_id>")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--example", action="store_true", help="Initialize a new synthetic example-lab-001")
    mode.add_argument("--finalize-only", action="store_true",
                      help="Validate and package reviewed artifacts without rerunning workers")
    args = parser.parse_args()
    try:
        report = build(args.artifact_dir, example=args.example, finalize_only=args.finalize_only)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Report: {report / 'report.html'}")
    print(f"Markdown: {report / 'report.md'}")
    print(f"Index: {report.parents[1] / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
