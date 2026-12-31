#!/usr/bin/env python3
"""Validate site observations and recompute their audit.

Checks lab_summary_input.json, lab_site_plan.json, lab_pages.jsonl,
lab_site_evidence.jsonl, and lab_site_audit.json against the contract.
No network calls, no file mutation.
"""

from __future__ import annotations

import argparse
import json
import runpy
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


ALLOWED_CLAIM_TYPES = {
    "research_direction", "pi_info", "lab_member", "alumni",
    "publication_ref", "position_signal", "funding_signal", "lab_url",
    "facility", "other",
}

ALLOWED_EVIDENCE_QUALITY = {
    "research_description", "profile_snippet", "link_text_only", "none",
}

ALLOWED_EXTRACTION_STATUS = {
    "extracted", "partial", "unavailable", "skipped",
}

ALLOWED_CONFIDENCE = {"high", "medium", "low", "unknown"}


def _is_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _load_json(path: Path) -> tuple[Any, list[str]]:
    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            return json.load(fh), []
    except Exception as exc:
        return None, [f"Failed to read {path.name}: {exc}"]


def _load_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    if not path.exists():
        return [], [f"File not found: {path.name}"]
    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            for i, line in enumerate(fh, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                    if isinstance(row, dict):
                        rows.append(row)
                    else:
                        errors.append(f"{path.name} line {i}: expected JSON object")
                except json.JSONDecodeError as exc:
                    errors.append(f"{path.name} line {i}: JSON decode error: {exc}")
    except Exception as exc:
        errors.append(f"Failed to read {path.name}: {exc}")
    return rows, errors


def _validate_lab_summary_input(data: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["lab_summary_input.json must be a JSON object."]
    for field in ("lab_id", "lab_name", "pi_name", "institution", "lab_url"):
        if not isinstance(data.get(field), str) or not data[field].strip():
            errors.append(f"lab_summary_input.json missing required field: {field}")
    if "lab_url" in data and not _is_url(data["lab_url"]):
        errors.append("lab_summary_input.json lab_url must be an http(s) URL.")
    return errors


def _validate_lab_site_plan(data: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["lab_site_plan.json must be a JSON object."]
    for field in ("lab_url", "allowed_domains", "entry_urls", "crawl_limits"):
        if field not in data:
            errors.append(f"lab_site_plan.json missing required field: {field}")
    if "lab_url" in data and not _is_url(data["lab_url"]):
        errors.append("lab_site_plan.json lab_url must be an http(s) URL.")
    if "entry_urls" in data:
        urls = data["entry_urls"]
        if not isinstance(urls, list) or not all(_is_url(u) for u in urls):
            errors.append("lab_site_plan.json entry_urls must be a list of http(s) URLs.")
    crawl_limits = data.get("crawl_limits")
    if not isinstance(crawl_limits, dict):
        errors.append("lab_site_plan.json crawl_limits must be an object.")
    else:
        for key in ("max_pages", "max_depth"):
            if type(crawl_limits.get(key)) is not int or crawl_limits[key] <= 0:
                errors.append(f"lab_site_plan.json crawl_limits.{key} must be a positive integer.")
    return errors


def _validate_lab_pages(rows: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen = set()
    for i, row in enumerate(rows):
        row_label = f"lab_pages.jsonl row {i + 1}"
        pid = row.get("page_id")
        if type(pid) is not int or pid < 1 or pid in seen:
            errors.append(f"{row_label} invalid or duplicate page_id")
        else:
            seen.add(pid)
        for field in ("page_id", "url", "depth"):
            if field not in row:
                errors.append(f"{row_label} missing required field: {field}")
        if "url" in row and not _is_url(row["url"]):
            errors.append(f"{row_label} url must be an http(s) URL.")
        if "depth" in row and (type(row["depth"]) is not int or row["depth"] < 0):
            errors.append(f"{row_label} depth must be a non-negative integer.")
    return errors


def _validate_lab_site_evidence(rows: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    has_research_direction = False
    seen = set()
    for i, row in enumerate(rows):
        row_label = f"lab_site_evidence.jsonl row {i + 1}"
        eid = row.get("evidence_id")
        if type(eid) is not int or eid < 1 or eid in seen:
            errors.append(f"{row_label} invalid or duplicate evidence_id")
        else:
            seen.add(eid)
        if not isinstance(row.get("snippet"), str) or (
            row.get("extraction_status") in ("extracted", "partial") and not row["snippet"].strip()
        ):
            errors.append(f"{row_label} missing source text")
        if row.get("claim_type") == "position_signal":
            for key in ("posted_date", "last_verified_date", "application_deadline"):
                value = row.get(key)
                if value is not None and value != "":
                    try:
                        if date.fromisoformat(value).isoformat() != value:
                            raise ValueError
                    except (ValueError, TypeError):
                        errors.append(f"{row_label} {key} must be YYYY-MM-DD")
            for key in ("position_id", "application_method", "funding_requirement",
                        "last_observed_or_posted_date"):
                if row.get(key) is not None and not isinstance(row[key], str):
                    errors.append(f"{row_label} {key} must be text")
        for field in ("evidence_id", "lab_id", "source_url", "snippet",
                      "claim_type", "evidence_quality", "extraction_status"):
            if field not in row:
                errors.append(f"{row_label} missing required field: {field}")
        if "source_url" in row and not _is_url(row["source_url"]):
            errors.append(f"{row_label} source_url must be an http(s) URL.")
        for key, choices in (
            ("claim_type", ALLOWED_CLAIM_TYPES),
            ("evidence_quality", ALLOWED_EVIDENCE_QUALITY),
            ("extraction_status", ALLOWED_EXTRACTION_STATUS),
            ("confidence", ALLOWED_CONFIDENCE),
        ):
            if key in row and (not isinstance(row[key], str) or row[key] not in choices):
                errors.append(f"{row_label} invalid {key}: {row[key]}")
        if row.get("claim_type") == "research_direction" and row.get("extraction_status") in (
            "extracted", "partial", "unavailable"
        ):
            has_research_direction = True
    if rows and not has_research_direction:
        errors.append("lab_site_evidence.jsonl: missing research_direction evidence")
    return errors


def _validate_lab_site_audit(data: Any, pages: list[dict], evidence: list[dict]) -> list[str]:
    if not isinstance(data, dict):
        return ["lab_site_audit.json must be a JSON object."]
    # Load only the bundled code, even when the caller uses runpy from another directory.
    module = runpy.run_path(str(Path(__file__).resolve().with_name("audit_lab_site_evidence.py")))
    expected = module["build_audit"](pages, evidence)
    errors = []
    for field in ("status", "observations_sha256", "blocking_failures", "warnings", "repair_hints"):
        if data.get(field) != expected[field]:
            errors.append(f"lab_site_audit.json {field} differs from current site observations")
    metrics = data.get("metrics")
    if not isinstance(metrics, dict):
        errors.append("lab_site_audit.json metrics must be an object.")
    else:
        for key, value in expected["metrics"].items():
            # Python equality conflates 1 with true and 0 with false, even in nested counts.
            if json.dumps(metrics.get(key), sort_keys=True) != json.dumps(value, sort_keys=True):
                errors.append(f"lab_site_audit.json metrics.{key} differs from current site observations")
    if errors:
        errors.append("Rerun audit_lab_site_evidence.py with the current inputs.")
    return errors


def validate_dir(artifact_dir: Path, sample_names: bool = False) -> list[str]:
    errors: list[str] = []

    def load(name: str) -> Any:
        path = artifact_dir / name
        if sample_names:
            path = path.with_name(f"{path.stem}.sample{path.suffix}")
        reader = _load_jsonl if path.suffix == ".jsonl" else _load_json
        rows, read_errors = reader(path)
        errors.extend(read_errors)
        return rows

    data = load("lab_summary_input.json")
    plan = load("lab_site_plan.json")
    pages = load("lab_pages.jsonl")
    evidence = load("lab_site_evidence.jsonl")
    audit = load("lab_site_audit.json")

    errors.extend(_validate_lab_summary_input(data))
    errors.extend(_validate_lab_site_plan(plan))
    errors.extend(_validate_lab_pages(pages))
    errors.extend(_validate_lab_site_evidence(evidence))
    if not pages:
        errors.append("lab_pages.jsonl: no pages")
    if not evidence:
        errors.append("lab_site_evidence.jsonl: no evidence")
    if isinstance(data, dict):
        lab_id = data.get("lab_id")
        if isinstance(plan, dict) and plan.get("lab_url") != data.get("lab_url"):
            errors.append("lab_site_plan.json: inconsistent lab_url")
        if any(row.get("lab_id", lab_id) != lab_id for row in pages):
            errors.append("lab_pages.jsonl: inconsistent lab_id")
        if any(row.get("lab_id") != lab_id for row in evidence):
            errors.append("lab_site_evidence.jsonl: inconsistent lab_id")
    if not errors:
        errors.extend(_validate_lab_site_audit(audit, pages, evidence))
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate site observations and recompute their audit."
    )
    parser.add_argument(
        "artifact_dir",
        type=Path,
        nargs="?",
        help="Directory containing the artifact files to validate.",
    )
    parser.add_argument(
        "--examples",
        action="store_true",
        help="Validate the synthetic example files from examples/.",
    )
    args = parser.parse_args(argv)

    if args.examples:
        examples_dir = Path(__file__).resolve().parent.parent / "examples"
        artifact_dir = examples_dir
        label = "synthetic examples"
        sample_names = True
    else:
        if args.artifact_dir is None:
            parser.error("artifact_dir is required without --examples")
        artifact_dir = args.artifact_dir
        label = str(artifact_dir)
        sample_names = False

    errors = validate_dir(artifact_dir, sample_names=sample_names)
    if errors:
        print(f"INVALID: {label}")
        for error in errors:
            print(f"  - {error}")
        return 1

    print(f"VALID: {label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
