"""Recompute the synthesis audit after reviewing an existing profile."""

from __future__ import annotations

import argparse
from pathlib import Path
import runpy

# Use the installed module next to this script, never code from the dossier.
_runner = runpy.run_path(str(Path(__file__).with_name("run_lab_profile_synthesis.py")))


def audit(artifact_dir: Path) -> dict:
    names = ("position_signals.json", "lab_summary_assessment.json", "lab_profile.json",
             "lab_site_evidence.jsonl", "publication_evidence.jsonl",
             "publications.curated.json", "research_theme_profile.json")
    missing = [f"{name} not found" for name in names if not (artifact_dir / name).is_file()]
    if missing:
        return {"lab_id": "unknown", "status": "fail", "metrics": {}, "blocking": missing,
                "warnings": [], "repair_hints": []}

    read, rows = _runner["read_json"], _runner["read_jsonl"]
    profile = read(artifact_dir / "lab_profile.json")
    return _runner["build_audit"](
        profile["lab_id"], rows(artifact_dir / "lab_site_evidence.jsonl"),
        rows(artifact_dir / "publication_evidence.jsonl"),
        read(artifact_dir / "publications.curated.json"),
        read(artifact_dir / "research_theme_profile.json"),
        read(artifact_dir / "position_signals.json"),
        read(artifact_dir / "lab_summary_assessment.json"), profile,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path)
    parser.add_argument("--out", type=Path, help="Default is <artifact_dir>/lab_summary_audit.json")
    args = parser.parse_args()
    if not args.artifact_dir.is_dir():
        parser.error(f"Not a directory: {args.artifact_dir}")
    try:
        result = audit(args.artifact_dir)
        output = args.out or args.artifact_dir / "lab_summary_audit.json"
        _runner["write_json"](output, result)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(f"Audit {result['status']}: wrote {output}")
    return 1 if result["status"] == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
