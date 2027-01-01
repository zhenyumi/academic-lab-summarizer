"""Curate local publication observations and resolve optional human theme reviews offline."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import hashlib
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from publication_searches import check_id, reconcile
    from publication_versions import (
        _normalize_title_key, _version_id, _work_id, bind_version_evidence, date_range,
        normalize_doi, timing, version_groups,
    )
finally:
    sys.path.pop(0)


def reconstruct_openalex_abstract(abstract_inverted_index: dict[str, list[int | None]] | None) -> str:
    """Reconstruct abstract text from OpenAlex abstract_inverted_index format.

    OpenAlex stores abstracts as an inverted index mapping each word to a list
    of positions where it appears. This function reconstructs the original text
    by placing words at their correct positions.

    Args:
        abstract_inverted_index: Dict mapping words to lists of integer positions.
            Example: {"The": [0], "cat": [1], "sat": [2]}

    Returns:
        Reconstructed abstract text, or empty string if input is None/empty.
    """
    if not abstract_inverted_index:
        return ""
    max_pos = -1
    for positions in abstract_inverted_index.values():
        for pos in positions:
            if isinstance(pos, int) and pos > max_pos:
                max_pos = pos
    if max_pos < 0:
        return ""
    words: list[str] = [""] * (max_pos + 1)
    for word, positions in abstract_inverted_index.items():
        for pos in positions:
            if isinstance(pos, int) and 0 <= pos <= max_pos:
                words[pos] = word
    return " ".join(w for w in words if w)


def validate_source_record(
    candidate: dict[str, Any],
    fetched_record: dict[str, Any] | None,
) -> dict[str, Any]:
    """Validate that a fetched source record matches the candidate's DOI/title.

    Args:
        candidate: The publication candidate dict with doi, source_id, source_db.
        fetched_record: The fetched record from the source API, or None if 404.

    Returns:
        Dict with 'valid' (bool) and 'issues' (list of str).
    """
    issues: list[str] = []
    if fetched_record is None:
        issues.append("Source ID not found (404)")
        return {"valid": False, "issues": issues}

    cand_doi = normalize_doi(candidate.get("doi"))
    fetched_doi_raw = fetched_record.get("doi", "")
    fetched_doi = normalize_doi(fetched_doi_raw)

    if cand_doi and fetched_doi and cand_doi != fetched_doi:
        issues.append(f"DOI mismatch: candidate={cand_doi}, fetched={fetched_doi}")

    cand_source_id = candidate.get("source_id", "")
    fetched_id = fetched_record.get("id", "")
    if cand_source_id and fetched_id and cand_source_id != fetched_id:
        issues.append(f"Source ID mismatch: candidate={cand_source_id}, fetched={fetched_id}")

    cand_title = (candidate.get("title", "") or "").strip().lower()
    fetched_title = (fetched_record.get("title", "") or "").strip().lower()
    if cand_title and fetched_title:
        cand_norm = re.sub(r"\s+", " ", cand_title)
        fetch_norm = re.sub(r"\s+", " ", fetched_title)
        if cand_norm != fetch_norm and not cand_norm.startswith(fetch_norm[:50]):
            issues.append(f"Title mismatch: candidate='{cand_title[:60]}', fetched='{fetched_title[:60]}'")

    return {"valid": len(issues) == 0, "issues": issues}


def candidate_needs_abstract(candidate: dict[str, Any]) -> bool:
    """Check if a candidate publication needs abstract enrichment.

    A candidate needs enrichment if:
    - Its abstract is empty or missing
    - Its abstract is identical to its title (not real content)
    - Its abstract is too short (< 50 chars)

    Args:
        candidate: Publication candidate dict.

    Returns:
        True if the candidate needs abstract enrichment.
    """
    abstract = candidate.get("abstract", "")
    if not abstract or len(abstract.strip()) < 50:
        return True
    title = (candidate.get("title", "") or "").strip().rstrip(".").lower()
    abstract_norm = abstract.strip().rstrip(".").lower()
    if abstract_norm == title:
        return True
    return False


def compute_abstract_coverage(
    candidates: list[dict[str, Any]],
    tiers: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Compute abstract coverage metrics for candidates.

    Args:
        candidates: List of publication candidate dicts.
        tiers: If provided, only count candidates whose match_tier is in this set.

    Returns:
        Dict with 'total', 'with_abstract', 'coverage_ratio', 'missing_abstract_ids'.
    """
    filtered = candidates
    if tiers is not None:
        filtered = [c for c in candidates if c.get("match_tier", "") in tiers]

    total = len(filtered)
    with_abstract = 0
    missing_ids: list[int] = []
    for c in filtered:
        if not candidate_needs_abstract(c):
            with_abstract += 1
        else:
            cid = c.get("candidate_id")
            if cid is not None:
                missing_ids.append(cid)

    ratio = round(with_abstract / total, 2) if total > 0 else 0.0
    return {
        "total": total,
        "with_abstract": with_abstract,
        "coverage_ratio": ratio,
        "missing_abstract_ids": missing_ids,
    }


def compute_source_validation_metrics(
    candidates: list[dict[str, Any]],
    validation_results: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    """Compute source validation metrics from validation results.

    Args:
        candidates: List of publication candidate dicts.
        validation_results: Dict mapping candidate_id to validation result dict.

    Returns:
        Dict with 'total', 'valid', 'invalid', 'unverifiable', 'invalid_source_id_count',
        'invalid_details'.
    """
    total = len(candidates)
    valid = 0
    invalid = 0
    unverifiable = 0
    invalid_details: list[dict[str, Any]] = []

    for c in candidates:
        cid = c.get("candidate_id")
        vr = validation_results.get(cid, {})
        if not vr:
            unverifiable += 1
            continue
        if vr.get("valid"):
            valid += 1
        else:
            invalid += 1
            invalid_details.append({
                "candidate_id": cid,
                "doi": c.get("doi", ""),
                "source_id": c.get("source_id", ""),
                "issues": vr.get("issues", []),
            })

    return {
        "total": total,
        "valid": valid,
        "invalid": invalid,
        "unverifiable": unverifiable,
        "invalid_source_id_count": invalid,
        "invalid_details": invalid_details,
    }


SOURCE_TIERS: dict[str, dict[str, Any]] = {
    "openalex": {"tier": 1, "role": "primary", "always_activate": True},
    "semantic_scholar": {"tier": 1, "role": "supplementary", "always_activate": True},
    "pubmed": {"tier": 1, "role": "conditional_primary", "always_activate": False, "requires": "biomedical_relevant"},
    "crossref": {"tier": 2, "role": "verification", "always_activate": False},
    "arxiv": {"tier": 2, "role": "supplementary", "always_activate": False},
    "biorxiv": {"tier": 2, "role": "supplementary", "always_activate": False},
    "medrxiv": {"tier": 2, "role": "supplementary", "always_activate": False},
    "lab_website": {"tier": 0, "role": "primary_context", "always_activate": False, "requires": "publication_ref_in_site_evidence"},
}


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_json(path: Path, data: Any) -> None:
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_search_plan(input_data: dict[str, Any]) -> dict[str, Any]:
    lab_name = input_data.get("lab_name", "")
    pi_name = input_data.get("pi_name", "")
    institution = input_data.get("institution", "")
    biomedical = bool(input_data.get("biomedical_relevant", False))
    current_year = date.fromisoformat(input_data["as_of"]).year if input_data.get("as_of") else date.today().year
    raw_yr = input_data.get("year_range")
    if (
        isinstance(raw_yr, list)
        and len(raw_yr) == 2
        and all(isinstance(y, int) for y in raw_yr)
    ):
        year_range = raw_yr
    else:
        year_range = [current_year - 5, current_year]

    if year_range[1] < year_range[0]:
        raise ValueError("Reversed publication year range")
    if "publication_run_id" in input_data:
        check_id(input_data["publication_run_id"], "publication_run_id")
    sources = []
    for source, meta in SOURCE_TIERS.items():
        if meta["tier"] == 0:
            sources.append({
                "source": source, "tier": 0, "role": meta["role"],
                "rationale": "Check website publication references as leads. Verify authorship and project origin separately.",
            })
        elif meta["tier"] == 1 and meta.get("always_activate"):
            sources.append({
                "source": source, "tier": 1, "role": meta["role"],
                "rationale": "Default primary search source.",
            })
        elif meta["tier"] == 1 and meta.get("requires") == "biomedical_relevant" and biomedical:
            sources.append({
                "source": source, "tier": 1, "role": meta["role"],
                "rationale": "PubMed is required for a biomedical search.",
            })
        elif source == "biorxiv" and biomedical:
            sources.append({
                "source": source, "tier": 1, "role": meta["role"],
                "rationale": "Check bioRxiv for relevant preprints alongside biomedical indexing services.",
            })
        elif meta["tier"] == 2:
            sources.append({
                "source": source, "tier": 2, "role": meta["role"],
                "rationale": "Use when additional coverage or bibliographic verification is needed.",
            })

    return {
        "lab_id": input_data.get("lab_id"),
        "coverage_version": 2,
        **{k: input_data[k] for k in ("publication_run_id", "as_of") if k in input_data},
        "lab_name": lab_name,
        "pi_name": pi_name,
        "institution": institution,
        "biomedical_relevant": biomedical,
        "year_range": year_range,
        "search_sources": sources,
        "excluded_sources": [
            {"source": "google_scholar", "reason": "Not recommended as automated primary source."}
        ],
    }


def _source_tier(source_db: str, biomedical: bool = False) -> int:
    if source_db == "biorxiv" and biomedical:
        return 1
    return SOURCE_TIERS.get(source_db, {}).get("tier", 2)


def _tier1_sufficient(confirmed: int, likely: int) -> bool:
    return confirmed >= 1 or likely >= 2


def _source_status(plan, raw, publications, log):
    """Observed retrieval and curated sufficiency are different measurements."""
    sources = []
    biomedical = plan.get("biomedical_relevant", False)
    active = {}
    for name, entry, ids, details in reconcile(plan, raw, log, SOURCE_TIERS):
        meta = SOURCE_TIERS.get(name, {"role": "supplementary"})
        outcome = entry.get("outcome", "not_activated")
        if details.get("scope", "author") == "author":
            active[name] = ids
            # Saving records and checking every page are separate observations.
            # Archived plans predate this distinction. Keep their audits replayable.
            if outcome == "success" and ("coverage_version" in plan or "channel" in entry):
                details.setdefault("scope_complete", False)
        if ids:
            outcome = "found_sufficient" if any(
                p.get("match_tier") in ("confirmed", "likely")
                and ids.intersection(p.get("source_candidate_ids", [p["candidate_id"]])) for p in publications
            ) else "found_insufficient"
        source = {
            "source": name, "tier": _source_tier(name, biomedical), "role": meta["role"],
            "activated": bool(ids or (entry and outcome != "skipped")),
            "activation_reason": entry.get("activation_reason", "observed" if ids or entry else "not_recorded"),
            "outcome": outcome, "candidates": len(ids),
            "duplicates": len(ids) - sum(p["candidate_id"] in ids for p in publications),
            **details,
        }
        if "rate_limit_state" in entry:
            source["rate_limit_state"] = entry["rate_limit_state"]
        sources.append(source)

    def sufficient(rows):
        tiers = Counter(p["match_tier"] for p in rows)
        return _tier1_sufficient(tiers["confirmed"], tiers["likely"])

    primary = {s["source"] for s in plan["search_sources"] if s["tier"] <= 1}

    def observed(names):
        ids = set().union(*(active.get(name, set()) for name in names))
        return (p for p in publications if ids.intersection(p.get("source_candidate_ids", [p["candidate_id"]])))

    first_ok = sufficient(observed(primary))
    second = any(s["tier"] == 2 and s["activated"] and s["source"] in active for s in sources)
    site = bool(active.get("lab_website"))
    if first_ok:
        reason = "tier0_plus_tier1_sufficient" if site else "tier1_sufficient"
    elif second:
        reason = "tier1_plus_tier2_sufficient" if sufficient(observed(active)) else "all_tiers_insufficient"
    else:
        reason = "insufficient_tier1"
    covered = {s["source"] for s in sources if s["source"] in active and s["outcome"] in
               {"no_results", "found_sufficient", "found_insufficient"}}
    searched = {s["source"] for s in sources if s.get("author_search_outcome") in ("success", "no_results")
                and s.get("scope_complete", True)}
    complete = primary - {"lab_website"} <= searched
    return {
        **({"run_id": plan["publication_run_id"]} if plan.get("publication_run_id") else {}),
        "tier0_available": site, "tier1_sufficient": first_ok, "tier2_attempted": second,
        "stop_reason": reason, "sources": sources,
        "coverage": "complete" if complete else "partial" if covered else "unverified",
    }


def _publication_sources(publication):
    return {publication.get("source_db")} | {r["source_db"] for r in publication.get("also_seen_in", [])}


_AFFILIATION_RANK = {"confirmed": 3, "likely": 2, "partial": 1, "unknown": 0}
_PUB_TYPE_RANK = {"peer_reviewed": 3, "preprint": 2, "unknown": 1}
_SOURCE_PRECEDENCE = {
    "lab_website": 6,
    "openalex": 5,
    "semantic_scholar": 4,
    "pubmed": 3,
    "crossref": 2,
    "biorxiv": 1,
    "medrxiv": 1,
    "arxiv": 1,
}


def _merge_funding_acks(existing: list[Any], incoming: list[Any]) -> list[Any]:
    seen: set[str] = set()
    merged: list[Any] = []
    for item in list(existing or []) + list(incoming or []):
        key = json.dumps(item, sort_keys=True, ensure_ascii=False) if isinstance(item, dict) else str(item).strip().lower()
        if key and key not in seen:
            seen.add(key)
            merged.append(item)
    return merged


_ROLE_FLAGS = {
    "co_first": "co_first_author", "equal_contribution": "equal_contribution",
    "corresponding": "corresponding_author", "co_corresponding": "co_corresponding_author",
}


def _author_roles(*records):
    """Keep only explicit PI credits, in a stable order independent of the source."""
    roles, denied = set(), set()
    for record in records:
        for source in (record, record["match_evidence"]):
            stated = source.get("author_roles", [])
            if not isinstance(stated, list) or any(
                    not isinstance(r, str) or r not in _ROLE_FLAGS for r in stated):
                raise ValueError("author_roles must list documented authorship roles")
            roles.update(stated)
            for role, flag in _ROLE_FLAGS.items():
                if source.get(flag) is False:
                    denied.add(role)
                if source.get(flag) is True or source.get("author_position") == role:
                    roles.add(role)
    if roles & denied or ("co_corresponding" in roles and "corresponding" in denied):
        raise ValueError("Conflicting authorship credits. Check the byline and author notes.")
    return [role for role in _ROLE_FLAGS if role in roles]


def _merge_candidate_pair(primary: dict[str, Any], secondary: dict[str, Any]) -> dict[str, Any]:
    """Merge duplicate candidate records across sources, preferring richer metadata."""
    p_type = primary.get("publication_type", "unknown")
    s_type = secondary.get("publication_type", "unknown")
    # Keep peer_reviewed as primary over preprint when merging preprint->published versions
    if _PUB_TYPE_RANK.get(s_type, 0) > _PUB_TYPE_RANK.get(p_type, 0):
        primary, secondary = secondary, primary

    merged = dict(primary)
    # Unchecked duplicates cannot supply positive evidence to a checked record.
    same_version = p_type == s_type and secondary.get("source_validation_status") not in (
        "unverified", "unavailable", "mismatch")
    # Keep abstracts and method claims attached to the correct version.
    if same_version and not candidate_needs_abstract(secondary) and (
        candidate_needs_abstract(merged) or len(secondary["abstract"]) > len(merged["abstract"])
    ):
        merged["abstract"] = secondary["abstract"]
        merged["abstract_source_url"] = secondary.get("source_url")
    if same_version and secondary.get("methods"):
        merged["methods"] = list(merged.get("methods") or []) + secondary["methods"]

    for field in ("doi", "venue", "source_url", "online_date"):
        if same_version and not merged.get(field) and secondary.get(field):
            merged[field] = secondary[field]

    # Do not let a positive hit override a conflicting identity or a review.
    me_a = dict(merged.get("match_evidence") or {})
    me_b = dict(secondary.get("match_evidence") or {})
    if same_version and len(secondary.get("authors") or []) > len(merged.get("authors") or []):
        merged["authors"] = secondary["authors"]
        me_a.pop("authors_truncated", None)
        if "authors_truncated" in me_b:
            me_a["authors_truncated"] = me_b["authors_truncated"]
    aff_a = me_a.get("affiliation_match", "unknown")
    aff_b = me_b.get("affiliation_match", "unknown")
    if same_version and _AFFILIATION_RANK.get(aff_b, 0) > _AFFILIATION_RANK.get(aff_a, 0):
        me_a["affiliation_match"] = aff_b

    pi_a = me_a.get("pi_name_match", "unknown")
    pi_b = me_b.get("pi_name_match", "unknown")
    if pi_b in (False, "rejected", "mismatch") or (same_version and pi_a in ("unknown", None)):
        me_a["pi_name_match"] = pi_b
    for key in ("orcid_match", "author_id_match"):
        if me_b.get(key) in (False, "mismatch", "rejected") or (same_version and me_a.get(key) in (None, "not_found", "unknown")):
            me_a[key] = me_b.get(key)
    for key in ("topic_overlap", "coauthor_overlap", "lab_page_overlap"):
        if same_version and me_b.get(key) is True:
            me_a[key] = True
    if same_version and _version_id(primary) == _version_id(secondary):
        for key in ("author_position", "author_rank", *_ROLE_FLAGS.values()):
            value = me_b.get(key, secondary.get(key))
            current = me_a.get(key, primary.get(key))
            if key == "author_rank" and current is not None and value is not None and current != value:
                raise ValueError("Conflicting author_rank for the same version")
            if current in (None, "unknown") and value is not None:
                me_a[key] = value
        if me_b.get("alphabetical_authorship") is True:
            me_a["alphabetical_authorship"] = True
        roles = _author_roles(primary, secondary)
        if roles:
            me_a["author_roles"] = roles
    for key in ("research_stage", "lab_contribution"):
        a, b = primary.get(key, "unknown"), secondary.get(key, "unknown")
        if not same_version and (key == "lab_contribution" or b == "current_lab"):
            continue
        if a == "unknown":
            merged[key] = b
        elif b not in ("unknown", a):
            merged[key] = "cross_stage" if key == "research_stage" else "unknown"
    if secondary.get("match_tier") == "rejected":
        merged["match_tier"] = "rejected"
        merged["match_rationale"] = secondary.get("match_rationale")
    merged["match_evidence"] = me_a

    # Merge funding acknowledgments
    acks = _merge_funding_acks(
        merged.get("funding_acknowledgments") or [],
        (secondary.get("funding_acknowledgments") or []) if same_version else [],
    )
    if acks:
        merged["funding_acknowledgments"] = acks

    # Track provenance of merged source
    seen_sources = list(merged.get("also_seen_in") or [])
    sec_entry = {
        "source_db": secondary.get("source_db", ""),
        "source_id": secondary.get("source_id", ""),
        "source_url": secondary.get("source_url", ""),
    }
    if sec_entry["source_db"] and sec_entry not in seen_sources:
        seen_sources.append(sec_entry)
    for extra in secondary.get("also_seen_in") or []:
        if extra not in seen_sources:
            seen_sources.append(extra)
    if seen_sources:
        merged["also_seen_in"] = seen_sources

    return merged


def deduplicate_candidates(candidates: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Keep the source rows intact. Only link different DOIs via explicit metadata."""
    groups = version_groups(candidates)
    deduped = []
    for key, group in groups.items():
        group.sort(key=lambda r: (-_PUB_TYPE_RANK.get(r.get("publication_type"), 0),
                                  r.get("source_validation_status") in ("unverified", "unavailable", "mismatch"),
                                  -_SOURCE_PRECEDENCE.get(r.get("source_db"), 0),
                                  str(r.get("source_id", "")), r.get("candidate_id", 0)))
        merged = dict(group[0])
        for extra in group[1:]:
            merged = _merge_candidate_pair(merged, extra)
        merged["work_id"] = key
        merged["source_candidate_ids"] = [r["candidate_id"] for r in group if "candidate_id" in r]
        bind_version_evidence(group, merged)
        deduped.append(merged)
    deduped.sort(key=lambda r: (r.get("candidate_id", 0), r["work_id"]))
    return deduped, len(candidates) - len(deduped)


def _name_key(name):
    if not isinstance(name, str):
        return ()
    if "," in name:
        family, given = name.split(",", 1)
        name = given + " " + family
    return tuple(re.findall(r"[^\W_]+", name.casefold()))


def _pi_indices(authors, pi_name):
    key = _name_key(pi_name)
    if len(key) < 2:
        return []
    return [i for i, name in enumerate(authors) if _name_key(name) == key]


def _identifier_match(evidence):
    return any(evidence.get(key) in (True, "confirmed") for key in ("orcid_match", "author_id_match"))


def _pi_possible(row, pi_name):
    """Do not rule out the PI if a full name, verified alias, ID or compatible initials occur."""
    me = row["match_evidence"]
    if _identifier_match(me):
        return True
    key = _name_key(pi_name)
    authors = row.get("authors", [])
    if len(key) < 2 or _pi_indices(authors, me.get("verified_alias")):
        return True
    for author in authors:
        name = _name_key(author)
        if not name or name == key or name == (key[-1],):
            return True
        if len(name) > 1:
            given, surname = name[0], name[-1]
            if given == key[-1]:  # family name followed by initials, no comma
                given, surname = surname, given
            if (surname == key[-1] and given[0] == key[0][0]
                    and (len(given) == 1 or len(key[0]) == 1 or given == key[0])):
                return True
    return False


def _pi_absent(row, pi_name):
    me = row["match_evidence"]
    return (me.get("authors_complete") is True and not me.get("authors_truncated")
            and bool(row.get("authors")) and not _pi_possible(row, pi_name))


def team_source(sources, lab):
    """A single reviewed observation must supply all evidence. Never splice fragments."""
    if any(_pi_possible(source, lab["pi_name"]) for source in sources):
        return None
    for source in sources:
        if source.get("source_validation_status") in ("unverified", "unavailable", "mismatch"):
            continue
        me = source["match_evidence"]
        if (source.get("reviewed") is not True or not _pi_absent(source, lab["pi_name"])
                or source.get("research_stage") != "current_lab"
                or source.get("lab_contribution") not in ("led", "co_led", "collaboration")):
            continue
        if timing(source, lab) == "before":
            continue
        quote, url = me.get("team_contribution_quote"), me.get("team_contribution_url")
        if not isinstance(quote, str) or not quote.strip() or not isinstance(url, str) or re.search(r"\s", url):
            continue
        try:
            parsed = urlsplit(url)
            if parsed.scheme in ("https", "http") and parsed.hostname:
                return source
        except ValueError:
            continue
    return None


def _pi_author_rank(authors, pi_name, match_evidence):
    """Return one-based byline order. Shared credit cannot determine numeric rank."""
    rank = match_evidence.get("author_rank")
    if rank is not None and (type(rank) is not int or rank < 1):
        raise ValueError("author_rank must be a positive integer")
    indices = _pi_indices(authors, pi_name) or _pi_indices(authors, match_evidence.get("verified_alias"))
    if len(indices) != 1 or match_evidence.get("authors_truncated"):
        return rank
    if rank is not None and rank != indices[0] + 1:
        raise ValueError("author_rank disagrees with the author list")
    return indices[0] + 1


def _infer_pi_author_position(authors, pi_name, match_evidence):
    explicit = match_evidence.get("author_position")
    if explicit in ("first", "last", "middle", "co_first"):
        return explicit
    rank = _pi_author_rank(authors, pi_name, match_evidence)
    if rank is None or match_evidence.get("authors_truncated"):
        return "unknown"
    if rank == 1:
        return "first"
    if rank > len(authors):
        return "unknown"
    return "last" if rank == len(authors) else "middle"


def _pi_authorship(row, pi_name, identity):
    fields = dict(author_position="unknown", corresponding_author=None,
                  co_corresponding_author=None, pi_is_senior_author=False)
    if identity != "confirmed" or row.get("source_validation_status") in ("unverified", "unavailable", "mismatch"):
        return fields
    evidence = {**row, **row["match_evidence"]}
    authors = row.get("authors", [])
    rank = _pi_author_rank(authors, pi_name, evidence)
    roles = _author_roles(row)
    if rank is not None:
        fields["author_rank"] = rank
    if roles:
        fields["author_roles"] = roles
    pos = "co_first" if "co_first" in roles else _infer_pi_author_position(authors, pi_name, evidence)
    co = True if "co_corresponding" in roles else evidence.get("co_corresponding_author")
    corresponding = True if co is True or "corresponding" in roles else evidence.get("corresponding_author")
    fields.update(author_position=pos, corresponding_author=corresponding, co_corresponding_author=co,
                  pi_is_senior_author=corresponding is True or (
                      pos == "last" and not evidence.get("alphabetical_authorship")))
    return fields


STAGES = {"phd", "postdoc", "previous_lab", "current_lab", "cross_stage", "unknown"}
CONTRIBUTIONS = {"led", "co_led", "collaboration", "none", "unknown"}


def withheld(row):
    return row.get("publication_notice", {}).get("kind") in ("correction_pending", "withdrawn", "retracted")


def _classify(row, lab):
    if withheld(row):
        return "rejected", "rejected", "Work withheld following a publication notice."
    if row.get("source_validation_status") == "mismatch":
        return "rejected", "rejected", "Source identity mismatch. Check the observation."
    me = row["match_evidence"]
    name = me.get("pi_name_match")
    identifiers = [me.get(field) for field in ("orcid_match", "author_id_match")]
    verified = _identifier_match(me) or len(_pi_indices(row.get("authors", []), me.get("verified_alias"))) == 1
    affiliation = me.get("affiliation_match")
    supporting = me.get("coauthor_overlap") is True or me.get("lab_page_overlap") is True
    exact = len(_pi_indices(row.get("authors", []), lab["pi_name"])) == 1
    if any(v in (False, "rejected", "mismatch") for v in [name] + identifiers):
        return "rejected", "rejected", "The PI identity is explicitly contradicted."
    if _pi_absent(row, lab["pi_name"]):
        return "rejected", "rejected", "The complete author list excludes the PI."
    identity = "confirmed" if verified or (
        exact and name != "partial" and (affiliation in ("confirmed", "likely") or supporting)
    ) else "ambiguous"
    if row.get("match_tier") == "rejected":
        return identity, "rejected", row.get("match_rationale") or "Explicit exclusion retained."
    if row.get("source_validation_status") in ("unverified", "unavailable"):
        return identity, "ambiguous", "Check the source record before attributing this publication."
    if identity != "confirmed":
        return identity, "ambiguous", "PI identity needs author-specific corroboration."
    stage = row.get("research_stage", "unknown")
    role = row.get("lab_contribution", "unknown")
    if stage not in STAGES or role not in CONTRIBUTIONS:
        raise ValueError(f"Invalid research_stage or lab_contribution for {row.get('candidate_id')}")
    if stage in ("phd", "postdoc", "previous_lab") or role == "none":
        return identity, "rejected", "PI history only. No current-group attribution."
    when = timing(row, lab)
    if when == "before":
        return identity, "rejected", "Publication predates the current group."
    if when == "cross_stage":
        stage = row["research_stage"] = "cross_stage"
    if when == "uncertain" and role not in ("led", "co_led", "collaboration"):
        return identity, "ambiguous", "Date precision cannot establish project timing relative to the group start."
    if stage == "cross_stage" and role not in ("led", "co_led", "collaboration"):
        return identity, "ambiguous", "Cross-stage work needs current-group contribution evidence."
    if me.get("topic_overlap") is True or me.get("lab_page_overlap") is True:
        if affiliation == "confirmed":
            return identity, "confirmed", "PI identity and affiliation corroborated by topic or lab listing."
        if affiliation == "likely" or supporting or role in ("led", "co_led", "collaboration"):
            return identity, "likely", "PI identified with supporting lab evidence. Check affiliation."
    return identity, "ambiguous", "Authenticated author with insufficient evidence for this group."


_STOPWORDS = {
    "about", "above", "across", "after", "against", "among", "analysis", "approach",
    "approaches", "associated", "based", "between", "both", "case", "cases", "cell",
    "cells", "cellular", "characterization", "clinical", "cohort", "combined", "common",
    "comparative", "compared", "complex", "control", "data", "demonstrate", "demonstrated",
    "derived", "described", "development", "developmental", "different", "distinct",
    "during", "effect", "effects", "evidence", "examined", "experimental", "expression",
    "factor", "factors", "findings", "following", "found", "from", "function", "functional",
    "further", "gene", "genes", "genetic", "group", "have", "here", "high", "higher",
    "human", "humans", "identified", "identify", "impact", "important", "including",
    "increased", "independent", "induced", "insights", "into", "investigate", "investigated",
    "known", "large", "levels", "line", "lines", "linked", "long", "loss", "major",
    "mechanism", "mechanisms", "mediated", "method", "methods", "mice", "model", "models",
    "molecular", "more", "most", "mouse", "multiple", "near", "network", "networks",
    "novel", "observed", "only", "other", "over", "paper", "pathways", "patient",
    "patients", "pattern", "patterns", "potential", "present", "primary", "process",
    "processes", "profile", "profiling", "program", "programs", "provide", "provided",
    "recent", "regulated", "regulates", "regulation", "related", "report", "reported",
    "research", "response", "responses", "result", "results", "reveal", "revealed",
    "review", "role", "roles", "same", "sample", "samples", "show", "showed", "shown",
    "shows", "signal", "signaling", "significant", "significantly", "single", "small",
    "specific", "state", "states", "status", "structure", "studied", "studies", "study",
    "such", "suggest", "suggests", "support", "system", "systems", "target", "targets",
    "technique", "techniques", "tested", "than", "that", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "time", "tissue", "toward", "towards",
    "treatment", "under", "understanding", "using", "used", "various", "very", "well",
    "were", "what", "when", "where", "which", "while", "with", "within", "without", "work",
}


def _tokenize_terms(text: str) -> list[str]:
    tokens = re.findall(r"[^\W_]+(?:-[^\W_]+)*", text or "")
    return [t.casefold() for t in tokens if t.casefold() not in _STOPWORDS and
            (len(t) >= 4 or (len(t) >= 2 and t.isupper())) and not t.isdigit()]


def _candidate_term_weights(candidate: dict[str, Any]) -> dict[str, int]:
    weights: dict[str, int] = {}
    for tok in _tokenize_terms(candidate.get("title", "")):
        weights[tok] = weights.get(tok, 0) + 2
    for tok in _tokenize_terms(candidate.get("abstract", "")):
        weights[tok] = weights.get(tok, 0) + 1
    return weights


def _current_research(row):
    """A link, unavailable page or training history cannot support a current direction."""
    return (
        row.get("claim_type") == "research_direction"
        and row.get("extraction_status") in ("extracted", "partial")
        and row.get("evidence_quality") in ("research_description", "profile_snippet")
        and row.get("research_stage", "unknown") in ("current_lab", "unknown")
        and not row.get("career_event")
        and not re.search(
            r"\b(past research|previous (work|research)|doctoral research|postdoc(?:toral)? research|ph\.?d\.? research)\b",
            str(row.get("section_path", "")), re.I,
        )
        and isinstance(row.get("snippet"), str) and bool(row["snippet"].strip())
        and isinstance(row.get("source_url"), str) and urlsplit(row["source_url"]).scheme in ("http", "https")
        and bool(urlsplit(row["source_url"]).hostname)
    )


def _build_domain_agnostic_themes(
    confirmed_likely: list[dict[str, Any]],
    site_evidence: list[dict[str, Any]],
    has_confirmed: bool,
) -> list[dict[str, Any]]:
    """Group papers by shared terms. Never split a single topic by position or count."""
    if not confirmed_likely:
        return []

    site_research = [ev for ev in site_evidence if _current_research(ev)]
    site_tokens: dict[int, set[str]] = {
        ev.get("evidence_id"): set(_tokenize_terms(ev.get("snippet", "")))
        for ev in site_research
        if isinstance(ev.get("evidence_id"), int)
    }

    doc_terms: dict[int, dict[str, int]] = {}
    doc_freq: dict[str, int] = {}
    total_weight: dict[str, int] = {}
    for c in confirmed_likely:
        cid = c.get("candidate_id")
        if not isinstance(cid, int):
            continue
        w = _candidate_term_weights(c)
        doc_terms[cid] = w
        for term, score in w.items():
            doc_freq[term] = doc_freq.get(term, 0) + 1
            total_weight[term] = total_weight.get(term, 0) + score

    n_docs = len(confirmed_likely)
    # Prefer discriminative terms shared across >=2 papers but not ubiquitous
    seed_candidates = [
        t for t, df in doc_freq.items()
        if 2 <= df < n_docs
    ]
    if not seed_candidates:
        seed_candidates = sorted(doc_freq, key=lambda t: (doc_freq[t], total_weight[t], t), reverse=True)[:1]
    seed_candidates.sort(key=lambda t: (doc_freq[t], total_weight[t], t), reverse=True)

    max_clusters = min(4, max(2, n_docs // 2))
    chosen_seeds: list[str] = []
    covered_docs: set[int] = set()
    for term in seed_candidates:
        docs_with_term = {cid for cid, w in doc_terms.items() if term in w}
        if not chosen_seeds or not docs_with_term.issubset(covered_docs):
            chosen_seeds.append(term)
            covered_docs |= docs_with_term
        if len(chosen_seeds) >= max_clusters:
            break

    if not chosen_seeds:
        chosen_seeds = ["Research topics pending review"]

    # Assign each publication to the seed cluster with best term overlap
    clusters: dict[str, list[int]] = {seed: [] for seed in chosen_seeds}
    for c in confirmed_likely:
        cid = c.get("candidate_id")
        if not isinstance(cid, int):
            continue
        weights = doc_terms.get(cid, {})
        if not any(seed in weights for seed in chosen_seeds):
            clusters.setdefault("Research topics pending review", []).append(cid)
            continue
        best_seed = max(
            chosen_seeds,
            key=lambda s: (weights.get(s, 0), -len(clusters[s])),
        )
        clusters[best_seed].append(cid)

    non_empty = [(seed, cids) for seed, cids in clusters.items() if cids]
    themes = []
    for tid, (seed, cids) in enumerate(non_empty, 1):
        if seed == "Research topics pending review":
            # Keep these works bibliographic until an actual theme is supported.
            continue
        cluster_weights: dict[str, int] = {}
        for cid in cids:
            for t, w in doc_terms.get(cid, {}).items():
                cluster_weights[t] = cluster_weights.get(t, 0) + w
        top_words = [seed] + [
            t for t, _ in sorted(cluster_weights.items(), key=lambda x: (-x[1], x[0]))
            if t != seed
        ][:2]
        name_words = [w.upper() if any(ch.isdigit() for ch in w) or len(w) <= 3 else w.title() for w in top_words[:2]]
        name = " & ".join(name_words)
        keyword_set = set(top_words)
        sids = sorted(sid for sid, stoks in site_tokens.items() if stoks & keyword_set)
        themes.append({
            "theme_id": tid,
            "name": name,
            "description": f"Research cluster centered on {', '.join(top_words)} across {len(cids)} curated publication(s).",
            "supporting_publications": cids,
            "supporting_site_evidence_ids": sids,
            "confidence": "medium" if has_confirmed and len(cids) > 1 and seed != "Research topics pending review" else "low",
        })
    return themes


def read_theme_review(path: Path) -> dict | None:
    if not path.exists():
        return None
    review = read_json(path, None)
    if not isinstance(review, dict):
        raise ValueError("theme_review.json must contain an object")
    return review


def _reviewed_themes(review, lab_id, eligible, site_evidence):
    """Resolve durable work IDs to this run's candidate IDs. Never discard a broken citation."""
    if review.get("lab_id") != lab_id:
        raise ValueError("Mismatched or missing lab_id in theme_review.json")
    if set(review) != {"lab_id", "themes"} or not isinstance(review["themes"], list):
        raise ValueError("theme_review.json requires lab_id and a themes list")

    works = {}
    for work in eligible:
        stage = work.get("research_stage", "unknown")
        role = work.get("lab_contribution", "unknown")
        if (work.get("author_identity") != "confirmed" or work.get("team_only")
                or work.get("lab_id", lab_id) != lab_id or role == "none"
                or stage in {"phd", "postdoc", "previous_lab"}
                or (stage == "cross_stage" and role not in {"led", "co_led", "collaboration"})):
            continue
        key = work.get("work_id")
        if not key or key in works:
            raise ValueError("theme_review.json requires unique work_id values in curated publications")
        works[key] = work["candidate_id"]

    sites = {}
    for row in site_evidence:
        sid = row.get("evidence_id")
        if type(sid) is int:
            if sid in sites:
                raise ValueError(f"theme_review.json cannot resolve duplicate site evidence ID {sid}")
            sites[sid] = row

    results = []
    allowed = {"name", "description", "confidence", "supporting_work_ids", "supporting_site_evidence_ids"}
    for number, theme in enumerate(review["themes"], 1):
        label = f"theme_review.json theme {number}"
        if not isinstance(theme, dict) or set(theme) - allowed:
            raise ValueError(f"{label} must use the documented fields and stable work IDs")
        if (any(not isinstance(theme.get(k), str) or not theme[k].strip() for k in ("name", "description"))
                or theme.get("confidence") not in ("high", "medium", "low")):
            raise ValueError(f"{label} requires a name, description and high/medium/low confidence")
        keys = theme.get("supporting_work_ids", [])
        ids = theme.get("supporting_site_evidence_ids", [])
        if not isinstance(keys, list) or not isinstance(ids, list) or not (keys or ids):
            raise ValueError(f"{label} requires at least one work or site evidence reference")
        if (any(not isinstance(key, str) or not key.strip() for key in keys)
                or any(type(sid) is not int or sid < 1 for sid in ids)
                or len(keys) != len(set(keys)) or len(ids) != len(set(ids))):
            raise ValueError(f"{label} contains invalid or duplicate references")
        for key in keys:
            if key not in works:
                raise ValueError(f"{label} cites a missing or ineligible work {key!r}")
        for sid in ids:
            row = sites.get(sid, {})
            if row.get("lab_id") != lab_id or not _current_research(row):
                raise ValueError(f"{label} cites missing or unsupported site evidence {sid}")
        results.append({
            "theme_id": number, "name": theme["name"], "description": theme["description"],
            "confidence": theme["confidence"], "supporting_publications": [works[key] for key in keys],
            "supporting_site_evidence_ids": ids,
        })
    return results


def build_theme_profile(curated: dict, site_evidence: list[dict], review: dict | None = None) -> dict:
    """Use the same derivation for the initial build and subsequent validation."""
    lab_id = curated["lab_id"]
    tier_counts = curated["tier_counts"]
    curated_pubs = curated["publications"]
    confirmed_likely = [c for c in curated_pubs if c["match_tier"] in ("confirmed", "likely")]
    ambiguous = [c for c in curated_pubs if c["match_tier"] == "ambiguous"]
    peer_reviewed_count = sum(1 for c in confirmed_likely if c.get("publication_type") == "peer_reviewed")
    preprint_count = sum(1 for c in confirmed_likely if c.get("publication_type") == "preprint")
    insufficient = not _tier1_sufficient(tier_counts["confirmed"], tier_counts["likely"])

    yearly_counts: dict[str, int] = {}
    for c in confirmed_likely:
        yr = c.get("year")
        if isinstance(yr, int):
            yearly_counts[str(yr)] = yearly_counts.get(str(yr), 0) + 1
    yearly_counts = dict(sorted(yearly_counts.items()))

    senior_author_count = sum(
        1 for p in curated_pubs
        if p.get("match_tier") in ("confirmed", "likely") and p.get("pi_is_senior_author")
    )
    senior_author_ratio = round(senior_author_count / len(confirmed_likely), 2) if confirmed_likely else 0.0

    if review is None:
        themes = _build_domain_agnostic_themes(confirmed_likely, site_evidence, tier_counts["confirmed"] > 0)
        notes = "Research themes are derived from confirmed and likely publications only."
    else:
        themes = _reviewed_themes(review, lab_id, confirmed_likely, site_evidence)
        notes = "Reviewed themes cite current works or website evidence. Website-only themes describe stated plans."

    return {
        "theme_source": "automatic" if review is None else "reviewed",
        "lab_id": lab_id,
        "research_themes": themes,
        "peer_reviewed_publication_count": peer_reviewed_count,
        "preprint_count": preprint_count,
        "ambiguous_excluded_count": len(ambiguous),
        "ambiguous_publications_excluded": [c.get("candidate_id") for c in ambiguous],
        "insufficient_evidence": insufficient,
        "yearly_counts": yearly_counts,
        "senior_author_count": senior_author_count,
        "senior_author_ratio": senior_author_ratio,
        "notes": notes
        + (" No confirmed publications found." if insufficient and tier_counts["confirmed"] == 0 else ""),
    }


def build_curated_and_themes(
    candidates: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
    input_data: dict[str, Any],
    site_evidence: list[dict[str, Any]] | None = None,
    source_rows: list[dict[str, Any]] | None = None,
    theme_review: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    lab_id = input_data.get("lab_id", "unknown")
    pi_name = input_data.get("pi_name", "")
    tier_counts = {"confirmed": 0, "likely": 0, "ambiguous": 0, "rejected": 0}

    observations = {row["candidate_id"]: row for row in source_rows or candidates}
    curated_pubs = []
    for c in candidates:
        if "source_candidate_ids" not in c:
            c = deduplicate_candidates([c])[0][0]
        if c.get("publication_notice") and c["publication_notice"]["date"] > (input_data.get("as_of") or date.today().isoformat()):
            raise ValueError("Publication notice postdates the observation date")
        identity, tier, rationale = _classify(c, input_data)
        sources = [observations[k] for k in c.get("source_candidate_ids", []) if k in observations] or [c]
        if any(_pi_absent(row, pi_name) for row in sources):
            identity, tier, rationale = "rejected", "rejected", "A complete author list excludes the PI."
        team = None if withheld(c) or c.get("source_validation_status") == "mismatch" else team_source(
            [r for r in sources if _version_id(r) == _version_id(c)], input_data)
        if team:
            rationale = "Reviewed team contribution. The PI is absent from the complete author list."
        if c.get("reviewed") and tier in ("confirmed", "likely"):
            if c.get("match_tier") in ("ambiguous", "likely"):
                tier = c["match_tier"]
            rationale = c.get("match_rationale") or rationale
        tier_counts[tier] += 1
        # Version links, method annotations, provenance and any agent review travel
        # together with the selected record. Do not overwrite the raw observation.
        pub_entry = dict(c)
        for key in ("team_only", "author_rank", "author_roles", "co_first_author", "equal_contribution"):
            pub_entry.pop(key, None)
        if team:
            pub_entry["team_only"] = True
            pub_entry["reviewed"] = True
            pub_entry["match_evidence"] = dict(team["match_evidence"])
            pub_entry["authors"] = team["authors"]
        pub_entry.update({
            "author_identity": identity, "match_tier": tier, "match_rationale": rationale,
            "research_stage": (team or c).get("research_stage", "unknown"),
            "lab_contribution": (team or c).get("lab_contribution", "unknown"),
            **_pi_authorship(c, pi_name, identity if not team else "rejected"),
            "abstract": "" if candidate_needs_abstract(c) else c["abstract"],
        })
        # Keep a short excerpt without promoting it to a complete abstract.
        excerpt = (c.get("abstract") or "").strip()
        if (excerpt and not pub_entry["abstract"]
                and excerpt.rstrip(".").casefold() != c["title"].strip().rstrip(".").casefold()):
            pub_entry["abstract_excerpt"] = excerpt
        curated_pubs.append(pub_entry)

    curated = {"lab_id": lab_id, "authorship_version": 1, "publications": curated_pubs, "tier_counts": tier_counts}

    theme_profile = build_theme_profile(curated, site_evidence or [], theme_review)

    publication_evidence = []
    mapped = {origin: c["candidate_id"] for c in curated_pubs
              for origin in c.get("source_candidate_ids", [c["candidate_id"]])}
    mismatches = {r["candidate_id"] for r in curated_pubs if r.get("source_validation_status") == "mismatch"}
    # Display IDs change when a preprint gains a journal version or inputs are
    # reordered. Resolve supplied passages to their original version first.
    versions = {_version_id(source): cid for cid, source in observations.items()}
    for row in evidence_rows:
        origin = versions.get(row["source_version"]) if "source_version" in row else row.get("candidate_id")
        if mapped.get(origin) in mismatches:
            continue
        if origin not in mapped or origin not in observations:
            raise ValueError("Unresolved candidate in supplied evidence. Recheck the source version.")
        source = observations[origin]
        publication_evidence.append(dict(row, lab_id=lab_id, evidence_id=len(publication_evidence) + 1,
                                         source_version=_version_id(source), source_kind=source["publication_type"],
                                         candidate_id=mapped[origin]))
    for c in curated_pubs:
        publication_evidence.append({
            "evidence_id": len(publication_evidence) + 1, "lab_id": lab_id,
            "candidate_id": c["candidate_id"], "evidence_type": "other",
            "description": c["match_rationale"], "source_url": c.get("source_url") or
                ("https://doi.org/" + normalize_doi(c["doi"]) if c.get("doi") else ""),
            "confidence": "high" if c["match_tier"] == "confirmed" else "medium" if c["match_tier"] == "likely" else "low",
            "generated": True,
        })

    return curated, theme_profile, publication_evidence


def build_publication_audit(plan, raw, curated, evidence, log):
    """One implementation serves both the baseline and subsequent audit."""
    pubs = curated["publications"]
    eligible = [p for p in pubs if p["match_tier"] in ("confirmed", "likely")]
    counts = Counter(p["match_tier"] for p in pubs)
    types = Counter(p.get("publication_type", "unknown") for p in eligible)
    sufficient = _tier1_sufficient(counts["confirmed"], counts["likely"])
    sources = _source_status(plan, raw, pubs, log)
    returned = sorted(s["source"] for s in sources["sources"] if s["candidates"] and s.get("scope", "author") == "author")
    empty = sorted(s["source"] for s in sources["sources"] if s.get("author_search_outcome") == "no_results")
    warnings = []
    hints = []
    if not sufficient:
        warnings.append("Insufficient current-group publications. Keep prior PI work separate.")
        hints.append({"field": "sources", "suggestion": "Check identity, earlier affiliations and alternative sources."})
    if sources["coverage"] != "complete":
        warnings.append("Primary source coverage is incomplete. Missing results are unknown.")
    if counts["ambiguous"]:
        warnings.append(f"{counts['ambiguous']} unresolved publication(s) excluded.")
    if plan.get("biomedical_relevant") and "pubmed" in empty:
        warnings.append("PubMed search returned zero candidates.")
    if any(p.get("source_validation_status") == "mismatch" for p in pubs):
        warnings.append("Mismatched source records excluded. Recheck publication identifiers.")
    if any(withheld(p) for p in pubs):
        warnings.append("Publication notice. Affected work withheld from the research summary.")
    if any(p.get("preprint_date_status") == "conflict" for p in pubs):
        warnings.append("Conflicting preprint dates. Check version-specific sources.")
    if types["unknown"]:
        warnings.append("Some eligible papers have unknown publication type.")
    coverage = compute_abstract_coverage(eligible)
    if coverage["total"] and coverage["coverage_ratio"] < 0.5:
        warnings.append("Abstract coverage for the current group is below 50%.")
        hints.append({"field": "abstract", "suggestion": "Use open sources or document missing evidence."})
    def ratio(n, d):
        return round(n / d, 2) if d else 0.0

    senior = sum(bool(p.get("pi_is_senior_author")) for p in eligible)
    years = Counter(str(p["year"]) for p in eligible if isinstance(p.get("year"), int))
    metrics = {
        "total_candidates": len(pubs), "raw_candidates": len(raw),
        "duplicates_merged": len(raw) - len(pubs),
        **{k: counts[k] for k in ("confirmed", "likely", "ambiguous", "rejected")},
        "peer_reviewed": types["peer_reviewed"], "preprint": types["preprint"], "unknown_type": types["unknown"],
        "sources_used": sorted(s["source"] for s in sources["sources"] if s["activated"]),
        "sources_returning_results": returned, "sources_returning_no_results": empty,
        "provenance_complete_ratio": ratio(sum(bool(c.get("source_id") and c.get("source_db")
            and (c.get("source_url") or c.get("doi"))) for c in raw), len(raw)),
        "evidence_provenance_complete_ratio": ratio(sum(bool(e.get("source_url")) for e in evidence), len(evidence)),
        "confirmed_likely_ratio": ratio(len(eligible), len(pubs)),
        "abstract_coverage_ratio": compute_abstract_coverage(pubs)["coverage_ratio"],
        "confirmed_likely_abstract_coverage_ratio": coverage["coverage_ratio"],
        "senior_author_count": senior, "senior_author_ratio": ratio(senior, len(eligible)),
        "yearly_counts": dict(sorted(years.items())), "sufficient": sufficient,
    }
    blocking = []
    if any(p["match_tier"] in ("confirmed", "likely") and
           (p.get("author_identity", "confirmed") != "confirmed" or
            p.get("research_stage") in ("phd", "postdoc", "previous_lab")) for p in pubs):
        blocking.append("Current lab output contains unresolved or historical work.")
    return {
        "status": "fail" if blocking else "partial" if warnings else "pass",
        "lab_id": curated["lab_id"], "year_range": plan.get("year_range"),
        "metrics": metrics, "source_status": sources, "blocking_failures": blocking,
        "observations_sha256": hashlib.sha256(json.dumps([raw, log], sort_keys=True).encode()).hexdigest(),
        "warnings": warnings, "repair_hints": hints,
    }


def run(input_path: Path, output_dir: Path, fixture_dir: Path | None = None) -> None:
    lab = read_json(input_path, {})
    if not all(lab.get(k) for k in ("lab_id", "pi_name", "institution", "lab_name")):
        raise ValueError("Missing lab identity in lab_summary_input.json")
    plan = build_search_plan(lab)
    if lab.get("current_lab_start"):
        date_range(lab["current_lab_start"], "current_lab_start")
    source = fixture_dir or output_dir

    def find(filename):
        path = source / filename
        if fixture_dir and source.resolve() != output_dir.resolve() and not path.exists():
            return source / filename.replace(".jsonl", ".sample.jsonl")
        return path

    raw_path = find("publication_candidates.jsonl")
    if not raw_path.is_file():
        raise FileNotFoundError(f"Missing {raw_path}. Supply the observed candidate file.")
    raw = read_jsonl(raw_path)
    log = read_jsonl(find("publication_search_log.jsonl"))
    site = read_jsonl(output_dir / "lab_site_evidence.jsonl")
    review = read_theme_review(output_dir / "theme_review.json")
    prior = read_json(output_dir / "publications.curated.json", {})
    evidence_in = read_jsonl(find("publication_evidence.jsonl"))
    for row in [*raw, *site, *log, *evidence_in, prior,
                read_json(output_dir / "lab_summary_input.json", {})]:
        if row.get("lab_id", lab["lab_id"]) != lab["lab_id"]:
            raise ValueError("Mismatched lab_id in publication inputs")
    if len({r.get("candidate_id") for r in raw}) != len(raw) or any(
        type(c.get("candidate_id")) is not int or not c.get("source_id")
        or not isinstance(c.get("source_db"), str) or not isinstance(c.get("authors"), list)
        or not isinstance(c.get("match_evidence"), dict) or not c.get("title")
        or "year" not in c or c.get("publication_type") not in _PUB_TYPE_RANK for c in raw
    ):
        raise ValueError("Each source row needs a unique integer candidate_id and complete candidate fields")
    deduped, _ = deduplicate_candidates(raw)
    for row in deduped:
        if row.get("research_stage", "unknown") not in STAGES or row.get("lab_contribution", "unknown") not in CONTRIBUTIONS:
            raise ValueError("Unsupported research stage or lab contribution")

    # Manual decisions survive renumbering by work_id. Automatic rejection can
    # be reconsidered on fresh evidence. An explicit rejection is always binding.
    reviews = {r.get("work_id") or _work_id(r): r for r in prior.get("publications", []) if (r.get("work_id") or r.get("doi"))
               and (r.get("reviewed") or (r.get("match_tier") == "rejected"
                                         and r.get("baseline_tier") != "rejected"))}
    for c in deduped:
        old = reviews.get(c["work_id"]) or reviews.get("doi:" + normalize_doi(c.get("preprint_doi")))
        if old and old.get("publication_notice") != c.get("publication_notice"):
            old = None
        if old and c.get("match_tier") != "rejected":
            # A previously reviewed current attribution cannot undo newly observed
            # training origins, an explicit non-contribution or a cross-stage check.
            protected = set()
            if old.get("publication_type") != c.get("publication_type") or _version_id(old) != _version_id(c):
                protected.update(("methods", "lab_contribution", "research_stage"))
            if c.get("research_stage") in ("phd", "postdoc", "previous_lab", "cross_stage"):
                protected.add("research_stage")
            if c.get("lab_contribution") == "none":
                protected.add("lab_contribution")
            for key in ("match_tier", "match_rationale", "research_stage", "lab_contribution", "methods"):
                if key in old and key not in protected:
                    c[key] = old[key]
            c["reviewed"] = True

    supplied = [e for e in evidence_in if not e.get("generated")]
    if source.resolve() == output_dir.resolve() and prior:
        # Upgrade earlier records without silently losing a passage on refresh.
        old_ids = {c["candidate_id"]: _version_id(c) for c in prior.get("publications", [])}
        active_versions = {_version_id(row) for row in raw}
        retained = []
        for entry in supplied:
            if entry.get("candidate_id") in old_ids:
                entry.setdefault("source_version", old_ids[entry["candidate_id"]])
                if entry["source_version"] not in active_versions:
                    continue
            retained.append(entry)
        if len(retained) != len(supplied):
            print("Review gap: omitted passages from versions outside the current candidate set. "
                  "Check the previous snapshot before restoring them.", file=sys.stderr)
        supplied = retained
    curated, themes, evidence = build_curated_and_themes(deduped, supplied, lab, site, raw, review)
    for row in curated["publications"]:
        row["baseline_tier"] = row["match_tier"]
    audit = build_publication_audit(plan, raw, curated, evidence, log)

    if raw_path.resolve() != (output_dir / "publication_candidates.jsonl").resolve():
        write_jsonl(output_dir / "publication_candidates.jsonl", raw)
    if source.resolve() != output_dir.resolve():
        write_jsonl(output_dir / "publication_search_log.jsonl", log)
    write_json(output_dir / "publication_search_plan.json", plan)
    write_json(output_dir / "publications.curated.json", curated)
    write_jsonl(output_dir / "publication_evidence.jsonl", evidence)
    write_json(output_dir / "publication_audit.json", audit)
    write_json(output_dir / "research_theme_profile.json", themes)
    print(f"Wrote {len(deduped)} works from {len(raw)} source rows, audit status={audit['status']}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__
    )
    parser.add_argument(
        "--input", type=Path, required=True,
        help="Path to lab_summary_input.json.",
    )
    parser.add_argument(
        "--out", type=Path, required=True,
        help="Output directory for artifacts.",
    )
    parser.add_argument(
        "--fixtures", type=Path, default=None,
        help="Explicit candidate source directory. Defaults to --out.",
    )
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        run(args.input, args.out, args.fixtures)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
