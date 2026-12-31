from __future__ import annotations

"""Copyable template runner for lab-profile-synthesis.

Reads lab_summary_input.json and upstream artifacts (site evidence, curated
publications, publication evidence, research theme profile) from fixtures or
real upstream outputs, then writes:
  - position_signals.json
  - lab_summary_assessment.json
  - lab_profile.json
  - report.md
  - lab_summary_audit.json

No network calls. Copy into <run>/tools/ and adapt for real runs.
"""

import argparse
from datetime import date, datetime
import json
import re
from pathlib import Path

EVIDENCE_REF_RE = re.compile(r"^(site|pub):(\d+)$")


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

_MODEL_SYSTEM_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Mouse", re.compile(r"\b(mouse|mice|murine|mus musculus)\b", re.I)),
    ("Rat", re.compile(r"\b(rat|rats|rattus)\b", re.I)),
    ("Zebrafish", re.compile(r"\b(zebrafish|danio rerio)\b", re.I)),
    ("Non-human primate", re.compile(r"\b(macaque|marmoset|primate|nhp)\b", re.I)),
    ("Drosophila", re.compile(r"\b(drosophila|fruit fly)\b", re.I)),
    ("C. elegans", re.compile(r"\b(c\.?\s*elegans|caenorhabditis)\b", re.I)),
    ("Human / Clinical cohort", re.compile(r"\b(human|patient|patients|participant|participants|cohort|postmortem)\b", re.I)),
    ("Human iPSC / Organoids", re.compile(r"\b(ipsc|induced pluripotent|organoid|organoids)\b", re.I)),
    ("Cell culture / In vitro", re.compile(r"\b(primary culture|cell line|in vitro|slice|ex vivo)\b", re.I)),
]

_TECHNIQUE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Two-photon / Calcium imaging", re.compile(r"\b(two[\-\s]?photon|2p\b|calcium imaging|gcamp|miniscope)\b", re.I)),
    ("Electrophysiology / Patch-clamp", re.compile(r"\b(electrophysiolog\w*|patch[\-\s]?clamp|whole[\-\s]?cell|lfp|field potential)\b", re.I)),
    ("In vivo recording / Neuropixels", re.compile(r"\b(neuropixels|tetrode|multi[\-\s]?electrode|silicon probe|spike sorting)\b", re.I)),
    ("Optogenetics / Chemogenetics", re.compile(r"\b(optogenetic\w*|chemogenetic\w*|dreadd|channelrhodopsin)\b", re.I)),
    ("Single-cell / Spatial transcriptomics", re.compile(r"\b(single[\-\s]?cell|scrna|snrna|spatial transcriptom\w*|rna[\-\s]?seq|transcriptomic\w*)\b", re.I)),
    ("CRISPR / Gene editing", re.compile(r"\b(crispr|cas9|knockout|knock[\-\s]?in|gene editing)\b", re.I)),
    ("Live / Confocal microscopy", re.compile(r"\b(live imaging|confocal|light[\-\s]?sheet|super[\-\s]?resolution|microscopy)\b", re.I)),
    ("Viral tracing / Connectomics", re.compile(r"\b(viral tracing|rabies|aav|connectom\w*|electron microscopy)\b", re.I)),
    ("fMRI / EEG / MEG", re.compile(r"\b(fmri|functional mri|eeg|meg\b|neuroimaging|tractography)\b", re.I)),
    ("Behavioral assays", re.compile(r"\b(behavior\w*|behaviour\w*|maze|operant|conditioning|task)\b", re.I)),
    ("Computational modeling / ML", re.compile(r"\b(computational model\w*|machine learning|deep learning|neural network|bayesian|decoding)\b", re.I)),
    ("Proteomics / Mass spec", re.compile(r"\b(proteomic\w*|mass spectrometry|lc[\-\s]?ms)\b", re.I)),
    ("Flow cytometry / FACS", re.compile(r"\b(flow cytometry|facs)\b", re.I)),
    ("Histology / IHC", re.compile(r"\b(immunohistochem\w*|immunofluorescen\w*|histolog\w*|in situ hybridization|fish\b)\b", re.I)),
]

_SITE_FUNDING_RE = re.compile(
    r"\b(grant|grants|funding|funded by|supported by|nih|nsf|ninds|nimh|nia|nida|"
    r"r01|u01|r35|k99|erc|horizon|wellcome|hhmi|simons|sfari|mrc|ukri|bbsrc|dfg|"
    r"nsfc|nhmrc|cihr|jsps|kakenhi|snsf|anr|foundation|endowment|endowed|"
    r"fellowship|sponsor\w*|brain initiative|chan zuckerberg|czi|allen institute|"
    r"max planck|intramural|pharma|biotech)\b",
    re.I,
)


def extract_pi_details(site_evidence: list[dict]) -> dict[str, str]:
    pi_title = ""
    pi_email = ""
    for ev in site_evidence:
        if ev.get("claim_type") != "pi_info":
            continue
        snippet = ev.get("snippet", "") or ""
        if not pi_email:
            m_email = _EMAIL_RE.search(snippet)
            if m_email:
                pi_email = m_email.group(0)
        if not pi_title:
            m_title = _TITLE_RE.search(snippet)
            if m_title:
                pi_title = re.sub(r"\s+", " ", m_title.group(1)).strip()
    return {"pi_title": pi_title, "pi_email": pi_email}


def extract_research_summary(site_evidence: list[dict]) -> str:
    snippets = [
        re.sub(r"\s+", " ", (ev.get("snippet") or "")).strip()
        for ev in site_evidence
        if ev.get("claim_type") == "research_direction"
        and ev.get("extraction_status") in ("extracted", "partial")
        and (ev.get("snippet") or "").strip()
    ]
    if not snippets:
        return ""
    joined = " ".join(snippets[:2])
    if len(joined) > 450:
        return joined[:447].rstrip() + "..."
    return joined


def extract_team_summary(site_evidence: list[dict]) -> dict:
    postdocs = 0
    phd_students = 0
    research_staff = 0
    undergrads_masters = 0
    other_members = 0
    alumni_count = 0
    alumni_highlights: list[str] = []
    member_refs: list[str] = []

    for ev in site_evidence:
        eid = ev.get("evidence_id")
        ctype = ev.get("claim_type")
        snippet = (ev.get("snippet") or "").strip()
        low = snippet.lower()
        if ctype == "lab_member" and ev.get("extraction_status") in ("extracted", "partial"):
            if isinstance(eid, int):
                member_refs.append(f"site:{eid}")
            if any(k in low for k in ("postdoc", "post-doc", "postdoctoral", "research fellow")):
                postdocs += 1
            elif any(k in low for k in ("phd", "ph.d", "doctoral", "graduate student")):
                phd_students += 1
            elif any(k in low for k in ("technician", "research assistant", "lab manager", "staff scientist", "research associate")):
                research_staff += 1
            elif any(k in low for k in ("undergraduate", "master", "msc", "intern")):
                undergrads_masters += 1
            else:
                other_members += 1
        elif ctype == "alumni" and ev.get("extraction_status") in ("extracted", "partial"):
            alumni_count += 1
            if isinstance(eid, int):
                member_refs.append(f"site:{eid}")
            if snippet and len(alumni_highlights) < 5:
                alumni_highlights.append(snippet[:180])

    total_observed = postdocs + phd_students + research_staff + undergrads_masters + other_members
    return {
        "total_current_observed": total_observed,
        "postdocs": postdocs,
        "phd_students": phd_students,
        "research_staff": research_staff,
        "undergrads_masters": undergrads_masters,
        "other_members": other_members,
        "alumni_count": alumni_count,
        "alumni_highlights": alumni_highlights,
        "evidence_refs": member_refs[:6],
    }


def extract_methods_and_models(site_evidence: list[dict], curated: dict) -> dict:
    model_systems: list[str] = []
    core_techniques: list[str] = []
    refs: list[str] = []

    site_texts: list[tuple[str, str]] = []
    for ev in site_evidence:
        if ev.get("claim_type") in ("research_direction", "facility", "pi_info") and ev.get("extraction_status") in ("extracted", "partial"):
            eid = ev.get("evidence_id")
            ref = f"site:{eid}" if isinstance(eid, int) else ""
            site_texts.append((ref, ev.get("snippet") or ""))

    pub_texts: list[tuple[str, str]] = []
    for c in curated_list(curated):
        if c.get("match_tier") in ("confirmed", "likely"):
            cid = c.get("candidate_id")
            text = f"{c.get('title', '')} {c.get('abstract', '')}"
            if isinstance(cid, int):
                pub_texts.append((f"pub:{cid}", text))

    all_texts = site_texts + pub_texts
    for label, pat in _MODEL_SYSTEM_PATTERNS:
        matched_refs = [ref for ref, txt in all_texts if pat.search(txt)]
        if matched_refs:
            model_systems.append(label)
            for r in matched_refs[:2]:
                if r and r not in refs:
                    refs.append(r)

    for label, pat in _TECHNIQUE_PATTERNS:
        matched_refs = [ref for ref, txt in all_texts if pat.search(txt)]
        if matched_refs:
            core_techniques.append(label)
            for r in matched_refs[:2]:
                if r and r not in refs:
                    refs.append(r)

    return {
        "model_systems": model_systems,
        "core_techniques": core_techniques,
        "evidence_refs": refs[:8],
    }


def _extract_pi_surname(pi_name: str) -> str:
    clean = (pi_name or "").strip()
    if not clean:
        return ""
    if "," in clean:
        return clean.split(",", 1)[0].strip().lower()
    return clean.split()[-1].strip(".").lower()


def extract_publication_trajectory(curated: dict, pi_name: str, current_year: int) -> dict:
    cl = [c for c in curated_list(curated) if c.get("match_tier") in ("confirmed", "likely")]
    yearly_counts: dict[str, int] = {}
    senior_count = 0
    recent_preprints: list[dict] = []
    surname = _extract_pi_surname(pi_name)

    for c in cl:
        yr = c.get("year")
        if isinstance(yr, int):
            yearly_counts[str(yr)] = yearly_counts.get(str(yr), 0) + 1
        is_senior = c.get("pi_is_senior_author")
        if is_senior is None:
            pos = c.get("author_position")
            if pos in ("last", "corresponding"):
                is_senior = True
            else:
                authors = c.get("authors") or []
                is_senior = bool(surname and authors and surname in str(authors[-1]).lower())
        if is_senior:
            senior_count += 1
        if c.get("publication_type") == "preprint" and isinstance(yr, int) and yr >= current_year - 2:
            recent_preprints.append({
                "candidate_id": c.get("candidate_id"),
                "title": c.get("title", ""),
                "year": yr,
                "source_db": c.get("source_db", "preprint"),
            })

    yearly_counts = dict(sorted(yearly_counts.items()))
    senior_ratio = round(senior_count / len(cl), 2) if cl else 0.0
    return {
        "yearly_counts": yearly_counts,
        "total_confirmed_likely": len(cl),
        "senior_author_count": senior_count,
        "senior_author_ratio": senior_ratio,
        "recent_preprints_count": len(recent_preprints),
        "recent_preprints": recent_preprints[:5],
    }


def build_funding_summary(
    site_evidence: list[dict],
    curated: dict,
    funding_records: list[dict],
    current_year: int,
) -> dict:
    active_grants: list[dict] = []
    historical_grants: list[dict] = []
    non_grant_support: list[dict] = []
    pub_ack_funders: dict[str, dict] = {}
    evidence_refs: list[str] = []

    for rec in funding_records or []:
        ftype = rec.get("funding_type", "government_grant")
        status = rec.get("status", "unknown")
        entry = {
            "funder": rec.get("funder", "Unknown"),
            "award_id": rec.get("award_id", ""),
            "title": rec.get("title", ""),
            "funding_type": ftype,
            "status": status,
            "start_date": rec.get("start_date", ""),
            "end_date": rec.get("end_date", ""),
            "amount": rec.get("amount"),
            "currency": rec.get("currency", ""),
            "source_db": rec.get("source_db", ""),
            "source_url": rec.get("source_url", ""),
        }
        if ftype in ("institutional_intramural", "foundation", "industry_partnership", "fellowship_support") and status != "historical":
            non_grant_support.append(entry)
        elif status == "active":
            active_grants.append(entry)
        elif status == "historical":
            historical_grants.append(entry)
        else:
            if ftype in ("institutional_intramural", "foundation", "industry_partnership", "fellowship_support"):
                non_grant_support.append(entry)
            else:
                historical_grants.append(entry)

    site_funding_items: list[dict] = []
    for ev in site_evidence:
        eid = ev.get("evidence_id")
        snippet = ev.get("snippet", "") or ""
        if ev.get("claim_type") == "funding_signal" or _SITE_FUNDING_RE.search(snippet):
            ref = f"site:{eid}" if isinstance(eid, int) else ""
            if ref and ref not in evidence_refs:
                evidence_refs.append(ref)
            site_funding_items.append({
                "evidence_ref": ref,
                "source_url": ev.get("source_url", ""),
                "snippet": snippet[:220],
            })

    for c in curated_list(curated):
        if c.get("match_tier") not in ("confirmed", "likely"):
            continue
        acks = c.get("funding_acknowledgments") or []
        yr = c.get("year")
        cid = c.get("candidate_id")
        for ack in acks:
            if isinstance(ack, dict):
                funder = (ack.get("funder") or ack.get("agency") or "").strip()
                award = (ack.get("award_id") or ack.get("grant_id") or "").strip()
            else:
                funder = str(ack).strip()
                award = ""
            if not funder:
                continue
            key = funder.lower()
            bucket = pub_ack_funders.setdefault(key, {
                "funder": funder,
                "award_ids": [],
                "years": [],
                "pub_refs": [],
            })
            if award and award not in bucket["award_ids"]:
                bucket["award_ids"].append(award)
            if isinstance(yr, int) and yr not in bucket["years"]:
                bucket["years"].append(yr)
            if cid is not None:
                pref = f"pub:{cid}"
                if pref not in bucket["pub_refs"]:
                    bucket["pub_refs"].append(pref)
                if pref not in evidence_refs and len(evidence_refs) < 8:
                    evidence_refs.append(pref)

    pub_funders_list = sorted(
        pub_ack_funders.values(),
        key=lambda x: (max(x["years"]) if x["years"] else 0, len(x["pub_refs"])),
        reverse=True,
    )
    for pf in pub_funders_list:
        pf["years"] = sorted(pf["years"])

    return {
        "active_grants": active_grants,
        "historical_grants": historical_grants,
        "non_grant_support": non_grant_support,
        "site_funding_signals": site_funding_items,
        "publication_acknowledged_funders": pub_funders_list,
        "active_count": len(active_grants),
        "historical_count": len(historical_grants),
        "non_grant_count": len(non_grant_support),
        "has_any_funding": bool(active_grants or historical_grants or non_grant_support or site_funding_items or pub_funders_list),
        "evidence_refs": evidence_refs[:8],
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
) -> dict:
    if current_year is None:
        current_year = datetime.now().year
    confirmed = {c.get("candidate_id") for c in curated_list(curated) if c.get("match_tier") == "confirmed" and c.get("candidate_id") is not None}
    likely = {c.get("candidate_id") for c in curated_list(curated) if c.get("match_tier") == "likely" and c.get("candidate_id") is not None}
    theme_pub_ids = set()
    for t in themes.get("themes", themes.get("research_themes", [])):
        for pid in t.get("supporting_publications", []):
            if isinstance(pid, int):
                theme_pub_ids.add(pid)

    site_research = [
        ev for ev in site_evidence
        if ev.get("claim_type") == "research_direction"
        and ev.get("extraction_status") in ("extracted", "partial")
    ]
    _ev_id_counter = [0]

    def _ev_id(ev: dict) -> int:
        eid = ev.get("evidence_id")
        if eid is not None:
            return eid
        _ev_id_counter[0] += 1
        return _ev_id_counter[0]

    confirmed_signals = [s for s in position_signals.get("signals", []) if s["signal_strength"] == "confirmed_opening"]
    likely_signals = [s for s in position_signals.get("signals", []) if s["signal_strength"] == "likely_opening"]
    generic_signals = [s for s in position_signals.get("signals", []) if s["signal_strength"] == "generic_recruitment"]

    dimensions = []

    if theme_pub_ids:
        dims_refs = [f"site:{_ev_id(ev)}" for ev in site_research[:2]]
        dims_refs += [f"pub:{pid}" for pid in list(theme_pub_ids)[:2]]
        dims_status = "assessed"
        dims_confidence = "high" if len(theme_pub_ids) >= 2 else "medium"
        dims_text = f"Lab has {len(theme_pub_ids)} publication(s) aligned with research themes."
    else:
        dims_refs = []
        dims_status = "unavailable"
        dims_confidence = "unknown"
        dims_text = "No publication themes available for alignment assessment."

    dimensions.append({
        "dimension": "research_focus",
        "description": "Research themes and directions evident in the lab's publications and site.",
        "assessment": dims_text,
        "confidence": dims_confidence,
        "evidence_refs": dims_refs,
        "status": dims_status,
        "limitations": [] if dims_status == "assessed" else ["No theme data."],
    })

    dimensions.append({
        "dimension": "publication_profile",
        "description": "Recent publications, attribution confidence, and theme coverage.",
        "assessment": f"{len(confirmed)} confirmed and {len(likely)} likely recent publication(s) support the lab profile.",
        "confidence": "high" if len(confirmed) >= 1 else ("medium" if len(likely) >= 2 else "low"),
        "evidence_refs": [f"pub:{pid}" for pid in list(confirmed | likely)[:3]],
        "status": "assessed" if confirmed or likely else "unavailable",
        "limitations": [] if confirmed or likely else ["No confirmed or likely publication matches."],
    })

    if confirmed_signals:
        ha_text = "Confirmed open position signal found."
        ha_refs = confirmed_signals[0]["evidence_refs"]
        ha_conf = "high"
        ha_status = "assessed"
    elif likely_signals:
        ha_text = "Likely position signal found."
        ha_refs = likely_signals[0]["evidence_refs"]
        ha_conf = "medium"
        ha_status = "assessed"
    elif generic_signals:
        ha_text = "Generic recruitment language found; no role-specific opening confirmed."
        ha_refs = generic_signals[0]["evidence_refs"]
        ha_conf = "low"
        ha_status = "partial"
    else:
        ha_text = "No specific position signal found."
        ha_refs = []
        ha_conf = "unknown"
        ha_status = "unavailable"

    dimensions.append({
        "dimension": "position_availability",
        "description": "Based on position signals, not inference.",
        "assessment": ha_text,
        "confidence": ha_conf,
        "evidence_refs": ha_refs,
        "status": ha_status,
        "limitations": [] if ha_status == "assessed" else ["No position signals."],
    })

    trajectory = extract_publication_trajectory(curated, pi_name, current_year)
    team = extract_team_summary(site_evidence)
    pub_count = len(confirmed) + len(likely)
    senior_cnt = trajectory["senior_author_count"]
    preprint_cnt = trajectory["recent_preprints_count"]
    team_total = team["total_current_observed"]
    if pub_count >= 1:
        parts = [f"PI has {pub_count} confirmed/likely recent publication(s) ({senior_cnt} senior-author"]
        if preprint_cnt:
            parts[0] += f", {preprint_cnt} recent preprint(s))"
        else:
            parts[0] += ")"
        if team_total > 0:
            parts.append(
                f"observed team: {team_total} member(s) ({team['postdocs']} postdoc(s), {team['phd_students']} PhD student(s))"
            )
        if team["alumni_count"] > 0:
            parts.append(f"{team['alumni_count']} alumni record(s)")
        lm_text = "; ".join(parts) + "."
        lm_refs = [f"pub:{pid}" for pid in list(confirmed | likely)[:3]]
        for tref in team["evidence_refs"][:2]:
            if tref not in lm_refs:
                lm_refs.append(tref)
        if pub_count >= 3 and team_total > 0:
            lm_status = "assessed"
            lm_conf = "high" if senior_cnt >= 2 else "medium"
            lm_lims: list[str] = []
        else:
            lm_status = "partial"
            lm_conf = "medium" if pub_count >= 3 else "low"
            lm_lims = ["Lab size not directly observed on site."] if team_total == 0 else ["Limited recent publication volume for maturity assessment."]
    else:
        lm_text = "No confirmed publications found."
        lm_refs = team["evidence_refs"][:3]
        lm_conf = "unknown"
        lm_status = "unavailable"
        lm_lims = ["No publication data."]

    dimensions.append({
        "dimension": "lab_activity_and_trajectory",
        "description": "PI career stage, senior-author output, team size, alumni, and publication trajectory.",
        "assessment": lm_text,
        "confidence": lm_conf,
        "evidence_refs": lm_refs,
        "status": lm_status,
        "limitations": lm_lims,
    })

    methods_info = extract_methods_and_models(site_evidence, curated)
    if methods_info["model_systems"] or methods_info["core_techniques"]:
        m_parts = []
        if methods_info["model_systems"]:
            m_parts.append("Models: " + ", ".join(methods_info["model_systems"][:4]))
        if methods_info["core_techniques"]:
            m_parts.append("Techniques: " + ", ".join(methods_info["core_techniques"][:5]))
        mf_text = "; ".join(m_parts) + "."
        mf_refs = methods_info["evidence_refs"][:4]
        mf_conf = "high" if any(r.startswith("site:") for r in mf_refs) and any(r.startswith("pub:") for r in mf_refs) else "medium"
        mf_status = "assessed"
        mf_lims: list[str] = []
    elif site_research:
        mf_text = site_research[0].get("snippet", "Methods described on lab site.")[:150]
        mf_refs = [f"site:{_ev_id(site_research[0])}"]
        mf_conf = "medium"
        mf_status = "assessed"
        mf_lims = []
    else:
        mf_text = "No methodological information found on lab site or publication abstracts."
        mf_refs = []
        mf_conf = "unknown"
        mf_status = "unavailable"
        mf_lims = ["No method data."]

    dimensions.append({
        "dimension": "methods_and_approaches",
        "description": "Techniques, model systems, and experimental approaches documented for the lab.",
        "assessment": mf_text,
        "confidence": mf_conf,
        "evidence_refs": mf_refs,
        "status": mf_status,
        "limitations": mf_lims,
    })

    funding_summary = build_funding_summary(site_evidence, curated, funding_records or [], current_year)
    if funding_summary["active_count"] > 0 or funding_summary["non_grant_count"] > 0:
        f_parts = []
        if funding_summary["active_count"]:
            f_parts.append(f"{funding_summary['active_count']} active grant(s)")
        if funding_summary["non_grant_count"]:
            f_parts.append(f"{funding_summary['non_grant_count']} institutional/foundation/non-grant funding source(s)")
        if funding_summary["historical_count"]:
            f_parts.append(f"{funding_summary['historical_count']} historical grant(s)")
        fi_text = "Observed funding: " + ", ".join(f_parts) + "."
        fi_refs = funding_summary["evidence_refs"][:4]
        fi_conf = "high" if funding_summary["active_count"] > 0 else "medium"
        fi_status = "assessed"
        fi_lims = []
    elif funding_summary["site_funding_signals"] or funding_summary["publication_acknowledged_funders"] or funding_summary["historical_count"] > 0:
        f_parts = []
        if funding_summary["historical_count"]:
            f_parts.append(f"{funding_summary['historical_count']} historical grant(s)")
        if funding_summary["site_funding_signals"]:
            f_parts.append(f"{len(funding_summary['site_funding_signals'])} site funding mention(s)")
        if funding_summary["publication_acknowledged_funders"]:
            top_f = ", ".join(p["funder"] for p in funding_summary["publication_acknowledged_funders"][:3])
            f_parts.append(f"publication acknowledgments ({top_f})")
        fi_text = "Funding signals identified via " + "; ".join(f_parts) + "."
        fi_refs = funding_summary["evidence_refs"][:4]
        fi_conf = "medium" if funding_summary["site_funding_signals"] else "low"
        fi_status = "assessed" if funding_summary["site_funding_signals"] else "partial"
        fi_lims = [] if fi_status == "assessed" else ["Active grant end dates not directly verified via public grant APIs."]
    else:
        fi_text = "No funding information found on the lab site, publications, or grant records."
        fi_refs = []
        fi_conf = "unknown"
        fi_status = "unavailable"
        fi_lims = ["No site, publication acknowledgment, or grant record evidence for funding."]

    dimensions.append({
        "dimension": "funding_indicators",
        "description": "Active/historical grants, institutional/foundation support, and publication acknowledgments.",
        "assessment": fi_text,
        "confidence": fi_conf,
        "evidence_refs": fi_refs,
        "status": fi_status,
        "limitations": fi_lims,
    })

    assessed = sum(1 for d in dimensions if d["status"] == "assessed")
    partial = sum(1 for d in dimensions if d["status"] == "partial")
    non_publication_assessed = sum(1 for d in dimensions if d["status"] == "assessed" and d["dimension"] != "publication_profile")
    if non_publication_assessed >= 4:
        overall_assessment = "strong_profile"
        overall_conf = "medium"
    elif non_publication_assessed >= 3:
        overall_assessment = "usable_profile"
        overall_conf = "medium"
    elif assessed + partial >= 4:
        overall_assessment = "limited_profile"
        overall_conf = "low"
    else:
        overall_assessment = "unknown"
        overall_conf = "low"

    return {
        "lab_id": lab_id,
        "dimensions": dimensions,
        "overall_assessment": overall_assessment,
        "overall_confidence": overall_conf,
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
        tier = c.get("match_tier", "")
        if tier not in ("confirmed", "likely"):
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
        if c.get("doi"):
            item["doi"] = c["doi"]
        if c.get("authors"):
            item["authors"] = c["authors"]
        if c.get("author_position"):
            item["author_position"] = c["author_position"]
        if "pi_is_senior_author" in c:
            item["pi_is_senior_author"] = c["pi_is_senior_author"]
        for key in ("lab_contribution", "research_stage", "corresponding_author", "work_id"):
            if key in c:
                item[key] = c[key]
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

    This template performs no network access. Real adapters can pass already
    retrieved open-access records for the selected important candidate IDs.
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
) -> dict:
    if current_year is None:
        current_year = datetime.now().year
    confirmed = [c for c in curated_list(curated) if c.get("match_tier") == "confirmed"]
    likely = [c for c in curated_list(curated) if c.get("match_tier") == "likely"]

    research_themes = []
    for t in themes.get("themes", themes.get("research_themes", [])):
        supporting = t.get("supporting_publications", [])
        site_ids = t.get("supporting_site_evidence_ids", [])
        research_themes.append({
            "theme": t.get("theme", t.get("name", "Unknown")),
            "description": t.get("description", ""),
            "confidence": t.get("confidence", "medium"),
            "evidence_refs": [f"pub:{pid}" for pid in supporting if isinstance(pid, int)] + [f"site:{sid}" for sid in site_ids if isinstance(sid, int)],
        })

    important_publications = build_important_publications(curated, themes, current_year=current_year)
    pi_details = extract_pi_details(site_evidence)
    research_summary = extract_research_summary(site_evidence)
    team_summary = extract_team_summary(site_evidence)
    methods_and_models = extract_methods_and_models(site_evidence, curated)
    pub_trajectory = extract_publication_trajectory(curated, pi_name, current_year)
    funding_summary = build_funding_summary(site_evidence, curated, funding_records or [], current_year)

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


def build_report(
    lab_name: str,
    pi_name: str,
    institution: str,
    curated: dict,
    themes: dict,
    position_signals: dict,
    fit_assessment: dict,
    lab_profile: dict,
) -> str:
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

    lines.append("## Research Themes\n")
    for theme in lab_profile.get("research_themes", []):
        refs_str = ", ".join(theme.get("evidence_refs", []))
        lines.append(f"**{theme['theme']}** ({theme.get('confidence', 'medium')} confidence)")
        desc = theme.get("description", "")
        if desc:
            lines.append(f"{desc}")
        lines.append(f"Evidence: [{refs_str}]\n")

    lines.append("## Important Recent Publications (Last 3-5 Years)\n")
    important = lab_profile.get("important_publications", [])
    if important:
        for pub in important:
            pub_type = pub.get("publication_type", "unknown")
            lines.append(f"- **{pub['title']}** ({pub.get('year', '?')}) [{pub_type}, {pub.get('match_tier', '?')}]")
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
    confirmed = [c for c in curated_list(curated) if c.get("match_tier") == "confirmed"]
    likely = [c for c in curated_list(curated) if c.get("match_tier") == "likely"]
    ambiguous = [c for c in curated_list(curated) if c.get("match_tier") == "ambiguous"]

    peer_reviewed = [c for c in confirmed + likely if c.get("publication_type") == "peer_reviewed"]
    preprints = [c for c in confirmed + likely if c.get("publication_type") == "preprint"]

    if peer_reviewed:
        lines.append("### Peer-reviewed\n")
        for i, c in enumerate(peer_reviewed, 1):
            venue = c.get("venue") or c.get("source_db", "")
            lines.append(f"{i}. {c.get('title', 'Untitled')} ({c.get('year', '?')}, {venue}) [{c.get('match_tier', '?')}]\n")

    if preprints:
        lines.append("### Preprints\n")
        for i, c in enumerate(preprints, 1):
            lines.append(f"{i}. {c.get('title', 'Untitled')} ({c.get('year', '?')}, preprint) [{c.get('match_tier', '?')}]\n")

    if ambiguous:
        lines.append("### Excluded\n")
        for c in ambiguous:
            lines.append(f"- {c.get('title', 'Untitled')} ({c.get('year', '?')}) — ambiguous match, excluded from research summaries\n")

    lines.append("## Position Signals\n")
    if position_signals.get("signals"):
        lines.append("| Strength | Type | Details | Evidence |\n")
        lines.append("|---|---|---|---|\n")
        for sig in position_signals["signals"]:
            refs = ", ".join(sig.get("evidence_refs", []))
            lines.append(f"| {sig['signal_strength']} | {sig.get('position_category', 'unknown')} | {sig.get('details', '')[:80]} | [{refs}] |\n")
    else:
        lines.append("No position signals found.\n")

    lines.append("\n## Lab Summary Assessment\n")
    lines.append("| Dimension | Assessment | Confidence | Evidence |\n")
    lines.append("|---|---|---|---|\n")
    for dim in fit_assessment.get("dimensions", []):
        refs = ", ".join(dim.get("evidence_refs", [])) or "—"
        lines.append(f"| {dim['dimension']} | {dim.get('assessment', '')[:80]} | {dim['confidence']} | [{refs}] |\n")

    lines.append(f"\n**Overall assessment: {lab_profile.get('overall_assessment', 'unknown')}** ({lab_profile.get('evidence_summary', {}).get('weak_evidence_ratio', 0)} weak evidence ratio)\n")

    traj = lab_profile.get("publication_trajectory", {})
    team = lab_profile.get("team_summary", {})
    if traj.get("yearly_counts") or team.get("total_current_observed") or team.get("alumni_count"):
        lines.append("\n### Trajectory & Team\n")
        if traj.get("yearly_counts"):
            yr_str = ", ".join(f"{y}: {cnt}" for y, cnt in traj["yearly_counts"].items())
            lines.append(
                f"- Senior-author publications: {traj.get('senior_author_count', 0)}/{traj.get('total_confirmed_likely', 0)} "
                f"({int(traj.get('senior_author_ratio', 0) * 100)}%); yearly counts: {yr_str}\n"
            )
        if team.get("total_current_observed"):
            lines.append(
                f"- Observed current members: {team['total_current_observed']} "
                f"(postdocs: {team['postdocs']}, PhD students: {team['phd_students']}, staff: {team['research_staff']})\n"
            )
        if team.get("alumni_count"):
            lines.append(f"- Observed alumni records: {team['alumni_count']}\n")

    methods_dim = next((d for d in fit_assessment.get("dimensions", []) if d.get("dimension") == "methods_and_approaches"), None)
    mm = lab_profile.get("methods_and_models", {})
    lines.append("\n## Methods and Approaches\n")
    if mm.get("model_systems") or mm.get("core_techniques"):
        if mm.get("model_systems"):
            lines.append(f"- **Model systems**: {', '.join(mm['model_systems'])}\n")
        if mm.get("core_techniques"):
            lines.append(f"- **Core techniques**: {', '.join(mm['core_techniques'])}\n")
    elif methods_dim:
        refs = ", ".join(methods_dim.get("evidence_refs", [])) or "—"
        lines.append(f"{methods_dim.get('assessment', 'No method information available.')} [{refs}]\n")
    else:
        lines.append("No method information available.\n")

    funding_dim = next((d for d in fit_assessment.get("dimensions", []) if d.get("dimension") == "funding_indicators"), None)
    fs = lab_profile.get("funding_summary", {})
    lines.append("\n## Funding/Resource Indicators\n")
    if fs.get("has_any_funding"):
        for g in fs.get("active_grants", []):
            lines.append(f"- **[Active]** {g.get('funder', '')} {g.get('award_id', '')}: {g.get('title', '')} ({g.get('start_date', '?')} – {g.get('end_date', '?')})\n")
        for g in fs.get("non_grant_support", []):
            lines.append(f"- **[{g.get('funding_type', 'support')}]** {g.get('funder', '')}: {g.get('title', '')}\n")
        for g in fs.get("historical_grants", []):
            lines.append(f"- **[Historical]** {g.get('funder', '')} {g.get('award_id', '')}: {g.get('title', '')} ({g.get('start_date', '?')} – {g.get('end_date', '?')})\n")
        for sf in fs.get("site_funding_signals", []):
            lines.append(f"- **[Site signal]** {sf.get('snippet', '')} [{sf.get('evidence_ref', '')}]\n")
        for pf in fs.get("publication_acknowledged_funders", [])[:8]:
            yrs = ", ".join(str(y) for y in pf.get("years", []))
            lines.append(f"- **[Publication ack]** {pf.get('funder', '')}" + (f" ({yrs})" if yrs else "") + "\n")
    elif funding_dim:
        refs = ", ".join(funding_dim.get("evidence_refs", [])) or "—"
        lines.append(f"{funding_dim.get('assessment', 'No funding/resource information available.')} [{refs}]\n")
    else:
        lines.append("No funding/resource information available.\n")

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
    confirmed = [c for c in curated_list(curated) if c.get("match_tier") == "confirmed"]
    likely = [c for c in curated_list(curated) if c.get("match_tier") == "likely"]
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

    important_pubs = lab_profile.get("important_publications", [])
    missing_overview_fields = 0
    full_text_count = 0
    abstract_count = 0
    metadata_only_count = 0
    for pub in important_pubs:
        level = pub.get("evidence_level")
        if level == "full_text":
            full_text_count += 1
        elif level == "abstract":
            abstract_count += 1
        elif level == "metadata_only":
            metadata_only_count += 1
        ov = pub.get("publication_overview", {})
        for field in ("research_question", "key_finding", "methods", "significance"):
            if not str(ov.get(field, "")).strip():
                missing_overview_fields += 1
    if missing_overview_fields > 0:
        warnings.append(
            f"{missing_overview_fields} important publication overview field(s) are missing overview fields."
        )
        repair_hints.append("Enrich important publications with open full text when available; otherwise use complete abstracts.")
    if metadata_only_count > 0:
        warnings.append(
            f"{metadata_only_count}/{len(important_pubs)} important publications are metadata-only."
        )
        repair_hints.append("Fetch abstracts or open full text for metadata-only important publications before summarizing them.")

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
            "important_publication_full_text_count": full_text_count,
            "important_publication_abstract_count": abstract_count,
            "important_publication_metadata_only_count": metadata_only_count,
            "important_publication_missing_overview_field_count": missing_overview_fields,
        },
        "blocking": blocking,
        "warnings": warnings,
        "repair_hints": repair_hints,
    }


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
    funding_records = load("funding_records.jsonl", optional=True)
    publication_audit = load("publication_audit.json", optional=True) or {}
    plan = load("publication_search_plan.json", optional=True) or {}
    if not site_evidence or not any(k in curated for k in ("publications", "candidates")):
        parser.error("Provide website evidence and an explicit curated publication list")
    if not any(k in themes for k in ("themes", "research_themes")):
        parser.error("Provide a theme list, which can be empty when evidence is limited")
    if publication_audit.get("status") == "fail":
        parser.error("Resolve failed publication audit before synthesis")
    as_of = inp.get("as_of") or date.today().isoformat()
    current_year = date.fromisoformat(as_of).year
    position_signals = build_position_signals(site_evidence, lab_id, as_of=as_of)
    fit_assessment = build_lab_summary_assessment(
        lab_id, themes, site_evidence, curated, position_signals,
        pi_name=pi_name, funding_records=funding_records, current_year=current_year,
    )
    lab_profile = build_lab_profile(
        lab_id, lab_name, pi_name, institution, lab_url,
        themes, curated, position_signals, fit_assessment,
        site_evidence, pub_evidence,
        funding_records=funding_records, current_year=current_year,
    )
    coverage = publication_audit.get("source_status", {}).get("coverage", "unverified")
    lab_profile.update({
        "as_of": as_of,
        "pi_id": inp.get("pi_id") or inp.get("orcid"),
        "publication_window": plan.get("year_range"),
        "publication_coverage": coverage,
    })
    if not (lab_profile["confirmed_publication_count"] or lab_profile["likely_publication_count"]):
        lab_profile["limitations"].append(
            "No current-group papers found in the checked sources." if coverage == "complete" else
            "Search coverage is incomplete. Current-group output is unknown."
        )
    report = build_report(lab_name, pi_name, institution, curated, themes,
                          position_signals, fit_assessment, lab_profile)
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
