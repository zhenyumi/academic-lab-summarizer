"""Reconcile the local search log and saved source rows without contacting a service."""
from collections import defaultdict
from datetime import date
import re


def check_id(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,96}", value):
        raise ValueError(f"{label} requires a short public identifier")


def _key(row, source, current, label):
    if "run_id" not in row and "search_id" not in row:
        return None
    if not current:
        raise ValueError(f"{label} requires publication_run_id in lab_summary_input.json")
    for field in ("run_id", "search_id"):
        check_id(row.get(field), f"{label} {field}")
    return source, row["run_id"], row["search_id"]


def reconcile(plan, raw, log, sources):
    """Select one final author attempt per source. Lookups have a separate history."""
    current = plan.get("publication_run_id")
    if "publication_run_id" in plan:
        check_id(current, "publication_run_id")
    results = defaultdict(set)
    all_ids = defaultdict(set)
    for i, row in enumerate(raw, 1):
        source = row["source_db"]
        key = _key(row, source, current, f"publication_candidates.jsonl row {i}")
        all_ids[source].add(row["candidate_id"])
        if key:
            results[key].add(row["candidate_id"])

    seen = set()
    attempts = defaultdict(list)
    logged = set()
    for i, row in enumerate(log, 1):
        label = f"publication_search_log.jsonl row {i}"
        if not isinstance(row, dict) or not isinstance(row.get("source"), str) or row["source"] not in sources:
            raise ValueError(f"{label} invalid source")
        source, outcome = row["source"], row.get("outcome")
        if outcome not in ("success", "no_results", "skipped", "rate_limited", "timeout", "error"):
            raise ValueError(f"{label} invalid outcome")
        key = _key(row, source, current, label)
        scope = row.get("scope", None if key else "author")
        if scope not in ("author", "work"):
            raise ValueError(f"{label} requires scope author or work")
        accessed = row.get("accessed", "")
        if key or "accessed" in row:
            try:
                if date.fromisoformat(accessed).isoformat() != accessed or (
                        plan.get("as_of") and accessed > plan["as_of"]):
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValueError(f"{label} requires accessed YYYY-MM-DD on or before as_of") from None
        if "result_count" in row:
            n = row["result_count"]
            if type(n) is not int or n < 0 or (n > 0) != (outcome == "success"):
                raise ValueError(f"{label} invalid result_count for outcome")
        if key:
            if key in seen:
                raise ValueError(f"{label} duplicate search_id within source and run")
            seen.add(key)
            count = len(results[key])
            if (count > 0) != (outcome == "success") or row.get("result_count", count) != count:
                raise ValueError(f"{label} outcome or result_count contradicts rows linked to this search_id")
        logged.add(source)
        if row.get("run_id") == current:
            attempts[source, scope].append((accessed, i, row, key))
    if results.keys() - seen:
        raise ValueError("publication_candidates.jsonl has a search_id without a matching source and run in the log")

    def latest(history):
        # Legacy logs can omit dates. In that case preserve their append order.
        return max(history) if all(attempt[0] for attempt in history) else history[-1]

    for source in sources:
        author, work = attempts[source, "author"], attempts[source, "work"]
        chosen = author or work
        fields = {}
        ids = all_ids[source] if not current else set()
        entry = {}
        if chosen:
            _, _, entry, key = latest(chosen)
            if key:
                ids = results[key]
            elif entry["outcome"] != "success":
                ids = set()
            elif not ids:
                raise ValueError(
                    f"publication_search_log.jsonl: {source} reports success but has no rows in "
                    "publication_candidates.jsonl. Restore the results or correct the outcome."
                )
            elif entry.get("result_count", len(ids)) != len(ids):
                raise ValueError("publication_search_log.jsonl result_count differs from saved candidates")
            fields.update({k: entry[k] for k in ("run_id", "search_id", "accessed") if k in entry})
            fields["scope"] = "author" if author else "work"
        if source in logged or (current and all_ids[source]):
            fields["author_search_outcome"] = entry["outcome"] if author else "not_activated"
            fields["work_lookups"] = len(work)
            if work:
                fields["work_lookup_outcome"] = latest(work)[2]["outcome"]
            active = set().union(*(results[k] for _, _, _, k in author + work)) if current else ids
            fields["historical_candidates"] = len(all_ids[source] - active)
        yield source, entry, ids, fields
