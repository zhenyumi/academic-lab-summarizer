"""Reconcile dated public notices and awards for the writer. No prose generation."""
from collections import defaultdict
import re

from publication_versions import date_range


def _day(value, field, latest=None):
    start, end = date_range(value, field)
    if start != end or (latest and start > latest):
        raise ValueError(f"Expected a valid day within scope for {field}")
    return start


def _merge(rows, fields):
    """Never pick a winner from conflicting observations of the same event."""
    merged = {"refs": sorted({r["ref"] for r in rows})}
    for field in fields:
        values = [r[field] for r in rows if r.get(field) not in ("", None)]
        if values and all(v == values[0] for v in values):
            merged[field] = values[0]
        elif values:
            merged.setdefault("conflicts", []).append(field)
    return merged


def _notice(row, today):
    posted = row.get("posted_date") or ""
    checked = row.get("last_verified_date") or ""
    if posted:
        _day(posted, "posted_date", today)
    if checked:
        _day(checked, "last_verified_date", today)
        if checked < posted:
            raise ValueError("Verification predates the notice")
    item = dict(ref=f"site:{row['evidence_id']}", posted_date=posted, status="unknown")
    review = row.get("notice_review")
    if review is None:
        if row.get("application_deadline"):
            _day(row["application_deadline"], "application_deadline")
        return item
    statuses = ("accepting", "rolling", "conditional", "invitation", "closed", "filled", "unknown", "detail")
    if (not isinstance(review, dict) or review.get("status") not in statuses
            or review.get("scope") not in ("full_notice", "snippet")):
        raise ValueError("Invalid notice_review status or scope")
    basis = review.get("basis")
    if not isinstance(basis, str) or not basis.strip() or basis not in row["snippet"]:
        raise ValueError("Quote a passage from this notice")
    full = review["scope"] == "full_notice" and row.get("extraction_status", "extracted") == "extracted"
    live = full and checked == today.isoformat()
    item.update(status=review["status"], live=live, full=full)
    for field in ("application_method", "funding_requirement", "contract_term"):
        value = (review if field == "contract_term" else row).get(field)
        if value:
            if not isinstance(value, str) or not value.strip() or value not in basis:
                raise ValueError(f"Missing literal support for {field}")
            item[field] = value
    if row.get("application_deadline"):
        deadline = _day(row["application_deadline"], "application_deadline")
        forms = [deadline.isoformat(), f"{deadline.year}年{deadline.month}月{deadline.day}日"]
        for month in (deadline.strftime("%B"), deadline.strftime("%b")):
            forms.extend([f"{month} {deadline.day}, {deadline.year}", f"{deadline.day} {month} {deadline.year}"])
        pattern = r"(?<!\d)(?:" + "|".join(map(re.escape, forms)) + r")(?!\d)"
        basis, found = re.subn(pattern, "", basis, flags=re.I)
        if not found or deadline.isoformat() < posted:
            raise ValueError("Check the stated deadline against the notice and its posting date")
        item["application_deadline"] = deadline.isoformat()
    # A term of one year or a date is not evidence of one remaining place.
    text = basis.casefold().replace(item.get("contract_term", "").casefold(), "")
    text = re.sub(r"\d{4}-\d\d-\d\d|\d{1,2},?\s+\d{4}", "", text)
    words = "zero one two three four five six seven eight nine ten".split()
    for field in ("original_count", "remaining_count"):
        count = review.get(field)
        if count is None:
            continue
        if type(count) is not int or count < (1 if field == "original_count" else 0):
            raise ValueError("Invalid notice headcount")
        term = f"{count}|{words[count]}" if count < len(words) else str(count)
        text, matches = re.subn(rf"(?<![\da-z])(?:{term})(?![\da-z年月日]|\s*[- ]?(?:years?|months?|days?)\b)",
                                "", text, count=1, flags=re.I)
        if not matches:
            raise ValueError("Quote each headcount separately")
        if field == "original_count" or live:
            item[field] = count
    return item


def _posting(key, observations, today):
    pid, role, _ = key
    # A repeat visit cannot reopen a filled position. Keep undated counterevidence.
    latest = max(r["posted_date"] for r in observations)
    rows = [r for r in observations if r["posted_date"] in ("", latest)]
    out = _merge(rows, ("application_deadline", "original_count", "remaining_count",
                        "contract_term", "application_method", "funding_requirement"))
    states = {r["status"] for r in rows} - {"detail"}
    closed = states & {"closed", "filled"}
    positive = states & {"rolling", "conditional", "accepting"}
    remaining = out.pop("remaining_count", None)
    deadline = out.get("application_deadline")
    out.update(position_id=pid, position_category=role, posted_date=latest, status="unknown")
    if ((closed and (positive or remaining)) or ("invitation" in states and len(states) > 1)
            or ("accepting" in states and remaining == 0)
            or (remaining is not None and remaining > out.get("original_count", remaining))):
        out.setdefault("conflicts", []).append("status")
    if out.get("conflicts"):
        return out
    if deadline and deadline < today.isoformat():
        out["status"] = "expired"
    elif closed:
        out["status"] = "filled" if "filled" in states else "closed"
    elif "unknown" in states:
        return out
    elif "invitation" in states:
        out["status"] = "invitation"
    elif "conditional" in states or out.get("funding_requirement"):
        out["status"] = "conditional"
    elif (pid and role != "other" and (deadline or "rolling" in states)
          and all(r["full"] for r in rows) and out.get("application_method")
          and any(r["live"] and r["status"] == "accepting" for r in rows)):
        out["status"] = "accepting"
        if remaining is not None:
            out["remaining_count"] = remaining
    elif "rolling" in states:
        out["status"] = "rolling"
    return out


def _award_status(row, today):
    checked = row.get("last_verified_date")
    if checked:
        _day(checked, "last_verified_date", today)
    start = date_range(row["start_date"], "start_date") if row.get("start_date") else None
    end = date_range(row["end_date"], "end_date") if row.get("end_date") else None
    if start and end and start[0] > end[1]:
        raise ValueError("Award start follows its end")
    if (row.get("funding_type") not in ("government_grant", "foundation", "institutional_intramural")
            or row.get("pi_role") not in ("PI", "Co-PI", "MPI", "Coordinator")
            or row.get("pi_match") is not True or row.get("institution_match") is not True
            or (start and start[0] > today)):
        return "unknown"
    if row.get("status") == "historical":
        return "historical"
    if row.get("status") != "active" or (end and end[1] < today):
        return "unknown"
    confirmed = row.get("status_verified") is True and checked == today.isoformat()
    return "active" if confirmed or (start and end and start[1] <= today <= end[0]) else "unknown"


def _coverage(log, sources, today):
    allowed = {"source", "outcome", "checked_date", "lab_id", "record_ids", "window", "channel", "access_mode"}
    outcomes = ("records", "no_results", "not_searched", "failed", "rate_limited", "privacy_skipped", "partial")
    covered, scopes = set(), defaultdict(set)
    for row in log:
        source, result = row.get("source"), row.get("outcome")
        ids, window = row.get("record_ids", []), row.get("window", [])
        if (row.keys() - allowed or result not in outcomes or not _source(source)
                or not isinstance(ids, list) or not all(_id(i) and sources.get(str(i)) == source for i in ids)
                or len(set(map(str, ids))) != len(ids) or (result == "records" and not ids)
                or (ids and result not in ("records", "partial"))):
            raise ValueError("Invalid funding search or mismatched source and record IDs")
        checked = _day(row.get("checked_date"), "checked_date", today)
        if (not isinstance(window, list) or len(window) != 2 or not all(type(y) is int for y in window)
                or not 1000 <= window[0] <= window[1] <= checked.year):
            raise ValueError("Invalid funding search window")
        if checked == today:
            scopes[source, tuple(window)].add(result)
            covered.update(map(str, ids))
    complete = scopes and covered == sources.keys() and all(
        s in ({"records"}, {"no_results"}) for s in scopes.values())
    return "complete" if complete else "partial"


def _source(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", value))


def _id(value):
    return (type(value) is int and value > 0) or _source(value)


def summarize(lab, site, funding, log):
    today = _day(lab["as_of"], "as_of")
    groups, awards, sources = defaultdict(list), defaultdict(list), {}
    for row in site:
        if row.get("claim_type") != "position_signal":
            continue
        pid, role = row.get("position_id", ""), row.get("position_category", "other")
        if not isinstance(pid, str) or pid.strip() != pid or not _source(role):
            raise ValueError("Invalid posting identifier or role")
        # Without an identifier, only exact reposts can be grouped.
        groups[pid, role, "" if pid else row["snippet"]].append(_notice(row, today))
    positions = [_posting(key, groups[key], today) for key in sorted(groups)]
    for row in funding or []:
        rid = row.get("record_id")
        if not _id(rid) or str(rid) in sources or not _source(row.get("source_db")) or not row.get("source_url"):
            raise ValueError("Invalid or duplicate funding record ID or source")
        sources[str(rid)] = row["source_db"]
        agency = str(row.get("funder_id") or row.get("funder") or "").strip().casefold()
        code = str(row.get("project_id") or row.get("award_id") or "").strip().casefold()
        identity = (agency, code) if agency and code else (row["source_url"], str(row.get("title", "")))
        key = (identity, str(row.get("cycle_id", "")), row.get("funding_type") == "publication_acknowledgment")
        awards[key].append(dict(row, ref=f"grant:{rid}", status=_award_status(row, today)))
    projects = []
    for key in sorted(awards):
        item = _merge(awards[key], ("award_id", "funding_type", "pi_role", "status", "start_date",
                                    "end_date", "amount", "currency"))
        if item.get("conflicts"):
            item["status"] = "unknown"
        projects.append(item)
    coverage = "not_searched" if funding is None else "unverified"
    if log:
        coverage = _coverage(log, sources, today)
    return dict(positions=positions, funding=projects, funding_coverage=coverage)
