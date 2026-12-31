"""Build one set of evidence rows for both report formats."""
from __future__ import annotations

from urllib.parse import urlsplit


def web_url(value):
    if not isinstance(value, str) or any(c.isspace() or c in '<>"' for c in value):
        return ""
    try:
        parts = urlsplit(value)
        return value if parts.scheme in ("https", "http") and parts.hostname else ""
    except ValueError:
        return ""


def join(*values):
    return " · ".join(str(v) for v in values if v is not None and str(v).strip())


def period(record, start="start", end="end"):
    if not (record.get(start) or record.get(end)):
        return "Dates unknown"
    return f"{record.get(start) or '?'} – {record.get(end) or '?'}"


def sections(profile, positions):
    result = {}

    def section(key, title, empty):
        rows = []
        result[key] = (title, rows, empty)

        def add(label, details="", refs=(), urls=()):
            rows.append((label, details, list(refs), list(filter(None, map(web_url, urls)))))
        return add

    add = section("coverage", "Evidence coverage", "")
    coverage = profile.get("publication_coverage", "unverified")
    window = profile.get("publication_window") or []
    add("Publications", join(coverage, "–".join(map(str, window)),
        "Current-group output remains unknown." if coverage != "complete"
        and not (profile.get("confirmed_publication_count") or profile.get("likely_publication_count")) else ""))
    for item in profile.get("publication_sources", []):
        if item.get("activated") or item.get("outcome") == "skipped":
            add(item["source"], join(item.get("outcome"), f'Records retrieved {item.get("candidates", 0)}'))
    context = profile.get("discipline_context", {})
    for guide in context.get("guides", []):
        add(f'{guide["id"]} v{guide["version"]}', guide.get("reason"))
    for warning in context.get("warnings", []):
        add("Guide selection", warning)

    trajectory = profile.get("publication_trajectory") or {}
    add = section("career", "PI career and earlier work", "No training or previous appointments verified.")
    for item in profile.get("pi_career", []):
        mentor = f'Mentor {item["mentor"]}' if item.get("mentor") else ""
        add(join(period(item), item["stage"], item.get("role")),
            join(item.get("institution"), item.get("lab"), mentor, item.get("focus"), *item.get("issues", [])),
            item.get("evidence_refs", []))
    for item in trajectory.get("prior_work", []):
        preprint = join(item.get("preprint_date"), item.get("preprint_doi"))
        add(join(item.get("year"), item.get("research_stage"), item["title"]),
            join(f'Current group contribution — {item.get("lab_contribution") or "unknown"}',
                 f"Preprint — {preprint}" if preprint else ""), urls=[item.get("source_url")])

    add = section("trajectory", "Current group research over time", "No attributable work in the available records.")
    if trajectory.get("total_confirmed_likely"):
        roles = trajectory.get("contribution_counts", {})
        add("Project contributions", join(*(f'{k.replace("_", " ")} {v}' for k, v in roles.items())))
        add("Last or corresponding author",
            f'{trajectory.get("senior_author_count", 0)} of {trajectory["total_confirmed_likely"]} papers. '
            "Author order alone cannot establish leadership.")
        for item in trajectory.get("evolution", []):
            add(join(item["year"], f'{item["count"]} work(s)'), join(*item["themes"]), item["evidence_refs"])

    for item in trajectory.get("team_only", []):
        add(join("Team work without PI authorship · excluded from PI totals", item.get("year"), item["title"]),
            join(item.get("lab_contribution"), item.get("quote")), urls=[item.get("source_url")])

    team = profile.get("team_summary") or {}
    add = section("team", "Team and alumni", "No verified roster available.")
    if team.get("alumni"):
        add("Documented destinations", f'{team["alumni_destinations_known"]} of {len(team["alumni"])} observed alumni')
    for group, label in (("members", "Current"), ("alumni", "Former"), ("unresolved_people", "Conflicting records")):
        for person in team.get(group, []):
            destination = person.get("destination") or ("Destination unknown" if group == "alumni" else "")
            add(join(label, person["name"], person.get("role")), join(period(person), destination),
                person.get("evidence_refs", []), [person.get("profile_url")])

    add = section("positions", "Position Signals", "No explicit announcement found on the pages reviewed.")
    for signal in positions:
        for i, item in enumerate([signal] + signal.get("prior_observations", [])):
            dates = [f'{label} {item[key]}' for key, label in (
                ("posted_date", "Posted"), ("application_deadline", "Deadline"),
                ("last_verified_date", "Checked")) if item.get(key)]
            add(join("Earlier notice" if i else "", item.get("position_category"), item.get("signal_strength")),
                join(item.get("snippet") or item.get("details"), *dates, item.get("classification_reason"),
                     item.get("application_method"), item.get("funding_requirement")),
                item.get("evidence_refs", []), [item.get("source_url")])

    add = section("methods", "Methods and Approaches", "No supported methods identified.")
    methods = profile.get("methods_and_models") or {}
    for item in sorted(methods.get("items", []), key=lambda v: not v["verified"]):
        ownership = item["ownership"].replace("_", " ") if item["verified"] else "Unverified mention"
        add(join(item["name"], ownership), item["quote"], item.get("evidence_refs", []))
    if not methods.get("items"):
        for key in ("model_systems", "core_techniques"):
            if methods.get(key):
                add(key.replace("_", " ").title(), join(*methods[key]))

    funding = profile.get("funding_summary") or {}
    add = section("funding", "Funding/Resource Indicators", "")
    summary = {"not_searched": "Not searched", "no_results": "Search returned no records",
               "records": "Records retrieved"}.get(funding.get("coverage"), "Unknown")
    add(summary, "Public awards alone cannot establish funding for a new hire.")
    for item in funding.get("timeline", []):
        amount = join(item.get("amount"), item.get("currency")) if item.get("amount") is not None else ""
        add(join(item.get("status"), item.get("funder"), item.get("award_id"), item.get("title")),
            join(period(item, "start_date", "end_date"), item.get("funding_type"),
                 f'PI role — {item.get("pi_role") or "unknown"}', amount, *item.get("issues", [])),
            urls=item.get("source_urls", []))
    for item in funding.get("site_funding_signals", []):
        add("Website mention", item.get("snippet"), [item["evidence_ref"]])
    for item in funding.get("publication_acknowledged_funders", []):
        add("Acknowledgment", join(item.get("funder"), *item.get("years", [])), item.get("pub_refs", []))

    add = section("questions", "Questions to ask", "No additional questions generated.")
    for question in profile.get("follow_up_questions", []):
        add(question)
    return result
