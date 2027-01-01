"""Keep public evidence bound to the version observed. No remote I/O."""
from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
try:
    from privacy import safe_public_url
finally:
    sys.path.pop(0)


def normalize_doi(doi: str | None) -> str:
    if not doi:
        return ""
    if not isinstance(doi, str):
        raise ValueError("Expected a DOI string")
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", "", doi.strip(), flags=re.I).strip().casefold()


def _normalize_title_key(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def _version_id(row):
    doi = normalize_doi(row.get("doi"))
    if doi:
        return "doi:" + doi
    for field in ("pmid", "openalex_id"):
        if row.get(field):
            return field + ":" + str(row[field]).split("/")[-1].lower()
    if row.get("source_id"):
        return f"{row.get('source_db')}:{row.get('source_id')}"
    return f"title:{_normalize_title_key(row.get('title', ''))}:{row.get('year')}"


def _published(row):
    published = normalize_doi(row.get("published_doi"))
    alias = row.get("published")
    legacy = normalize_doi(alias) if isinstance(alias, str) else ""
    if legacy.startswith("10."):
        if published and published != legacy:
            raise ValueError("Conflicting published DOI links")
        published = legacy
    return published


def _work_id(row):
    published = _published(row)
    return "doi:" + published if published else _version_id(row)


def _supported(row):
    return row.get("source_validation_status", "verified") == "verified"


def version_groups(rows):
    """Build a one-to-one preprint/article map before grouping duplicates."""
    forward, reverse = {}, {}
    kinds = {}
    prepared = []
    for original in rows:
        row = dict(original)
        status = row.get("source_validation_status")
        if "source_validation_status" in row and status not in ("verified", "unverified", "mismatch", "unavailable"):
            raise ValueError("Invalid source_validation_status")
        if status == "verified" and not safe_public_url(row.get("source_url")):
            raise ValueError("A verified source requires a safe public source_url")
        if not _supported(row):
            for key in ("published", "published_doi", "preprint_doi", "preprint_date_source_url"):
                row.pop(key, None)
        prepared.append(row)
        kind = row.get("publication_type")
        identity = _version_id(row)
        if kind in ("peer_reviewed", "preprint"):
            if kinds.setdefault(identity, kind) != kind:
                raise ValueError("The same identifier cannot be both a preprint and a journal version")
        preprint, article = normalize_doi(row.get("preprint_doi")), _published(row)
        if not (preprint or article):
            continue
        for doi in (preprint, article, normalize_doi(row.get("doi"))):
            if doi and not re.fullmatch(r"10\.\d{4,9}/[^\s<>]+", doi):
                raise ValueError("Invalid DOI on linked publication")
        if kind == "preprint":
            if preprint and identity != "doi:" + preprint:
                raise ValueError("Conflicting preprint DOI")
            if not article:
                continue
            early, final = identity, "doi:" + article
        elif kind == "peer_reviewed":
            if article and identity != "doi:" + article:
                raise ValueError("Conflicting journal DOI")
            if not preprint:
                continue
            early, final = "doi:" + preprint, identity
        else:
            raise ValueError("A version link requires a known publication_type")
        if forward.setdefault(early, final) != final or reverse.setdefault(final, early) != early:
            raise ValueError("Conflicting preprint and journal version links")

    for early, final in forward.items():
        if final in forward or kinds.get(early) == "peer_reviewed" or kinds.get(final) == "preprint":
            raise ValueError("Invalid or cyclic preprint and journal version links")
    groups = defaultdict(list)
    for row in prepared:
        identity = _version_id(row)
        groups[forward.get(identity, identity)].append(row)
    return groups


def date_range(value, field):
    """Use the full interval represented by each precision, including leap months."""
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value):
        raise ValueError(f"{field} must be YYYY, YYYY-MM or YYYY-MM-DD")
    try:
        year, *parts = map(int, value.split("-"))
        if not parts:
            return date(year, 1, 1), date(year, 12, 31)
        if len(parts) == 1:
            return date(year, parts[0], 1), date(year, parts[0], calendar.monthrange(year, parts[0])[1])
        day = date(year, *parts)
        return day, day
    except ValueError:
        raise ValueError(f"Invalid calendar date in {field}") from None


def timing(row, lab):
    """Return before, uncertain, cross_stage or None without guessing a missing day."""
    if not lab.get("current_lab_start"):
        return None
    start, end = date_range(lab["current_lab_start"], "current_lab_start")
    early = row.get("preprint_date")
    event = (early if row.get("publication_type") == "preprint" else row.get("online_date")) or row.get("year")
    uncertain = False
    if event:
        first, last = date_range(event, "publication date")
        if last < start:
            return "before"
        uncertain = first < end
    if row.get("preprint_date_status") in ("unknown", "conflict"):
        uncertain = True
    if early and row.get("publication_type") == "peer_reviewed":
        first, last = date_range(early, "preprint_date")
        if last < start:
            return "cross_stage"
        uncertain |= first < end
    return "uncertain" if uncertain else None


def _dates(group, work):
    for field in ("preprint_date", "preprint_date_source_url", "preprint_date_status"):
        work.pop(field, None)
    evidence = []
    linked = False
    for row in group:
        is_preprint = row.get("publication_type") == "preprint"
        doi = normalize_doi(row.get("doi") if is_preprint else row.get("preprint_doi"))
        if doi and work.get("publication_type") == "peer_reviewed":
            work["preprint_doi"] = doi
        source, value = row.get("preprint_date_source_url"), row.get("preprint_date")
        linked |= bool(is_preprint or row.get("preprint_doi") or value or source)
        if source and (not value or not safe_public_url(source)):
            raise ValueError("preprint_date_source_url requires a date and a safe public URL")
        if value:
            date_range(value, "preprint_date")
        if not _supported(row):
            continue
        if source:
            evidence.append((str(value), source))
        if is_preprint and type(row.get("year")) is int:
            date_range(row["year"], "preprint year")
            evidence.append((str(row["year"]), ""))
    if not linked:
        return
    if not evidence:
        work["preprint_date_status"] = "unknown"
        return
    value, source = max(evidence, key=lambda pair: (len(pair[0]), pair[1]))
    journal_date = work.get("online_date") or work.get("year")
    if (any(not value.startswith(v) for v, _ in evidence) or
            (work.get("publication_type") == "peer_reviewed" and journal_date
             and date_range(value, "preprint_date")[0] > date_range(journal_date, "journal date")[1])):
        work["preprint_date_status"] = "conflict"
        return
    work["preprint_date"] = value
    work["preprint_date_status"] = "year_only" if len(value) == 4 else "verified"
    if source:
        work["preprint_date_source_url"] = source


def _resources(group, work):
    """Only explicit, verified, version-matched public links leave raw observations."""
    work.pop("resources", None)
    allowed = {"kind", "version", "url", "source_url", "status"}
    links = defaultdict(list)
    for row in group:
        resources = row.get("resources", [])
        if not isinstance(resources, list):
            raise ValueError("Publication resources must be a list")
        for item in resources:
            if (not isinstance(item, dict) or set(item) != allowed
                    or item["kind"] not in ("dataset", "code", "supplement")
                    or item["version"] not in ("peer_reviewed", "preprint")
                    or item["version"] != row.get("publication_type")
                    or item["status"] not in ("verified", "restricted", "unverified", "unavailable")):
                raise ValueError("Invalid resource kind, version, status or fields")
            for field in ("url", "source_url"):
                url = item[field]
                if not safe_public_url(url) or urlsplit(url).scheme != "https" or "?" in url:
                    raise ValueError("Resource links require clean public HTTPS URLs")
            key = _version_id(row), item["kind"], item["url"]
            if _supported(row) and item not in links[key]:
                links[key].append(item)
    for (version, _, _), observations in sorted(links.items()):
        if any(item["status"] != "verified" for item in observations):
            continue
        for item in sorted(observations, key=lambda r: r["source_url"]):
            work.setdefault("resources", []).append(dict(item, work_id=work["work_id"], version_id=version))


def _notice(group, work):
    # Retain the cited notice even when only a lower-priority index observed it.
    # Supersession needs an explicit update of the observations, never row order.
    notices = []
    for row in group:
        if "publication_notice" not in row:
            continue
        item = row["publication_notice"]
        if (not isinstance(item, dict) or set(item) != {"kind", "date", "source_url"}
                or item["kind"] not in ("correction_pending", "corrected", "withdrawn", "retracted")
                or not safe_public_url(item["source_url"]) or not _supported(row)
                or not isinstance(item["date"], str) or len(item["date"]) != 10):
            raise ValueError("Check publication_notice kind, date and verified public source_url")
        date_range(item["date"], "publication_notice date")
        if item not in notices:
            notices.append(item)
    if not notices:
        return
    if len(notices) > 1:
        raise ValueError("Conflicting publication_notice records. Check the original version history.")
    work["publication_notice"] = notices[0]
    if notices[0]["kind"] != "corrected":
        work.pop("resources", None)
        work.pop("methods", None)


def bind_version_evidence(group, work):
    _dates(group, work)
    _resources(group, work)
    _notice(group, work)
    statuses = {r.get("source_validation_status") for r in group}
    if "mismatch" in statuses:
        # Keep the observation reference for correction. Never propagate a mismatched link.
        keep = {"candidate_id", "source_candidate_ids", "work_id", "source_db", "source_id",
                "publication_type", "year", "title", "authors", "lab_id"}
        for key in list(work.keys() - keep):
            del work[key]
        work.update(source_validation_status="mismatch", match_evidence={}, match_tier="rejected")
    if work.get("publication_type") == "preprint" and work["work_id"].startswith("doi:") and (
            work["work_id"] != _version_id(work) and "mismatch" not in statuses):
        work["published_doi"] = work["work_id"][4:]
