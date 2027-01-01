"""Read one private dossier's inputs and give a precise next action on failure."""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from urllib.parse import urlsplit

from select_disciplines import select

REQUIRED = {
    "lab_summary_input.json": "Verify the PI and institution on the official page. See references/input.md.",
    "lab_pages.jsonl": "Record the pages visited. See modules/site/guide.md.",
    "lab_site_evidence.jsonl": "Record per-claim excerpts or an explicit research gap. See modules/site/guide.md.",
    "publication_candidates.jsonl": "Record one row per result. If none, keep an empty file and log search outcomes. See modules/publications/guide.md.",
}
OBSERVATIONS = set(REQUIRED) | {"publication_search_log.jsonl", "funding_records.jsonl", "theme_review.json",
                                "funding_search_log.jsonl", "dossier_review.json"}
FIELDS = {
    "lab_pages.jsonl": ("url",),
    "lab_site_evidence.jsonl": ("source_url", "claim_type", "snippet", "extraction_status", "evidence_quality"),
    "publication_candidates.jsonl": ("candidate_id", "source_db", "source_id", "title", "year", "authors",
                                      "publication_type", "match_evidence"),
    "publication_search_log.jsonl": ("source", "outcome"),
}


def record(text, location, lab_id):
    try:
        item = json.loads(text)
    except json.JSONDecodeError as exc:
        where = location if " line " in location else f"{location} line {exc.lineno}"
        raise ValueError(f"{where}, column {exc.colno}: {exc.msg}") from None
    if not isinstance(item, dict):
        raise ValueError(f"{location}: expected a JSON object, not an array or scalar")
    if item.get("lab_id", lab_id) != lab_id:
        raise ValueError(f"{location}: mismatched lab_id. Keep each lab in its own directory.")
    return item


def check_identity(data, folder):
    for field in ("lab_id", "pi_name", "lab_name", "institution", "lab_url"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip() or value.lstrip().startswith("<"):
            raise ValueError(f"lab_summary_input.json: verify and supply {field}. See references/input.md.")
    if data["lab_id"] != folder.name:
        raise ValueError("lab_summary_input.json: lab_id differs from the directory. Check the workspace.")
    if data.get("identity_status", "verified") != "verified":
        raise ValueError("lab_summary_input.json: unresolved PI identity. Request the official URL or institution before continuing.")
    url = urlsplit(data["lab_url"])
    if url.scheme not in ("http", "https") or not url.hostname or any(c.isspace() for c in data["lab_url"]):
        raise ValueError("lab_summary_input.json: supply the official http(s) lab_url.")
    if "as_of" in data:
        try:
            if date.fromisoformat(data["as_of"]).isoformat() != data["as_of"]:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValueError("lab_summary_input.json: as_of must be a valid YYYY-MM-DD date.") from None
    if not isinstance(data.get("biomedical_relevant", False), bool):
        raise ValueError("lab_summary_input.json: biomedical_relevant must be true or false without quotes.")
    if data.get("report_language", "en") not in ("zh", "en"):
        raise ValueError("lab_summary_input.json: report_language must be zh or en.")
    count = data.get("representative_count")
    if count is not None and (type(count) is not int or count < 0):
        raise ValueError("representative_count must be a nonnegative integer or null.")
    years = data.get("year_range")
    if years is not None and (not isinstance(years, list) or len(years) != 2
            or any(type(v) is not int for v in years) or years[1] < years[0]):
        raise ValueError("lab_summary_input.json: year_range must be [first_year, last_year].")


def check_inputs(directory: Path, files: set[str]):
    """Read only the explicit allowlist, in workflow order. Never patch source files."""
    ordered = [*REQUIRED, *sorted(files - set(REQUIRED))]
    for name in ordered:
        path = directory / name
        if not path.is_file():
            raise ValueError(f"Missing required input {name}. {REQUIRED[name]}")
        if name.endswith(".json"):
            item = record(path.read_text(encoding="utf-8-sig"), name, directory.name)
            if name == "lab_summary_input.json":
                check_identity(item, directory)
                context, paths = select(item)
                print("Read:", ", ".join(map(str, paths)), flush=True)
                for warning in context["warnings"]:
                    print("Guide warning:", warning)
        elif name.endswith(".jsonl"):
            seen = {}
            identifier = {"publication_candidates.jsonl": "candidate_id", "lab_pages.jsonl": "page_id",
                          "lab_site_evidence.jsonl": "evidence_id"}.get(name)
            with path.open(encoding="utf-8-sig") as stream:
                for n, line in enumerate(stream, 1):
                    if not line.strip():
                        continue
                    location = f"{name} line {n}"
                    item = record(line, location, directory.name)
                    missing = [key for key in FIELDS.get(name, ()) if key not in item]
                    if missing:
                        raise ValueError(f"{location}: missing {', '.join(missing)}. {REQUIRED.get(name, 'See modules/publications/guide.md.')}")
                    if identifier and identifier in item:
                        value = item[identifier]
                        if type(value) is not int:
                            raise ValueError(f"{location}: {identifier} must be an integer.")
                        if value in seen:
                            raise ValueError(f"{location}: duplicate {identifier} {value} from line {seen[value]}. Check both rows.")
                        seen[value] = n
                    if name == "publication_candidates.jsonl":
                        if not isinstance(item["authors"], list) or not isinstance(item["match_evidence"], dict):
                            raise ValueError(f"{location}: supply authors as an array and match_evidence as an object.")
    return context


def prepare_review(directory: Path) -> Path:
    """Seed a durable review from existing themes without touching a previous review."""
    target = directory / "theme_review.json"
    if target.exists():
        raise ValueError("theme_review.json already exists. Edit that file and run a full build.")
    names = ("publications.curated.json", "research_theme_profile.json")
    if any(not (directory / name).is_file() for name in names):
        raise ValueError("Run a full build before --prepare-review to obtain eligible works and themes.")
    papers, profile = [record((directory / name).read_text(encoding="utf-8-sig"), name, directory.name)
                       for name in names]
    for name, data, key in ((names[0], papers, "publications"), (names[1], profile, "research_themes")):
        if not isinstance(data.get(key), list) or any(not isinstance(r, dict) for r in data[key]):
            raise ValueError(f"{name}: {key} must be a list of records. Restore the previous file before review.")
    ids = {p["candidate_id"]: p["work_id"] for p in papers["publications"]
           if p.get("match_tier") in ("confirmed", "likely") and p.get("work_id")}
    rows = []
    for item in profile["research_themes"]:
        refs = item.get("supporting_publications", [])
        if not all(ref in ids for ref in refs):
            raise ValueError("A theme references a missing or excluded work. Check supporting_publications.")
        rows.append({
            "name": item["name"], "description": item.get("description", ""),
            "confidence": item.get("confidence", "low"),
            "supporting_work_ids": [ids[ref] for ref in refs],
            "supporting_site_evidence_ids": item.get("supporting_site_evidence_ids", []),
        })
    if not rows:
        raise ValueError("No themes to copy. Gather evidence or provide a supported theme manually as in modules/publications/guide.md.")
    content = json.dumps({"lab_id": directory.name, "themes": rows}, indent=2, ensure_ascii=False)
    with target.open("x", encoding="utf-8") as stream:
        stream.write(content + "\n")
    return target
