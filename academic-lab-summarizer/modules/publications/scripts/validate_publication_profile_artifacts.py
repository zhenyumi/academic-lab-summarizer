#!/usr/bin/env python3
"""Validate publication artifacts against the raw observations and current review."""

from __future__ import annotations

import argparse
import json
import runpy
import sys
from pathlib import Path
from typing import Any


ALLOWED_PUBLICATION_TYPE = {"peer_reviewed", "preprint", "unknown"}

ALLOWED_MATCH_TIER = {"confirmed", "likely", "ambiguous", "rejected"}

ALLOWED_AFFILIATION_MATCH = {"confirmed", "likely", "unknown", "partial"}

ALLOWED_EVIDENCE_TYPE = {
    "affiliation_match", "topic_overlap", "coauthor_overlap",
    "lab_page_overlap", "doi_match", "ambiguous_name_match", "other",
}

ALLOWED_SOURCE_ROLE = {"primary", "supplementary", "conditional_primary", "verification", "primary_context"}

ALLOWED_SOURCE_TIER = {0, 1, 2}

ALLOWED_OUTCOME = {
    "found_sufficient", "found_insufficient", "no_results",
    "error", "skipped", "not_activated", "timeout", "rate_limited",
}

ALLOWED_AUDIT_STATUS = {"pass", "partial", "fail"}

ALLOWED_STOP_REASON = {
    "tier0_sufficient", "tier0_plus_tier1_sufficient", "tier1_sufficient",
    "insufficient_tier1",
    "tier1_plus_tier2_sufficient", "tier1_plus_tier2_insufficient",
    "all_tiers_insufficient",
}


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
                    item = json.loads(line)
                    if isinstance(item, dict):
                        rows.append(item)
                    else:
                        errors.append(f"{path.name} line {i}: expected an object")
                except json.JSONDecodeError as exc:
                    errors.append(f"{path.name} line {i}: JSON decode error: {exc}")
    except Exception as exc:
        errors.append(f"Failed to read {path.name}: {exc}")
    return rows, errors


def _validate_search_plan(data: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["publication_search_plan.json must be a JSON object."]
    for field in ("lab_name", "pi_name", "institution", "search_sources"):
        if field not in data:
            errors.append(f"publication_search_plan.json missing required field: {field}")
    sources = data.get("search_sources")
    if not isinstance(sources, list):
        errors.append("publication_search_plan.json search_sources must be a list.")
        return errors
    for i, src in enumerate(sources):
        label = f"publication_search_plan.json search_sources[{i}]"
        for field in ("source", "tier", "role", "rationale"):
            if field not in src:
                errors.append(f"{label} missing required field: {field}")
        if src.get("tier") not in ALLOWED_SOURCE_TIER:
            errors.append(f"{label} invalid tier: {src.get('tier')}")
        if src.get("role") not in ALLOWED_SOURCE_ROLE:
            errors.append(f"{label} invalid role: {src.get('role')}")
    tier0_sources = {s["source"] for s in sources if s.get("tier") == 0 and "source" in s}
    tier1_sources = {s["source"] for s in sources if s.get("tier") == 1 and "source" in s}
    tier2_sources = {s["source"] for s in sources if s.get("tier") == 2 and "source" in s}
    if not tier1_sources:
        errors.append("publication_search_plan.json must have at least one tier 1 source.")
    for s in sources:
        if s.get("tier") == 0 and s.get("role") != "primary_context":
            errors.append(
                f"publication_search_plan.json: tier 0 source {s.get('source')} must have role 'primary_context'."
            )
    if data.get("biomedical_relevant") and "pubmed" not in tier1_sources:
        errors.append(
            "publication_search_plan.json: biomedical_relevant=true but PubMed not in tier 1 sources."
        )
    return errors


def _validate_candidates(rows: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_ids: set[int] = set()
    for i, row in enumerate(rows):
        label = f"publication_candidates.jsonl row {i + 1}"
        for field in ("candidate_id", "title", "authors", "year", "source_db",
                      "source_id", "publication_type", "match_evidence"):
            if field not in row:
                errors.append(f"{label} missing required field: {field}")
        cid = row.get("candidate_id")
        if type(cid) is not int:
            errors.append(f"{label} candidate_id must be an integer")
        else:
            if cid in seen_ids:
                errors.append(f"{label} duplicate candidate_id: {cid}")
            seen_ids.add(cid)
        if not isinstance(row.get("source_db"), str):
            errors.append(f"{label} invalid source_db")
        if row.get("publication_type") and row["publication_type"] not in ALLOWED_PUBLICATION_TYPE:
            errors.append(f"{label} invalid publication_type: {row['publication_type']}")
        if "authors" in row and not isinstance(row["authors"], list):
            errors.append(f"{label} authors must be a list.")
        me = row.get("match_evidence")
        if isinstance(me, dict):
            if "affiliation_match" in me and me["affiliation_match"] not in ALLOWED_AFFILIATION_MATCH:
                errors.append(
                    f"{label} match_evidence.affiliation_match invalid: {me['affiliation_match']}"
                )
        elif me is not None:
            errors.append(f"{label} match_evidence must be an object.")
    return errors


def _validate_curated(data: Any, candidates: list[dict[str, Any]] | None) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["publications.curated.json must be a JSON object."]
    for field in ("lab_id", "publications", "tier_counts"):
        if field not in data:
            errors.append(f"publications.curated.json missing required field: {field}")
    pubs = data.get("publications")
    if not isinstance(pubs, list):
        errors.append("publications.curated.json publications must be a list.")
        return errors
    if any(not isinstance(pub, dict) for pub in pubs):
        return ["publications.curated.json entries must be objects."]
    seen_ids: set[int] = set()
    raw = {c.get("candidate_id"): c for c in candidates or [] if type(c.get("candidate_id")) is int}
    used = set()
    for i, pub in enumerate(pubs):
        label = f"publications.curated.json publications[{i}]"
        for field in ("candidate_id", "title", "authors", "year", "match_tier",
                      "match_rationale", "source_db"):
            if field not in pub:
                errors.append(f"{label} missing required field: {field}")
        cid = pub.get("candidate_id")
        if type(cid) is not int:
            errors.append(f"{label} candidate_id must be an integer")
        else:
            if cid in seen_ids:
                errors.append(f"{label} duplicate candidate_id in curated: {cid}")
            seen_ids.add(cid)
        if pub.get("match_tier") not in ALLOWED_MATCH_TIER:
            errors.append(f"{label} invalid match_tier: {pub['match_tier']}")
        if not isinstance(pub.get("source_db"), str):
            errors.append(f"{label} invalid source_db")
        if pub.get("lab_id", data.get("lab_id")) != data.get("lab_id"):
            errors.append(f"{label} mismatched lab_id")
        raw_ids = pub.get("source_candidate_ids", [cid])
        if not isinstance(raw_ids, list) or not raw_ids or any(type(k) is not int for k in raw_ids):
            errors.append(f"{label} invalid source_candidate_ids")
            continue
        if candidates is not None and (cid not in raw_ids or any(k not in raw or k in used for k in raw_ids)):
            errors.append(f"{label} unknown or reused source candidate")
        used.update(raw_ids)
        if pub.get("research_stage", "unknown") not in {"phd", "postdoc", "previous_lab", "current_lab", "cross_stage", "unknown"}:
            errors.append(f"{label} invalid research_stage")
        if pub.get("lab_contribution", "unknown") not in {"led", "co_led", "collaboration", "none", "unknown"}:
            errors.append(f"{label} invalid lab_contribution")
        if pub.get("match_tier") in ("confirmed", "likely"):
            if pub.get("author_identity", "confirmed") != "confirmed" or pub.get("research_stage") in ("phd", "postdoc", "previous_lab"):
                errors.append(f"{label} historical or ambiguous PI included as current lab output")
            if pub.get("lab_contribution") == "none" or (pub.get("research_stage") == "cross_stage"
                    and pub.get("lab_contribution") not in {"led", "co_led", "collaboration"}):
                errors.append(f"{label} lacks current group contribution")
            for k in raw_ids:
                row = raw.get(k, {})
                evidence = row.get("match_evidence") or {}
                if not isinstance(evidence, dict) or row.get("match_tier") == "rejected" or any(
                    evidence.get(field) in (False, "mismatch", "rejected")
                    for field in ("pi_name_match", "orcid_match", "author_id_match")
                ):
                    errors.append(f"{label} contradicts explicit exclusion on source {k}")
    if candidates is not None and set(raw) != used:
        errors.append("Not all source candidates were accounted for")
    tier_counts = data.get("tier_counts")
    if isinstance(tier_counts, dict):
        for tier in ("confirmed", "likely", "ambiguous", "rejected"):
            if tier not in tier_counts:
                errors.append(f"publications.curated.json tier_counts missing key: {tier}")
        actual_counts: dict[str, int] = {}
        for pub in pubs:
            t = pub.get("match_tier", "unknown")
            actual_counts[t] = actual_counts.get(t, 0) + 1
        for tier in ("confirmed", "likely", "ambiguous", "rejected"):
            expected = tier_counts.get(tier, 0)
            actual = actual_counts.get(tier, 0)
            if expected != actual:
                errors.append(
                    f"publications.curated.json tier_counts.{tier}={expected} "
                    f"but actual count is {actual}"
                )
    return errors


def _validate_evidence(rows: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_ids: set[int] = set()
    for i, row in enumerate(rows):
        label = f"publication_evidence.jsonl row {i + 1}"
        for field in ("evidence_id", "lab_id", "candidate_id", "evidence_type",
                      "description", "source_url"):
            if field not in row:
                errors.append(f"{label} missing required field: {field}")
        eid = row.get("evidence_id")
        if isinstance(eid, int):
            if eid in seen_ids:
                errors.append(f"{label} duplicate evidence_id: {eid}")
            seen_ids.add(eid)
        if row.get("evidence_type") and row["evidence_type"] not in ALLOWED_EVIDENCE_TYPE:
            errors.append(f"{label} invalid evidence_type: {row['evidence_type']}")
    return errors


def _validate_audit(data: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["publication_audit.json must be a JSON object."]
    for field in ("status", "metrics", "source_status", "blocking_failures", "warnings"):
        if field not in data:
            errors.append(f"publication_audit.json missing required field: {field}")
    if data.get("status") and data["status"] not in ALLOWED_AUDIT_STATUS:
        errors.append(f"publication_audit.json invalid status: {data['status']}")
    if "blocking_failures" in data and not isinstance(data["blocking_failures"], list):
        errors.append("publication_audit.json blocking_failures must be a list.")
    if "warnings" in data and not isinstance(data["warnings"], list):
        errors.append("publication_audit.json warnings must be a list.")
    metrics = data.get("metrics")
    if not isinstance(metrics, dict):
        return errors + ["publication_audit.json metrics must be an object."]
    for field in ("abstract_coverage_ratio", "confirmed_likely_abstract_coverage_ratio"):
        if field not in metrics:
            errors.append(f"publication_audit.json metrics missing field: {field}")
    ss = data.get("source_status")
    if not isinstance(ss, dict):
        errors.append("publication_audit.json missing source status object")
    else:
        if ss.get("coverage", "unverified") not in {"complete", "partial", "unverified"}:
            errors.append("publication_audit.json invalid coverage")
        if "coverage" in ss and not metrics.get("sufficient") and (
            ss.get("stop_reason") in {"tier0_sufficient", "tier0_plus_tier1_sufficient", "tier1_sufficient", "tier1_plus_tier2_sufficient"}
            or data.get("status") == "pass"
        ):
            errors.append("publication_audit.json insufficient evidence reported as sufficient")
        for field in ("tier0_available", "tier1_sufficient", "tier2_attempted", "stop_reason", "sources"):
            if field not in ss:
                errors.append(f"publication_audit.json source_status missing field: {field}")
        if ss.get("stop_reason") and ss["stop_reason"] not in ALLOWED_STOP_REASON:
            errors.append(f"publication_audit.json source_status invalid stop_reason: {ss['stop_reason']}")
        sources = ss.get("sources")
        if isinstance(sources, list):
            for i, src in enumerate(sources):
                label = f"publication_audit.json source_status.sources[{i}]"
                for field in ("source", "tier", "role", "activated", "outcome"):
                    if field not in src:
                        errors.append(f"{label} missing required field: {field}")
                if src.get("tier") not in ALLOWED_SOURCE_TIER:
                    errors.append(f"{label} invalid tier: {src.get('tier')}")
                if src.get("role") and src["role"] not in ALLOWED_SOURCE_ROLE:
                    errors.append(f"{label} invalid role: {src['role']}")
                if src.get("outcome") and src["outcome"] not in ALLOWED_OUTCOME:
                    errors.append(f"{label} invalid outcome: {src['outcome']}")
    return errors


SAMPLE_NAME_MAP = {
    "publication_search_plan.json": "publication_search_plan.sample.json",
    "publication_candidates.jsonl": "publication_candidates.sample.jsonl",
    "publications.curated.json": "publications.curated.sample.json",
    "publication_evidence.jsonl": "publication_evidence.sample.jsonl",
    "publication_audit.json": "publication_audit.sample.json",
    "research_theme_profile.json": "research_theme_profile.sample.json",
}


def _check_observations(directory, sample, plan, raw, curated, evidence, audit, themes):
    """Replay source checks with the bundled runner, never a script from the artifact directory."""
    runner = runpy.run_path(str(Path(__file__).resolve().with_name("run_publication_profile.py")))
    read = runner["read_json"]
    identity = read(directory / ("lab_summary_input.sample.json" if sample else "lab_summary_input.json"), {})
    lab = {**plan, **identity}
    if lab["pi_name"] != plan["pi_name"] or lab.get("lab_id") != curated["lab_id"]:
        return ["Mismatched PI or lab identity in publication inputs"]
    errors = []
    if identity and (identity.get("publication_run_id") != plan.get("publication_run_id")
                     or ("as_of" in plan and identity.get("as_of") != plan["as_of"])):
        errors.append("Stale publication_search_plan.json. Check publication_run_id and as_of.")
    if "coverage_version" in plan:
        expected = runner["build_search_plan"](identity if identity.get("as_of") else lab)

        def required(value):
            return {s["source"] for s in value["search_sources"] if s["tier"] <= 1}

        if (expected["coverage_version"] != plan["coverage_version"]
                or expected["year_range"] != plan.get("year_range") or required(expected) != required(plan)):
            errors.append("Stale publication_search_plan.json. Rebuild the required source scope and date range.")
    indexed = {row["candidate_id"]: row for row in raw}
    merged, _ = runner["deduplicate_candidates"](raw)
    by_work = {p["work_id"]: p for p in merged}
    versions = {(p["candidate_id"], runner["_version_id"](indexed[i]), indexed[i]["publication_type"])
                for p in merged for i in p["source_candidate_ids"]}
    for row in evidence:
        if "source_version" in row and (row["candidate_id"], row["source_version"], row.get("source_kind")) not in versions:
            errors.append("Publication evidence is attached to the wrong version. Recheck the source.")
    check_credits = "authorship_version" in curated
    if check_credits and (type(curated["authorship_version"]) is not int or curated["authorship_version"] != 1):
        errors.append("Unsupported authorship_version in publications.curated.json")
    for pub in curated["publications"]:
        cid = pub["candidate_id"]
        expected = by_work.get(pub.get("work_id"))
        if not expected or expected["candidate_id"] != cid or expected["source_candidate_ids"] != pub.get("source_candidate_ids"):
            errors.append(f"Candidate {cid} has a work_id inconsistent with its source observations")
            continue
        for field in ("source_db", "source_id", "source_url", "source_validation_status", "publication_type",
                      "doi", "published_doi", "preprint_doi", "preprint_date", "preprint_date_source_url",
                      "preprint_date_status", "online_date", "year", "resources", "publication_notice", "run_id", "search_id"):
            if ("as_of" not in plan and expected.get("preprint_date_status") == "year_only"
                    and field in ("preprint_date", "preprint_date_status") and field not in pub):
                continue  # Older snapshots store only the standalone preprint year.
            if pub.get(field) != expected.get(field):
                errors.append(f"Candidate {cid} has unsupported {field}. Rebuild from source observations.")
        if runner["withheld"](expected) and (pub.get("author_identity") != "rejected"
                                             or pub["match_tier"] != "rejected" or pub.get("team_only")):
            errors.append(f"Candidate {cid} must be withheld following a publication notice")
        if expected.get("source_validation_status") == "mismatch" and (
                pub.get("author_identity") != "rejected" or pub["match_tier"] != "rejected" or
                any(row.get("source_url") for row in evidence if row["candidate_id"] == cid)):
            errors.append(f"Candidate {cid} cannot cite a mismatched source")
        if pub["match_tier"] in ("confirmed", "likely"):
            if expected.get("source_validation_status") in ("unverified", "unavailable"):
                errors.append(f"Candidate {cid} requires a verified source before attribution")
            when = runner["timing"](expected, lab)
            if (when == "before" or (when == "cross_stage" and pub.get("research_stage") != "cross_stage")
                    or (when == "uncertain" and pub.get("lab_contribution") not in ("led", "co_led", "collaboration"))):
                errors.append(f"Candidate {cid} requires review of project timing")
        sources = [indexed[key] for key in pub.get("source_candidate_ids", [cid])]
        excluded = pub["match_tier"] == "rejected" and pub.get("author_identity") == "rejected"
        absent = any(runner["_pi_absent"](row, lab["pi_name"]) for row in sources)
        if absent and not excluded:
            errors.append(f"Candidate {cid} must exclude the PI based on a complete author list")
        # Historical snapshots predate separate rank and role fields. Check every
        # new work against raw evidence, even if both derived fields were deleted.
        if check_credits or "author_rank" in pub or "author_roles" in pub:
            identity = "rejected" if absent else runner["_classify"](dict(expected), lab)[0]
            credits = runner["_pi_authorship"](expected, lab["pi_name"], identity)
            for field in credits.keys() | {"author_rank", "author_roles"}:
                if (field in pub) != (field in credits) or json.dumps(pub.get(field)) != json.dumps(credits.get(field)):
                    errors.append(f"Candidate {cid} has unsupported {field}. Rebuild from source observations.")
        if pub.get("team_only"):
            version_id = runner["_version_id"]
            team = runner["team_source"]([r for r in sources if version_id(r) == version_id(pub)], lab)
            if (not team or not excluded or pub["team_only"] is not True or pub.get("reviewed") is not True
                    or any(pub.get(field) for field in ("pi_is_senior_author", "corresponding_author",
                                                        "co_corresponding_author", "author_roles", "author_rank"))
                    or pub.get("author_position") != "unknown"
                    or any(pub.get(field) != team[field] for field in
                           ("research_stage", "lab_contribution", "authors", "match_evidence"))):
                errors.append(f"Unsupported team_only attribution for candidate {cid}")
    suffix = ".sample" if sample else ""
    log = runner["read_jsonl"](directory / f"publication_search_log{suffix}.jsonl")
    site = runner["read_jsonl"](directory / f"lab_site_evidence{suffix}.jsonl")
    review = runner["read_theme_review"](directory / f"theme_review{suffix}.json")
    if any(row.get("lab_id", lab["lab_id"]) != lab["lab_id"] for row in site + log):
        errors.append("Mismatched lab_id in site evidence or publication search log")
    expected_themes = runner["build_theme_profile"](curated, site, review)
    if json.dumps(themes, sort_keys=True) != json.dumps(expected_themes, sort_keys=True):
        errors.append("Stale research_theme_profile.json. Edit theme_review.json and rebuild.")
    expected = runner["build_publication_audit"](plan, raw, curated, evidence, log)
    for field, value in expected.items():
        if json.dumps(audit.get(field), sort_keys=True) != json.dumps(value, sort_keys=True):
            errors.append(f"Stale publication_audit.json {field}. Recompute after changing observations.")
    return errors


def validate_dir(artifact_dir: Path, sample_names: bool = False) -> list[str]:
    errors: list[str] = []

    search_plan_path = artifact_dir / (
        SAMPLE_NAME_MAP["publication_search_plan.json"]
        if sample_names else "publication_search_plan.json"
    )
    plan_data, read_errors = _load_json(search_plan_path)
    errors.extend(read_errors)
    if plan_data is not None:
        errors.extend(_validate_search_plan(plan_data))

    candidates_path = artifact_dir / (
        SAMPLE_NAME_MAP["publication_candidates.jsonl"]
        if sample_names else "publication_candidates.jsonl"
    )
    candidates, read_errors = _load_jsonl(candidates_path)
    errors.extend(read_errors)
    if candidates:
        errors.extend(_validate_candidates(candidates))

    curated_path = artifact_dir / (
        SAMPLE_NAME_MAP["publications.curated.json"]
        if sample_names else "publications.curated.json"
    )
    curated_data, read_errors = _load_json(curated_path)
    errors.extend(read_errors)
    if curated_data is not None:
        errors.extend(_validate_curated(curated_data, candidates))

    evidence_path = artifact_dir / (
        SAMPLE_NAME_MAP["publication_evidence.jsonl"]
        if sample_names else "publication_evidence.jsonl"
    )
    evidence_rows, read_errors = _load_jsonl(evidence_path)
    errors.extend(read_errors)
    if evidence_rows:
        errors.extend(_validate_evidence(evidence_rows))

    audit_path = artifact_dir / (
        SAMPLE_NAME_MAP["publication_audit.json"]
        if sample_names else "publication_audit.json"
    )
    audit_data, read_errors = _load_json(audit_path)
    errors.extend(read_errors)
    if audit_data is not None:
        errors.extend(_validate_audit(audit_data))

    themes_path = artifact_dir / (
        SAMPLE_NAME_MAP["research_theme_profile.json"]
        if sample_names else "research_theme_profile.json"
    )
    themes_data, read_errors = _load_json(themes_path)
    errors.extend(read_errors)
    if not isinstance(themes_data, dict):
        errors.append("research_theme_profile.json must be an object")

    if isinstance(curated_data, dict):
        lab_id = curated_data.get("lab_id")
        for record in [plan_data, themes_data, audit_data, *candidates, *evidence_rows]:
            if isinstance(record, dict) and record.get("lab_id", lab_id) != lab_id:
                errors.append("Mismatched lab_id across publication artifacts")
                break
        pubs = curated_data.get("publications")
        if isinstance(pubs, list):
            ids = {pub.get("candidate_id") for pub in pubs if isinstance(pub, dict) and type(pub.get("candidate_id")) is int}
            if any(type(e.get("candidate_id")) is not int or e["candidate_id"] not in ids for e in evidence_rows):
                errors.append("Unresolvable candidate_id in publication_evidence.jsonl")
    if not errors:
        try:
            errors.extend(_check_observations(artifact_dir, sample_names, plan_data, candidates,
                                              curated_data, evidence_rows, audit_data, themes_data))
        except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
            errors.append(f"Invalid publication observations: {exc}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__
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
    if not args.examples and args.artifact_dir is None:
        parser.error("Provide an artifact directory or --examples")

    if args.examples:
        examples_dir = Path(__file__).resolve().parent.parent / "examples"
        artifact_dir = examples_dir
        label = "synthetic examples"
        sample_names = True
    else:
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
