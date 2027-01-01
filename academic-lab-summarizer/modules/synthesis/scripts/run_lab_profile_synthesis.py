"""Build a dated profile, reviewable Markdown and audit from local evidence."""

from __future__ import annotations

import argparse
import runpy
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
try:
    from investigation import assess
    from privacy import check_access_fields
finally:
    sys.path.pop(0)

_REVIEW = runpy.run_path(str(Path(__file__).resolve().parents[3] / "scripts" / "review.py"))
_FORMAT = runpy.run_path(str(Path(__file__).with_name("dossier_sections.py")))
_READING = runpy.run_path(str(Path(__file__).with_name("publication_reading.py")))

_LEGACY_EXCERPTS = ContextVar("legacy_excerpts", default=False)


@contextmanager
def legacy_excerpts():
    """Reproduce the original clipping rules only when verifying archived reports."""
    token = _LEGACY_EXCERPTS.set(True)
    try:
        yield
    finally:
        _LEGACY_EXCERPTS.reset(token)


def _source_text(text: str, legacy_limit: int, *, ellipsis=False) -> str:
    """Keep the whole supplied observation, including qualifications after punctuation."""
    if not _LEGACY_EXCERPTS.get() or len(text) <= legacy_limit:
        return text
    if ellipsis:
        return text[:legacy_limit - 3].rstrip() + "..."
    return text[:legacy_limit]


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


_NOTICE_STATUSES = (
    "accepting", "rolling", "conditional", "invitation", "closed", "filled", "unknown", "detail",
)
_NOTICE_LABELS = {
    "accepting": "Accepting applications", "rolling": "Rolling review, availability unverified",
    "conditional": "Conditional recruitment", "invitation": "General invitation",
    "closed": "Closed", "filled": "Filled", "expired": "Deadline passed",
    "unknown": "Application status unverified",
}


def _notice_review(ev: dict) -> dict:
    """The reviewer supplies meaning. Check each cited value against that row's public excerpt."""
    review = ev["notice_review"]
    if not isinstance(review, dict) or review.keys() - {
        "scope", "status", "basis", "original_count", "remaining_count", "contract_term",
    }:
        raise ValueError("Invalid notice_review fields")
    basis = review.get("basis")
    if (not isinstance(basis, str) or not basis.strip() or basis not in ev.get("snippet", "")
            or not _FORMAT["web_url"](ev.get("source_url"))):
        raise ValueError("notice_review needs a literal excerpt and a public source")
    if review.get("scope") not in ("full_notice", "snippet") or review.get("status") not in _NOTICE_STATUSES:
        raise ValueError("Invalid notice_review scope or status")
    if ev.get("position_category") not in (*POSITION_KEYWORDS, "other"):
        raise ValueError("notice_review needs a position_category")
    for field in ("posted_date", "last_verified_date", "application_deadline"):
        if ev.get(field) and _position_date(ev[field]) != ev[field]:
            raise ValueError("Invalid notice date")
    if ev.get("posted_date") and ev.get("last_verified_date") and ev["posted_date"] > ev["last_verified_date"]:
        raise ValueError("Verification predates the notice")
    if (ev.get("application_deadline") and ev["application_deadline"] not in basis
            and _deadline(basis) != ev["application_deadline"]):
        raise ValueError("Application deadline needs a quoted date")
    for value in (review.get("contract_term"), ev.get("application_method"), ev.get("funding_requirement")):
        if value is not None and (not isinstance(value, str) or (value and (not value.strip() or value not in basis))):
            raise ValueError("Notice terms need literal source support")
    # Exclude date and contract numerals from the candidate count evidence.
    text = re.sub(r"\d{4}-\d\d-\d\d", "", basis.replace(review.get("contract_term") or "", ""))
    text = _DEADLINE.sub("", text)
    words = "zero one two three four five six seven eight nine ten".split()
    for field in ("original_count", "remaining_count"):
        value = review.get(field)
        if value is None:
            continue
        if type(value) is not int or value < (1 if field == "original_count" else 0):
            raise ValueError("Invalid notice headcount")
        choices = f"{value}|{words[value]}" if value < len(words) else str(value)
        matches = re.findall(rf"(?<![\dA-Za-z])(?:{choices})(?![\dA-Za-z]|\s*[- ]?(?:years?|months?|days?)\b)",
                             text, re.I)
        required = 2 if review.get("original_count") == review.get("remaining_count") else 1
        if len(matches) < required:
            raise ValueError("Notice headcount needs a direct quotation")
    if (review.get("remaining_count") is not None and review.get("original_count") is not None
            and review["remaining_count"] > review["original_count"]):
        raise ValueError("Remaining count exceeds original headcount")
    return review


def _position_snapshot(ev: dict, snippet: str, role: str, as_of: str) -> dict:
    stated = _deadline(snippet)
    supplied = _position_date(ev.get("application_deadline"))
    deadline = supplied or stated
    strength, reason = _position_decision(snippet, role, ev, as_of, deadline)
    deadlines = {_deadline(m[0]) for m in _DEADLINE.finditer(snippet)}
    if (supplied and stated and supplied != stated) or len(deadlines) > 1:
        strength, reason = "unknown", "conflicting_deadlines"
    review = ev.get("notice_review") or {}
    if review and reason not in {"missing_evidence", "future_observation", "conflicting_deadlines", "weak_evidence"}:
        if ev.get("extraction_status") not in ("extracted", "partial"):
            strength, reason = "unknown", "missing_evidence"
        elif ev.get("evidence_quality") not in ("research_description", "profile_snippet"):
            strength, reason = "unknown", "weak_evidence"
        elif review["status"] in {"closed", "filled"}:
            strength, reason = "closed_or_past", "reviewed_closure"
        elif reason in {"not_recruitment", "unresolved_deadline"}:
            strength, reason = "unknown", "reviewed_excerpt"
    eid = ev.get("evidence_id")
    refs = [f"site:{eid}"] if type(eid) is int and eid > 0 else []
    if not refs or not ev.get("source_url"):
        strength, reason = "unknown", "missing_provenance"
    observed = ev.get("last_verified_date") or ev.get("last_observed_or_posted_date") or ev.get("posted_date") or ""
    funding = ev.get("funding_requirement") or ""
    if not funding and (reason == "conditional_funding" or (review and _FELLOWSHIP.search(snippet.casefold()))):
        funding = "Check fellowship or external funding conditions"
    remaining = review.get("remaining_count")
    if (ev.get("last_verified_date") != as_of or review.get("scope") != "full_notice"
            or ev.get("extraction_status") != "extracted"):
        remaining = None
    return {
        "source_url": ev.get("source_url", ""),
        "extraction_status": ev.get("extraction_status", ""),
        "notice_review": review,
        "original_count": review.get("original_count"),
        "remaining_count": remaining,
        "contract_term": review.get("contract_term") or "",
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


def _notice_summary(signal, zh=False):
    role = signal["position_category"]
    if zh:
        role = {"postdoc": "博士后", "phd": "博士生", "masters": "硕士生", "undergraduate": "本科生",
                "research_assistant": "研究助理", "technician": "技术员", "lab_manager": "实验室经理",
                "staff_scientist": "研究科学家"}.get(role, "招聘")
    else:
        role = role.replace("_", " ") if role not in {"other", "none"} else "Recruitment"
    parts = [role]
    if signal.get("position_id"):
        parts.append(signal["position_id"])
    status = signal["application_status"]
    original = signal.get("original_count")
    if original is not None:
        parts.append(f"原招 {original} 人" if zh else f"Originally advertised {original}")
    labels = {
        "accepting": "接受申请", "rolling": "滚动审阅，当前状态待核", "conditional": "有条件招募",
        "invitation": "一般邀请", "closed": "已关闭", "filled": "已招满", "expired": "已截止",
        "unknown": "申请状态待核",
    } if zh else _NOTICE_LABELS
    parts.append(labels[status])
    if status == "accepting":
        parts.extend([("核查于 " if zh else "Checked ") + signal["last_verified_date"], signal["application_method"]])
    if signal.get("application_deadline"):
        parts.append(("截止日 " if zh else "Deadline ") + signal["application_deadline"])
    if signal.get("funding_requirement"):
        parts.append(signal["funding_requirement"])
    if status in {"accepting", "conditional", "rolling", "unknown"}:
        count = signal["remaining_count"]
        if zh:
            parts.append("余缺未核实" if count is None else f"剩余 {count} 人")
        else:
            parts.append("Remaining places unverified" if count is None else f"{count} remaining")
    return " · ".join(parts)


def _resolve_posting(history: list[dict], today: str, ambiguous=False) -> dict:
    # Posted dates identify versions. Visiting an old page again cannot supersede a closure.
    ordered = sorted(history, key=lambda r: (r["evidence_refs"], r["source_url"], r["snippet"]))
    ordered.sort(key=lambda r: r["posted_date"], reverse=True)
    version = ordered[0]["posted_date"]
    current = [s for s in ordered if s["posted_date"] in ("", version)]
    latest = dict(current[0])
    latest["prior_observations"] = [s for s in ordered if s["posted_date"] not in ("", version)]
    latest["observations"] = current
    latest["evidence_refs"] = sorted({ref for s in current for ref in s["evidence_refs"]})
    latest["source_urls"] = sorted({s["source_url"] for s in current})
    latest["last_verified_date"] = max(s["last_verified_date"] for s in current)
    latest["snippet"] = " ".join(dict.fromkeys(s["snippet"] for s in current))
    latest.pop("notice_review", None)
    reviewed = [s for s in current if s.get("notice_review")]
    statuses = {s["notice_review"]["status"] for s in reviewed} - {"detail"}
    conflict = ambiguous or any(s["classification_reason"] in {
        "conflicting_deadlines", "missing_evidence", "future_observation", "missing_provenance",
        "unresolved_deadline", "weak_evidence",
    } for s in current)
    for field in ("application_deadline", "original_count", "remaining_count", "contract_term"):
        values = {s.get(field) for s in current if s.get(field) not in ("", None)}
        if len(values) > 1:
            conflict = True
        latest[field] = next(iter(values)) if len(values) == 1 else (None if field.endswith("_count") else "")
    for field in ("application_method", "funding_requirement"):
        latest[field] = " / ".join(sorted({s[field] for s in current if s[field]}))
    deadline = latest["application_deadline"]
    original, remaining = latest["original_count"], latest["remaining_count"]
    if original is not None and remaining is not None and remaining > original:
        conflict = True

    strengths = {s["signal_strength"] for s in current}
    closed = "closed_or_past" in strengths or bool(statuses & {"closed", "filled"})
    positive = bool(statuses & {"accepting", "rolling", "conditional"})
    if not reviewed:
        # Keep legacy signals for readers of the old schema. A legacy keyword match
        # never establishes that applications or specific places remain available.
        if len(strengths) > 1:
            conflict = True
    if reviewed and "unknown" in statuses:
        conflict = True
    if "invitation" in statuses and (positive or closed):
        conflict = True
    if closed and (positive or bool({"likely_opening", "confirmed_opening"} & {
            s["signal_strength"] for s in current if not s.get("notice_review")})):
        # An actual expiry is decisive even if the original notice still welcomes applications.
        if not deadline or deadline >= today:
            conflict = True
    if (closed and remaining) or ("accepting" in statuses and remaining == 0):
        conflict = True

    status = "unknown"
    strength, reason = latest["signal_strength"], latest["classification_reason"]
    if conflict:
        strength, reason = "unknown", "ambiguous_identity" if ambiguous else "conflicting_evidence"
        latest["remaining_count"] = None
    elif closed or (deadline and deadline < today):
        status = "filled" if "filled" in statuses else ("expired" if deadline and deadline < today else "closed")
        strength, reason = "closed_or_past", status
    elif "invitation" in statuses or (not reviewed and strength == "generic_recruitment"):
        status, strength, reason = "invitation", "generic_recruitment", "general_invitation"
    elif "conditional" in statuses or latest["funding_requirement"]:
        status, strength, reason = "conditional", "likely_opening", "conditional_funding"
    elif reviewed:
        live = any(s["notice_review"]["status"] == "accepting"
                   and s["notice_review"]["scope"] == "full_notice"
                   and s["extraction_status"] == "extracted" and s["last_verified_date"] == today
                   for s in reviewed)
        if (live and latest["position_category"] in POSITION_KEYWORDS
                and any(s["application_method"] and s["notice_review"]["scope"] == "full_notice"
                        and s["extraction_status"] == "extracted" for s in reviewed)
                and (any(s["application_deadline"] for s in reviewed) or "rolling" in statuses)):
            status, strength, reason = "accepting", "confirmed_opening", "verified_application_route"
        elif "rolling" in statuses:
            status, strength, reason = "rolling", "likely_opening", "rolling_review"
        elif positive:
            strength, reason = "likely_opening", "verify_current_availability"
        else:
            strength, reason = "unknown", "missing_recruitment_evidence"
    if status not in {"accepting", "closed", "filled"}:
        latest["remaining_count"] = None
    latest.update(application_status=status, signal_strength=strength, classification_reason=reason)
    latest["notice_status"] = ("invitation" if status == "invitation" else
                               "documented" if statuses - {"unknown"} else "unverified")
    latest["confidence"] = {
        "confirmed_opening": "high", "likely_opening": "medium", "generic_recruitment": "low"
    }.get(strength, "unknown")
    latest["signal_type"] = {
        "closed_or_past": "closed_or_past", "none": "no_opening", "unknown": "other",
        "generic_recruitment": "generic_recruitment",
    }.get(strength, latest["position_category"] + "_opening")
    latest["details"] = _notice_summary(latest)
    latest["details_zh"] = _notice_summary(latest, zh=True)
    return latest


def build_position_signals(site_evidence: list[dict], lab_id: str, as_of=None) -> dict:
    today = _position_date(as_of) if as_of is not None else datetime.now().date().isoformat()
    if not today:
        raise ValueError("as_of must be a calendar date in YYYY-MM-DD format")
    postings = {}
    unnumbered = {}
    seen = set()
    for ev in site_evidence:
        if ev.get("claim_type") != "position_signal":
            continue
        if ev.get("lab_id", lab_id) != lab_id:
            raise ValueError("Foreign lab_id in position evidence")
        eid = ev.get("evidence_id")
        if type(eid) is not int or eid <= 0 or eid in seen:
            raise ValueError("Invalid or duplicate position evidence_id")
        seen.add(eid)
        pid = ev.get("position_id") or ""
        if not isinstance(pid, str) or pid.strip() != pid:
            raise ValueError("Invalid position_id")
        # A review binds one explicit role to a particular excerpt, including non-English text.
        if "notice_review" in ev:
            review = _notice_review(ev)
            clauses = [(review["basis"], [ev["position_category"]])]
        else:
            clauses = [(c, _position_roles(c) or [ev.get("position_category") or classify_position(c)])
                       for c in _position_clauses(ev.get("snippet") or "")]
        for clause, roles in clauses:
            for role in roles:
                # Collapse exact reposts only. Other anonymous observations stay independent.
                identity = ""
                if not pid:
                    identity = json.dumps({k: ev.get(k) for k in (
                        "posted_date", "application_deadline", "notice_review", "application_method",
                        "funding_requirement", "extraction_status", "evidence_quality",
                    )}, sort_keys=True) + clause
                key = (pid, role, identity)
                postings.setdefault(key, []).append(_position_snapshot(ev, clause, role, today))
                if not pid:
                    unnumbered.setdefault((ev.get("source_url"), role), set()).add(key)

    # Same page and role do not suffice to merge different unnumbered notices.
    ambiguous = {key for keys in unnumbered.values() if len(keys) > 1 for key in keys}
    for key in list(postings):
        pid, role, _ = key
        if not pid or role not in ("other", "none"):
            continue
        group = postings[key]
        matches = [k for k in postings if k[0] == pid and k[1] in POSITION_KEYWORDS]
        if not all(s["signal_strength"] == "closed_or_past" for s in group):
            continue
        if len(matches) == 1:
            target = matches[0]
            postings[target].extend(dict(s, position_category=target[1]) for s in group)
            del postings[key]
        elif matches:
            ambiguous.update(matches)
    signals = [dict(_resolve_posting(postings[key], today, key in ambiguous), signal_id=i)
               for i, key in enumerate(sorted(postings), 1)]
    return {
        "lab_id": lab_id,
        "as_of": today,
        "signals": signals,
        "overall_position_signal": position_summary(signals),
        "postdoc_position_signal": position_summary(signals, "postdoc"),
        "summary": ". ".join(dict.fromkeys(s["details"] for s in signals)) or "No recruitment evidence found.",
        "summary_zh": "。".join(dict.fromkeys(s["details_zh"] for s in signals)) or "尚未查到招聘依据。",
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
    return _source_text(text, 450, ellipsis=True)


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
            highlights.append(_source_text(source["snippet"], 180))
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
    if any(field in record and record[field] not in (True, "confirmed", "verified")
           for field in ("pi_match", "institution_match")):
        return "unknown", ["Check investigator and institution identity."]
    role = str(record.get("pi_role") or "").casefold().strip()
    if record.get("funding_type") not in _NON_GRANT_SUPPORT and role not in {
        "pi", "co-pi", "co-i", "mpi", "coordinator", "principal investigator", "co-investigator",
        "co-principal investigator", "contact pi", "project lead",
    }:
        return "unknown", ["The target investigator's award role is unverified."]
    if record.get("last_verified_date"):
        checked = record["last_verified_date"]
        if _position_date(checked) != checked or checked > as_of:
            return "unknown", ["Award verification date needs review."]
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
    current_confirmation = (record.get("status_verified") is True
                            and (not record.get("last_verified_date") or record["last_verified_date"] == as_of))
    if not current_confirmation:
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
    for rec in records:
        agency = str(rec.get("funder_id") or rec.get("funder") or "").casefold().strip()
        code = str(rec.get("project_id") or rec.get("award_id") or "").strip().casefold()
        # A paper acknowledgment and a retrieved grant represent distinct evidence.
        key = (agency, code, rec.get("cycle_id"), rec.get("funding_type", "government_grant"))
        if not code or not agency:
            key += (rec.get("source_url"), rec.get("title"), rec.get("start_date"))
        groups.setdefault(key, []).append((rec.get("record_id"), rec))

    timeline = []
    for rows in groups.values():
        rows.sort(key=lambda item: (str(item[0]), item[1].get("source_url", "")))
        entry = {k: rows[0][1][k] for k in fields if k in rows[0][1]}
        entry["record_ids"] = [rid for rid, _ in rows if rid is not None]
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


_FUNDING_OUTCOMES = {
    "records", "no_results", "not_searched", "failed", "rate_limited", "privacy_skipped", "partial",
}


def _record_id(value) -> bool:
    return (type(value) is int and value > 0) or (
        isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value))
    )


def validate_funding_search_log(rows, lab_id, as_of):
    """Keep only source-level results. Reject raw requests, free text errors and foreign rows."""
    allowed = {"source", "outcome", "checked_date", "lab_id", "record_ids", "window", "channel", "access_mode"}
    checked = []
    for index, row in enumerate(rows or [], 1):
        error = f"Invalid funding_search_log.jsonl row {index}"
        if not isinstance(row, dict) or row.keys() - allowed:
            raise ValueError(error + " fields")
        check_access_fields(row, error)
        name, outcome = row.get("source"), row.get("outcome")
        if not isinstance(name, str) or not re.fullmatch(r"[\w][\w .-]{0,79}", name):
            raise ValueError(error + " source")
        if not isinstance(outcome, str) or outcome not in _FUNDING_OUTCOMES:
            raise ValueError(error + " outcome")
        if lab_id is not None and row.get("lab_id", lab_id) != lab_id:
            raise ValueError(error + " lab_id")
        if "checked_date" in row:
            when = row["checked_date"]
            if not when or _position_date(when) != when or when > as_of:
                raise ValueError(error + " checked_date")
        if "window" in row:
            years = row["window"]
            if (not isinstance(years, list) or len(years) != 2
                    or not all(type(y) is int for y in years)
                    or not 1000 <= years[0] <= years[1] <= int(as_of[:4])):
                raise ValueError(error + " window")
        ids = row.get("record_ids", [])
        if (not isinstance(ids, list) or not all(_record_id(i) for i in ids)
                or len(ids) != len(set(ids)) or (ids and outcome not in {"records", "partial"})):
            raise ValueError(error + " record_ids")
        checked.append(dict(row))
    return sorted(checked, key=lambda row: (row["source"], row.get("checked_date", ""), row["outcome"]))


def _funding_coverage(records, sources, lab_id):
    """Separate retrieval of records from completion of the explicitly named search scope."""
    by_id = {}
    for index, record in enumerate(records or []):
        if lab_id is not None and record.get("lab_id", lab_id) != lab_id:
            raise ValueError("Foreign lab_id in funding records")
        if "record_id" in record:
            key = record["record_id"]
            if not _record_id(key) or str(key) in by_id:
                raise ValueError("Invalid or duplicate funding record_id")
            by_id[str(key)] = index
    if not sources:
        return "not_searched" if records is None else "unverified"
    complete = True
    covered = set()
    outcomes = {}
    for row in sources:
        ids = [str(key) for key in row.get("record_ids", [])]
        scope = (row["source"], tuple(row.get("window", [])), row.get("checked_date"))
        outcomes.setdefault(scope, set()).add(row["outcome"])
        if {"records", "no_results"} <= outcomes[scope]:
            complete = False
        if not set(ids) <= by_id.keys():
            raise ValueError("Unknown funding record_id in search log")
        # New observations must identify their actual source. A separate notice
        # cannot fill the gap in a registry just because it names the same award.
        if "channel" in row:
            if row["outcome"] == "records" and not ids:
                raise ValueError("Funding records retrieved via a channel require explicit record_ids")
            if any(records[by_id[key]].get("source_db") != row["source"] for key in ids):
                raise ValueError("Funding search source differs from the linked record")
        if not row.get("checked_date") or not row.get("window") or row["outcome"] not in {"records", "no_results"}:
            complete = False
        if row["outcome"] == "records":
            matches = [by_id[key] for key in ids] if ids else [
                i for i, rec in enumerate(records or []) if rec.get("source_db") == row["source"]
            ]
            if not matches:
                complete = False
            covered.update(matches)
    if complete and len(covered) == len(records or []):
        return "complete"
    if not records and all(s["outcome"] == "not_searched" for s in sources):
        return "not_searched"
    return "partial"


def _funding_text(search, active, historical, unknown, support, acknowledgments, zh=False):
    text = []
    if active:
        text.append(f"核实在研项目 {len(active)} 项。" if zh else f"{len(active)} active award(s) verified.")
    if historical:
        text.append(f"历史资助 {len(historical)} 项。" if zh else f"{len(historical)} historical award(s) documented.")
    if unknown:
        text.append(f"{len(unknown)} 条记录的状态或归属待核。" if zh else
                    f"{len(unknown)} record(s) need award status or attribution review.")
    if support:
        text.append(f"其他支持记录 {len(support)} 条。" if zh else f"{len(support)} other support record(s).")
    if acknowledgments:
        text.append("论文致谢不能单独证明项目在研。" if zh else
                    "Publication acknowledgments alone cannot verify active awards.")
    if search == "complete" and not (active or historical or unknown or support):
        text.append("所列来源和时间范围内未找到匹配记录。" if zh else
                    "No matches in the listed sources and time windows.")
    elif not active:
        text.append("当前在研项目未核实。" if zh else "Current awards remain unverified.")
    labels = {
        "complete": "已查完所列范围。", "partial": "检索覆盖不完整。",
        "not_searched": "未查询外部资助。", "unverified": "缺少分来源检索记录，覆盖范围未核实。",
    } if zh else {
        "complete": "Search completed for the listed scope.",
        "partial": "Search coverage is incomplete.",
        "not_searched": "External awards were not searched.",
        "unverified": "Search coverage is unverified without a source log.",
    }
    text.append(labels[search])
    return ("" if zh else " ").join(text)


def build_funding_summary(
    site_evidence: list[dict],
    curated: dict,
    funding_records: list[dict] | None,
    current_year: int,
    as_of: str | None = None,
    funding_search_log: list[dict] | None = None,
    *, lab_id: str | None = None,
) -> dict:
    if as_of is None:
        now = datetime.now()
        as_of = now.date().isoformat() if now.year == current_year else f"{current_year:04d}-12-31"
    as_of = datetime.strptime(as_of, "%Y-%m-%d").date().isoformat()
    sources = validate_funding_search_log(funding_search_log, lab_id, as_of)
    search = _funding_coverage(funding_records, sources, lab_id)
    # Keep legacy file-state labels for older consumers. Use search_coverage for all claims.
    coverage = "not_searched" if funding_records is None else ("records" if funding_records else "no_results")
    if sources and not funding_records:
        coverage = "no_results" if search == "complete" else search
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
        site_funding_items.append({"evidence_ref": ref, "source_url": ev.get("source_url", ""),
                                   "snippet": _source_text(snippet, 220)})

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
        "coverage": coverage, "search_coverage": search, "sources": sources,
        "summary": _funding_text(search, active_grants, historical_grants, unknown_grants, non_grant_support, pub_funders),
        "summary_zh": _funding_text(search, active_grants, historical_grants, unknown_grants,
                                    non_grant_support, pub_funders, zh=True),
        "as_of": as_of, "timeline": timeline, "unknown_grants": unknown_grants,
        "active_grants": active_grants, "historical_grants": historical_grants,
        "non_grant_support": non_grant_support, "site_funding_signals": site_funding_items,
        "publication_acknowledged_funders": pub_funders, "evidence_refs": evidence_refs,
        "active_count": None if coverage in {"not_searched", "partial"} else len(active_grants),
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
    funding_search_log: list[dict] | None = None,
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
        "confirmed_opening": "Role-specific notice. Check current availability.",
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
    matching_refs = [r for item in signals for r in item["evidence_refs"]]
    accepting = any(s.get("application_status") == "accepting" for s in signals)
    confidences = {"confirmed_opening": "high", "likely_opening": "medium",
                   "closed_or_past": "medium", "generic_recruitment": "low"}
    dimension(
        "position_availability", "Recruitment signals across all roles.",
        position_signals.get("summary") or messages[overall],
        "medium" if overall == "confirmed_opening" and not accepting else confidences.get(overall, "unknown"),
        "assessed" if accepting else ("partial" if matching_refs else "unavailable"),
        matching_refs, [] if accepting else ["Current acceptance of applications is unverified."],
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

    funds = build_funding_summary(site_evidence, curated, funding_records, current_year, as_of, funding_search_log, lab_id=lab_id)
    active = funds["active_count"]
    funding_text = funds["summary"]
    sources = [{"source_url": url, "record_ids": row["record_ids"]}
               for row in funds["timeline"] for url in row["source_urls"]]
    dimension(
        "funding_indicators", "Documented award periods, roles and other support.", funding_text,
        "medium" if active else ("low" if funds["has_any_funding"] else "unknown"),
        "assessed" if active and funds["search_coverage"] == "complete"
        else ("partial" if funds["has_any_funding"] or funds["sources"] else "unavailable"),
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


def _automatic_quote(abstract: str, sentence: str) -> str:
    # A later sentence can qualify or retract an earlier one. Use sentence matches
    # only as field hints, never as boundaries for the quote.
    if _LEGACY_EXCERPTS.get():
        return _source_text(sentence + "." if sentence else abstract, 250).strip()
    return abstract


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
        if not _LEGACY_EXCERPTS.get():
            abstract = " ".join(abstract.split())
            # Budget one short extract in place of multiple 250-character fragments.
            # Longer material stays at the source for review. Never copy a prefix.
            if len(abstract) > 500:
                return overview
        sentences = _split_sentences(abstract)
        overview["one_line"] = _automatic_quote(abstract, sentences[0] if sentences else "")
        overview["key_finding"] = _extract_finding(abstract, sentences)
        overview["research_question"] = _extract_question(abstract, sentences)
        overview["methods"] = _extract_methods(abstract, sentences)
        # Match rationale describes attribution, not the scientific finding.
        if theme_name:
            overview["significance"] = theme_name
        elif overview["key_finding"]:
            overview["significance"] = overview["key_finding"]
    return overview


def _extract_finding(abstract: str, sentences: list[str]) -> str:
    for s in sentences:
        if _FINDING_SIGNALS.search(s):
            return _automatic_quote(abstract, s)
    return ""


def _extract_question(abstract: str, sentences: list[str]) -> str:
    for s in sentences:
        if _QUESTION_SIGNALS.search(s):
            return _automatic_quote(abstract, s)
    if len(sentences) > 2:
        for s in sentences[:3]:
            if any(w in s.lower() for w in ("unclear", "unknown", "gap", "limited", "little")):
                return _automatic_quote(abstract, s)
    return ""


def _extract_methods(abstract: str, sentences: list[str]) -> str:
    method_sentences = []
    for s in sentences:
        if _METHOD_SIGNALS.search(s):
            method_sentences.append(s)
    if method_sentences:
        return _automatic_quote(abstract, method_sentences[0])
    return ""


def _publication_item(c: dict, theme: str, review: dict) -> dict:
    """Separate available material, actual reading, and what the summary documents."""
    abstract = (c.get("abstract") or c.get("abstract_excerpt") or "").strip()
    has_text = bool(abstract and abstract.casefold().rstrip(".") != c["title"].strip().casefold().rstrip("."))
    kind = review.get("article_kind", "unknown")
    # Length or sentence structure cannot certify a complete abstract, or that anyone read it.
    access = review.get("access_level", "abstract_excerpt" if has_text else "metadata_only")
    read = review.get("reading_level", "unreviewed")
    if review:
        overview = {key: review.get("publication_overview", {}).get(key, "").strip()
                    for key in ("one_line", *_READING["overview_fields"](kind), "limitations")}
    else:
        overview = _build_publication_overview(c, theme)
    # The v2 evidence_level names the source family. It never attests a full reading.
    source = read if review else access
    level = {"abstract_excerpt": "abstract", "partial_text": "full_text"}.get(source, source)
    url = review.get("source_url")
    if not url and level == "abstract":
        url = c.get("abstract_source_url")
    url = url or c.get("source_url") or ("https://doi.org/" + c["doi"] if c.get("doi") else "")
    item = {
        "candidate_id": c["candidate_id"], "title": c["title"], "year": c.get("year"),
        "venue": c.get("venue", ""), "publication_type": c.get("publication_type", "unknown"),
        "match_tier": c.get("match_tier", "unknown"), "theme": theme, "article_kind": kind,
        "access_level": access, "reading_level": read, "evidence_level": level,
        "summary_source": {"type": level, "source_url": url,
                           "retrieval_status": "available" if level != "metadata_only" else "unavailable"},
        "publication_overview": overview,
        "evidence_refs": [f"pub:{c['candidate_id']}"],
    }
    if not _LEGACY_EXCERPTS.get() and not review and has_text:
        item["summary_source"]["extract_status"] = "intact" if overview["one_line"] else "source_only"
    for field in ("research_stage", "lab_contribution", "author_position", "corresponding_author",
                  "co_corresponding_author", "preprint_date", "preprint_doi", "pi_is_senior_author",
                  "work_id", "doi", "authors", "author_rank", "author_roles"):
        if field in c:
            item[field] = c[field]
    for field in ("selection_reason", "locator", "selected"):
        if field in review:
            item[field] = review[field]
    _READING["describe_fields"](item)
    return item


def build_important_publications(
    curated: dict,
    themes: dict,
    max_items: int | None = 6,
    recent_years: int = 5,
    current_year: int | None = None,
    paper_reviews=(),
) -> list[dict]:
    """Apply explicit choices first and fill remaining display slots with suggestions."""
    if max_items is not None and (type(max_items) is not int or max_items < 0):
        raise ValueError("representative_count must be a nonnegative integer or null")
    if current_year is None:
        current_year = datetime.now().year
    current = [c for c in curated_list(curated) if _current_paper(c)]
    reviews = _READING["index_reviews"](paper_reviews, current, _REVIEW["plain"])
    topics = {}
    for theme in themes.get("themes", themes.get("research_themes", [])):
        for pid in theme.get("supporting_publications", []):
            topics.setdefault(pid, set()).add(theme.get("theme") or theme.get("name") or "")

    remaining = []
    for c in current:
        review = reviews.get(c.get("work_id"), {})
        explicit = review.get("selected")
        if explicit is False:
            continue
        year = c.get("year")
        if (type(year) is not int or year > current_year or _is_erratum_or_correction(c["title"])):
            if explicit:
                raise ValueError("dossier_review.json: check selected paper year or correction status")
            continue
        if not explicit and year < current_year - recent_years:
            continue
        # Keywords guide automatic suggestions only. A review determines the article type.
        kind = review.get("article_kind", "unknown")
        secondary = kind in ("viewpoint", "review") or (
            kind == "unknown" and _is_review_or_non_original(c["title"]))
        depth = _READING["LEVELS"].index(review["reading_level"]) if review else 0
        confidence = (c.get("match_tier") == "confirmed", depth, not secondary,
                      _has_valid_abstract(c), c.get("publication_type") == "peer_reviewed")
        stable_id = c.get("work_id") or c.get("doi") or c["title"]
        remaining.append((c, review, confidence, stable_id))

    results, covered, roles = [], set(), set()
    while remaining:
        def priority(row):
            c, review, confidence, stable_id = row
            role = c.get("lab_contribution")
            return (review.get("selected") is True,
                    bool(topics.get(c["candidate_id"], set()) - covered),
                    role in _CURRENT_ROLES and role not in roles, *confidence, c["year"], stable_id)

        best = max(remaining, key=priority)
        c, review, _, _ = best
        if max_items is not None and len(results) >= max_items and not review.get("selected"):
            break
        remaining.remove(best)
        names = topics.get(c["candidate_id"], set())
        theme = min(names - covered or names, default="")
        results.append(_publication_item(c, theme, review))
        covered.update(names)
        roles.add(c.get("lab_contribution"))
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
        if record and item.get("reading_level", "unreviewed") == "unreviewed":
            text = record.get("text", "")
            item["reading_level"] = "unreviewed"
            item["access_level"] = "full_text" if record.get("access_level") == "full_text" else "partial_text"
            item["evidence_level"] = "full_text"
            item["summary_source"] = {
                "type": record.get("source_type", "full_text"),
                "source_url": record.get("source_url", ""),
                "retrieval_status": record.get("retrieval_status", "available"),
            }
            source_candidate = dict(item, abstract=text) if _LEGACY_EXCERPTS.get() else {}
            if not _LEGACY_EXCERPTS.get():
                item["summary_source"]["extract_status"] = "source_only"
            item["publication_overview"] = _build_publication_overview(source_candidate, item.get("theme", ""))
            _READING["describe_fields"](item)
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
    funding_search_log: list[dict] | None = None,
    paper_reviews=(),
    representative_count: int | None = 6,
    report_language: str = "en",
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

    important_publications = build_important_publications(
        curated, themes, max_items=representative_count, current_year=current_year, paper_reviews=paper_reviews,
    )
    pi_details = extract_pi_details(site_evidence)
    research_summary = extract_research_summary(site_evidence)
    team_summary = extract_team_summary(site_evidence)
    methods_and_models = extract_methods_and_models(site_evidence, curated)
    pub_trajectory = extract_publication_trajectory(curated, pi_name, current_year, themes)
    funding_summary = build_funding_summary(site_evidence, curated, funding_records, current_year, as_of, funding_search_log, lab_id=lab_id)

    weak_count = sum(1 for ev in site_evidence if ev.get("evidence_quality") in ("link_text_only", "none"))
    weak_ratio = round(weak_count / len(site_evidence), 2) if site_evidence else 0.0

    limitations = []
    if funding_summary["search_coverage"] != "complete":
        limitations.append("Funding coverage is incomplete. Award counts cover only the records reviewed.")
    if funding_summary["unknown_grants"]:
        limitations.append("Some award records have unresolved dates, status or attribution.")
    generic_sigs = [s for s in position_signals.get("signals", []) if s["signal_strength"] == "generic_recruitment"]
    if generic_sigs:
        limitations.append("General invitations leave current vacancies unverified.")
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
        "position_summary": position_signals.get("summary_zh" if report_language == "zh" else "summary", ""),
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
    total_works = len(confirmed) + len(likely)
    if len(important_publications) < total_works:
        profile["selection_gap"] = (
            f"在 {total_works} 项可归属本组的成果中选取了 {len(important_publications)} 项。"
            "按复核意见和近期主题选取，可能遗漏其他贡献。其余记录见论文目录。"
            if report_language == "zh" else
            f"{len(important_publications)} of {total_works} attributable works are highlighted. "
            "The selection reflects review choices and recent themes. Other contributions may be missed. "
            "See the publication record for the wider set."
        )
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


def markdown_themes(themes: list[dict], sources: dict, *, zh=False, modern=False) -> str:
    """This block is generated from reviewed themes. Other report text may be annotated."""
    if modern and not themes:
        return "尚未核实可归属本组的研究主题。\n" if zh else "No research theme has been verified for this group.\n"
    lines = []
    for theme in themes:
        refs = ", ".join(_markdown_link(ref, sources.get(ref)) for ref in theme["evidence_refs"])
        if zh:
            confidence = {"high": "高", "medium": "中", "low": "低"}.get(theme["confidence"], "待核")
            lines.append(f"**{theme['theme']}**（可信度{confidence}）")
        else:
            lines.append(f"**{theme['theme']}** ({theme['confidence']} confidence)")
        if theme.get("description"):
            lines.append(theme["description"])
        lines.append(("依据　" if zh else "Evidence: ") + refs + "\n")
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
    pub_evidence=(),
) -> str:
    sections = _FORMAT["sections"](lab_profile, position_signals.get("signals", []))
    sources = evidence_urls(site_evidence or [], curated)
    link = _markdown_link
    modern = lab_profile.get("reading_layout") == 3
    zh = lab_profile.get("report_language") == "zh"
    citations = {}
    primary = {c["candidate_id"]: c for c in curated_list(curated)} if modern else {}
    bound = lab_profile.get("evidence_version") == 1
    entries = _FORMAT["evidence_rows"](lab_profile, site_evidence or [], primary, pub_evidence) if bound else {}

    def cite(key):
        if key not in entries and not _FORMAT["web_url"](key):
            return ""
        return "〔" + str(citations.setdefault(key, len(citations) + 1)) + "〕"

    def markers(refs, urls=()):
        if not bound:
            return [cite(url) for url in dict.fromkeys([sources.get(r) for r in refs] + list(urls)) if url]
        # A page can contain several independent observations. Only remove redundant links.
        if any(ref not in entries for ref in refs):
            raise ValueError("Unresolved report citation. Recheck evidence and work identity.")
        shown = {url for ref in refs for _, url in entries[ref]}
        return [cite(ref) for ref in dict.fromkeys(refs)] + [cite(u) for u in dict.fromkeys(urls) if u not in shown]

    def append_section(key):
        title, rows, empty = sections[key]
        lines.append(f"\n## {title}\n")
        if not rows:
            lines.append(empty + "\n")
        for heading, body, refs, urls in rows:
            links = [link(ref, sources.get(ref)) for ref in refs]
            links += [link("Source", url) for url in urls if url not in [sources.get(r) for r in refs]]
            if modern:
                links = markers(refs, urls)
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
    if not modern and lab_profile.get("research_summary"):
        lines.append(f"{lab_profile['research_summary']}\n")

    lines.append(f"Evidence as of {lab_profile.get('as_of', 'unknown')}\n")
    if lab_profile.get("brief"):
        append_section("brief")
    priority = lab_profile.get("section_order", [])
    for key in priority:
        if key in sections:
            append_section(key)
    if "findings" in sections and sections["findings"][1] and "findings" not in priority:
        append_section("findings")
    if not modern:
        append_section("coverage")
    for key in (() if modern else ("career", "trajectory")):
        if key not in priority:
            append_section(key)
    lines.append("## Research Themes\n")
    if modern or lab_profile.get("research_themes"):
        lines.append(markdown_themes(lab_profile["research_themes"], sources, zh=modern and zh, modern=modern))

    language = lab_profile.get("report_language", "en")
    zh = language.startswith("zh")
    lines.append("## Important Recent Publications\n")
    important = lab_profile.get("important_publications", [])
    pub_types = {"peer_reviewed": "同行评议论文", "preprint": "预印本", "unknown": "发表状态未核实"}
    tiers = {"confirmed": "归属已确认", "likely": "可能属于本组"}

    def publication_label(pub):
        status = pub.get("publication_type", "unknown")
        tier = pub.get("match_tier", "unknown")
        if zh:
            return f"{pub_types.get(status, status)} · {tiers.get(tier, tier)}"
        return f"{status.replace('_', ' ')} · {tier}"

    for pub in important:
        title = pub["title"]
        if modern:
            title = link(*_FORMAT["work_link"](primary[pub["candidate_id"]], zh))
        lines.append(f"- **{title}** ({pub.get('year', '?')}) [{publication_label(pub)}]")
        source = pub.get("summary_source") or {}
        location = " " + " ".join(markers(pub["evidence_refs"])) if bound else ""
        lines.append("  - " + link("来源" if zh else "Source", source.get("source_url")) + location)
        if pub.get("venue"):
            lines.append(f"  - {pub['venue']}")
        for label, value in _READING["publication_rows"](pub, language, compact=modern):
            lines.append(f"  - {label} — {value}")
        lines.append("")
    if not important:
        lines.append("本次未选取代表作。\n" if zh else "No representative works selected.\n")

    lines.append("## Recent Publications\n")
    current = [c for c in curated_list(curated) if _current_paper(c)]
    ambiguous = [c for c in curated_list(curated) if c.get("match_tier") == "ambiguous"]
    def directory_entry(work):
        label, target = _FORMAT["work_link"](work, zh)
        title = link(label, target)
        resources = [link(k, v) for k, v in _FORMAT["resource_links"](work, zh)]
        return " · ".join([title, *resources])

    for i, c in enumerate(current, 1):
        title = link(c.get("title", "Untitled"), c.get("source_url") or sources.get(f"pub:{c['candidate_id']}"))
        if modern:
            title = directory_entry(c)
        lines.append(f"{i}. {title} ({c.get('year', '?')}) [{publication_label(c)}]\n")
    if not current:
        if lab_profile.get("publication_coverage") == "complete":
            lines.append("在列明范围内未找到可归属本组的论文。" if zh else "No attributable records in the checked scope.")
        else:
            lines.append("检索范围不完整，本组成果待核实。" if zh else "Coverage incomplete. Group output remains unknown.")
    if ambiguous:
        lines.append("### 归属待核实，未计入统计\n" if zh else "### Unresolved matches excluded from totals\n")
        for c in ambiguous:
            label = directory_entry(c) if modern else link(c.get('title', 'Untitled'), c.get('source_url'))
            lines.append(f"- {label} ({c.get('year', '?')})\n")

    if modern:
        for key in ("positions", "funding", "career", "trajectory", "team", "methods"):
            if key not in priority:
                append_section(key)
        append_section("questions")
        append_section("coverage")
        lines.append("## Lab Summary Assessment\n")
        for dim in fit_assessment.get("dimensions", []):
            title, status = _FORMAT["assessment_label"](dim, zh)
            lines.append(f"- **{title}** — {status}")
        lines.append("\n## Limitations\n")
        lines.extend("- " + lim for lim in lab_profile.get("limitations", []))
        lines.append("\n## " + ("来源与附注" if zh else "Sources and notes") + "\n")
        if lab_profile.get("research_summary") and not any(
                b["text"] == lab_profile["research_summary"] for b in lab_profile.get("brief", [])):
            refs = " ".join(markers(lab_profile.get("research_refs", [])))
            lines.append(("网站摘录　" if zh else "Website excerpt — ") + lab_profile["research_summary"] + " " + refs + "\n")
        for key, number in citations.items():
            for i, (text, url) in enumerate(entries.get(key, [("", key)])):
                prefix = "  - " if i else f"- 〔{number}〕 "
                target = link(_FORMAT["url_label"](url), url) if _FORMAT["web_url"](url) else ""
                lines.append(prefix + _FORMAT["join"](text, target))
        directory_ids = {c["candidate_id"] for c in current + ambiguous}
        for c in curated_list(curated):
            if c.get("match_tier") != "rejected" and c["candidate_id"] not in directory_ids:
                lines.append("- " + directory_entry(c))
        if zh:
            lines = [_FORMAT["localize"](s) for s in lines]
        return "\n".join(lines) + "\n"

    for key in ("positions", "team", "methods", "funding"):
        if key not in priority:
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

    if lab_profile.get("report_language") == "zh":
        lines = [_FORMAT["localize"](s) for s in lines]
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

    for path in lab_profile.get("pending_review", []):
        warnings.append(f"dossier_review.json {path} is stale. Omitted until rechecked.")
        repair_hints.append("Recheck the changed source before updating its review stamp.")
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
    reviewed = {level: 0 for level in (*_READING["LEVELS"], "unreviewed")}
    available = {level: 0 for level in _READING["LEVELS"]}
    reviews = missing_overview_fields = 0
    outdated, corrections = [], []
    for pub in important:
        title = pub.get("title") or ""
        if _is_erratum_or_correction(title):
            corrections.append(_source_text(title, 80))
        kind = pub.get("article_kind", "unknown")
        if kind in ("review", "viewpoint") or (kind == "unknown" and _is_review_or_non_original(title)):
            reviews += 1
        if (isinstance(pub.get("year"), int) and
                (pub["year"] > year or (pub["year"] < year - 5 and not pub.get("selected")))):
            outdated.append(f"{_source_text(title, 60)} ({pub['year']})")
        level = pub.get("evidence_level")
        if level in levels:
            levels[level] += 1
        if pub.get("access_level") in available:
            available[pub["access_level"]] += 1
        if pub.get("reading_level") in reviewed:
            reviewed[pub["reading_level"]] += 1
        overview = pub.get("publication_overview", {})
        missing_overview_fields += sum(
            not str(overview.get(field) or "").strip()
            for field in _READING["overview_fields"](kind)
        )
    if corrections:
        warnings.append(f"Excluded article types in important_publications: {corrections}")
        repair_hints.append("Remove corrections, retractions, supplements and protocols.")
    if reviews > len(important) / 2:
        warnings.append(f"important_publications is review-heavy ({reviews}/{len(important)}).")
        repair_hints.append("Distinguish reviews and viewpoints from original contributions.")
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
            "important_publication_access_counts": available,
            "important_publication_reading_counts": reviewed,
        },
        "blocking": blocking,
        "warnings": warnings,
        "repair_hints": repair_hints,
    }


def derive_profile(
    inp: dict, site_evidence: list[dict], curated: dict, pub_evidence: list[dict],
    themes: dict, *, as_of: str, discipline: dict | None, funding_records: list[dict] | None,
    publication_audit: dict, plan: dict, review=None, funding_search_log=None, reading_layout=3,
    evidence_version=1, assess_investigation=True,
) -> tuple[dict, dict, dict]:
    """Generate source-derived values for both synthesis and independent replay."""
    lab_id, lab_name = inp["lab_id"], inp["lab_name"]
    pi_name, institution, lab_url = inp["pi_name"], inp["institution"], inp["lab_url"]
    current_year = date.fromisoformat(as_of).year
    language = inp.get("report_language", "en")
    if language not in ("en", "zh"):
        raise ValueError("report_language must be en or zh")
    bindings = reading_layout == 3 and evidence_version == 1
    sources = {}
    if review is not None or (bindings and assess_investigation):
        sources = _REVIEW["catalog"](site_evidence, curated, funding_records, layout=reading_layout,
                                     evidence=pub_evidence, bindings=bindings)
    resolved = _REVIEW["resolve"](review, lab_id, as_of, sources, curated)
    position_signals = build_position_signals(site_evidence, lab_id, as_of=as_of)
    if reading_layout == 3 and funding_search_log:
        # An old negative search cannot establish coverage today. Retain its scope as a gap
        # unless a new check of the same source and window has superseded it.
        history = validate_funding_search_log(funding_search_log, lab_id, as_of)
        _funding_coverage(funding_records, history, lab_id)
        current = [r for r in history if r.get("checked_date", as_of) == as_of]
        scopes = {(r["source"], tuple(r.get("window", []))) for r in current}
        for row in reversed(history):
            key = row["source"], tuple(row.get("window", []))
            if key not in scopes:
                current.append(dict(source=key[0], outcome="not_searched", **({"window": list(key[1])} if key[1] else {})))
                scopes.add(key)
        funding_search_log = current
    if reading_layout == 3 and position_signals["signals"]:
        # Keep machine IDs for merging and history, never use them as a human job title.
        for item in position_signals["signals"]:
            for field, zh in (("details", False), ("details_zh", True)):
                item[field] = _notice_summary(dict(item, position_id=""), zh)
        for key, name, sep in (("summary", "details", ". "), ("summary_zh", "details_zh", "。")):
            position_signals[key] = sep.join(s[name] for s in position_signals["signals"])
    fit_assessment = build_lab_summary_assessment(
        lab_id, themes, site_evidence, curated, position_signals,
        pi_name=pi_name, funding_records=funding_records, current_year=current_year, as_of=as_of,
        funding_search_log=funding_search_log,
    )
    lab_profile = build_lab_profile(
        lab_id, lab_name, pi_name, institution, lab_url,
        themes, curated, position_signals, fit_assessment,
        site_evidence, pub_evidence,
        paper_reviews=resolved["papers"], report_language=language, representative_count=inp.get("representative_count", 6),
        funding_records=funding_records, current_year=current_year, as_of=as_of,
        funding_search_log=funding_search_log,
    )
    coverage = publication_audit.get("source_status", {}).get("coverage", "unverified")
    priority = inp.get("section_order", [])
    if (not isinstance(priority, list) or any(k not in _FORMAT["TOPICS"] for k in priority)
            or len(set(priority)) != len(priority)):
        raise ValueError("lab_summary_input.json: use unique section_order keys. See references/input.md.")
    lab_profile.update({
        "theme_source": themes.get("theme_source", "unknown"),
        "section_order": priority,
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
    for dim in fit_assessment["dimensions"]:
        if dim["dimension"] == "publication_profile":
            dim["assessment"] += f" Attribution confidence only. Search coverage: {coverage}."
            if coverage != "complete" and dim["status"] == "assessed":
                dim["status"] = "partial"
    questions = []
    if reading_layout == 3:
        statuses = {s.get("application_status") for s in position_signals["signals"]}
        if not statuses or statuses & {"invitation", "unknown", "conditional", "rolling"}:
            questions.append("Which positions are open now, and when could work start?")
    elif not any(s.get("application_status") == "accepting" for s in position_signals["signals"]):
        questions.append("Which positions are currently open, and what would fund them?")
    if not lab_profile["funding_summary"]["active_grants"] or lab_profile["funding_summary"]["unknown_grants"]:
        questions.append("Which awards or extensions currently support the proposed project?")
    if any(i["ownership"] != "in_house" for i in lab_profile["methods_and_models"]["items"]):
        questions.append("Which techniques are taught in the group and which require a collaborator or facility?")
    if not lab_profile["publication_trajectory"]["total_confirmed_likely"]:
        questions.append("Which projects have started in the independent group?")
    if not lab_profile["team_summary"].get("alumni_destinations_known"):
        questions.append("What career paths have former trainees pursued?")
    if language == "zh":
        questions = [_FORMAT["ZH"].get(q, q) for q in questions]
        lab_profile["limitations"] = [_FORMAT["ZH"].get(q, q) for q in lab_profile["limitations"]]
    lab_profile["follow_up_questions"] = questions
    if bindings:
        lab_profile["evidence_version"] = 1
        grants, grant_refs = {}, {}
        for key, ref, row in _REVIEW["grant_rows"](funding_records):
            grants[ref] = {"title": row.get("title") or row.get("funder"), "source_url": row["source_url"]}
            grant_refs[key] = ref
        if grants:
            lab_profile["grant_sources"] = grants
            lab_profile["funding_summary"]["evidence_refs"].extend(grants)
            for award in lab_profile["funding_summary"]["timeline"]:
                keys = (f"grant:{rid}" for rid in award["record_ids"])
                award["evidence_refs"] = [grant_refs[key] for key in keys if key in grant_refs]
    if reading_layout == 3:
        if lab_profile.get("research_summary"):
            lab_profile["research_refs"] = [f"site:{row['evidence_id']}" for row in site_evidence
                                            if row.get("claim_type") == "research_direction" and _current_site(row)][:2]
        by_id = {work["candidate_id"]: work for work in curated_list(curated)}
        notices = [dict(w["publication_notice"], title=w["title"]) for w in by_id.values()
                   if w.get("publication_notice")]
        if notices:
            lab_profile["publication_notices"] = notices
        for record in lab_profile["publication_trajectory"].get("prior_work", []):
            original = by_id[record["candidate_id"]]
            record["work_url"] = _FORMAT["work_link"](original, language == "zh")[1]
            position = original.get("author_position")
            if position:
                record["author_position"] = position
            if bindings:
                for key in ("author_rank", "author_roles", "corresponding_author", "co_corresponding_author"):
                    if key in original:
                        record[key] = original[key]
        for work in lab_profile["important_publications"]:
            source = by_id[work["candidate_id"]]
            if source.get("preprint_date_status") == "conflict":
                work["preprint_date_status"] = "conflict"
        if language == "zh":
            for theme in lab_profile.get("research_themes", []):
                if lab_profile["theme_source"] == "automatic" and theme.get("description", "").startswith("Research cluster centered on"):
                    theme["description"] = "根据已有题录自动归纳，研究主题仍需结合原文复核。"
    if reading_layout == 3 and language == "zh":
        lab_profile["limitations"] = [_FORMAT["translation"](s) for s in lab_profile["limitations"]]
    if bindings and assess_investigation:
        lab_profile["investigation"] = assess(inp, lab_profile, review or {}, sources, resolved,
                                              curated_list(curated), position_signals["signals"])
    _REVIEW["integrate"](lab_profile, position_signals, resolved, language, layout=reading_layout)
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
            review=load("dossier_review.json", optional=True),
            funding_search_log=load("funding_search_log.jsonl", optional=True),
        )
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(f"Invalid profile evidence: {exc}")
    report = build_report(lab_name, pi_name, institution, curated, themes,
                          position_signals, fit_assessment, lab_profile, site_evidence, pub_evidence)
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
