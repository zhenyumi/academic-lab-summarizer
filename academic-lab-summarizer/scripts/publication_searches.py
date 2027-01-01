"""Check public lookup provenance and counts before grouping publications."""
from collections import Counter
from datetime import date
import re

from privacy import check_access_fields


def _key(row, source):
    run, search = row.get("run_id"), row.get("search_id")
    if (not isinstance(source, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", source)
            or source in ("doi", "pmid", "openalex_id")):
        raise ValueError("Expected a public database slug")
    for field in ("run_id", "search_id"):
        if field in row and (not isinstance(row[field], str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,96}", row[field])):
            raise ValueError(f"Invalid publication {field}")
    if run and not search:
        raise ValueError("A named run requires search_id")
    return source, run, search


def reconcile(candidates, log, as_of):
    """Never count a lookup, another run or a partial page as a complete author search."""
    counts = Counter(_key(row, row.get("source_db")) for row in candidates)
    seen = set()
    attempts = Counter(row.get("source") for row in log if isinstance(row.get("source"), str))
    for i, row in enumerate(log, 1):
        label = f"publication_search_log.jsonl row {i}"
        key = _key(row, row.get("source"))
        source, _, search = key
        if key in seen or (attempts[source] > 1 and not search):
            raise ValueError(f"{label} repeated searches require distinct search IDs per run")
        seen.add(key)
        check_access_fields(row, label)
        if row.get("scope") not in ("author", "work", "discovery"):
            raise ValueError(f"{label} requires scope author, work or discovery")
        accessed = row.get("accessed")
        try:
            day = date.fromisoformat(accessed)
            if day.isoformat() != accessed or day > as_of:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError(f"{label} requires accessed YYYY-MM-DD on or before as_of") from None
        outcome = row.get("outcome")
        if outcome not in ("success", "no_results", "skipped", "rate_limited", "timeout", "error"):
            raise ValueError(f"{label} invalid outcome")
        complete = row.get("scope_complete", False)
        state = row.get("rate_limit_state", {})
        if (type(complete) is not bool or not isinstance(state, dict)
                or (complete and (state.get("failure_reason") or outcome not in ("success", "no_results")))
                or (outcome == "no_results" and not complete)):
            raise ValueError(f"{label} completion conflicts with search outcome or interruption")
        count = row.get("result_count", counts[key])
        if type(count) is not int or count != counts[key] or (count > 0) != (outcome == "success"):
            raise ValueError(f"{label} outcome or result_count contradicts saved records")
    if any(search or source in attempts for source, _, search in counts.keys() - seen):
        raise ValueError("Unmatched publication search. Check source, run_id and search_id")
