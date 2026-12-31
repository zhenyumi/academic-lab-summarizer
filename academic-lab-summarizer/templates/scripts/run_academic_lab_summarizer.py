from __future__ import annotations

"""Copyable template runner for academic-lab-summarizer.

Reads lab_summary_input.json and upstream worker artifacts (from fixtures or
real worker outputs), then writes lab_summary_manifest.json.

No network calls. Copy into <run>/tools/ and adapt for real runs.
"""

import argparse
import hashlib
import runpy
import subprocess
import sys
import json
from pathlib import Path


EXPECTED_SITE_ARTIFACTS = [
    "lab_site_plan.json",
    "lab_pages.jsonl",
    "lab_site_evidence.jsonl",
    "lab_site_audit.json",
]

EXPECTED_PUB_ARTIFACTS = [
    "publication_search_plan.json",
    "publication_candidates.jsonl",
    "publications.curated.json",
    "publication_evidence.jsonl",
    "publication_audit.json",
    "research_theme_profile.json",
]

EXPECTED_FIT_ARTIFACTS = [
    "position_signals.json",
    "lab_summary_assessment.json",
    "lab_profile.json",
    "report.md",
    "lab_summary_audit.json",
]


def read_json(path: Path) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def file_exists(path: Path) -> bool:
    return path.is_file()


def read_audit_status(audit_path: Path) -> str:
    """Read audit status, trying .sample. variant if canonical name not found."""
    if not audit_path.exists():
        sample_path = audit_path.with_name(
            audit_path.name.replace(".json", ".sample.json")
        )
        if sample_path.exists():
            audit_path = sample_path
        else:
            return "fail"
    try:
        data = read_json(audit_path)
        return data.get("status", "fail")
    except Exception:
        return "fail"


def _all_artifacts_present(expected: list[str], target_dir: Path, allow_sample: bool) -> bool:
    for name in expected:
        if (target_dir / name).is_file():
            continue
        if allow_sample:
            stem, dot, ext = name.rpartition(".")
            sample_name = f"{stem}.sample.{ext}" if dot else f"{name}.sample"
            if (target_dir / sample_name).is_file():
                continue
        return False
    return True


def build_manifest(
    input_data: dict,
    out_dir: Path,
    site_fixtures: Path | None,
    pub_fixtures: Path | None,
    fit_fixtures: Path | None,
) -> dict:
    lab_id = input_data["lab_id"]
    rel_prefix = f"lab_summaries/{lab_id}/"

    def artifact_entry(filename: str) -> str:
        return f"{rel_prefix}{filename}"

    # Step 1: site evidence
    site_dir = site_fixtures or out_dir
    site_audit_status = read_audit_status(site_dir / "lab_site_audit.json")
    site_files_ok = _all_artifacts_present(EXPECTED_SITE_ARTIFACTS, site_dir, allow_sample=site_fixtures is not None)
    site_status = "completed" if site_audit_status in ("pass", "partial") and site_files_ok else "failed"
    site_artifacts = {a: artifact_entry(a) for a in EXPECTED_SITE_ARTIFACTS}

    # Step 2: publication profile
    pub_dir = pub_fixtures or out_dir
    pub_audit_status = read_audit_status(pub_dir / "publication_audit.json")

    if site_audit_status == "fail" or site_status == "failed":
        pub_status = "skipped"
        pub_audit_status_val = "skipped"
        pub_artifacts = {}
    else:
        pub_audit_status_val = pub_audit_status
        pub_files_ok = _all_artifacts_present(EXPECTED_PUB_ARTIFACTS, pub_dir, allow_sample=pub_fixtures is not None)
        pub_status = "completed" if pub_audit_status in ("pass", "partial") and pub_files_ok else "failed"
        pub_artifacts = {a: artifact_entry(a) for a in EXPECTED_PUB_ARTIFACTS}

    # Step 3: lab profile synthesis
    fit_dir = fit_fixtures or out_dir

    if site_audit_status == "fail" or site_status == "failed" or pub_audit_status == "fail" or pub_status == "failed":
        fit_status = "skipped"
        fit_audit_status_val = "skipped"
        fit_artifacts = {}
    else:
        fit_audit_status = read_audit_status(fit_dir / "lab_summary_audit.json")
        fit_audit_status_val = fit_audit_status
        fit_files_ok = _all_artifacts_present(EXPECTED_FIT_ARTIFACTS, fit_dir, allow_sample=fit_fixtures is not None)
        fit_status = "completed" if fit_audit_status in ("pass", "partial") and fit_files_ok else "failed"
        fit_artifacts = {a: artifact_entry(a) for a in EXPECTED_FIT_ARTIFACTS}

    # overall_status
    step_statuses = [site_status, pub_status, fit_status]
    if "failed" in step_statuses:
        overall = "failed"
    elif all(s in ("completed", "partial") for s in step_statuses):
        overall = "completed"
    else:
        overall = "partial"

    steps = [
        {
            "skill": "lab-site-evidence-extraction",
            "status": site_status,
            "audit_status": site_audit_status,
            "artifacts": site_artifacts,
        },
        {
            "skill": "lab-publication-profile",
            "status": pub_status,
            "audit_status": pub_audit_status_val,
            "artifacts": pub_artifacts,
        },
        {
            "skill": "lab-profile-synthesis",
            "status": fit_status,
            "audit_status": fit_audit_status_val,
            "artifacts": fit_artifacts,
        },
    ]

    return {
        "lab_id": lab_id,
        "lab_name": input_data.get("lab_name", ""),
        "pi_name": input_data.get("pi_name", ""),
        "institution": input_data.get("institution", ""),
        "lab_url": input_data.get("lab_url", ""),
        "input_mode": input_data.get("input_mode", "from_lab_url"),
        "steps": steps,
        "overall_status": overall,
    }


VALIDATORS = (
    "validate_lab_site_artifacts.py",
    "validate_publication_profile_artifacts.py",
    "validate_lab_summary_artifacts.py",
)


def validate_run(manifest: dict, folder: Path, skills: Path) -> None:
    """Run the installed validators against the canonical files before publishing."""
    failed = False
    partial = False
    for step, checker in zip(manifest["steps"], VALIDATORS):
        if failed:
            step.update(status="skipped", audit_status="skipped", artifacts={})
            continue
        validator = skills / step["skill"] / "scripts" / checker
        result = subprocess.run([sys.executable, str(validator), str(folder)],
                                capture_output=True, text=True)
        step["validation_status"] = "fail" if result.returncode else "pass"
        if result.returncode or step["status"] != "completed":
            failed = True
            step["status"] = "failed"
            step["diagnostic"] = (result.stderr or result.stdout or "Audit failed").strip()[:2000]
            print(step["diagnostic"], file=sys.stderr)
        elif step["audit_status"] == "partial":
            partial = True
            step["status"] = "partial"
    if not failed:
        profile = read_json(folder / "lab_profile.json")
        inputs = read_json(folder / "lab_summary_input.json")
        context = profile.get("discipline_context", {})
        if inputs.get("disciplines") or (folder / "discipline_context.json").exists():
            try:
                selector = skills / "academic-lab-summarizer/scripts/select_disciplines.py"
                expected, _ = runpy.run_path(str(selector))["select"](inputs)
                if context != expected:
                    raise ValueError("Stale discipline selection. Rerun select_disciplines.py and synthesis.")
            except (OSError, ValueError) as exc:
                failed = True
                manifest["steps"][-1].update(status="failed", validation_status="fail", diagnostic=str(exc))
                print(str(exc), file=sys.stderr)
        for name in ("as_of", "pi_id", "publication_window", "publication_coverage"):
            manifest[name] = profile.get(name)
        manifest["funding_coverage"] = profile.get("funding_summary", {}).get("coverage", "unknown")
        manifest["disciplines"] = context.get("guides", [])
    manifest["schema_version"] = 2
    manifest["overall_status"] = "failed" if failed else ("partial" if partial else "completed")
    if not failed:
        manifest["validated_files"] = {
            f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in folder.iterdir()
            if f.is_file() and f.suffix in (".md", ".json", ".jsonl") and f.name != "lab_summary_manifest.json"
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Path to lab_summary_input.json")
    parser.add_argument("--out", required=True, help="Output directory for manifest")
    parser.add_argument("--site-fixtures", help="Directory with site evidence fixtures")
    parser.add_argument("--pub-fixtures", help="Directory with publication profile fixtures")
    parser.add_argument("--fit-fixtures", help="Directory with lab profile synthesis fixtures")
    parser.add_argument("--skills-root", type=Path, default=Path(__file__).resolve().parent.parent.parent.parent,
                        help="Directory containing all four skills when running a copied template")
    args = parser.parse_args()

    input_data = read_json(Path(args.input))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    site_fix = Path(args.site_fixtures) if args.site_fixtures else None
    pub_fix = Path(args.pub_fixtures) if args.pub_fixtures else None
    fit_fix = Path(args.fit_fixtures) if args.fit_fixtures else None

    dirs = [site_fix, pub_fix, fit_fix]
    example = any(d and d.resolve() != out_dir.resolve() for d in dirs)
    if example:
        if not all(d and d.name == "examples" for d in dirs):
            parser.error("Keep all real artifacts in --out. Separate directories are for packaged examples only.")
        manifest = build_manifest(input_data, out_dir, *dirs)
        manifest["example_only"] = True
    else:
        if Path(args.input).resolve() != (out_dir / "lab_summary_input.json").resolve():
            parser.error("Real runs require --input <out>/lab_summary_input.json")
        manifest = build_manifest(input_data, out_dir, None, None, None)
        validate_run(manifest, out_dir, args.skills_root)

    manifest_path = out_dir / "lab_summary_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")

    n_steps = len(manifest["steps"])
    completed = sum(1 for s in manifest["steps"] if s["status"] in ("completed", "partial"))
    skipped = sum(1 for s in manifest["steps"] if s["status"] == "skipped")
    print(f"Wrote {manifest_path}: {n_steps} steps, {completed} completed/partial, {skipped} skipped, overall={manifest['overall_status']}")


    return 1 if manifest["overall_status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
