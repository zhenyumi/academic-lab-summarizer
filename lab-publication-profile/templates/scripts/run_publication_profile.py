"""Copyable template to run lab-publication-profile from publication candidates.

This template is stdlib-only and does not perform network requests.
For real runs, retrieve candidates via the live retrieval flow documented in
references/sources/, write them to publication_candidates.jsonl in the output
directory, then run this script with --fixtures pointing at that directory.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import re
from pathlib import Path
from typing import Any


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


def normalize_doi(doi: str | None) -> str:
    """Normalize a DOI string to lowercase with common prefixes stripped.

    Args:
        doi: Raw DOI string, possibly with URL prefix or 'doi:' prefix.

    Returns:
        Normalized lowercase DOI, or empty string if input is None/empty.
    """
    if not doi:
        return ""
    doi = doi.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if doi.lower().startswith(prefix):
            doi = doi[len(prefix):]
            break
    return doi.lower()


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
    current_year = datetime.now().year
    raw_yr = input_data.get("year_range")
    if (
        isinstance(raw_yr, list)
        and len(raw_yr) == 2
        and all(isinstance(y, int) for y in raw_yr)
    ):
        year_range = raw_yr
    else:
        year_range = [current_year - 5, current_year]

    sources = []
    for source, meta in SOURCE_TIERS.items():
        if meta["tier"] == 0:
            sources.append({
                "source": source, "tier": 0, "role": meta["role"],
                "rationale": "Lab site evidence contains publication references; PI-curated publication list provides authoritative attribution.",
            })
        elif meta["tier"] == 1 and meta.get("always_activate"):
            sources.append({
                "source": source, "tier": 1, "role": meta["role"],
                "rationale": "Default primary search source.",
            })
        elif meta["tier"] == 1 and meta.get("requires") == "biomedical_relevant" and biomedical:
            sources.append({
                "source": source, "tier": 1, "role": meta["role"],
                "rationale": "Biomedical/neuroscience lab; PubMed is required.",
            })
        elif source == "biorxiv" and biomedical:
            sources.append({
                "source": source, "tier": 1, "role": meta["role"],
                "rationale": "Biomedical/neuroscience lab; bioRxiv preprints surface active ongoing work 12-24 months ahead of journal publication.",
            })
        elif meta["tier"] == 2:
            sources.append({
                "source": source, "tier": 2, "role": meta["role"],
                "rationale": "Tier 2; activated if Tier 1 insufficient.",
            })

    return {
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


def _build_source_status(
    source_db_counts: dict[str, int],
    tier1_sufficient: bool,
    tier2_attempted: bool,
    biomedical: bool,
) -> dict[str, Any]:
    tier0_activated = source_db_counts.get("lab_website", 0) > 0
    sources = []
    for source, meta in SOURCE_TIERS.items():
        tier = _source_tier(source, biomedical)
        role = meta["role"]
        count = source_db_counts.get(source, 0)
        activated = False
        activation_reason = "not_activated"
        outcome = "skipped"

        if tier == 0:
            activated = tier0_activated
            activation_reason = "publication_ref_in_site_evidence" if tier0_activated else "no_publication_ref"
            if tier0_activated:
                outcome = "found_sufficient" if count > 0 else "no_results"
            else:
                outcome = "skipped"
        elif tier == 1:
            if meta.get("always_activate"):
                activated = True
                activation_reason = "default"
            elif meta.get("requires") == "biomedical_relevant" and biomedical:
                activated = True
                activation_reason = "biomedical_relevant"
            elif source == "biorxiv" and biomedical:
                activated = True
                activation_reason = "biomedical_relevant"
            if activated:
                outcome = "found_sufficient" if count > 0 else "no_results"
        elif tier == 2 and tier2_attempted:
            activated = True
            activation_reason = "tier1_insufficient"
            outcome = "found_sufficient" if count > 0 else "no_results"

        sources.append({
            "source": source, "tier": tier, "role": role,
            "activated": activated, "activation_reason": activation_reason,
            "outcome": outcome, "candidates": count,
        })

    tier1_has_results = any(
        source_db_counts.get(s, 0) > 0
        for s, m in SOURCE_TIERS.items()
        if _source_tier(s, biomedical) == 1
        and (
            m.get("always_activate")
            or (m.get("requires") == "biomedical_relevant" and biomedical)
            or (s == "biorxiv" and biomedical)
        )
    )
    if tier0_activated and tier1_sufficient:
        stop_reason = "tier0_plus_tier1_sufficient" if tier1_has_results else "tier0_sufficient"
    elif tier1_sufficient:
        stop_reason = "tier1_sufficient"
    elif tier2_attempted:
        stop_reason = "tier1_plus_tier2_sufficient"
    else:
        stop_reason = "insufficient_tier1"

    return {
        "tier0_available": tier0_activated,
        "tier1_sufficient": tier1_sufficient,
        "tier2_attempted": tier2_attempted,
        "stop_reason": stop_reason,
        "sources": sources,
    }


def _human_readable_rationale(candidate: dict[str, Any]) -> str:
    me = candidate.get("match_evidence", {})
    parts = []
    pi_match = me.get("pi_name_match")
    if pi_match in ("confirmed", "partial"):
        parts.append(f"PI name {pi_match} as author")
    aff_match = me.get("affiliation_match")
    if aff_match in ("confirmed", "likely"):
        parts.append(f"affiliation {aff_match}")
    if me.get("topic_overlap"):
        parts.append("topic overlaps with lab research")
    if not parts:
        return "Match evidence insufficient for confident classification."
    return "; ".join(parts) + "."


_AFFILIATION_RANK = {"confirmed": 3, "likely": 2, "partial": 1, "unknown": 0}
_PI_MATCH_RANK = {True: 3, "confirmed": 3, "partial": 2, False: 1, "unknown": 0}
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


def _normalize_title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def _merge_funding_acks(existing: list[Any], incoming: list[Any]) -> list[Any]:
    seen: set[str] = set()
    merged: list[Any] = []
    for item in list(existing or []) + list(incoming or []):
        key = json.dumps(item, sort_keys=True, ensure_ascii=False) if isinstance(item, dict) else str(item).strip().lower()
        if key and key not in seen:
            seen.add(key)
            merged.append(item)
    return merged


def _merge_candidate_pair(primary: dict[str, Any], secondary: dict[str, Any]) -> dict[str, Any]:
    """Merge duplicate candidate records across sources, preferring richer metadata."""
    p_type = primary.get("publication_type", "unknown")
    s_type = secondary.get("publication_type", "unknown")
    # Keep peer_reviewed as primary over preprint when merging preprint->published versions
    if _PUB_TYPE_RANK.get(s_type, 0) > _PUB_TYPE_RANK.get(p_type, 0):
        primary, secondary = secondary, primary

    merged = dict(primary)
    if merged.get("publication_type") == "peer_reviewed" and secondary.get("publication_type") == "preprint":
        if secondary.get("doi"):
            merged["preprint_doi"] = normalize_doi(secondary["doi"])
        if secondary.get("preprint_date"):
            merged["preprint_date"] = secondary["preprint_date"]

    # Prefer richer abstract
    if candidate_needs_abstract(merged) and not candidate_needs_abstract(secondary):
        merged["abstract"] = secondary.get("abstract", "")
    elif not candidate_needs_abstract(secondary) and len(secondary.get("abstract", "")) > len(merged.get("abstract", "")):
        merged["abstract"] = secondary.get("abstract", "")

    for field in ("doi", "venue", "source_url", "preprint_date", "online_date"):
        if not merged.get(field) and secondary.get(field):
            merged[field] = secondary[field]

    if len(secondary.get("authors") or []) > len(merged.get("authors") or []):
        merged["authors"] = secondary["authors"]

    # Merge match_evidence conservatively upward
    me_a = dict(merged.get("match_evidence") or {})
    me_b = dict(secondary.get("match_evidence") or {})
    aff_a = me_a.get("affiliation_match", "unknown")
    aff_b = me_b.get("affiliation_match", "unknown")
    if _AFFILIATION_RANK.get(aff_b, 0) > _AFFILIATION_RANK.get(aff_a, 0):
        me_a["affiliation_match"] = aff_b

    pi_a = me_a.get("pi_name_match", "unknown")
    pi_b = me_b.get("pi_name_match", "unknown")
    if _PI_MATCH_RANK.get(pi_b, 0) > _PI_MATCH_RANK.get(pi_a, 0):
        me_a["pi_name_match"] = pi_b

    for bfield in ("topic_overlap", "coauthor_overlap", "lab_page_overlap", "corresponding_author"):
        if me_b.get(bfield):
            me_a[bfield] = True
    if not me_a.get("orcid_match") and me_b.get("orcid_match"):
        me_a["orcid_match"] = me_b["orcid_match"]
    if not me_a.get("author_position") and me_b.get("author_position"):
        me_a["author_position"] = me_b["author_position"]
    merged["match_evidence"] = me_a

    # Merge funding acknowledgments
    acks = _merge_funding_acks(
        merged.get("funding_acknowledgments") or [],
        secondary.get("funding_acknowledgments") or [],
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
    """Deduplicate candidates across sources by DOI, published_doi, or normalized title+year."""
    deduped: list[dict[str, Any]] = []
    doi_index: dict[str, int] = {}
    title_index: dict[tuple[str, Any], int] = {}
    merged_count = 0

    for c in candidates:
        doi = normalize_doi(c.get("doi"))
        pub_doi_raw = c.get("published_doi") or c.get("published") or ""
        pub_doi = "" if str(pub_doi_raw).strip().upper() == "NA" else normalize_doi(str(pub_doi_raw))
        title_key = _normalize_title_key(c.get("title", ""))
        year = c.get("year")

        match_idx: int | None = None
        if doi and doi in doi_index:
            match_idx = doi_index[doi]
        elif pub_doi and pub_doi in doi_index:
            match_idx = doi_index[pub_doi]
        elif len(title_key) >= 25 and (title_key, year) in title_index:
            match_idx = title_index[(title_key, year)]

        if match_idx is not None:
            merged = _merge_candidate_pair(deduped[match_idx], c)
            deduped[match_idx] = merged
            merged_count += 1
            for d_key in (doi, pub_doi, normalize_doi(merged.get("doi")), normalize_doi(merged.get("preprint_doi"))):
                if d_key:
                    doi_index[d_key] = match_idx
            if len(title_key) >= 25:
                title_index[(title_key, year)] = match_idx
        else:
            idx = len(deduped)
            deduped.append(dict(c))
            if doi:
                doi_index[doi] = idx
            if pub_doi:
                doi_index[pub_doi] = idx
            if len(title_key) >= 25:
                title_index[(title_key, year)] = idx

    return deduped, merged_count


def _extract_pi_surname(pi_name: str) -> str:
    clean = (pi_name or "").strip()
    if not clean:
        return ""
    if "," in clean:
        return clean.split(",", 1)[0].strip().lower()
    return clean.split()[-1].strip(".").lower()


def _infer_pi_author_position(
    authors: list[str],
    pi_name: str,
    match_evidence: dict[str, Any],
) -> str:
    explicit = match_evidence.get("author_position")
    if explicit in ("first", "last", "middle", "corresponding"):
        return str(explicit)
    surname = _extract_pi_surname(pi_name)
    if not surname or not authors:
        return "unknown"
    matches = [i for i, a in enumerate(authors) if surname in str(a).lower()]
    if not matches:
        return "unknown"
    if len(authors) == 1:
        return "last"
    if matches[-1] == len(authors) - 1:
        return "last"
    if matches[0] == 0:
        return "first"
    return "middle"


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
    tokens = re.findall(r"[a-z][a-z\-]{3,}", (text or "").lower())
    return [t.strip("-") for t in tokens if len(t.strip("-")) >= 4 and t.strip("-") not in _STOPWORDS]


def _candidate_term_weights(candidate: dict[str, Any]) -> dict[str, int]:
    weights: dict[str, int] = {}
    for tok in _tokenize_terms(candidate.get("title", "")):
        weights[tok] = weights.get(tok, 0) + 2
    for tok in _tokenize_terms(candidate.get("abstract", "")):
        weights[tok] = weights.get(tok, 0) + 1
    return weights


def _build_domain_agnostic_themes(
    confirmed_likely: list[dict[str, Any]],
    site_evidence: list[dict[str, Any]],
    has_confirmed: bool,
) -> list[dict[str, Any]]:
    """Group confirmed/likely publications into >=2 readable themes without domain hardcoding."""
    if not confirmed_likely:
        return []

    site_research = [
        ev for ev in site_evidence
        if ev.get("claim_type") == "research_direction"
        and ev.get("extraction_status") in ("extracted", "partial")
        and ev.get("snippet")
    ]
    site_tokens: dict[int, set[str]] = {
        ev.get("evidence_id"): set(_tokenize_terms(ev.get("snippet", "")))
        for ev in site_research
        if isinstance(ev.get("evidence_id"), int)
    }

    if len(confirmed_likely) < 3:
        return [{
            "theme_id": 1,
            "name": "Lab research directions",
            "description": "Derived from confirmed and likely publications.",
            "supporting_publications": [c.get("candidate_id") for c in confirmed_likely],
            "supporting_site_evidence_ids": sorted(site_tokens.keys()),
            "confidence": "high" if has_confirmed else "medium",
        }]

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
        seed_candidates = list(doc_freq.keys())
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

    # Guarantee at least 2 seeds when >=3 publications exist
    if len(chosen_seeds) < 2:
        for term in seed_candidates:
            if term not in chosen_seeds:
                chosen_seeds.append(term)
            if len(chosen_seeds) >= 2:
                break

    if len(chosen_seeds) < 2:
        # Fallback: split into 2 balanced groups by most distinctive title term
        mid = n_docs // 2
        groups = [confirmed_likely[:mid], confirmed_likely[mid:]]
        themes = []
        for idx, grp in enumerate(groups, 1):
            cids = [c.get("candidate_id") for c in grp if isinstance(c.get("candidate_id"), int)]
            grp_terms: dict[str, int] = {}
            for cid in cids:
                for t, w in doc_terms.get(cid, {}).items():
                    grp_terms[t] = grp_terms.get(t, 0) + w
            top_words = [t for t, _ in sorted(grp_terms.items(), key=lambda x: (-x[1], x[0]))[:3]]
            label = ", ".join(w.replace("-", " ").title() for w in top_words[:2]) or f"Research Stream {idx}"
            sids = sorted(
                sid for sid, stoks in site_tokens.items()
                if stoks & set(top_words)
            )
            themes.append({
                "theme_id": idx,
                "name": label,
                "description": f"Publications focusing on {', '.join(top_words) if top_words else 'core lab topics'}.",
                "supporting_publications": cids,
                "supporting_site_evidence_ids": sids,
                "confidence": "high" if len(cids) >= 2 and has_confirmed else "medium",
            })
        return themes

    # Assign each publication to the seed cluster with best term overlap
    clusters: dict[str, list[int]] = {seed: [] for seed in chosen_seeds}
    for c in confirmed_likely:
        cid = c.get("candidate_id")
        if not isinstance(cid, int):
            continue
        weights = doc_terms.get(cid, {})
        best_seed = max(
            chosen_seeds,
            key=lambda s: (weights.get(s, 0), -len(clusters[s])),
        )
        clusters[best_seed].append(cid)

    # Prune empty clusters, keeping at least 2 if possible
    non_empty = [(seed, cids) for seed, cids in clusters.items() if cids]
    if len(non_empty) == 1 and n_docs >= 3:
        sole_seed, sole_cids = non_empty[0]
        split_idx = max(1, len(sole_cids) // 2)
        second_seed = next((s for s in chosen_seeds if s != sole_seed), "Secondary")
        non_empty = [
            (sole_seed, sole_cids[:split_idx]),
            (second_seed, sole_cids[split_idx:]),
        ]

    themes = []
    for tid, (seed, cids) in enumerate(non_empty, 1):
        cluster_weights: dict[str, int] = {}
        for cid in cids:
            for t, w in doc_terms.get(cid, {}).items():
                cluster_weights[t] = cluster_weights.get(t, 0) + w
        top_words = [seed] + [
            t for t, _ in sorted(cluster_weights.items(), key=lambda x: (-x[1], x[0]))
            if t != seed
        ][:2]
        name_words = [w.replace("-", " ").title() for w in top_words[:2]]
        name = " & ".join(name_words)
        keyword_set = set(top_words)
        sids = sorted(sid for sid, stoks in site_tokens.items() if stoks & keyword_set)
        themes.append({
            "theme_id": tid,
            "name": name,
            "description": f"Research cluster centered on {', '.join(top_words)} across {len(cids)} curated publication(s).",
            "supporting_publications": cids,
            "supporting_site_evidence_ids": sids,
            "confidence": "high" if len(cids) >= 2 and has_confirmed else "medium",
        })
    return themes


def build_curated_and_themes(
    candidates: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
    input_data: dict[str, Any],
    site_evidence: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    lab_id = input_data.get("lab_id", "unknown")
    pi_name = input_data.get("pi_name", "")
    tier_counts = {"confirmed": 0, "likely": 0, "ambiguous": 0, "rejected": 0}

    for c in candidates:
        me = c.get("match_evidence", {})
        tier = "ambiguous"
        if me.get("affiliation_match") == "confirmed" and me.get("topic_overlap"):
            tier = "confirmed"
        elif me.get("affiliation_match") in ("confirmed", "likely") or me.get("topic_overlap"):
            tier = "likely"
        elif me.get("pi_name_match") == "partial" or me.get("affiliation_match") == "unknown":
            tier = "ambiguous"
        c["_derived_tier"] = tier
        c["match_tier"] = tier
        tier_counts[tier] = tier_counts.get(tier, 0) + 1

    curated_pubs = []
    for c in candidates:
        me = c.get("match_evidence", {})
        authors = c.get("authors", [])
        author_pos = _infer_pi_author_position(authors, pi_name, me)
        pub_entry: dict[str, Any] = {
            "candidate_id": c.get("candidate_id"),
            "title": c.get("title", ""),
            "authors": authors,
            "year": c.get("year"),
            "doi": c.get("doi"),
            "venue": c.get("venue"),
            "abstract": c.get("abstract", ""),
            "publication_type": c.get("publication_type", "unknown"),
            "match_tier": c.get("_derived_tier", "ambiguous"),
            "match_rationale": _human_readable_rationale(c),
            "source_db": c.get("source_db", "unknown"),
            "source_url": c.get("source_url", ""),
            "author_position": author_pos,
            "pi_is_senior_author": author_pos in ("last", "corresponding"),
        }
        if c.get("funding_acknowledgments"):
            pub_entry["funding_acknowledgments"] = c["funding_acknowledgments"]
        if c.get("preprint_date"):
            pub_entry["preprint_date"] = c["preprint_date"]
        if c.get("also_seen_in"):
            pub_entry["also_seen_in"] = c["also_seen_in"]
        curated_pubs.append(pub_entry)

    curated = {"lab_id": lab_id, "publications": curated_pubs, "tier_counts": tier_counts}

    confirmed_likely = [c for c in candidates if c.get("_derived_tier") in ("confirmed", "likely")]
    ambiguous = [c for c in candidates if c.get("_derived_tier") == "ambiguous"]
    peer_reviewed_count = sum(1 for c in confirmed_likely if c.get("publication_type") == "peer_reviewed")
    preprint_count = sum(1 for c in confirmed_likely if c.get("publication_type") == "preprint")
    insufficient = tier_counts["confirmed"] == 0 and tier_counts["likely"] < 2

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

    themes = _build_domain_agnostic_themes(
        confirmed_likely,
        site_evidence or [],
        has_confirmed=tier_counts["confirmed"] > 0,
    )

    theme_profile = {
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
        "notes": "Research themes are derived from confirmed and likely publications only."
        + (" No confirmed publications found." if insufficient and tier_counts["confirmed"] == 0 else ""),
    }

    publication_evidence = []
    ev_id = 0
    for c in candidates:
        cid = c.get("candidate_id")
        me = c.get("match_evidence", {})
        if me.get("affiliation_match") in ("confirmed", "likely"):
            ev_id += 1
            publication_evidence.append({
                "evidence_id": ev_id, "lab_id": lab_id, "candidate_id": cid,
                "evidence_type": "affiliation_match",
                "description": f"Affiliation match status: {me['affiliation_match']}",
                "source_url": c.get("source_url", ""), "confidence": "high",
            })
        if me.get("topic_overlap"):
            ev_id += 1
            publication_evidence.append({
                "evidence_id": ev_id, "lab_id": lab_id, "candidate_id": cid,
                "evidence_type": "topic_overlap",
                "description": "Topic overlaps with lab research direction.",
                "source_url": c.get("source_url", ""), "confidence": "medium",
            })
        if me.get("pi_name_match") == "partial":
            ev_id += 1
            publication_evidence.append({
                "evidence_id": ev_id, "lab_id": lab_id, "candidate_id": cid,
                "evidence_type": "ambiguous_name_match",
                "description": "Author initials match PI but full name not confirmed.",
                "source_url": c.get("source_url", ""), "confidence": "low",
            })

    return curated, theme_profile, publication_evidence


def run(input_path: Path, output_dir: Path, fixture_dir: Path | None = None) -> None:
    input_data = read_json(input_path, {})
    plan = build_search_plan(input_data)
    write_json(output_dir / "publication_search_plan.json", plan)

    if fixture_dir is not None:
        candidates_path = fixture_dir / "publication_candidates.jsonl"
        if not candidates_path.exists():
            candidates_path = fixture_dir / "publication_candidates.sample.jsonl"
        evidence_in_path = fixture_dir / "publication_evidence.jsonl"
        if not evidence_in_path.exists():
            evidence_in_path = fixture_dir / "publication_evidence.sample.jsonl"
        candidates = read_jsonl(candidates_path)
        evidence_in = read_jsonl(evidence_in_path)
    else:
        candidates = []
        evidence_in = []

    site_evidence_path = input_path.parent / "lab_site_evidence.jsonl"
    if not site_evidence_path.exists():
        site_evidence_path = input_path.parent / "lab_site_evidence.sample.jsonl"
    site_evidence = read_jsonl(site_evidence_path)

    lab_id = input_data.get("lab_id", "unknown")
    candidates, duplicates_merged = deduplicate_candidates(candidates)
    for i, c in enumerate(candidates):
        c["candidate_id"] = i + 1
    for j, e in enumerate(evidence_in):
        e["evidence_id"] = j + 1
        e["lab_id"] = lab_id

    write_jsonl(output_dir / "publication_candidates.jsonl", candidates)

    curated, theme_profile, pub_evidence = build_curated_and_themes(
        candidates, evidence_in, input_data, site_evidence,
    )
    write_json(output_dir / "publications.curated.json", curated)
    write_jsonl(output_dir / "publication_evidence.jsonl", pub_evidence)

    source_db_counts: dict[str, int] = {}
    for c in candidates:
        db = c.get("source_db", "unknown")
        source_db_counts[db] = source_db_counts.get(db, 0) + 1

    tier_counts = curated.get("tier_counts", {})
    confirmed = tier_counts.get("confirmed", 0)
    likely = tier_counts.get("likely", 0)
    tier1_sufficient = _tier1_sufficient(confirmed, likely)
    tier2_attempted = not tier1_sufficient
    biomedical = input_data.get("biomedical_relevant", False)

    source_status = _build_source_status(
        source_db_counts, tier1_sufficient, tier2_attempted, biomedical,
    )

    blocking: list[str] = []
    warnings: list[str] = []
    repair_hints: list[dict[str, str]] = []
    if not candidates:
        blocking.append("No publication candidates found from any source.")
    if confirmed == 0 and likely == 0:
        blocking.append("No confirmed or likely publications found.")
    ambiguous_count = tier_counts.get("ambiguous", 0)
    if ambiguous_count > 0:
        warnings.append(
            f"{ambiguous_count} ambiguous publication(s) excluded from research summaries."
        )
    if not tier1_sufficient:
        warnings.append(
            "Tier 1 sources produced insufficient confirmed/likely publications. "
            "Consider activating Tier 2 sources."
        )
        repair_hints.append({
            "field": "source_tier",
            "suggestion": "Activate Tier 2 sources (Crossref, preprint servers) to resolve ambiguous candidates.",
        })

    abstract_cov_all = compute_abstract_coverage(candidates)
    abstract_cov_cl = compute_abstract_coverage(candidates, tiers=("confirmed", "likely"))
    if abstract_cov_cl["coverage_ratio"] < 0.5 and abstract_cov_cl["total"] > 0:
        warnings.append(
            f"Abstract coverage is low: {abstract_cov_cl['with_abstract']}/{abstract_cov_cl['total']} "
            f"confirmed/likely publications have abstracts."
        )
        repair_hints.append({
            "field": "abstract",
            "suggestion": "Enrich publication metadata: use DOI-based lookup from OpenAlex, PubMed, "
            "Semantic Scholar, or Crossref to retrieve missing abstracts. "
            "Do not fabricate summaries from titles alone.",
        })

    sources_returning = sorted(s for s, c in source_db_counts.items() if c > 0)
    plan_sources = {s.get("source") for s in plan.get("search_sources", []) if isinstance(s, dict)}
    sources_no_results = sorted(plan_sources - set(sources_returning))

    bio = input_data.get("biomedical_relevant", False)
    if bio and "pubmed" not in sources_returning:
        warnings.append("PubMed returned 0 candidates for this biomedical lab.")
        repair_hints.append({
            "field": "pubmed",
            "suggestion": "For biomedical labs, verify PubMed search terms and try PMID/DOI-based lookup "
            "for confirmed candidates to retrieve abstracts.",
        })

    status = "fail" if blocking else ("partial" if warnings else "pass")
    sufficient = tier1_sufficient

    audit = {
        "status": status,
        "metrics": {
            "total_candidates": len(candidates),
            "confirmed": confirmed,
            "likely": likely,
            "ambiguous": tier_counts.get("ambiguous", 0),
            "rejected": tier_counts.get("rejected", 0),
            "peer_reviewed": sum(
                1 for c in candidates if c.get("publication_type") == "peer_reviewed"
            ),
            "preprint": sum(
                1 for c in candidates if c.get("publication_type") == "preprint"
            ),
            "unknown_type": sum(
                1 for c in candidates if c.get("publication_type") == "unknown"
            ),
            "sources_used": sorted(source_db_counts.keys()),
            "sources_returning_results": sources_returning,
            "sources_returning_no_results": sources_no_results,
            "provenance_complete_ratio": round(
                sum(
                    1 for c in candidates
                    if c.get("source_db") and c.get("source_id")
                    and (c.get("source_url") or c.get("doi"))
                ) / len(candidates), 2,
            ) if candidates else 0.0,
            "confirmed_likely_ratio": round(
                (confirmed + likely) / len(candidates), 2,
            ) if candidates else 0.0,
            "abstract_coverage_ratio": abstract_cov_all["coverage_ratio"],
            "confirmed_likely_abstract_coverage_ratio": abstract_cov_cl["coverage_ratio"],
            "duplicates_merged": duplicates_merged,
            "senior_author_count": theme_profile.get("senior_author_count", 0),
            "senior_author_ratio": theme_profile.get("senior_author_ratio", 0.0),
            "yearly_counts": theme_profile.get("yearly_counts", {}),
            "sufficient": sufficient,
        },
        "source_status": source_status,
        "blocking_failures": blocking,
        "warnings": warnings,
        "repair_hints": repair_hints,
    }

    write_json(output_dir / "publication_audit.json", audit)
    write_json(output_dir / "research_theme_profile.json", theme_profile)

    print(
        f"Wrote {len(candidates)} candidates, {len(pub_evidence)} evidence, "
        f"audit status={audit['status']}, tier1_sufficient={tier1_sufficient}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run lab-publication-profile from publication candidates (synthetic fixtures or live retrieval output)."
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
        help="Directory with synthetic fixture files.",
    )
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    run(args.input, args.out, args.fixtures)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
