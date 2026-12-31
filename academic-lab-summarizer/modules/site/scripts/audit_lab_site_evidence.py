"""Audit site evidence and write lab_site_audit.json without network access."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if line:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"Expected a JSON object in {path.name}")
                rows.append(row)
    return rows


def write_json(path: Path, data: Any) -> None:
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def audit(artifact_dir: Path) -> dict[str, Any]:
    pages = read_jsonl(artifact_dir / "lab_pages.jsonl")
    evidence = read_jsonl(artifact_dir / "lab_site_evidence.jsonl")

    return build_audit(pages, evidence)


def build_audit(pages: list[dict], evidence: list[dict]) -> dict[str, Any]:
    """Calculate the same result from imported records and from validator inputs."""
    claim_type_counts = Counter(item.get("claim_type", "unknown") for item in evidence)
    quality_counts = Counter(item.get("evidence_quality", "unknown") for item in evidence)

    pages_fetched = len(pages)
    successful_pages = sum(1 for p in pages if p.get("status_code") == 200)
    evidence_items = len(evidence)
    research_items = claim_type_counts.get("research_direction", 0)
    extracted_research_items = sum(
        1 for item in evidence
        if item.get("claim_type") == "research_direction"
        and item.get("extraction_status") in ("extracted", "partial")
        and item.get("evidence_quality") in ("research_description", "profile_snippet")
        and (item.get("snippet") or "").strip()
    )
    hiring_items = claim_type_counts.get("position_signal", 0)
    pi_info_items = claim_type_counts.get("pi_info", 0)
    funding_signal_items = claim_type_counts.get("funding_signal", 0)
    alumni_items = claim_type_counts.get("alumni", 0)
    lab_member_items = claim_type_counts.get("lab_member", 0)

    weak_count = quality_counts.get("link_text_only", 0)
    weak_ratio = round(weak_count / evidence_items, 2) if evidence_items else 0.0

    pi_info_complete = any(
        item.get("claim_type") == "pi_info"
        and item.get("extraction_status") in ("extracted", "partial")
        and item.get("evidence_quality") in ("profile_snippet", "research_description")
        and item.get("snippet")
        for item in evidence
    )

    blocking: list[str] = []
    warnings: list[str] = []
    repair_hints: list[dict[str, str]] = []

    if not pages:
        blocking.append("No pages were fetched from the lab site.")
    elif not successful_pages:
        warnings.append("No page has a recorded HTTP 200 response.")
    if not evidence:
        blocking.append("No evidence items were extracted.")
    if extracted_research_items == 0 and evidence_items > 0:
        warnings.append(
            "No substantive research_direction excerpt. Check publications for evidence."
        )
        repair_hints.append({
            "field": "site_extraction",
            "suggestion": "If the lab site is JS-rendered or minimal, retry with a browser tool or rely on publication and funding sources downstream.",
        })

    hiring_link_text_only = [
        item for item in evidence
        if item.get("claim_type") == "position_signal"
        and item.get("evidence_quality") == "link_text_only"
    ]
    if hiring_link_text_only:
        warnings.append(
            f"{len(hiring_link_text_only)} position signal(s) rely on link text alone."
        )

    if weak_ratio > 0.5 and evidence_items > 0:
        warnings.append(f"High weak evidence ratio: {weak_ratio}")
        repair_hints.append({
            "field": "extraction_focus",
            "suggestion": "Prioritize pages with substantive research descriptions over listing pages.",
        })

    unavailable_items = [
        item for item in evidence
        if item.get("extraction_status") in ("unavailable", "skipped")
    ]
    if unavailable_items:
        warnings.append(
            f"{len(unavailable_items)} evidence item(s) have unavailable/skipped extraction status."
        )

    generic_hiring = [
        item for item in evidence
        if item.get("claim_type") == "position_signal"
        and item.get("evidence_quality") == "link_text_only"
        and any(
            phrase in (item.get("snippet") or "").lower()
            for phrase in ("join our", "join us", "join the", "we are hiring")
        )
    ]
    if generic_hiring:
        warnings.append(
            f"{len(generic_hiring)} position signal(s) use generic join-us language only."
        )
        repair_hints.append({
            "field": "position_signal",
            "suggestion": "Look for specific position descriptions, deadlines, or application instructions before confirming hiring.",
        })

    if not pi_info_complete:
        warnings.append("PI info is missing from extracted evidence.")

    if blocking:
        status = "fail"
    elif warnings:
        status = "partial"
    else:
        status = "pass"

    observations = json.dumps([pages, evidence], sort_keys=True).encode("utf-8")
    return {
        "status": status,
        "observations_sha256": hashlib.sha256(observations).hexdigest(),
        "metrics": {
            "pages_fetched": pages_fetched,
            "successful_pages": successful_pages,
            "evidence_items": evidence_items,
            "research_direction_items": research_items,
            "extracted_research_direction_items": extracted_research_items,
            "position_signal_items": hiring_items,
            "pi_info_items": pi_info_items,
            "lab_member_items": lab_member_items,
            "alumni_items": alumni_items,
            "funding_signal_items": funding_signal_items,
            "weak_evidence_ratio": weak_ratio,
            "pi_info_complete": pi_info_complete,
            "quality_counts": dict(quality_counts),
            "claim_type_counts": dict(claim_type_counts),
        },
        "blocking_failures": blocking,
        "warnings": warnings,
        "repair_hints": repair_hints,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__
    )
    parser.add_argument("artifact_dir", type=Path)
    args = parser.parse_args()
    try:
        report = audit(args.artifact_dir)
        write_json(args.artifact_dir / "lab_site_audit.json", report)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(f"Audit {report['status']}: wrote {args.artifact_dir / 'lab_site_audit.json'}")
    return 0 if report["status"] in {"pass", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
