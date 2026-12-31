"""Copyable template to audit lab-publication-profile artifacts and write publication_audit.json.

This template is stdlib-only and does not perform network requests.
For real runs, copy into <run>/tools/ and adapt the audit logic if needed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_publication_profile import build_publication_audit, read_json, read_jsonl, write_json


def audit(artifact_dir: Path) -> dict[str, Any]:
    required = ["publication_search_plan.json", "publication_candidates.jsonl",
                "publications.curated.json", "publication_evidence.jsonl", "research_theme_profile.json"]
    for filename in required:
        if not (artifact_dir / filename).is_file():
            raise FileNotFoundError(f"Missing publication input: {filename}")
    return build_publication_audit(
        read_json(artifact_dir / "publication_search_plan.json", {}),
        read_jsonl(artifact_dir / "publication_candidates.jsonl"),
        read_json(artifact_dir / "publications.curated.json", {}),
        read_jsonl(artifact_dir / "publication_evidence.jsonl"),
        read_jsonl(artifact_dir / "publication_search_log.jsonl"),
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit lab-publication-profile artifacts."
    )
    parser.add_argument("artifact_dir", type=Path)
    args = parser.parse_args()
    report = audit(args.artifact_dir)
    write_json(args.artifact_dir / "publication_audit.json", report)
    print(f"Audit {report['status']}: wrote {args.artifact_dir / 'publication_audit.json'}")
    return 0 if report["status"] in {"pass", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
