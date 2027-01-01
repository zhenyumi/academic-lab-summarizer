"""Read the private observations once. Resolve usable passages before parsing the draft."""
from datetime import datetime
from hashlib import sha256
import json
from urllib.parse import urlsplit

from investigation import summarize
from privacy import check_access_fields, check_text, read_record, safe_public_url
from publication_versions import date_range, version_id
from publications import curate

FILES = ("lab_summary_input.json", "lab_pages.jsonl", "lab_site_evidence.jsonl",
         "publication_candidates.jsonl", "publication_search_log.jsonl", "publication_evidence.jsonl",
         "funding_records.jsonl", "funding_search_log.jsonl", "draft.md")
LEVELS = ("abstract", "partial_text", "full_text")


def snapshot(folder):
    files = {}
    for name in FILES:
        path = folder / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Expected a regular private file for {name}")
        if path.is_file():
            files[name] = path.read_bytes()
    return files


def digest(files):
    stamps = {name: sha256(data).hexdigest() for name, data in files.items()}
    return sha256(json.dumps(stamps, sort_keys=True).encode()).hexdigest()


def header(files):
    # Include negative searches and uncited counterevidence. Edits to prose are independent.
    stamp = digest({k: v for k, v in files.items() if k != "draft.md"})
    return f"<!-- evidence {stamp[:24]} -->"


def required(row, *fields):
    for key in fields:
        if not isinstance(row.get(key), str) or not row[key].strip():
            raise ValueError(f"Missing or empty {key}")


def check_identity(lab, lab_id):
    required(lab, "pi_name", "institution", "lab_name", "lab_url", "as_of")
    if (lab.get("lab_id") != lab_id or lab.get("identity_status") != "verified"
            or not safe_public_url(lab["lab_url"])):
        raise ValueError("Verify the official group, PI and lab_id before building")
    if lab.get("report_language", "en") not in ("en", "zh"):
        raise ValueError("Use zh or en for report_language")
    if len(lab["as_of"]) != 10 or date_range(lab["as_of"], "as_of")[0].isoformat() != lab["as_of"]:
        raise ValueError("Use YYYY-MM-DD for as_of")


def rows(files, name, lab, key=None):
    filename = name + ".jsonl"
    seen = set()
    for i, line in enumerate(files.get(filename, b"").decode("utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        where = f"{filename} line {i}"
        row = read_record(line, where)
        if row.get("lab_id", lab["lab_id"]) != lab["lab_id"]:
            raise ValueError(f"{where}: mismatched lab_id")
        if key:
            value = row.get(key)
            if type(value) is not int or value < 1 or value in seen:
                raise ValueError(f"{where}: invalid or duplicate {key}")
            seen.add(value)
        if "source_url" in row and not safe_public_url(row["source_url"]):
            raise ValueError(f"{where}: invalid source_url")
        check_access_fields(row, where)
        yield row


def site_sources(files, lab, sources):
    pages = {}
    for page in rows(files, "lab_pages", lab, "page_id"):
        if not safe_public_url(page.get("url")):
            raise ValueError("Invalid page URL")
        if "fetched_at" in page:
            try:
                fetched = datetime.fromisoformat(page["fetched_at"]).date()
            except (ValueError, TypeError):
                raise ValueError("Use an ISO date or timestamp for fetched_at") from None
            if fetched.isoformat() > lab["as_of"]:
                raise ValueError("Page observation postdates as_of")
        if 200 <= page.get("status_code", 200) < 300:
            pages[page["url"]] = page.get("title") or urlsplit(page["url"]).hostname

    usable = []
    for row in rows(files, "lab_site_evidence", lab, "evidence_id"):
        required(row, "claim_type", "source_url")
        if row.get("extraction_status") in ("skipped", "unavailable"):
            continue
        required(row, "snippet")
        if row.get("evidence_quality") in ("none", "link_text_only"):
            continue
        url = row["source_url"]
        if (url not in pages or row.get("extraction_status") not in ("extracted", "partial")
                or row.get("evidence_quality") not in ("research_description", "profile_snippet")):
            raise ValueError("Bind each excerpt to a successful page, extraction status and evidence quality")
        for name in ("career_event", "person"):
            event = row.get(name, {})
            start = date_range(event["start"], "start")[0] if event.get("start") else None
            end = date_range(event["end"], "end")[1] if event.get("end") else None
            if start and end and start > end:
                raise ValueError("Career or membership dates in reverse order")
        for method in row.get("methods", []):
            if method.get("verified") and (not method.get("quote") or method["quote"] not in row["snippet"]):
                raise ValueError("Verify the method against this excerpt")
        sources[f"site:{row['evidence_id']}"] = (url, pages[url], row)
        usable.append(row)
    return usable


def paper_sources(files, lab, sources):
    candidates = list(rows(files, "publication_candidates", lab, "candidate_id"))
    log = list(rows(files, "publication_search_log", lab))
    works = curate(lab, candidates, log)
    original = {c["candidate_id"]: c for c in candidates}
    # Linked versions share one review group. Each passage keeps its own candidate.
    eligible = {}
    for work in works:
        if work["match_tier"] in ("confirmed", "historical") or work.get("team_only"):
            work["passages"] = {}
            for cid in work["source_candidate_ids"]:
                eligible[cid] = work["passages"]
    versions = {}
    for passage in rows(files, "publication_evidence", lab, "evidence_id"):
        required(passage, "source_url", "source_version", "locator", "snippet")
        cid = passage.get("candidate_id")
        item = original.get(cid)
        if (type(cid) is not int or not item or version_id(item) != passage["source_version"]
                or passage["source_url"] != item["source_url"]):
            raise ValueError("Paper excerpt, candidate, version and URL must refer to the same record")
        read, access = passage.get("reading_level"), passage.get("access_level")
        if read not in LEVELS or access not in LEVELS or LEVELS.index(read) > LEVELS.index(access):
            raise ValueError("A reading needs at least an abstract and cannot exceed access")
        if cid in eligible and item["source_validation_status"] == "verified":
            url = item["source_url"]
            if versions.setdefault(url, passage["source_version"]) != passage["source_version"]:
                raise ValueError("Use distinct original URLs for different paper versions")
            key = f"paper:{passage['evidence_id']}"
            sources[key] = (url, item["title"], passage)
            eligible[cid][key] = cid
    return works


def collect(files, lab_id):
    if "lab_summary_input.json" not in files:
        raise ValueError("Create lab_summary_input.json. See references/input.md")
    lab = read_record(files["lab_summary_input.json"].decode("utf-8-sig"), "lab_summary_input.json")
    check_identity(lab, lab_id)
    sources = {}
    site = site_sources(files, lab, sources)
    works = paper_sources(files, lab, sources)
    grants = list(rows(files, "funding_records", lab)) if "funding_records.jsonl" in files else None
    checks = summarize(lab, site, grants, list(rows(files, "funding_search_log", lab)))
    for row in grants or []:
        required(row, "title", "source_url", "snippet")
        sources[f"grant:{row['record_id']}"] = (row["source_url"], row["title"], row)
    fields = ("work_id", "match_tier", "source_candidate_ids", "team_only", "author_identity",
              "research_stage", "lab_contribution", "author_rank", "author_roles", "preprint_date",
              "preprint_date_status", "publication_notice", "resources", "passages")
    checks["works"] = [{k: w[k] for k in fields if k in w} for w in works]
    checks["citations"] = list(sources)
    if "draft.md" in files:
        check_text(files["draft.md"].decode("utf-8-sig"), "draft.md")
    return lab, sources, checks
