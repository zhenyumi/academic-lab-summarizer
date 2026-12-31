#!/usr/bin/env python3
"""Check migration-specific policy invariants for academic-lab-summarizer."""

from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCAN_DIRS = [
    "lab-site-evidence-extraction",
    "lab-publication-profile",
    "lab-profile-synthesis",
    "academic-lab-summarizer",
]
TEXT_SUFFIXES = {".md", ".py", ".yaml", ".json", ".jsonl", ".sh"}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def check_skill_metadata(errors: list[str]) -> None:
    """Check the discovery fields used by agents in the four sibling skills."""
    for directory in SCAN_DIRS:
        path = ROOT / directory / "SKILL.md"
        if not path.is_file():
            errors.append(f"{directory}/SKILL.md is missing")
            continue
        lines = read(path).splitlines()
        if not lines or lines[0] != "---" or "---" not in lines[1:]:
            errors.append(f"{directory}/SKILL.md is missing front matter")
            continue
        header = lines[1:lines.index("---", 1)]
        for key in ("name", "description"):
            if not any(line.startswith(key + ":") and line.partition(":")[2].strip() for line in header):
                errors.append(f"{directory}/SKILL.md is missing {key}")


def check_publication_priority(errors: list[str]) -> None:
    text = read(ROOT / "lab-publication-profile" / "SKILL.md")
    contract = read(ROOT / "lab-publication-profile" / "references" / "publication-profile-contract.md")
    combined = text + "\n" + contract
    required = [
        "OpenAlex",
        "Semantic Scholar",
        "PubMed",
        "Crossref",
        "bioRxiv",
        "medRxiv",
        "arXiv",
        "lab_website",
        "Tier 0",
        "Tier 1",
        "Tier 2",
        "primary_context",
        "publication_search_plan.json",
    ]
    for token in required:
        if token not in combined:
            errors.append(f"publication priority policy missing token: {token}")


def check_position_contract(errors: list[str]) -> None:
    sample_path = ROOT / "lab-profile-synthesis" / "examples" / "position_signals.sample.json"
    data = json.loads(read(sample_path))
    if "signals" not in data:
        errors.append("position_signals.sample.json missing signals")
        return
    for sig in data["signals"]:
        for field in (
            "source_url",
            "snippet",
            "position_category",
            "signal_strength",
            "evidence_refs",
            "confidence",
            "last_observed_or_posted_date",
        ):
            if field not in sig:
                errors.append(f"position signal {sig.get('signal_id', '?')} missing {field}")
        if sig.get("position_category") in {"other", "none"} and sig.get("signal_strength") == "confirmed_opening":
            errors.append("generic/none position category was labeled confirmed_opening")

    report_text = read(ROOT / "lab-profile-synthesis" / "examples" / "report.sample.md")
    for section in (
        "## Position Signals",
        "## Important Recent Publications",
        "## Methods and Approaches",
        "## Funding/Resource Indicators",
        "## Limitations",
    ):
        if section not in report_text:
            errors.append(f"report.sample.md missing required section: {section}")


def check_old_names(errors: list[str]) -> None:
    forbidden = [
        "Postdoc Finder",
        "postdoc-finder",
        "institution-crawl-report",
        "lab-result-curation",
        "postdoc-deep-dive-workflow",
        "lab-postdoc-fit-assessment",
        "reports/finder",
        "reports/deep-dive",
        "deep_dive_manifest",
        "deep_dive_input",
        "postdoc_fit_assessment",
        "postdoc_fit_audit",
    ]
    self_path = Path(__file__).resolve()
    for directory in SCAN_DIRS:
        for path in (ROOT / directory).rglob("*"):
            if path.resolve() == self_path or not path.is_file() or path.suffix not in TEXT_SUFFIXES:
                continue
            try:
                text = read(path)
            except UnicodeDecodeError:
                continue
            for token in forbidden:
                if token in text:
                    errors.append(f"old migration name found in {path.relative_to(ROOT)}: {token}")


def check_script_execution_required(errors: list[str]) -> None:
    synth_skill = read(ROOT / "lab-profile-synthesis" / "SKILL.md")
    orchestrator_skill = read(ROOT / "academic-lab-summarizer" / "SKILL.md")
    required_in_synth = [
        "run_lab_profile_synthesis.py",
        "validate_lab_summary_artifacts.py",
    ]
    required_in_orch = [
        "validate_lab_site_artifacts.py",
        "validate_publication_profile_artifacts.py",
        "validate_lab_summary_artifacts.py",
        "must be produced by running",
    ]
    for token in required_in_synth:
        if token not in synth_skill:
            errors.append(f"lab-profile-synthesis/SKILL.md missing required token: {token}")
    for token in required_in_orch:
        if token not in orchestrator_skill:
            errors.append(f"academic-lab-summarizer/SKILL.md missing required token: {token}")


def main() -> int:
    errors: list[str] = []
    check_skill_metadata(errors)
    if not errors:
        check_publication_priority(errors)
        check_position_contract(errors)
        check_script_execution_required(errors)
    check_old_names(errors)
    if errors:
        print("INVALID: migration policy")
        for error in errors:
            print(f"  - {error}")
        return 1
    print("VALID: migration policy")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
