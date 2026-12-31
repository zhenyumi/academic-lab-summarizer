"""Build a dated profile, reviewable Markdown and audit from local evidence."""

from __future__ import annotations

import argparse
import runpy
from datetime import date, datetime
import json
import re
from pathlib import Path

_FORMAT = runpy.run_path(str(Path(__file__).with_name("dossier_sections.py")))


def read_json(path: Path) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def curated_list(curated: dict) -> list[dict]:
    return curated.get("candidates", curated.get("publications", []))


def write_json(path: Path, data: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def find_fixture(fixtures_dir: Path | None, canonical: str, sample: str) -> Path | None:
    if fixtures_dir is None:
        return None
    p = fixtures_dir / canonical
    if p.exists():
        return p
    p = fixtures_dir / sample
    if p.exists():
        return p
    return None


POSITION_KEYWORDS = {
    "postdoc": r"\b(?:post[- ]?doc(?:toral)?s?|research fellows?)\b",
    "phd": r"\b(?:ph\.?d|(?:pre)?doctoral|graduate students?)\b",
    "masters": r"\b(?:master(?:'s|s)?|msc|m\.s)\b",
    "undergraduate": r"\b(?:undergraduates?|interns?|summer students?)\b",
    "research_assistant": r"\b(?:research assistants?|ra|research associates?)\b",
    "technician": r"\b(?:technicians?|lab techs?)\b",
    "lab_manager": r"\b(?:lab(?:oratory)? managers?)\b",
    "staff_scientist": r"\b(?:staff|research) scientists?\b",
}
_POSITION_PRIORITY = ("confirmed_opening", "likely_opening", "unknown",
                      "generic_recruitment", "closed_or_past", "none")
_NEGATIVE = re.compile(
    r"\b(?:no (?:current(?:ly)? |available |open |funded |new |more |vacant )*"
    r"(?:post[- ]?doc|ph\.?d|positions?|vacanc|openings?|jobs?|plans? to |longer|applicat|"
    r"research|technician|lab |graduate|master|staff|undergraduate|student)|"
    r"(?:not|isn't|aren't|don't|won't|cannot|can't|unable to) (?:currently |yet |actively |presently |now |at present |be )?"
    r"(?:available|open|looking|seek|accept|tak|hir|recruit|apply|have|offer|consider|submit|send|fund|advertis))"
)
_ROLLING = re.compile(r"\b(?:until|till)\s+(?:(?:the\s+)?(?:positions?|posts?|roles?|vacanc(?:y|ies))\s+(?:is|are)\s+)?filled\b")
_CLOSED = re.compile(r"\b(?:closed|filled|deadline (?:has )?passed|expired|applications? (?:has |have )?ended)\b")
_POSITIVE = re.compile(
    r"\b(?:openings?|vacanc(?:y|ies)|available|open|hiring|(?:are |is )?(?:seeking|recruiting)|"
    r"looking for|invites? applications|apply|accepting applications|applications? (?:are )?welcome|"
    r"send (?:your |a )?(?:cv|resume)|submit (?:your |a )?(?:application|cv))\b"
)
_FELLOWSHIP = re.compile(
    r"\b(?:own (?:funding|fellowship|salary)|self[- ]funded|external (?:funding|fellowship)|"
    r"fellowship (?:applicants?|applications?|holders?|required)|bring (?:a |your )?fellowship)\b"
)
_DEADLINE = re.compile(
    r"\b(?:deadline(?: for applications)?|apply (?:before|by)|applications? (?:close|due|by|until)|"
    r"closing date|submit (?:your )?application by)\s*(?:is|on)?\s*[:\-]?\s*"
    r"(\d{4}-\d{2}-\d{2}|[a-z]+\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|"
    r"\d{1,2}(?:st|nd|rd|th)?\s+[a-z]+\.?,?\s+\d{4})",
    re.I,
)


def _position_date(raw) -> str:
    text = str(raw or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T.*)?", text):
        try:
            return datetime.strptime(text[:10], "%Y-%m-%d").date().isoformat()
        except ValueError:
            pass
    return ""


def _deadline(text: str) -> str:
    match = _DEADLINE.search(text)
    if not match:
        return ""
    value = re.sub(r"(?<=\d)(st|nd|rd|th)\b|[,.]", "", match[1], flags=re.I)
    for fmt in ("%Y-%m-%d", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def _position_roles(text: str) -> list[str]:
    # A doctorate listed as a qualification is not a second job.
    roles = [role for role, pattern in POSITION_KEYWORDS.items() if re.search(pattern, text, re.I)]
    if "phd" in roles and len(roles) > 1 and not re.search(
        r"\b(?:ph\.?d\.?|doctoral)\s+(?:students?|positions?|applications?|openings?|candidateships?)\b", text, re.I
    ):
        roles.remove("phd")
    return roles


def classify_position(snippet: str) -> str:
    roles = _position_roles(snippet)
    if roles:
        return roles[0]
    return "other" if re.search(r"join|appl[yi]|position|open|recruit|hirin|filled|closed", snippet, re.I) else "none"


def _position_clauses(text: str) -> list[str]:
    """Separate contrasting roles while keeping application details with their role."""
    parts = re.split(r"(?<=[.!?;,])\s+|\s+(?:but|however|while|and)\s+", text, flags=re.I)
    clauses = []
    start = offset = 0
    has_role = False
    for part in parts:
        index = text.find(part, offset)
        offset = index + len(part)
        roles = _position_roles(part)
        if not roles:
            continue
        previous = text[start:index].lower()
        contrast = _NEGATIVE.search(part.lower()) or _CLOSED.search(_ROLLING.sub("", part.lower()))
        paired = _POSITIVE.search(part.lower()) and (
            _POSITIVE.search(previous) or _NEGATIVE.search(previous) or _CLOSED.search(previous)
        )
        if has_role and (contrast or paired):
            clauses.append(text[start:index].strip())
            start = index
        has_role = True
    clauses.append(text[start:].strip())
    return clauses


def _position_decision(text: str, role: str, ev: dict, as_of: str, deadline: str) -> tuple[str, str]:
    text = text.lower().replace("’", "'")
    if ev.get("extraction_status") in {"unavailable", "skipped"} or not text:
        return "unknown", "missing_evidence"
    if any(_position_date(ev.get(field)) > as_of for field in ("posted_date", "last_verified_date")):
        return "unknown", "future_observation"
    if _NEGATIVE.search(text):
        return "closed_or_past", "explicit_no_openings"
    if _CLOSED.search(_ROLLING.sub("", text)):
        return "closed_or_past", "explicit_closure"
    if deadline and deadline < as_of:
        return "closed_or_past", "deadline_passed"
    if role == "none" or re.search(r"joined (?:the|our) lab|welcomed|congratulations|was awarded|graduated|defended", text):
        return "none", "not_recruitment"
    if role == "other":
        return "generic_recruitment", "unspecified_role"
    if ev.get("evidence_quality") not in ("research_description", "profile_snippet"):
        return "unknown", "weak_evidence"
    if not _POSITIVE.search(text) and not _FELLOWSHIP.search(text):
        return "unknown", "no_recruitment_language"
    if ev.get("funding_requirement") or _FELLOWSHIP.search(text):
        return "likely_opening", "conditional_funding"
    if ev.get("application_deadline") and not _position_date(ev["application_deadline"]):
        return "unknown", "unresolved_deadline"
    if not deadline and re.search(r"\b(?:deadline|apply (?:by|before)|closing date|applications? (?:close|due))\b", text):
        return "unknown", "unresolved_deadline"
    if ev.get("extraction_status") == "partial":
        return "likely_opening", "partial_evidence"
    if not deadline and not ev.get("application_method") and not re.search(
        r"\b(?:send (?:your |a )?(?:cv|resume)|apply (?:at|via|through|online)|submit (?:your |a )?(?:cv|application))\b", text
    ):
        return "likely_opening", "verify_current_availability"
    if not deadline and _position_date(ev.get("last_verified_date")) != as_of:
        return "likely_opening", "verify_current_availability"
    return "confirmed_opening", "role_and_application_evidence"


def classify_position_strength(snippet: str, category: str, quality: str) -> str:
    return _position_decision(snippet, category, {"evidence_quality": quality},
                              datetime.now().date().isoformat(), _deadline(snippet))[0]


def position_summary(signals: list[dict], category: str | None = None) -> str:
    observed = {s["signal_strength"] for s in signals if not category or s["position_category"] == category}
    return next((s for s in _POSITION_PRIORITY if s in observed), "none")


def _position_snapshot(ev: dict, snippet: str, role: str, as_of: str) -> dict:
    stated = _deadline(snippet)
    supplied = _position_date(ev.get("application_deadline"))
    deadline = supplied or stated
    strength, reason = _position_decision(snippet, role, ev, as_of, deadline)
    if supplied and stated and supplied != stated:
        strength, reason = "unknown", "conflicting_deadlines"
    eid = ev.get("evidence_id")
    refs = [f"site:{eid}"] if type(eid) is int and eid > 0 else []
    if not refs or not ev.get("source_url"):
        strength, reason = "unknown", "missing_provenance"
    observed = ev.get("last_verified_date") or ev.get("last_observed_or_posted_date") or ev.get("posted_date") or ""
    funding = ev.get("funding_requirement") or ""
    if reason == "conditional_funding" and not funding:
        funding = "Check fellowship or external funding conditions"
    return {
        "source_url": ev.get("source_url", ""),
        "snippet": snippet,
        "position_category": role,
        "signal_strength": strength,
        "classification_reason": reason,
        "evidence_refs": refs,
        "last_observed_or_posted_date": observed,
        "application_deadline": deadline,
        "funding_requirement": funding,
        **{key: ev.get(key) or "" for key in (
            "posted_date", "last_verified_date", "application_method", "position_id"
        )},
    }


def _resolve_posting(history: list[dict]) -> dict:
    # A recent page visit must not reopen a dated and explicitly closed job.
    def effective_date(row):
        return _position_date(row["posted_date"]) or _position_date(row["last_observed_or_posted_date"])

    ordered = sorted(history, key=effective_date, reverse=True)
    latest = dict(ordered[0])
    unresolved = [s for s in ordered if not effective_date(s) or effective_date(s) == effective_date(latest)]
    strengths = {s["signal_strength"] for s in unresolved}
    if len(strengths) > 1:
        latest.update(signal_strength="unknown", classification_reason="conflicting_evidence")
        latest["evidence_refs"] = list(dict.fromkeys(ref for s in unresolved for ref in s["evidence_refs"]))
    strength = latest["signal_strength"]
    latest["confidence"] = {
        "confirmed_opening": "high", "likely_opening": "medium", "generic_recruitment": "low"
    }.get(strength, "unknown")
    latest["signal_type"] = {
        "closed_or_past": "closed_or_past", "none": "no_opening", "unknown": "other",
        "generic_recruitment": "generic_recruitment",
    }.get(strength, latest["position_category"] + "_opening")
    latest["details"] = latest["snippet"][:120] or "No details"
    latest["prior_observations"] = ordered[1:]
    return latest


def build_position_signals(site_evidence: list[dict], lab_id: str, as_of=None) -> dict:
    today = _position_date(as_of) if as_of is not None else datetime.now().date().isoformat()
    if not today:
        raise ValueError("as_of must be a calendar date in YYYY-MM-DD format")
    postings = {}
    for ev in site_evidence:
        if ev.get("claim_type") != "position_signal":
            continue
        if ev.get("lab_id", lab_id) != lab_id:
            raise ValueError("Foreign lab_id in position evidence")
        # A dedicated requisition ID can link a lab notice and an HR page.
        key = ev.get("position_id") or ev.get("source_url")
        for clause in _position_clauses(ev.get("snippet") or ""):
            roles = _position_roles(clause) or [ev.get("position_category") or classify_position(clause)]
            for role in roles:
                postings.setdefault((key, role), []).append(_position_snapshot(ev, clause, role, today))

    # A closure update may give the requisition ID without repeating the role.
    for key, role in list(postings):
        if role not in ("other", "none"):
            continue
        group = postings[key, role]
        matches = [r for k, r in postings if k == key and r in POSITION_KEYWORDS]
        if len(matches) == 1 and all(s["position_id"] and s["signal_strength"] == "closed_or_past" for s in group):
            target = matches[0]
            postings[key, target].extend(dict(s, position_category=target) for s in group)
            del postings[key, role]
    signals = [dict(_resolve_posting(rows), signal_id=i) for i, rows in enumerate(postings.values(), 1)]
    return {
        "lab_id": lab_id,
        "as_of": today,
        "signals": signals,
        "overall_position_signal": position_summary(signals),
        "postdoc_position_signal": position_summary(signals, "postdoc"),
        "notes": f"Found {len(signals)} position signal(s).",
    }


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_TITLE_RE = re.compile(
    r"\b((?:Assistant|Associate|Full|Clinical|Research)?\s*Professor(?:\s+of\s+[A-Za-z &]+)?|"
    r"Principal Investigator|Group Leader|Director|Investigator)\b",
    re.IGNORECASE,
)
_PAST_STAGES = {"phd", "postdoc", "previous_lab"}
_CURRENT_ROLES = {"led", "co_led", "collaboration"}


def _usable_site(ev: dict) -> bool:
    return (
        isinstance(ev.get("evidence_id"), int)
        and ev.get("extraction_status") in ("extracted", "partial")
        and ev.get("evidence_quality") not in ("none", "link_text_only")
        and bool((ev.get("snippet") or "").strip())
    )


def _current_site(ev: dict) -> bool:
    if not _usable_site(ev) or ev.get("career_event") or ev.get("research_stage") in _PAST_STAGES:
        return False
    return not re.search(
        r"\b(past research|previous (work|research)|doctoral research|postdoc(?:toral)? research|ph\.?d\.? research)\b",
        str(ev.get("section_path", "")), re.I,
    )


def _current_paper(paper: dict) -> bool:
    stage = paper.get("research_stage")
    contribution = paper.get("lab_contribution")
    return (
        paper.get("match_tier") in ("confirmed", "likely")
        and paper.get("author_identity", "confirmed") == "confirmed"
        and stage not in _PAST_STAGES and contribution != "none"
        and (stage != "cross_stage" or contribution in _CURRENT_ROLES)
    )


def _date_span(value: str) -> tuple[str, str]:
    """Bounds for date comparisons only. Do not display invented dates."""
    from calendar import monthrange

    if not value:
        return "", ""
    if re.fullmatch(r"\d{4}", value):
        datetime.strptime(value, "%Y")
        return value + "-01-01", value + "-12-31"
    if re.fullmatch(r"\d{4}-\d{2}", value):
        date = datetime.strptime(value, "%Y-%m")
        return value + "-01", value + f"-{monthrange(date.year, date.month)[1]:02d}"
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"Expected an ISO year, month or date, got {value!r}")
    datetime.strptime(value, "%Y-%m-%d")
    return value, value


def extract_pi_details(site_evidence: list[dict]) -> dict[str, str]:
    pi_title = ""
    pi_email = ""
    for ev in site_evidence:
        if ev.get("claim_type") != "pi_info" or not _current_site(ev):
            continue
        email = _EMAIL_RE.search(ev["snippet"])
        title = _TITLE_RE.search(ev["snippet"])
        if email and not pi_email:
            pi_email = email.group(0)
        if title and not pi_title:
            pi_title = re.sub(r"\s+", " ", title.group(1)).strip()
    return {"pi_title": pi_title, "pi_email": pi_email}


def _mentor_supported(mentor: str, snippet: str) -> bool:
    """Require a named training relationship in the cited text, beyond coauthorship."""
    name = r"(?<!\w)" + re.escape(mentor) + r"(?!\w)"
    for sentence in re.split(r"[;\n]|(?<!Dr)\.\s+", snippet, flags=re.I):
        if re.search(r"\b(no|not|never|unconfirmed)\b", sentence, re.I):
            continue
        if re.search(r"(?:师从|師從|导师|導師)\s*(?:为|為|是|[:：])?\s*" + re.escape(mentor), sentence):
            return True
        if re.search(
            r"(?:mentored by|supervised by|trained (?:under|with)|mentor|supervisor|advis[eo]r|"
            r"(?:lab(?:oratory)?|group) of|under the (?:mentorship|supervision) of)"
            r"\s*[:,-]?\s*(?:(?:Dr|Prof|Professor)\.?\s+)?" + name
            + "|" + name + r"\s+(?:mentored|supervised)\b"
            + r"|(?:joined|trained|studied|worked|training|postdoc\w*|ph\.?d\.?)[^.;]{0,65}"
            + name + r"(?:['’]s)?\s+(?:lab(?:oratory)?|group)\b",
            sentence, re.I,
        ):
            return True
    return False


def extract_pi_career(site_evidence: list[dict]) -> list[dict]:
    """Keep independent events, partial dates and overlaps. Never infer intervening jobs."""
    events = {}
    for ev in site_evidence:
        rec = ev.get("career_event")
        if (not _usable_site(ev) or ev.get("claim_type") != "pi_info"
                or not ev.get("source_url") or not isinstance(rec, dict) or not rec.get("stage")):
            continue
        entry = {k: str(rec.get(k) or "").strip() for k in
                 ("stage", "role", "institution", "lab", "mentor", "start", "end", "focus")}
        issues = []
        if entry["mentor"] and not _mentor_supported(entry["mentor"], ev["snippet"]):
            entry["mentor"] = ""
            issues.append("Mentor relationship requires direct evidence.")
        try:
            start, _ = _date_span(entry["start"])
            _, end = _date_span(entry["end"])
            if start and end and start > end:
                issues.append("Start follows end. Check the cited dates.")
        except ValueError:
            issues.append("Unresolved date precision. Check the original profile.")
        key = tuple(entry.values())
        event = events.setdefault(key, dict(entry, issues=issues, evidence_refs=[]))
        event["evidence_refs"].append(f"site:{ev['evidence_id']}")
    return sorted(events.values(), key=lambda e: e["start"] or e["end"] or "9999")


def extract_research_summary(site_evidence: list[dict]) -> str:
    snippets = [
        re.sub(r"\s+", " ", ev["snippet"]).strip()
        for ev in site_evidence if ev.get("claim_type") == "research_direction" and _current_site(ev)
    ]
    text = " ".join(snippets[:2])
    return text if len(text) <= 450 else text[:447].rstrip() + "..."


def _member_role(label: str) -> str:
    for role, pattern in (
        ("postdocs", r"post[ -]?doc(?:toral|s)?|research fellow"),
        ("research_staff", r"technician|research assistant|lab manager|staff scientist|research associate"),
        ("undergrads_masters", r"undergraduate|bachelor|master['’]?s?|msc|intern"),
        ("phd_students", r"(?:ph\.?d\.?|doctoral)\s+(?:student|candidate|researcher|trainee)"),
    ):
        if re.search(r"\b(?:" + pattern + r")\b", label, re.I):
            return role
    return "other_members"


def extract_team_summary(site_evidence: list[dict]) -> dict:
    """One person per evidence record. Prefer stable profile IDs over text fragments."""
    groups = {}
    names = {}
    for ev in site_evidence:
        if ev.get("claim_type") not in ("lab_member", "alumni") or not _usable_site(ev):
            continue
        raw = ev.get("person") or {}
        if not isinstance(raw, dict):
            raise ValueError("person must be an object")
        snippet = ev["snippet"].strip()
        label = re.split(r"\s*[,–—|:(]|\s+-\s+", snippet, maxsplit=1)
        name = (raw.get("name") or label[0]).strip()
        profile = raw.get("person_id") or (raw.get("profile_url") or "").rstrip("/")
        # A single, unstructured role heading cannot establish how many people exist.
        if not name or (not raw.get("name") and _member_role(name) != "other_members"):
            continue
        key = " ".join(name.casefold().split())
        names.setdefault(key, set())
        if profile:
            names[key].add(profile)
        person = {k: raw.get(k) or "" for k in ("start", "end", "destination", "profile_url")}
        person.update(name=name, role=raw.get("role") or (label[1].strip() if len(label) > 1 else ""))
        groups.setdefault((key, profile), []).append((person, ev))

    merged = {}
    for (name, profile), rows in groups.items():
        # A name-only observation cannot safely resolve two same-name profiles.
        if not profile and len(names[name]) > 1:
            continue
        identity = profile or next(iter(names[name]), None)
        key = ("profile", identity) if identity else ("name", name)
        merged.setdefault(key, []).extend(rows)

    counts = dict(postdocs=0, phd_students=0, research_staff=0, undergrads_masters=0, other_members=0)
    members, alumni, unresolved, highlights, refs = [], [], [], [], []
    for rows in merged.values():
        person, source = rows[0]
        person["evidence_refs"] = [f"site:{ev['evidence_id']}" for _, ev in rows]
        refs.extend(person["evidence_refs"])
        kinds = {ev["claim_type"] for _, ev in rows}
        roles = {_member_role(p["role"]) for p, _ in rows} - {"other_members"}
        for field in ("start", "end", "destination", "profile_url", "role"):
            values = {p[field] for p, _ in rows if p[field]}
            if len(values) == 1:
                person[field] = next(iter(values))
            elif len(values) > 1:
                person[field] = ""
        if len(kinds) > 1 or len(roles) > 1:
            unresolved.append(person)
        elif "alumni" in kinds:
            alumni.append(person)
            highlights.append(source["snippet"][:180])
        else:
            members.append(person)
            counts[next(iter(roles), "other_members")] += 1
    return {
        **counts, "total_current_observed": len(members), "members": members,
        "alumni": alumni, "alumni_count": len(alumni), "alumni_highlights": highlights[:5],
        "alumni_destinations_known": sum(bool(p["destination"]) for p in alumni),
        "unresolved_people": unresolved, "evidence_refs": refs,
    }


# Patterns provide search hints only. Ownership requires a reviewed source extract.
_MODEL_HINTS = {
    "Mouse": r"mouse|mice|murine|mus musculus", "Rat": r"rats?|rattus",
    "Zebrafish": r"zebrafish|danio rerio", "Drosophila": r"drosophila|fruit fly",
    "C. elegans": r"c\.?\s*elegans|caenorhabditis", "Non-human primate": r"macaque|marmoset|nhp",
    "Human participants": r"patients?|human participants?", "iPSC": r"ipscs?|induced pluripotent",
    "Organoids": r"organoids?", "Cell culture": r"cell culture|cell line",
}
_METHOD_HINTS = {
    "Two-photon imaging": r"two[ -]?photon imaging",
    "Calcium imaging": r"calcium imaging|gcamp",
    "Electrophysiology": r"electrophysiolog\w*|patch[ -]?clamp|field potential",
    "In vivo recording": r"neuropixels|tetrode|silicon probe",
    "Optogenetics": r"optogenetic\w*", "Chemogenetics": r"chemogenetic\w*",
    "Bulk RNA-seq": r"bulk rna[ -]?seq(?:uencing)?",
    "Single-cell RNA-seq": r"(?:sc|single[ -]?cell )rna[ -]?seq(?:uencing)?",
    "Single-nucleus RNA-seq": r"(?:sn|single[ -]?nucleus )rna[ -]?seq(?:uencing)?",
    "Spatial transcriptomics": r"spatial transcriptom\w*",
    "Gene editing": r"crispr|cas9|gene editing",
    "Microscopy": r"confocal|light[ -]?sheet|microscopy",
    "Viral tracing": r"viral tracing|rabies tracing", "Connectomics": r"connectom\w*",
    "AAV": r"aav", "EEG": r"eeg", "fMRI": r"fmri", "MEG": r"meg",
    "Behavioral assays": r"behaviou?ral (?:assays?|tests?)|maze|operant conditioning",
    "Computational modeling": r"computational model\w*",
    "Machine learning": r"machine learning|deep learning|neural networks?",
    "Mass spectrometry": r"mass spectrometry|lc[ -]?ms",
    "Flow cytometry": r"flow cytometry|facs",
    "Histology": r"histolog\w*|immunohistochem\w*|immunofluorescen\w*",
}


def extract_methods_and_models(site_evidence: list[dict], curated: dict) -> dict:
    sources = [
        (f"site:{ev['evidence_id']}", ev["snippet"], ev.get("methods", []))
        for ev in site_evidence
        if _current_site(ev) and ev.get("claim_type") in {"research_direction", "facility", "pi_info"}
    ]
    for c in curated_list(curated):
        if _current_paper(c) and isinstance(c.get("candidate_id"), int):
            text = " ".join(c.get(k) or "" for k in ("title", "abstract"))
            sources.append((f"pub:{c['candidate_id']}", text, c.get("methods", [])))

    items, refs = [], []
    for ref, text, reviews in sources:
        if reviews is not None and (not isinstance(reviews, list) or not all(isinstance(i, dict) for i in reviews)):
            raise ValueError(f"{ref}: methods must be an array of review objects")
        labels = set()
        for item in reviews or []:
            label = (item.get("name") or "").strip()
            quote = (item.get("quote") or "").strip()
            kind = item.get("kind", "technique")
            owner = item.get("ownership", "unknown")
            if not label or kind not in ("model", "technique") or not quote or quote not in text:
                continue
            verified = item.get("verified") is True and owner in {"in_house", "collaborator", "facility", "mentioned"}
            if owner == "in_house" and re.search(
                r"\b(no|not|never|without|outsourced|core facility|by (?:our )?collaborators)\b", quote, re.I,
            ):
                verified = False
            labels.add(label.casefold())
            items.append({"name": label, "kind": kind, "quote": quote, "evidence_refs": [ref],
                          "verified": verified, "ownership": owner if verified else "unknown"})
        for kind, hints in (("model", _MODEL_HINTS), ("technique", _METHOD_HINTS)):
            for label, pattern in hints.items():
                match = re.search(r"\b(?:" + pattern + r")\b", text, re.I)
                if match and label.casefold() not in labels:
                    items.append({"name": label, "kind": kind, "quote": match.group(), "evidence_refs": [ref],
                                  "verified": False, "ownership": "unknown"})
                    labels.add(label.casefold())
        if labels:
            refs.append(ref)

    def in_house(kind: str) -> list[str]:
        return list(dict.fromkeys(i["name"] for i in items if i["kind"] == kind and i["ownership"] == "in_house"))

    return {"model_systems": in_house("model"), "core_techniques": in_house("technique"),
            "items": items, "evidence_refs": refs}


def extract_publication_trajectory(
    curated: dict, pi_name: str, current_year: int, themes: dict | None = None,
) -> dict:
    """Keep author order independent of the team's actual contribution."""
    themes = themes or {}
    by_paper = {}
    for theme in themes.get("themes", themes.get("research_themes", [])):
        for pid in theme.get("supporting_publications", []):
            by_paper.setdefault(pid, []).append(theme.get("name") or theme.get("theme") or "Unlabeled")
    years, prior, preprints, team_only = {}, [], [], []
    counts = dict(led=0, co_led=0, collaboration=0, unknown=0)
    senior_count = 0
    for c in curated_list(curated):
        if c.get("team_only") is True and c.get("match_tier") == "rejected":
            evidence = c.get("match_evidence", {})
            team_only.append({
                "title": c["title"], "year": c.get("year"), "lab_contribution": c.get("lab_contribution"),
                "source_url": evidence.get("team_contribution_url"),
                "quote": evidence.get("team_contribution_quote"),
            })
            continue
        if c.get("author_identity") == "confirmed" and c.get("research_stage") in _PAST_STAGES | {"cross_stage"}:
            prior.append({k: c.get(k) for k in (
                "candidate_id", "title", "year", "research_stage", "source_url", "doi",
                "preprint_date", "preprint_doi", "lab_contribution",
            )})
        if not _current_paper(c):
            continue
        role = c.get("lab_contribution")
        if role not in _CURRENT_ROLES:
            role = "unknown"
        counts[role] += 1
        senior = c.get("pi_is_senior_author")
        if senior is None:
            senior = (c.get("author_position") in ("last", "corresponding")
                      or c.get("corresponding_author") is True or c.get("co_corresponding_author") is True)
        senior_count += int(senior is True)
        year = c.get("year")
        if not isinstance(year, int):
            continue
        row = years.setdefault(year, {"year": year, "count": 0, "themes": [], "evidence_refs": []})
        row["count"] += 1
        pid = c.get("candidate_id")
        if isinstance(pid, int):
            row["evidence_refs"].append(f"pub:{pid}")
            for topic in by_paper.get(pid, []):
                if topic not in row["themes"]:
                    row["themes"].append(topic)
        if c.get("publication_type") == "preprint" and current_year - 2 <= year <= current_year:
            preprints.append({k: c.get(k) for k in ("candidate_id", "title", "year", "source_db")})
    total = sum(counts.values())
    return {
        "yearly_counts": {str(y): years[y]["count"] for y in sorted(years)},
        "evolution": [years[y] for y in sorted(years)], "contribution_counts": counts,
        "prior_work": sorted(prior, key=lambda row: row.get("year") or 0),
        "team_only": team_only,
        "total_confirmed_likely": total, "senior_author_count": senior_count,
        "senior_author_ratio": round(senior_count / total, 2) if total else None,
        "recent_preprints_count": len(preprints),
        "recent_preprints": sorted(preprints, key=lambda p: -p["year"])[:5],
    }


_NON_GRANT_SUPPORT = {"institutional_intramural", "foundation", "industry_partnership", "fellowship_support"}


def _award_period(record: dict, as_of: str) -> tuple[str, list[str]]:
    """Reconcile reported status with actual dates, including partial precision."""
    status = record.get("status") or "unknown"
    if not re.match(r"^https?://[^/\s]+", record.get("source_url") or ""):
        return "unknown", ["No direct source URL."]
    if record.get("funding_type") == "publication_acknowledgment":
        return "unknown", ["A publication acknowledgment cannot establish an active award."]
    if any(record.get(field) in (False, "rejected", "mismatch") for field in ("pi_match", "institution_match")):
        return "unknown", ["Check investigator and institution identity."]
    try:
        start, latest_start = _date_span(str(record.get("start_date") or ""))
        earliest_end, end = _date_span(str(record.get("end_date") or ""))
    except ValueError:
        return "unknown", ["Invalid date."]
    if start and end and start > end:
        return "unknown", ["Start follows end."]
    if end and end < as_of:
        if status == "active":
            return "unknown", ["Marked active after end date. Verify renewal or extension."]
        return "historical", []
    if start and start > as_of:
        return "unknown", ["Project has not started."]
    if status == "historical":
        return status, []
    if status != "active":
        return "unknown", ["Active status has not been verified."]
    if record.get("status_verified") is not True:
        if not end:
            return "unknown", ["No end date or explicit active-status confirmation."]
        if (start and as_of < latest_start) or earliest_end < as_of:
            return "unknown", ["Date precision does not establish current activity."]
    return "active", []


def _funding_timeline(records: list[dict], as_of: str) -> list[dict]:
    # Group by issuing funder and award cycle. A second source for the same
    # award adds evidence. It does not create an extra project or double its amount.
    groups = {}
    fields = ("record_id", "source_db", "source_url", "title", "funder", "award_id", "cycle_id",
              "project_id", "funding_type", "pi_role", "status", "start_date", "end_date",
              "amount", "currency", "snippet", "last_verified_date")
    for idx, rec in enumerate(records, 1):
        agency = str(rec.get("funder_id") or rec.get("funder") or "").casefold().strip()
        code = str(rec.get("project_id") or rec.get("award_id") or "").strip().casefold()
        # A paper acknowledgment and a retrieved grant represent distinct evidence.
        key = (agency, code, rec.get("cycle_id"), rec.get("funding_type", "government_grant"))
        if not code or not agency:
            key += (rec.get("source_url"), rec.get("title"), rec.get("start_date"))
        groups.setdefault(key, []).append((rec.get("record_id") or idx, rec))

    timeline = []
    for rows in groups.values():
        entry = {k: rows[0][1][k] for k in fields if k in rows[0][1]}
        entry["record_ids"] = list(dict.fromkeys(rid for rid, _ in rows))
        entry["source_urls"] = list(dict.fromkeys(
            rec["source_url"] for _, rec in rows if re.match(r"^https?://[^/\s]+", rec.get("source_url") or "")
        ))
        entry["source_url"] = next(iter(entry["source_urls"]), "")
        entry["reported_status"] = entry.get("status", "unknown")
        entry.setdefault("pi_role", "Unknown")
        entry.setdefault("funding_type", "government_grant")
        states, issues = set(), []
        for _, rec in rows:
            state, problems = _award_period(rec, as_of)
            states.add(state)
            issues.extend(problems)
        if len(states) > 1:
            issues.append("Sources disagree about current status.")
        for field in ("pi_role", "start_date", "end_date", "amount", "currency"):
            values = {rec[field] for _, rec in rows if rec.get(field) not in ("", None, "Unknown")}
            if len(values) == 1:
                entry[field] = next(iter(values))
            elif len(values) > 1:
                issues.append(f"Conflicting {field} values.")
                entry[field] = None
        entry["status"] = "unknown" if issues else next(iter(states))
        if issues:
            entry["observations"] = [{k: rec[k] for k in fields if k in rec} for _, rec in rows]
        entry["issues"] = list(dict.fromkeys(issues))
        timeline.append(entry)
    return sorted(timeline, key=lambda rec: (str(rec.get("start_date") or "9999"), str(rec.get("award_id") or "")))


def build_funding_summary(
    site_evidence: list[dict],
    curated: dict,
    funding_records: list[dict] | None,
    current_year: int,
    as_of: str | None = None,
) -> dict:
    if as_of is None:
        now = datetime.now()
        as_of = now.date().isoformat() if now.year == current_year else f"{current_year:04d}-12-31"
    as_of = datetime.strptime(as_of, "%Y-%m-%d").date().isoformat()
    coverage = "not_searched" if funding_records is None else ("records" if funding_records else "no_results")
    timeline = _funding_timeline(funding_records or [], as_of)
    non_grant_support = [r for r in timeline if r["funding_type"] in _NON_GRANT_SUPPORT]
    grants = [r for r in timeline if r["funding_type"] not in _NON_GRANT_SUPPORT]
    active_grants = [r for r in grants if r["status"] == "active"]
    historical_grants = [r for r in grants if r["status"] == "historical"]
    unknown_grants = [r for r in grants if r["status"] == "unknown"]

    site_funding_items, evidence_refs = [], []
    for ev in site_evidence:
        if ev.get("claim_type") != "funding_signal" or not _current_site(ev):
            continue
        snippet = ev["snippet"].strip()
        if re.fullmatch(r"(?:our )?(?:funding|grants?|support)(?: information)?[.:]?", snippet, re.I):
            continue
        ref = f"site:{ev['evidence_id']}"
        evidence_refs.append(ref)
        site_funding_items.append({"evidence_ref": ref, "source_url": ev.get("source_url", ""), "snippet": snippet[:220]})

    pub_ack_funders = {}
    for c in curated_list(curated):
        if not _current_paper(c):
            continue
        for ack in c.get("funding_acknowledgments") or []:
            if isinstance(ack, dict):
                funder = (ack.get("funder") or ack.get("agency") or "").strip()
                award = str(ack.get("award_id") or ack.get("grant_id") or "").strip()
            else:
                funder, award = str(ack).strip(), ""
            if not funder:
                continue
            bucket = pub_ack_funders.setdefault(funder.casefold(), {
                "funder": funder, "award_ids": [], "years": [], "pub_refs": [],
            })
            if award and award not in bucket["award_ids"]:
                bucket["award_ids"].append(award)
            year, cid = c.get("year"), c.get("candidate_id")
            if isinstance(year, int) and year not in bucket["years"]:
                bucket["years"].append(year)
            if isinstance(cid, int):
                ref = f"pub:{cid}"
                if ref not in bucket["pub_refs"]:
                    bucket["pub_refs"].append(ref)
                if ref not in evidence_refs:
                    evidence_refs.append(ref)
    pub_funders = sorted(pub_ack_funders.values(), key=lambda x: -max(x["years"], default=0))
    for pf in pub_funders:
        pf["years"].sort()
    return {
        "coverage": coverage, "as_of": as_of, "timeline": timeline, "unknown_grants": unknown_grants,
        "active_grants": active_grants, "historical_grants": historical_grants,
        "non_grant_support": non_grant_support, "site_funding_signals": site_funding_items,
        "publication_acknowledged_funders": pub_funders, "evidence_refs": evidence_refs,
        "active_count": None if funding_records is None else len(active_grants),
        "historical_count": len(historical_grants), "non_grant_count": len(non_grant_support),
        "has_any_funding": bool(timeline or site_funding_items or pub_funders),
    }


def build_lab_summary_assessment(
    lab_id: str,
    themes: dict,
    site_evidence: list[dict],
    curated: dict,
    position_signals: dict,
    pi_name: str = "",
    funding_records: list[dict] | None = None,
    current_year: int | None = None,
    as_of: str | None = None,
) -> dict:
    """Assess public evidence coverage. Research quality and personal fit are outside scope."""
    if current_year is None:
        current_year = int(as_of[:4]) if as_of else datetime.now().year
    dimensions = []

    def dimension(name, description, text, confidence, status, refs, limitations=(), **extra):
        dimensions.append({
            "dimension": name, "description": description, "assessment": text,
            "confidence": confidence, "status": status,
            "evidence_refs": list(dict.fromkeys(refs)), "limitations": list(limitations), **extra,
        })

    papers = [c for c in curated_list(curated) if _current_paper(c)]
    ids = {c["candidate_id"] for c in papers if isinstance(c.get("candidate_id"), int)}
    refs = [f"pub:{pid}" for pid in sorted(ids)]
    confirmed = sum(c.get("match_tier") == "confirmed" for c in papers)
    theme_ids = {
        pid for t in themes.get("themes", themes.get("research_themes", []))
        for pid in t.get("supporting_publications", []) if pid in ids
    }
    site_refs = [f"site:{ev['evidence_id']}" for ev in site_evidence
                 if ev.get("claim_type") == "research_direction" and _current_site(ev)]
    if theme_ids:
        focus_text = f"{len(theme_ids)} publication(s) aligned with the reported themes."
    elif site_refs:
        focus_text = "The lab describes its research plans. Publication support remains unverified."
    else:
        focus_text = "Research focus could not be verified."
    dimension(
        "research_focus", "Documented research themes and plans.", focus_text,
        "high" if confirmed and len(theme_ids) >= 2 else ("medium" if theme_ids or site_refs else "unknown"),
        "assessed" if theme_ids else ("partial" if site_refs else "unavailable"),
        site_refs[:2] + [f"pub:{pid}" for pid in sorted(theme_ids)],
        [] if theme_ids else ["No verified current-lab research themes from papers."],
    )
    dimension(
        "publication_profile", "Publication coverage and confidence in attribution.",
        (f"{confirmed} confirmed and {len(papers)-confirmed} likely current-lab publication(s)."
         if papers else "No attributable current-lab paper in the available records."),
        "high" if confirmed else ("medium" if papers else "unknown"),
        "assessed" if confirmed else ("partial" if papers else "unavailable"), refs,
        [] if confirmed else ["Check search coverage and author identity before interpreting gaps."],
    )

    messages = {
        "confirmed_opening": "Confirmed role-specific opening.",
        "likely_opening": "Possible opening. Confirm current availability and funding.",
        "unknown": "Conflicting or insufficient recruitment evidence.",
        "generic_recruitment": "General invitation to contact the group.",
        "closed_or_past": "Explicit negative, closed or past opportunity.",
        "none": "No specific position signal found.",
    }
    signals = position_signals.get("signals", [])
    overall = position_signals.get("overall_position_signal")
    if overall not in messages:
        overall = next((s for s in messages if any(item.get("signal_strength") == s for item in signals)), "none")
    matching_refs = [r for item in signals if item.get("signal_strength") == overall for r in item["evidence_refs"]]
    confidences = {"confirmed_opening": "high", "likely_opening": "medium",
                   "closed_or_past": "medium", "generic_recruitment": "low"}
    dimension(
        "position_availability", "Recruitment signals across all roles.", messages[overall],
        confidences.get(overall, "unknown"),
        "assessed" if overall == "confirmed_opening" else ("partial" if matching_refs else "unavailable"),
        matching_refs, [] if overall == "confirmed_opening" else ["No current opening confirmed."],
    )

    trajectory = extract_publication_trajectory(curated, pi_name, current_year, themes)
    team = extract_team_summary(site_evidence)
    career = extract_pi_career(site_evidence)
    history_refs = [ref for event in career for ref in event["evidence_refs"]]
    activity_refs = refs + team["evidence_refs"] + history_refs
    details = []
    if papers:
        details.append(f"{len(papers)} current-lab paper(s), including {trajectory['senior_author_count']} with senior-author signals.")
    if team["members"]:
        details.append(f"{len(team['members'])} observed current member(s), including {team['postdocs']} postdoc(s).")
    if team["alumni"]:
        details.append(f"Public destinations for {team['alumni_destinations_known']} of {len(team['alumni'])} observed alumni.")
    if career:
        details.append(f"{len(career)} documented PI career event(s).")
    broad = confirmed >= 3 and bool(team["members"])
    dimension(
        "lab_activity_and_trajectory", "PI history, authorship, team and alumni.",
        " ".join(details) or "Current group activity could not be established.",
        "medium" if broad else ("low" if activity_refs else "unknown"),
        "assessed" if broad else ("partial" if activity_refs else "unavailable"), activity_refs,
        [] if broad else ["Insufficient current team or publication data to establish a trend."],
    )

    methods = extract_methods_and_models(site_evidence, curated)
    internal = methods["core_techniques"] + methods["model_systems"]
    if internal:
        method_text = "Verified in-house methods or models: " + ", ".join(internal) + "."
    elif methods["items"]:
        method_text = "Method or model mentions found. In-house capability is unverified."
    else:
        method_text = "No supported method or model information."
    dimension(
        "methods_and_approaches", "Methods, models and where the work was performed.", method_text,
        "medium" if internal else ("low" if methods["items"] else "unknown"),
        "assessed" if internal else ("partial" if methods["items"] else "unavailable"),
        methods["evidence_refs"], [] if internal else ["Ask which capabilities are available to new group members."],
    )

    funds = build_funding_summary(site_evidence, curated, funding_records, current_year, as_of)
    active = funds["active_count"]
    if active:
        funding_text = f"{active} active award(s) associated with the group."
    elif funds["coverage"] == "not_searched":
        funding_text = "External award coverage unknown."
    elif funds["coverage"] == "no_results":
        funding_text = "No award returned in the supplied search."
    else:
        funding_text = "No active award verified in the provided records."
    if funds["non_grant_count"]:
        funding_text += f" {funds['non_grant_count']} institutional or other support record(s)."
    if funds["unknown_grants"]:
        funding_text += f" {len(funds['unknown_grants'])} award record(s) need review."
    sources = [{"source_url": url, "record_ids": row["record_ids"]}
               for row in funds["timeline"] for url in row["source_urls"]]
    dimension(
        "funding_indicators", "Documented award periods, roles and other support.", funding_text,
        "medium" if active else ("low" if funds["has_any_funding"] else "unknown"),
        "assessed" if active else ("partial" if funds["has_any_funding"] else "unavailable"),
        funds["evidence_refs"], ["Project support alone cannot establish a hiring budget."],
        funding_sources=sources,
    )

    assessed = [d for d in dimensions if d["status"] == "assessed"]
    non_publication = sum(d["dimension"] != "publication_profile" for d in assessed)
    if non_publication >= 4:
        overall_assessment = "strong_profile"
    elif non_publication >= 3:
        overall_assessment = "usable_profile"
    elif sum(d["status"] != "unavailable" for d in dimensions) >= 4:
        overall_assessment = "limited_profile"
    else:
        overall_assessment = "unknown"
    return {
        "lab_id": lab_id,
        "dimensions": dimensions,
        "overall_assessment": overall_assessment,
        "overall_confidence": "medium" if non_publication >= 3 else "low",
    }


_ERRATUM_KEYWORDS = re.compile(
    r"erratum|errata|correction|corrected|corrigendum|retraction|retracted|withdrawn|"
    r"additional file|supplementary material|supplemental file|protocol\b",
    re.IGNORECASE,
)

_REVIEW_KEYWORDS = re.compile(
    r"\breview\b|\breviews\b|systematic review|meta[\-\s]?analysis|"
    r"\bperspective\b|\bcommentary\b|\beditorial\b|\bopinion\b|"
    r"nature reviews|trends in\b",
    re.IGNORECASE,
)

_METHOD_SIGNALS = re.compile(
    r"\bmodel\b|\bcohort\b|\bassay\b|\bsequenc\w*\b|\bimaging\b|\bintervention\b|"
    r"\btreatment\b|\bexperiment\b|\bsurvey\b|\banalysis\b|\btechnique\b|\bapproach\b|"
    r"\bmethod\b|\bprotocol\b|\bsample\b|\bparticipant\b|\bsubject\b|\bmouse\b|\bmice\b|"
    r"\bpatient\b|\bstudy design\b|\bclinical trial\b|\brandomized\b",
    re.IGNORECASE,
)

_QUESTION_SIGNALS = re.compile(
    r"\bwhether\b|\bhow\b|\bwhy\b|\bwhat\b|\bwhich\b|\bquestion\b|\brole of\b|\bimpact of\b|\beffect of\b|"
    r"\baim\b|\bobjective\b|\bhypothesis\b|\bgoal\b|\binvestigate\b|\bexplore\b|"
    r"\bwe sought\b|\bwe examined\b|\bwe assessed\b|\bwe evaluated\b",
    re.IGNORECASE,
)

_FINDING_SIGNALS = re.compile(
    r"\bwe show\b|\bwe demonstrate\b|\bwe identify\b|\bwe found\b|\bwe report\b|"
    r"\bwe reveal\b|\bwe discover\b|\bfindings\b|\bresults\b|\bour results\b|"
    r"\bwe observed\b|\bwe determined\b|\bwe established\b|\bour data\b",
    re.IGNORECASE,
)


def _is_erratum_or_correction(title: str, abstract: str = "") -> bool:
    combined = f"{title} {abstract}"
    return bool(_ERRATUM_KEYWORDS.search(combined))


def _is_review_or_non_original(title: str, abstract: str = "") -> bool:
    combined = f"{title} {abstract}"
    return bool(_REVIEW_KEYWORDS.search(combined))


def _has_valid_abstract(candidate: dict) -> bool:
    abstract = candidate.get("abstract", "")
    return bool(
        abstract
        and len(abstract) >= 50
        and abstract.strip().rstrip(".").lower() != candidate.get("title", "").strip().rstrip(".").lower()
        and not _looks_fragmentary_text(abstract)
    )


def _looks_fragmentary_text(text: str) -> bool:
    stripped = re.sub(r"\s+", " ", (text or "")).strip()
    if not stripped:
        return True
    first_alpha = next((ch for ch in stripped if ch.isalpha()), "")
    if first_alpha and first_alpha.islower():
        return True
    return bool(re.match(r"^(and|or|but|which|that)\b", stripped))


def _split_sentences(text: str) -> list[str]:
    """Split prose without breaking common biomedical decimal notation."""
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return []

    abbreviations = {"dr", "mr", "mrs", "ms", "prof", "fig", "al", "vs", "e.g", "i.e"}
    sentences: list[str] = []
    start = 0
    for i, ch in enumerate(clean):
        if ch not in ".!?":
            continue
        prev_ch = clean[i - 1] if i > 0 else ""
        next_ch = clean[i + 1] if i + 1 < len(clean) else ""
        if ch == "." and prev_ch.isdigit() and next_ch.isdigit():
            continue
        token = clean[start:i].strip().split(" ")[-1].rstrip(".").lower() if clean[start:i].strip() else ""
        if ch == "." and token in abbreviations:
            continue
        if next_ch and not next_ch.isspace():
            continue
        sentence = clean[start:i].strip()
        if sentence:
            sentences.append(sentence)
        start = i + 1

    tail = clean[start:].strip()
    if tail:
        sentences.append(tail.rstrip(".!?"))
    return sentences


def _build_publication_overview(candidate: dict, theme_name: str) -> dict:
    abstract = candidate.get("abstract", "")
    is_valid = _has_valid_abstract(candidate)
    overview = {
        "one_line": "",
        "research_question": "",
        "key_finding": "",
        "methods": "",
        "significance": "",
    }
    if is_valid:
        sentences = _split_sentences(abstract)
        overview["one_line"] = (sentences[0] + "." if sentences else abstract)[:250].strip()
        overview["key_finding"] = _extract_finding(abstract, sentences)
        overview["research_question"] = _extract_question(abstract, sentences)
        overview["methods"] = _extract_methods(abstract, sentences)
    else:
        overview["one_line"] = candidate.get("title", "Untitled")
    if theme_name:
        overview["significance"] = f"Relates to lab theme: {theme_name}"
    elif is_valid:
        rationale = candidate.get("match_rationale", "")
        if rationale:
            overview["significance"] = rationale[:250].strip()
        elif overview.get("key_finding"):
            overview["significance"] = ("Evidence supports this paper as a research-relevant recent contribution: " + overview["key_finding"])[:250].strip()
    return overview


def _extract_finding(abstract: str, sentences: list[str]) -> str:
    for s in sentences:
        if _FINDING_SIGNALS.search(s):
            return (s + ".")[:250].strip()
    return ""


def _extract_question(abstract: str, sentences: list[str]) -> str:
    for s in sentences:
        if _QUESTION_SIGNALS.search(s):
            return (s + ".")[:250].strip()
    if len(sentences) > 2:
        for s in sentences[:3]:
            if any(w in s.lower() for w in ("unclear", "unknown", "gap", "limited", "little")):
                return (s + ".")[:250].strip()
    return ""


def _extract_methods(abstract: str, sentences: list[str]) -> str:
    method_sentences = []
    for s in sentences:
        if _METHOD_SIGNALS.search(s):
            method_sentences.append(s)
    if method_sentences:
        return (method_sentences[0] + ".")[:250].strip()
    return ""


def _score_candidate(
    c: dict,
    theme_name: str,
    themes_covered: set[str],
    current_year: int,
    recent_years: int,
) -> float:
    title = c.get("title", "")
    abstract = c.get("abstract", "")
    year = c.get("year") or 0
    match_tier = c.get("match_tier", "")
    pub_type = c.get("publication_type", "")
    is_valid_abstract = _has_valid_abstract(c)
    is_review = _is_review_or_non_original(title, abstract)
    is_erratum = _is_erratum_or_correction(title, abstract)

    if is_erratum:
        return -1.0

    score = 0.0

    if match_tier == "confirmed":
        score += 3.0
    elif match_tier == "likely":
        score += 1.0

    if c.get("lab_contribution") in {"led", "co_led"}:
        score += 1.0

    if pub_type == "peer_reviewed":
        score += 2.0
    elif pub_type == "preprint":
        score += 0.5

    if is_review:
        score -= 5.0

    if year >= current_year - recent_years:
        score += 1.0
    else:
        score -= 10.0

    if is_valid_abstract:
        score += 3.0

    if theme_name and theme_name not in themes_covered:
        score += 1.5

    if is_review and score < 0:
        score = max(score, -8.0)

    return score


def build_important_publications(
    curated: dict,
    themes: dict,
    max_items: int = 6,
    recent_years: int = 5,
    current_year: int | None = None,
) -> list[dict]:
    if current_year is None:
        current_year = datetime.now().year
    curated_items = curated.get("candidates", curated.get("publications", []))
    theme_by_pub: dict[int, str] = {}
    for t in themes.get("themes", themes.get("research_themes", [])):
        for pid in t.get("supporting_publications", []):
            if isinstance(pid, int) and pid not in theme_by_pub:
                theme_by_pub[pid] = t.get("theme", t.get("name", ""))

    eligible: list[tuple[int, dict]] = []
    for idx, c in enumerate(curated_items):
        cid = c.get("candidate_id", idx + 1)
        if not _current_paper(c):
            continue
        title = c.get("title", "")
        abstract = c.get("abstract", "")
        if _is_erratum_or_correction(title, abstract):
            continue
        if not isinstance(c.get("year"), int) or not current_year - recent_years <= c["year"] <= current_year:
            continue
        eligible.append((cid, c))

    results: list[dict] = []
    themes_covered: set[str] = set()
    remaining = list(eligible)
    while remaining and len(results) < max_items:
        best_idx = -1
        best_score = -1.0
        best_key: tuple[float, int, int] = (-1.0, -1, 0)
        for i, (cid, c) in enumerate(remaining):
            theme_name = theme_by_pub.get(cid, "")
            score = _score_candidate(c, theme_name, themes_covered, current_year, recent_years)
            if score < 0:
                continue
            year_val = c.get("year") if isinstance(c.get("year"), int) else 0
            key = (score, year_val, -cid)
            if best_idx == -1 or key > best_key:
                best_idx = i
                best_score = score
                best_key = key
        if best_idx == -1 or best_score < 0:
            break
        cid, c = remaining.pop(best_idx)
        theme_name = theme_by_pub.get(cid, "")
        overview = _build_publication_overview(c, theme_name)
        evidence_level = "abstract" if _has_valid_abstract(c) else "metadata_only"
        item = {
            "candidate_id": cid,
            "title": c.get("title", "Untitled"),
            "year": c.get("year"),
            "venue": c.get("venue", ""),
            "publication_type": c.get("publication_type", "unknown"),
            "match_tier": c.get("match_tier", "unknown"),
            "theme": theme_name,
            "evidence_level": evidence_level,
            "summary_source": {
                "type": evidence_level,
                "source_url": c.get("source_url", ""),
                "retrieval_status": "available" if evidence_level == "abstract" else "unavailable",
            },
            "publication_overview": overview,
            "evidence_refs": [f"pub:{cid}"],
        }
        for field in ("research_stage", "lab_contribution", "author_position", "corresponding_author",
                      "co_corresponding_author", "preprint_date", "preprint_doi", "pi_is_senior_author",
                      "work_id", "doi", "authors"):
            if field in c:
                item[field] = c[field]
        missing = [k for k in ("research_question", "key_finding", "methods", "significance") if not overview.get(k)]
        if missing:
            item["evidence_gaps"] = missing
            item["repair_hint"] = "Check the abstract or open text before reporting missing details."
        results.append(item)
        if theme_name:
            themes_covered.add(theme_name)

    return results


def enrich_important_publications_with_full_text(
    important_publications: list[dict],
    full_text_records: list[dict] | None = None,
) -> list[dict]:
    """Attach open full-text summaries to selected important publications only.

    Pass already retrieved open-access records for the selected candidate IDs.
    """
    records_by_id = {
        r.get("candidate_id"): r
        for r in (full_text_records or [])
        if r.get("candidate_id") is not None and r.get("retrieval_status") == "available" and r.get("text")
    }
    enriched: list[dict] = []
    for pub in important_publications:
        item = dict(pub)
        cid = item.get("candidate_id")
        record = records_by_id.get(cid)
        if record:
            text = record.get("text", "")
            item["evidence_level"] = "full_text"
            item["summary_source"] = {
                "type": record.get("source_type", "full_text"),
                "source_url": record.get("source_url", ""),
                "retrieval_status": record.get("retrieval_status", "available"),
            }
            if text and not _looks_fragmentary_text(text):
                source_candidate = dict(item)
                source_candidate["abstract"] = text
                item["publication_overview"] = _build_publication_overview(source_candidate, item.get("theme", ""))
        else:
            level = item.get("evidence_level") or "metadata_only"
            item["evidence_level"] = level
            item.setdefault("summary_source", {
                "type": level,
                "source_url": "",
                "retrieval_status": "available" if level == "abstract" else "unavailable",
            })
        enriched.append(item)
    return enriched


def build_lab_profile(
    lab_id: str,
    lab_name: str,
    pi_name: str,
    institution: str,
    lab_url: str,
    themes: dict,
    curated: dict,
    position_signals: dict,
    fit_assessment: dict,
    site_evidence: list[dict],
    pub_evidence: list[dict],
    funding_records: list[dict] | None = None,
    current_year: int | None = None,
    as_of: str | None = None,
) -> dict:
    if current_year is None:
        current_year = datetime.now().year
    confirmed = [c for c in curated_list(curated) if _current_paper(c) and c.get("match_tier") == "confirmed"]
    likely = [c for c in curated_list(curated) if _current_paper(c) and c.get("match_tier") == "likely"]

    research_themes = []
    current_ids = {p["candidate_id"] for p in confirmed + likely}
    site_ids = {row["evidence_id"] for row in site_evidence}
    if "themes" in themes and "research_themes" in themes:
        raise ValueError("Ambiguous theme lists in research_theme_profile.json")
    for t in themes.get("research_themes", themes.get("themes", [])):
        name = t.get("name", t.get("theme"))
        if not isinstance(name, str) or not name.strip() or t.get("theme", name) != name:
            raise ValueError("Missing or conflicting title in research_theme_profile.json")
        refs = []
        for field, prefix, allowed in (("supporting_publications", "pub", current_ids),
                                       ("supporting_site_evidence_ids", "site", site_ids)):
            ids = t.get(field, [])
            if not isinstance(ids, list) or any(type(i) is not int or i not in allowed for i in ids):
                raise ValueError(f"research_theme_profile.json: invalid {field} for {name}")
            refs.extend(f"{prefix}:{i}" for i in ids)
        if not refs:
            raise ValueError(f"research_theme_profile.json: no supporting evidence for {name}")
        research_themes.append({"theme": name, "description": t.get("description", ""),
                                "confidence": t.get("confidence", "medium"), "evidence_refs": refs})

    important_publications = build_important_publications(curated, themes, current_year=current_year)
    pi_details = extract_pi_details(site_evidence)
    research_summary = extract_research_summary(site_evidence)
    team_summary = extract_team_summary(site_evidence)
    methods_and_models = extract_methods_and_models(site_evidence, curated)
    pub_trajectory = extract_publication_trajectory(curated, pi_name, current_year, themes)
    funding_summary = build_funding_summary(site_evidence, curated, funding_records, current_year, as_of)

    weak_count = sum(1 for ev in site_evidence if ev.get("evidence_quality") in ("link_text_only", "none"))
    weak_ratio = round(weak_count / len(site_evidence), 2) if site_evidence else 0.0

    limitations = []
    fi_dim = next((d for d in fit_assessment["dimensions"] if d["dimension"] == "funding_indicators"), None)
    if fi_dim and fi_dim["status"] in ("unavailable", "partial"):
        limitations.append("Active grant details or end dates could not be fully verified from available funding sources.")
    generic_sigs = [s for s in position_signals.get("signals", []) if s["signal_strength"] == "generic_recruitment"]
    if generic_sigs:
        limitations.append("One or more position signals are generic recruitment language, not confirmed openings.")
    if not position_signals.get("signals"):
        limitations.append("No explicit open position posting was found on reviewed lab website pages.")
    ambig = themes.get("ambiguous_excluded_count", 0)
    if ambig > 0:
        limitations.append(f"{ambig} publication(s) ambiguous and excluded from research themes.")
    if team_summary["total_current_observed"] == 0:
        limitations.append("Current lab size and member roles were not directly observed in extracted site evidence.")
    if len(limitations) < 2:
        limitations.append("Automated synthesis relies on public website text, open metadata, and open-access abstracts.")

    if len(limitations) < 2:
        limitations.append("Public funding records cannot establish the budget for a particular hire.")

    profile: dict = {
        "schema_version": 2,
        "lab_id": lab_id,
        "lab_name": lab_name,
        "pi_name": pi_name,
        "institution": institution,
        "lab_url": lab_url,
        "research_themes": research_themes,
        "important_publications": important_publications,
        "confirmed_publication_count": len(confirmed),
        "likely_publication_count": len(likely),
        "position_signal": position_signals.get("overall_position_signal", "none"),
        "postdoc_position_signal": position_signals.get("postdoc_position_signal", "none"),
        "overall_assessment": fit_assessment.get("overall_assessment", "unknown"),
        "evidence_summary": {
            "site_evidence_count": len(site_evidence),
            "publication_evidence_count": len(pub_evidence),
            "weak_evidence_ratio": weak_ratio,
        },
        "pi_career": extract_pi_career(site_evidence),
        "team_summary": team_summary,
        "publication_trajectory": pub_trajectory,
        "methods_and_models": methods_and_models,
        "funding_summary": funding_summary,
        "limitations": limitations,
    }
    if len(confirmed) + len(likely) >= 3 and len(important_publications) < 3:
        profile["selection_gap"] = "Fewer than three eligible recent works after date and article-type filters."
        profile["limitations"].append(profile["selection_gap"])
    if research_summary:
        profile["research_summary"] = research_summary
    if pi_details["pi_title"]:
        profile["pi_title"] = pi_details["pi_title"]
    if pi_details["pi_email"]:
        profile["pi_email"] = pi_details["pi_email"]
    return profile


def evidence_urls(site_evidence: list[dict], curated: dict) -> dict:
    sources = {f'site:{row["evidence_id"]}': row.get("source_url") for row in site_evidence}
    sources.update({f'pub:{row.get("candidate_id")}': row.get("source_url") for row in curated_list(curated)})
    return sources


def _markdown_link(label, url):
    url = _FORMAT["web_url"](url)
    return f"[{label}](<{url}>)" if url else label


def markdown_themes(themes: list[dict], sources: dict) -> str:
    """This block is generated from reviewed themes. Other report text may be annotated."""
    lines = []
    for theme in themes:
        refs = ", ".join(_markdown_link(ref, sources.get(ref)) for ref in theme["evidence_refs"])
        lines.append(f"**{theme['theme']}** ({theme['confidence']} confidence)")
        if theme.get("description"):
            lines.append(theme["description"])
        lines.append(f"Evidence: {refs}\n")
    return "\n".join(lines)


def build_report(
    lab_name: str,
    pi_name: str,
    institution: str,
    curated: dict,
    themes: dict,
    position_signals: dict,
    fit_assessment: dict,
    lab_profile: dict,
    site_evidence: list[dict] | None = None,
) -> str:
    sections = _FORMAT["sections"](lab_profile, position_signals.get("signals", []))
    sources = evidence_urls(site_evidence or [], curated)
    link = _markdown_link

    def append_section(key):
        title, rows, empty = sections[key]
        lines.append(f"\n## {title}\n")
        if not rows:
            lines.append(empty + "\n")
        for heading, body, refs, urls in rows:
            links = [link(ref, sources.get(ref)) for ref in refs]
            links += [link("Source", url) for url in urls if url not in [sources.get(r) for r in refs]]
            detail = f" — {body}" if body else ""
            lines.append((f"- **{heading}**{detail} " + " ".join(links)).rstrip())
        lines.append("")

    lines = []
    lines.append(f"# Lab Profile: {lab_name}\n")
    pi_line = f"## PI: {pi_name}"
    if lab_profile.get("pi_title"):
        pi_line += f" ({lab_profile['pi_title']})"
    lines.append(pi_line + "\n")
    lines.append(f"## Institution: {institution}\n")
    if lab_profile.get("pi_email"):
        lines.append(f"Contact: {lab_profile['pi_email']}\n")
    if lab_profile.get("research_summary"):
        lines.append(f"{lab_profile['research_summary']}\n")

    lines.append(f"Evidence as of {lab_profile.get('as_of', 'unknown')}\n")
    append_section("coverage")
    append_section("career")
    append_section("trajectory")
    lines.append("## Research Themes\n")
    if lab_profile.get("research_themes"):
        lines.append(markdown_themes(lab_profile["research_themes"], sources))

    lines.append("## Important Recent Publications (Last 3-5 Years)\n")
    important = lab_profile.get("important_publications", [])
    if important:
        for pub in important:
            pub_type = pub.get("publication_type", "unknown")
            lines.append(f"- **{pub['title']}** ({pub.get('year', '?')}) [{pub_type}, {pub.get('match_tier', '?')}]")
            source = pub.get("summary_source") or {}
            lines.append("  - " + link(pub.get("evidence_level", "Source"), source.get("source_url")))
            lines.append(f"  - Stage {pub.get('research_stage', 'unknown')} · Group contribution {pub.get('lab_contribution', 'unknown')}")
            if pub.get("repair_hint"):
                lines.append(f"  - Follow-up — {pub['repair_hint']}")
            if pub.get("venue"):
                lines.append(f"  - Venue: {pub['venue']}")
            ov = pub.get("publication_overview", {})
            if ov.get("one_line"):
                lines.append(f"  - Overview: {ov['one_line']}")
            no_abstract = not any([ov.get("research_question"), ov.get("key_finding"), ov.get("methods")])
            rq = ov.get("research_question", "").strip() or "Not stated in available evidence."
            lines.append(f"  - Research question: {rq}")
            kf = ov.get("key_finding", "").strip() or "Not stated in available evidence."
            lines.append(f"  - Key finding: {kf}")
            mt = ov.get("methods", "").strip() or "Not stated in available evidence."
            lines.append(f"  - Methods: {mt}")
            sg = ov.get("significance", "").strip() or "Not stated in available evidence."
            lines.append(f"  - Significance: {sg}")
            if no_abstract:
                lines.append("  - [Overview limited — no abstract available]")
            if pub.get("theme"):
                lines.append(f"  - Research theme: {pub['theme']}")
            lines.append("")
    else:
        lines.append("No recent publications available.\n")

    lines.append("## Recent Publications\n")
    confirmed = [c for c in curated_list(curated) if _current_paper(c) and c.get("match_tier") == "confirmed"]
    likely = [c for c in curated_list(curated) if _current_paper(c) and c.get("match_tier") == "likely"]
    ambiguous = [c for c in curated_list(curated) if c.get("match_tier") == "ambiguous"]

    peer_reviewed = [c for c in confirmed + likely if c.get("publication_type") == "peer_reviewed"]
    preprints = [c for c in confirmed + likely if c.get("publication_type") == "preprint"]

    if peer_reviewed:
        lines.append("### Peer-reviewed\n")
        for i, c in enumerate(peer_reviewed, 1):
            venue = c.get("venue") or c.get("source_db", "")
            lines.append(f"{i}. {link(c.get('title', 'Untitled'), c.get('source_url'))} ({c.get('year', '?')}, {venue}) [{c.get('match_tier', '?')}]\n")

    if preprints:
        lines.append("### Preprints\n")
        for i, c in enumerate(preprints, 1):
            lines.append(f"{i}. {link(c.get('title', 'Untitled'), c.get('source_url'))} ({c.get('year', '?')}, preprint) [{c.get('match_tier', '?')}]\n")

    if ambiguous:
        lines.append("### Excluded\n")
        for c in ambiguous:
            lines.append(f"- {c.get('title', 'Untitled')} ({c.get('year', '?')}) — ambiguous match, excluded from research summaries\n")

    for key in ("positions", "team", "methods", "funding"):
        append_section(key)

    lines.append("\n## Lab Summary Assessment\n")
    lines.append("| Dimension | Assessment | Confidence | Evidence |")
    lines.append("|---|---|---|---|")
    for dim in fit_assessment.get("dimensions", []):
        refs = ", ".join(dim.get("evidence_refs", [])) or "—"
        lines.append(f"| {dim['dimension']} | {dim.get('assessment', '').replace('|', '&#124;')} | {dim['confidence']} | [{refs}] |")

    lines.append(f"\n**Evidence coverage — {lab_profile.get('overall_assessment', 'unknown')}** ({lab_profile.get('evidence_summary', {}).get('weak_evidence_ratio', 0)} weak evidence ratio)\n")

    append_section("questions")
    lines.append("\n## Limitations\n")
    for lim in lab_profile.get("limitations", []):
        lines.append(f"- {lim}\n")

    return "\n".join(lines)


def build_audit(
    lab_id: str,
    site_evidence: list[dict],
    pub_evidence: list[dict],
    curated: dict,
    themes: dict,
    position_signals: dict,
    fit_assessment: dict,
    lab_profile: dict,
) -> dict:
    confirmed = [c for c in curated_list(curated) if _current_paper(c) and c.get("match_tier") == "confirmed"]
    likely = [c for c in curated_list(curated) if _current_paper(c) and c.get("match_tier") == "likely"]
    ambiguous = [c for c in curated_list(curated) if c.get("match_tier") == "ambiguous"]

    confirmed_sigs = [s for s in position_signals.get("signals", []) if s["signal_strength"] == "confirmed_opening"]
    generic_sigs = [s for s in position_signals.get("signals", []) if s["signal_strength"] == "generic_recruitment"]

    dims_assessed = sum(1 for d in fit_assessment.get("dimensions", []) if d["status"] == "assessed")
    dims_partial = sum(1 for d in fit_assessment.get("dimensions", []) if d["status"] == "partial")
    dims_unavail = sum(1 for d in fit_assessment.get("dimensions", []) if d["status"] == "unavailable")

    all_refs = []
    for sig in position_signals.get("signals", []):
        all_refs.extend(sig.get("evidence_refs", []))
    for dim in fit_assessment.get("dimensions", []):
        all_refs.extend(dim.get("evidence_refs", []))
    for theme in lab_profile.get("research_themes", []):
        all_refs.extend(theme.get("evidence_refs", []))

    weak_count = sum(1 for ev in site_evidence if ev.get("evidence_quality") in ("link_text_only", "none"))
    weak_ratio = round(weak_count / len(site_evidence), 2) if site_evidence else 0.0

    blocking = []
    warnings = []
    repair_hints = []

    if not site_evidence:
        blocking.append("No site evidence found.")
    if not confirmed and not likely:
        warnings.append("Current group publications could not be established. Check source coverage.")
    if not position_signals.get("signals"):
        warnings.append("No position signals found.")

    for ws in generic_sigs:
        warnings.append(f"Signal {ws['signal_id']}: generic recruitment — must not be reported as a confirmed open position.")

    if ambiguous:
        warnings.append(f"{len(ambiguous)} publication(s) ambiguous and excluded from research themes.")

    fi_dim = next((d for d in fit_assessment.get("dimensions", []) if d["dimension"] == "funding_indicators"), None)
    if fi_dim and fi_dim["status"] == "unavailable":
        warnings.append("Funding indicators dimension is unavailable.")
        repair_hints.append("Check lab site for grant or funding pages if funding indicators are important.")

    if dims_unavail > 2:
        warnings.append(f"{dims_unavail} dimensions unavailable — limited assessment quality.")

    important = lab_profile.get("important_publications", [])
    year = int(str(lab_profile.get("as_of") or date.today().year)[:4])
    levels = {"full_text": 0, "abstract": 0, "metadata_only": 0}
    reviews = missing_overview_fields = 0
    outdated, corrections = [], []
    for pub in important:
        title = pub.get("title") or ""
        if _is_erratum_or_correction(title):
            corrections.append(title[:80])
        if _is_review_or_non_original(title):
            reviews += 1
        if isinstance(pub.get("year"), int) and not year - 5 <= pub["year"] <= year:
            outdated.append(f"{title[:60]} ({pub['year']})")
        level = pub.get("evidence_level")
        if level in levels:
            levels[level] += 1
        overview = pub.get("publication_overview", {})
        missing_overview_fields += sum(
            not str(overview.get(field) or "").strip()
            for field in ("research_question", "key_finding", "methods", "significance")
        )
    if len(important) > 6:
        warnings.append(f"important_publications has {len(important)} entries. Expected at most 6.")
        repair_hints.append("Select up to six representative publications.")
    if corrections:
        warnings.append(f"Excluded article types in important_publications: {corrections}")
        repair_hints.append("Remove corrections, retractions, supplements and protocols.")
    if reviews > len(important) / 2:
        warnings.append(f"important_publications is review-heavy ({reviews}/{len(important)}).")
        repair_hints.append("Prioritize original research over reviews in important_publications.")
    if outdated:
        warnings.append(f"Important publications outside the recent window: {outdated}")
        repair_hints.append("Check the publication years against the observation date.")
    if missing_overview_fields:
        warnings.append(f"Important publications have {missing_overview_fields} missing overview fields.")
    if levels["metadata_only"]:
        warnings.append(f"{levels['metadata_only']}/{len(important)} important publications are metadata-only.")
    if missing_overview_fields or levels["metadata_only"]:
        repair_hints.append("Verify missing details against open text or complete abstracts. Keep unsupported fields empty.")

    status = "fail" if blocking else ("partial" if warnings or dims_unavail > 0 else "pass")

    return {
        "lab_id": lab_id,
        "status": status,
        "metrics": {
            "site_evidence_count": len(site_evidence),
            "publication_evidence_count": len(pub_evidence),
            "confirmed_publication_count": len(confirmed),
            "likely_publication_count": len(likely),
            "ambiguous_publications_excluded": len(ambiguous),
            "position_signals_count": len(position_signals.get("signals", [])),
            "confirmed_position_signals": len(confirmed_sigs),
            "generic_position_signals": len(generic_sigs),
            "dimensions_assessed": dims_assessed,
            "dimensions_partial": dims_partial,
            "dimensions_unavailable": dims_unavail,
            "evidence_refs_total": len(all_refs),
            "weak_evidence_ratio": weak_ratio,
            "important_publication_full_text_count": levels["full_text"],
            "important_publication_abstract_count": levels["abstract"],
            "important_publication_metadata_only_count": levels["metadata_only"],
            "important_publication_missing_overview_field_count": missing_overview_fields,
        },
        "blocking": blocking,
        "warnings": warnings,
        "repair_hints": repair_hints,
    }


def derive_profile(
    inp: dict, site_evidence: list[dict], curated: dict, pub_evidence: list[dict],
    themes: dict, *, as_of: str, discipline: dict | None, funding_records: list[dict] | None,
    publication_audit: dict, plan: dict,
) -> tuple[dict, dict, dict]:
    """Generate source-derived values for both synthesis and independent replay."""
    lab_id, lab_name = inp["lab_id"], inp["lab_name"]
    pi_name, institution, lab_url = inp["pi_name"], inp["institution"], inp["lab_url"]
    current_year = date.fromisoformat(as_of).year
    position_signals = build_position_signals(site_evidence, lab_id, as_of=as_of)
    fit_assessment = build_lab_summary_assessment(
        lab_id, themes, site_evidence, curated, position_signals,
        pi_name=pi_name, funding_records=funding_records, current_year=current_year, as_of=as_of,
    )
    lab_profile = build_lab_profile(
        lab_id, lab_name, pi_name, institution, lab_url,
        themes, curated, position_signals, fit_assessment,
        site_evidence, pub_evidence,
        funding_records=funding_records, current_year=current_year, as_of=as_of,
    )
    coverage = publication_audit.get("source_status", {}).get("coverage", "unverified")
    lab_profile.update({
        "as_of": as_of,
        "pi_id": inp.get("pi_id") or inp.get("orcid"),
        "publication_window": plan.get("year_range"),
        "discipline_context": discipline or {
            "lab_id": lab_id, "guides": [], "warnings": ["No discipline context supplied."]},
        "publication_coverage": coverage,
        "publication_sources": publication_audit.get("source_status", {}).get("sources", []),
    })
    if not (lab_profile["confirmed_publication_count"] or lab_profile["likely_publication_count"]):
        lab_profile["limitations"].append(
            "No current-group papers found in the checked sources." if coverage == "complete" else
            "Search coverage is incomplete. Current-group output is unknown."
        )
    questions = []
    if lab_profile["position_signal"] != "confirmed_opening":
        questions.append("Which positions are currently open, and what would fund them?")
    if not lab_profile["funding_summary"]["active_grants"] or lab_profile["funding_summary"]["unknown_grants"]:
        questions.append("Which awards or extensions currently support the proposed project?")
    if any(i["ownership"] != "in_house" for i in lab_profile["methods_and_models"]["items"]):
        questions.append("Which techniques are taught in the group and which require a collaborator or facility?")
    if not lab_profile["publication_trajectory"]["total_confirmed_likely"]:
        questions.append("Which projects have started in the independent group?")
    if not lab_profile["team_summary"].get("alumni_destinations_known"):
        questions.append("What career paths have former trainees pursued?")
    lab_profile["follow_up_questions"] = questions
    return position_signals, fit_assessment, lab_profile


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Path to lab_summary_input.json")
    parser.add_argument("--out", required=True, help="Output directory")
    parser.add_argument("--fixtures", help="Directory with fixture files (optional)")
    args = parser.parse_args()

    inp = read_json(Path(args.input))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    required = ("lab_id", "lab_name", "pi_name", "institution", "lab_url")
    for field in required:
        if not isinstance(inp.get(field), str) or not inp[field].strip():
            parser.error(f"Missing lab identity field: {field}")
    lab_id, lab_name, pi_name, institution, lab_url = (inp[k] for k in required)

    # Only an explicit fixture directory may resolve .sample. filenames.
    fixtures = Path(args.fixtures) if args.fixtures else None
    def load(name: str, *, optional: bool = False):
        stem, _, ext = name.rpartition(".")
        path = find_fixture(fixtures, name, f"{stem}.sample.{ext}") if fixtures else out / name
        if not path or not path.is_file():
            if optional:
                return None
            parser.error(f"Missing upstream artifact: {name}")
        data = read_jsonl(path) if ext == "jsonl" else read_json(path)
        rows = data if ext == "jsonl" else [data]
        for row in rows:
            if not isinstance(row, dict) or row.get("lab_id", lab_id) != lab_id:
                parser.error(f"{name}: invalid record or mismatched lab_id")
        return data

    site_evidence = load("lab_site_evidence.jsonl")
    curated = load("publications.curated.json")
    pub_evidence = load("publication_evidence.jsonl")
    themes = load("research_theme_profile.json")
    discipline = load("discipline_context.json", optional=True)
    if discipline and (not isinstance(discipline.get("guides"), list)
                       or not discipline["guides"] or discipline["guides"][0].get("id") != "general"):
        parser.error("Refresh discipline_context.json using select_disciplines.py")
    funding_records = load("funding_records.jsonl", optional=True)
    publication_audit = load("publication_audit.json", optional=True) or {}
    plan = load("publication_search_plan.json", optional=True) or {}
    if not site_evidence or not any(k in curated for k in ("publications", "candidates")):
        parser.error("Provide website evidence and an explicit curated publication list")
    if not any(k in themes for k in ("themes", "research_themes")):
        parser.error("Provide a theme list, which can be empty when evidence is limited")
    if publication_audit.get("status") == "fail":
        parser.error("Resolve failed publication audit before synthesis")
    try:
        position_signals, fit_assessment, lab_profile = derive_profile(
            inp, site_evidence, curated, pub_evidence, themes,
            as_of=inp.get("as_of") or date.today().isoformat(), discipline=discipline,
            funding_records=funding_records, publication_audit=publication_audit, plan=plan,
        )
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(f"Invalid profile evidence: {exc}")
    report = build_report(lab_name, pi_name, institution, curated, themes,
                          position_signals, fit_assessment, lab_profile, site_evidence)
    audit = build_audit(lab_id, site_evidence, pub_evidence, curated, themes,
                        position_signals, fit_assessment, lab_profile)

    write_json(out / "position_signals.json", position_signals)
    write_json(out / "lab_summary_assessment.json", fit_assessment)
    write_json(out / "lab_profile.json", lab_profile)
    write_text(out / "report.md", report)
    write_json(out / "lab_summary_audit.json", audit)

    sig_count = len(position_signals.get("signals", []))
    dims = len(fit_assessment.get("dimensions", []))
    themes_count = len(lab_profile.get("research_themes", []))
    print(f"Wrote {sig_count} signals, {dims} dimensions, {themes_count} themes, audit status={audit['status']}")
    return 1 if audit["status"] == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
