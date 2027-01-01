"""Keep public evidence bound to the version observed. No remote I/O."""
import calendar
from collections import defaultdict
from datetime import date
import re
from urllib.parse import urlsplit

from privacy import safe_public_url


def normalize_doi(doi):
    if doi is None or doi == "":
        return ""
    if not isinstance(doi, str):
        raise ValueError("Expected a DOI string")
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", "", doi.strip(), flags=re.I).strip().casefold()
    if not re.fullmatch(r"10\.\d{4,9}/[^\s<>]+", value):
        raise ValueError("Invalid DOI")
    return value


def version_id(row):
    if row.get("doi"):
        return "doi:" + normalize_doi(row["doi"])
    for field in ("pmid", "openalex_id"):
        if row.get(field):
            return field + ":" + str(row[field]).rstrip("/").split("/")[-1].lower()
    return f"{row['source_db']}:{row['source_id']}"


def version_groups(rows):
    """Group only on record IDs or explicit, verified preprint/article links."""
    forward, reverse, kinds, ids = {}, {}, {}, {}
    for row in rows:
        identity = version_id(row)
        if row["source_validation_status"] != "verified":
            continue
        key = row["source_db"], row["source_id"]
        if ids.setdefault(key, identity) != identity:
            raise ValueError("Conflicting identifiers on the same source record")
        kind = row["publication_type"]
        if kind != "unknown" and kinds.setdefault(identity, kind) != kind:
            raise ValueError("One identifier cannot be both a preprint and a journal article")
        early, final = normalize_doi(row.get("preprint_doi")), normalize_doi(row.get("published_doi"))
        if not early and not final:
            continue
        if kind == "preprint" and final and not early:
            early, final = identity, "doi:" + final
        elif kind == "peer_reviewed" and early and not final:
            early, final = "doi:" + early, identity
        else:
            raise ValueError("Set published_doi on a preprint or preprint_doi on a journal article")
        if forward.setdefault(early, final) != final or reverse.setdefault(final, early) != early:
            raise ValueError("Conflicting preprint and journal version links")

    for early, final in forward.items():
        if final in forward or kinds.get(early) == "peer_reviewed" or kinds.get(final) == "preprint":
            raise ValueError("Invalid or cyclic preprint and journal version links")
    groups = defaultdict(list)
    for row in rows:
        identity = version_id(row)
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
    event = (early if row["publication_type"] == "preprint" else row.get("online_date")) or row["year"]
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
        if source:
            evidence.append((str(value), source))
        if is_preprint:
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
            key = version_id(row), item["kind"], item["url"]
            if item not in links[key]:
                links[key].append(item)
    for (version, _, _), observations in sorted(links.items()):
        if any(item["status"] != "verified" for item in observations):
            continue
        for item in sorted(observations, key=lambda r: r["source_url"]):
            work.setdefault("resources", []).append(dict(item, work_id=work["work_id"], version_id=version))


def _notice(group, work, as_of):
    # Retain the cited notice even when only a lower-priority index observed it.
    # Supersession needs an explicit update of the observations, never row order.
    notices = []
    for row in group:
        if "publication_notice" not in row:
            continue
        item = row["publication_notice"]
        if (not isinstance(item, dict) or set(item) != {"kind", "date", "source_url"}
                or item["kind"] not in ("correction_pending", "corrected", "withdrawn", "retracted")
                or not safe_public_url(item["source_url"]) or row["source_validation_status"] != "verified"
                or not isinstance(item["date"], str) or len(item["date"]) != 10):
            raise ValueError("Check publication_notice kind, date and verified public source_url")
        if date_range(item["date"], "publication_notice date")[0] > as_of:
            raise ValueError("Publication notice postdates the observation date")
        if item not in notices:
            notices.append(item)
    if not notices:
        return
    if len(notices) > 1:
        raise ValueError("Conflicting publication_notice records. Check the original version history.")
    work["publication_notice"] = notices[0]
    if notices[0]["kind"] != "corrected":
        work.pop("resources", None)


def bind_version_evidence(group, work, as_of):
    """Build the version timeline separately from the selected byline and text."""
    verified = [row for row in group if row["source_validation_status"] == "verified"]
    _dates(verified, work)
    _resources(verified, work)
    _notice(group, work, as_of)
