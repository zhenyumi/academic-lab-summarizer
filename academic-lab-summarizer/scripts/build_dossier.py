"""Check, review or build one dossier from local, collected evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from inputs import OBSERVATIONS, check_inputs, prepare_review
from run_academic_lab_summarizer import ROOT, call, read_json, run_workflow
from validate_lab_summary_manifest import EXPECTED_ARTIFACTS

EXAMPLES = {
    "lab_summary_input.json": "publications",
    "lab_pages.jsonl": "site",
    "lab_site_evidence.jsonl": "site",
    "publication_candidates.jsonl": "publications",
}
MANIFEST = "lab_summary_manifest.json"
ARTIFACTS = OBSERVATIONS.union(*EXPECTED_ARTIFACTS.values(), {MANIFEST, "discipline_context.json"})


def snapshot(directory: Path) -> dict[str, str]:
    """Use the same set of files as the manifest, plus the manifest itself."""
    result = {}
    for item in directory.iterdir() if directory.exists() else ():
        if item.name in ARTIFACTS:
            if item.is_symlink() or not item.is_file():
                raise ValueError(f"Expected a regular artifact file at {item}")
            result[item.name] = hashlib.sha256(item.read_bytes()).hexdigest()
    return result


def prepare_stage(module: str, directory: Path) -> None:
    args = ("--input", directory / "lab_summary_input.json", "--out", directory)
    if module == "site":
        call(module, "run_lab_site_extraction", *args)
        call(module, "audit_lab_site_evidence", directory)
    elif module == "publications":
        call(module, "run_publication_profile", *args)
    elif module == "synthesis":
        call(module, "run_lab_profile_synthesis", *args)
    else:
        raise ValueError(f"Unrecognized stage {module}")


def guard_changes(directory, before, finalize_only):
    if MANIFEST not in before:
        if finalize_only:
            raise ValueError("No previous validated run. Run a full build first.")
        return
    previous = read_json(directory / MANIFEST)
    validated = previous.get("validated_files") or {}
    if finalize_only:
        if not validated or previous.get("overall_status") not in ("completed", "partial"):
            raise ValueError("No verified snapshot. Run a full build first.")
        protected = OBSERVATIONS | {"research_theme_profile.json", "publications.curated.json",
                                     "publication_evidence.jsonl", "discipline_context.json"}
        changed = sorted(name for name in protected if before.get(name) != validated.get(name))
        if changed:
            raise ValueError(f"Changed {', '.join(changed)}. Run a full build without --finalize-only.")
    themes = "research_theme_profile.json"
    if (themes in before and themes in validated and before[themes] != validated[themes]
            and "theme_review.json" not in before):
        raise ValueError("Edited generated themes. Use --prepare-review to preserve the edits, "
                         "verify theme_review.json, then run a full build.")


def generate(directory: Path, finalize_only: bool, context: dict) -> Path:
    if not finalize_only:
        (directory / "discipline_context.json").write_text(
            json.dumps(context, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = run_workflow(directory, None if finalize_only else prepare_stage)
    call("synthesis", "build_lab_summary_html", directory)
    reports = directory.parents[1] / "reports/lab-summaries"
    report, = (folder for folder in reports.iterdir() if (folder / "report_manifest.json").is_file())
    call("synthesis", "validate_lab_summary_artifacts", "--report-package", report)
    print(f"Evidence status: {manifest['overall_status']} | publication coverage: "
          f"{manifest['publication_coverage']} | funding: {manifest['funding_coverage']}")
    for step in manifest["steps"]:
        if step["status"] == "partial":
            audit_name = next(f for f in step["artifacts"] if f.endswith("_audit.json"))
            audit = read_json(directory / audit_name)
            print(f"Review gaps ({audit_name}):")
            warnings = audit.get("warnings") or ["Check the source coverage."]
            for warning in warnings[:3]:
                print(" -", warning)
            if len(warnings) > 3:
                print(f" - {len(warnings) - 3} more in the saved audit after building.")
            for hint in audit.get("repair_hints", [])[:2]:
                print("Next:", hint.get("suggestion", hint) if isinstance(hint, dict) else hint)
    return report


def build(directory: Path, *, example: bool = False, finalize_only: bool = False, check: bool = False):
    directory = directory.resolve()
    if directory.parent.name != "lab_summaries":
        raise ValueError("Expected <workspace>/lab_summaries/<lab_id>")
    workspace = directory.parents[1]
    if example:
        if directory.name != "example-lab-001" or (directory.exists() and any(directory.iterdir())):
            raise ValueError("--example needs an empty lab_summaries/example-lab-001 directory")
        directory.parent.mkdir(parents=True, exist_ok=True)
    elif not directory.is_dir():
        raise ValueError("Create the private lab directory and lab_summary_input.json. See references/input.md.")

    reports = workspace / "reports/lab-summaries"
    before = snapshot(directory)
    if not example:
        context = check_inputs(directory, set(before))
        guard_changes(directory, before, finalize_only)
    # Run against a private copy. Checks discard all outputs, even on success.
    with tempfile.TemporaryDirectory(dir=None if check else workspace) as temporary:
        staged = Path(temporary) / "lab_summaries" / directory.name
        staged.mkdir(parents=True)
        if example:
            for filename, module in EXAMPLES.items():
                base, _, ext = filename.rpartition(".")
                source = ROOT / "modules" / module / "examples" / f"{base}.sample.{ext}"
                shutil.copyfile(source, staged / filename)
            context = check_inputs(staged, set(EXAMPLES))
        else:
            for filename in before:
                shutil.copyfile(directory / filename, staged / filename)
            if before != snapshot(staged):
                raise ValueError("Inputs changed during staging. Retry with a consistent snapshot.")
        if check:
            generate(staged, False, context)
            print("READY to build. Check the evidence and disclose gaps. Rerun without --check to save a report.")
            return None

        # Reserve existing package names so fast consecutive builds get distinct IDs.
        for existing in reports.iterdir() if reports.is_dir() else ():
            (Path(temporary) / "reports/lab-summaries" / existing.name).mkdir(parents=True)

        package = generate(staged, finalize_only, context)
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

    call("", "build_report_index", workspace)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path, help="<workspace>/lab_summaries/<lab_id>")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Dry run in disposable storage and show the next step")
    mode.add_argument("--example", action="store_true", help="Run the synthetic demo in a new example-lab-001 folder")
    mode.add_argument("--prepare-review", action="store_true", help="Create an editable theme_review.json once")
    mode.add_argument("--finalize-only", action="store_true", help="Check and package an already reviewed report")
    args = parser.parse_args()
    try:
        if args.prepare_review:
            directory = args.artifact_dir.resolve()
            if directory.parent.name != "lab_summaries":
                raise ValueError("Expected <workspace>/lab_summaries/<lab_id>")
            snapshot(directory)
            print("Edit", prepare_review(directory), "then rerun without --prepare-review.")
            return
        report = build(args.artifact_dir, example=args.example, finalize_only=args.finalize_only, check=args.check)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"STOP. {exc}\nFix the indicated input and rerun --check. Keep existing evidence.\n")
    if report:
        print(f"Report: {report / 'report.html'}")
        print(f"Markdown: {report / 'report.md'}")
        print(f"Index: {report.parents[1] / 'index.html'}")


if __name__ == "__main__":
    main()
