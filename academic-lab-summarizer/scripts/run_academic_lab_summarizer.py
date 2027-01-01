"""Check the three stages in order and bind the manifest to this run's files."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from privacy import MANIFEST, check_workspace, snapshot
from select_disciplines import select
from validate_lab_summary_manifest import EXPECTED_ARTIFACTS, validate_manifest

ROOT = Path(__file__).resolve().parents[1]
# The first column preserves the step identifiers in saved manifests.
STAGES = (
    ("lab-site-evidence-extraction", "site", "lab_site_audit.json", "validate_lab_site_artifacts"),
    ("lab-publication-profile", "publications", "publication_audit.json", "validate_publication_profile_artifacts"),
    ("lab-profile-synthesis", "synthesis", "lab_summary_audit.json", "validate_lab_summary_artifacts"),
)


def read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return data


def call(module: str, script: str, *args) -> None:
    owner = ROOT / "modules" / module if module else ROOT
    path = owner / "scripts" / (script + ".py")
    result = subprocess.run([sys.executable, str(path), *map(str, args)], capture_output=True, text=True)
    if result.returncode:
        text = (result.stderr or result.stdout).strip()
        if text.startswith("Traceback"):
            text = text.splitlines()[-1]
        guide = (owner / "guide.md" if module else owner / "SKILL.md").relative_to(ROOT)
        raise ValueError(f"{script} failed. See {guide}.\n{text}")
    if script == "run_publication_profile" and result.stderr.startswith("Review gap:"):
        print("Review gap: earlier passages have no current version. Check the previous snapshot.")


def run_workflow(folder: Path, prepare=None) -> dict:
    """Prepare if requested, validate immediately, then move to the next stage.

    Standalone checks and finalization supply no callback. All three validators
    still run, and a failed step prevents every subsequent step from starting.
    """
    if not prepare:
        check_workspace(folder)
    inputs = read_json(folder / "lab_summary_input.json")
    lab_id = inputs["lab_id"]
    manifest = {key: inputs.get(key, "") for key in ("lab_id", "lab_name", "pi_name", "institution", "lab_url")}
    manifest.update(schema_version=2, input_mode=inputs.get("input_mode", "from_lab_url"),
                    overall_status="completed", steps=[])
    failure = None
    for identifier, module, audit_name, validator in STAGES:
        step = dict(skill=identifier, status="skipped", audit_status="skipped", artifacts={})
        manifest["steps"].append(step)
        if failure:
            continue
        names = sorted(EXPECTED_ARTIFACTS[identifier])
        step.update(artifacts={f: f"lab_summaries/{lab_id}/{f}" for f in names}, audit_status="fail")
        try:
            if prepare:
                prepare(module, folder)
            missing = [name for name in names if not (folder / name).is_file()]
            if missing:
                raise ValueError(f"{module}: missing {', '.join(missing)}")
            status = read_json(folder / audit_name).get("status")
            if status not in ("pass", "partial"):
                raise ValueError(f"Resolve the findings in {audit_name} before continuing")
            step["audit_status"] = status
            call(module, validator, folder)
            if module == "synthesis":
                profile = read_json(folder / "lab_profile.json")
                context = profile.get("discipline_context", {})
                if inputs.get("disciplines") or (folder / "discipline_context.json").exists():
                    if context != select(inputs)[0]:
                        raise ValueError("Stale discipline selection. Run a full build.")
                for field in ("as_of", "pi_id", "publication_window", "publication_coverage"):
                    manifest[field] = profile.get(field)
                manifest["funding_coverage"] = profile.get("funding_summary", {}).get("coverage", "unknown")
                manifest["disciplines"] = context.get("guides", [])
            step.update(validation_status="pass", status="partial" if status == "partial" else "completed")
            if status == "partial":
                manifest["overall_status"] = "partial"
        except (OSError, ValueError, KeyError, TypeError) as exc:
            failure = f"{module}: {exc}"
            step.update(status="failed", validation_status="fail", diagnostic=failure[:2000])
            manifest["overall_status"] = "failed"

    if not failure:
        files = snapshot(folder)
        files.pop(MANIFEST, None)
        manifest["validated_files"] = files
        issues = validate_manifest(manifest)
        if issues:
            raise ValueError("Invalid workflow manifest: " + ", ".join(issues))
    (folder / "lab_summary_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if failure:
        raise ValueError(failure)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.input.resolve() != (args.out / "lab_summary_input.json").resolve():
        parser.error("Use --input <out>/lab_summary_input.json")
    try:
        print(run_workflow(args.out)["overall_status"])
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
