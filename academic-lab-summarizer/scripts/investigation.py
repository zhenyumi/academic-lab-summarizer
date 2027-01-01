"""Review the requested scope separately from technical checks and search coverage."""
from datetime import date


# Only controlled text and validated integer row references can reach the diagnostic.
# A page, free-text review or source name must never turn into an instruction.
HINTS = {
    "research": "Compare stated projects with dated work. Separate plans, current results and training work.",
    "review": "Use --prepare-dossier-review to see current source stamps. Recheck every affected claim "
              "against the original before updating its stamp. Keep unsupported claims out.",
    "conflict": "Compare the disputed claim with the dated originals. Check whether both describe the same "
                "object and period. Cite both sides if neither supersedes the other.",
    "notice": "Read the original requisition for the role. Look for a later closure, deadline or funding "
              "condition. Record notice_review and separate advertised from remaining places. Never apply.",
    "scope": "Check an unexamined institutional bibliography or field repository against the dated author "
             "record. Keep skipped or failed sources as gaps and log work lookups separately.",
    "identity": "Compare an uncertain byline with the author's institutional record. Look for a namesake or "
                "contradictory identifier before granting PI credit. Leave ambiguous matches excluded.",
    "origin": "Compare the earliest version and contribution statement with the dated appointment. "
              "Record research_stage and lab_contribution separately. A recent byline can be training work.",
    "version": "Check the original preprint history and publisher version link for a revision or correction. "
               "Record the earliest supported date and its source. Preserve unresolved discrepancies.",
    "reading": "Test a representative claim against the cited result and its limitations. Use an open copy "
               "or a complete abstract. Record actual reading_level and locator, or leave the claim open.",
    "funding": "Check the award ID against a public funder record for recipient, role and end date. "
               "Keep acknowledgments separate from current support and hiring.",
    "career": "Check a dated appointment or training record against the institutional biography. "
              "Preserve date precision and require explicit evidence of supervision.",
    "team": "Compare the current roster with dated alumni or institutional profiles. "
            "Keep unresolved affiliations separate from current membership.",
    "methods": "Read the methods and facility credits for who actually performed the work. "
               "Record ownership only with a supporting quote.",
    "question": "Take the most consequential unresolved question. Test it against a distinct primary "
                "source or state why the answer remains unknown.",
}
INDEXES = {"pubmed": "PubMed", "openalex": "OpenAlex", "semantic_scholar": "Semantic Scholar",
           "biorxiv": "bioRxiv"}
UNAVAILABLE = ("skipped", "rate_limited", "timeout", "error")

# The full brief has defaults, not quotas. A focused task can choose any relevant
# branches, including new questions. These labels also keep private reminders out of exports.
DEFAULT_SCOPE = ("career", "research", "scope", "reading", "methods", "team", "funding", "notice")
TOPICS = {
    "career": ("Career", "学术经历", "career"), "research": ("Research", "研究方向", "trajectory"),
    "scope": ("Publication search", "论文检索", "coverage"), "reading": ("Paper review", "代表作", "trajectory"),
    "team": ("People", "团队与去向", "team"), "methods": ("Methods", "技术归属", "methods"),
    "funding": ("Funding", "资助", "funding"), "notice": ("Openings", "招聘", "positions"),
    "identity": ("Authorship", "作者身份", "trajectory"), "version": ("Versions", "论文版本", "trajectory"),
    "origin": ("Project origin", "项目归属", "trajectory"), "conflict": ("Conflict", "证据冲突", "coverage"),
    "question": ("Follow-up", "补充问题", "coverage"), "review": ("Review", "复核", "coverage"),
}
STATES = {"open": ("Unfinished", "未完成"), "verified": ("Verified", "已核实"),
          "exhausted": ("Checked within scope", "已充分查找"), "blocked": ("Limited access", "受限")}


def validate_leads(leads, as_of):
    """Keep one small, private reminder per topic. Never interpolate untrusted values."""
    if not isinstance(leads, list):
        raise ValueError("dossier_review.json leads: expected a list")
    seen = set()
    for number, item in enumerate(leads, 1):
        prefix = f"dossier_review.json leads item {number}: "
        if not isinstance(item, dict) or item.keys() - {
                "branch", "status", "reason", "next_step", "as_of", "public_note", "refs"}:
            raise ValueError(prefix + "check fields in references/review.md")
        branch = item.get("branch")
        if not isinstance(branch, str) or branch not in HINTS or branch in seen:
            raise ValueError(prefix + "use one entry per branch from references/review.md")
        seen.add(branch)
        if not isinstance(item.get("status"), str) or item["status"] not in STATES:
            raise ValueError(prefix + "use open, verified, exhausted or blocked")
        when = item.get("as_of", as_of)
        try:
            valid = date.fromisoformat(when).isoformat() == when and when <= as_of
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise ValueError(prefix + "check the date against the observation date")
        refs = item.get("refs", [])
        if (not isinstance(refs, list) or not all(isinstance(k, str) and k for k in refs)
                or (refs and "public_note" not in item)):
            raise ValueError(prefix + "cite source keys with a public_note")
        if item["status"] == "verified" and "public_note" in item and not refs:
            raise ValueError(prefix + "a verified public answer needs refs")
        for key in ("reason", "next_step", "public_note"):
            if key in item:
                text = item[key]
                if (not isinstance(text, str) or not text.strip() or not text.isprintable()
                        or len(text) > 240 or any(c in text for c in ("://", "<", ">", "](", "@"))):
                    raise ValueError(prefix + "keep only a short plain public note without links or contacts")


def _version_disputed(work):
    return (work.get("preprint_date_status") == "conflict" or
            work.get("publication_notice", {}).get("kind") == "correction_pending")


def _notice_disputed(signal):
    return signal.get("classification_reason") in ("conflicting_evidence", "ambiguous_identity", "conflicting_deadlines")


def assess(inputs, profile, review, sources, resolved, works=(), signals=()):
    """Project only explicit public dispositions. A private 'closed' hint proves nothing."""
    scope = inputs.get("investigation_scope", list(DEFAULT_SCOPE))
    if (not isinstance(scope, list) or not scope or
            any(not isinstance(k, str) or k not in TOPICS for k in scope) or len(set(scope)) != len(scope)):
        raise ValueError("lab_summary_input.json: choose distinct investigation_scope branches from references/review.md")
    zh = inputs.get("report_language") == "zh"
    leads = {item["branch"]: item for item in review.get("leads", [])}
    # A live lead beyond the initial request must be resolved or scoped out by
    # the reviewer. It cannot silently disappear because a narrow task was chosen.
    topics = dict.fromkeys(scope)
    topics.update((k, None) for k, v in leads.items() if v["status"] == "open" or "public_note" in v)
    stamps = review.get("sources", {})
    # Absence claims also depend on added records, even when an old citation
    # still matches. Do not silently re-approve a changed set of evidence.
    changed = (any("public_note" in item for item in leads.values()) and
               stamps != {key: value[0] for key, value in sources.items()})
    if resolved["stale"] or changed:
        topics["review"] = None
    conflicts = set()
    if any(f["kind"] == "conflict" for f in resolved["findings"]):
        conflicts.add("conflict")
    if topics.keys() & {"scope", "reading", "research", "origin", "version"} and any(map(_version_disputed, works)):
        conflicts.add("version")
    if "notice" in topics and any(map(_notice_disputed, signals)):
        conflicts.add("notice")
    topics.update(dict.fromkeys(sorted(conflicts)))
    readings = {"work:" + r["work_id"] for r in resolved["papers"]
                if r.get("reading_level") in ("abstract", "partial_text", "full_text")}
    rows = []
    for key in topics:
        item = leads.get(key, {})
        state, note = item.get("status", "open"), item.get("public_note", "")
        refs = item.get("refs", [])
        if any(r not in stamps for r in refs):
            raise ValueError("dossier_review.json leads: check refs against the prepared source keys")
        stale = changed or item.get("as_of", review.get("as_of")) != profile["as_of"]
        if stale or not note or (key == "review" and resolved["stale"]):
            state, note, refs = "open", "", []
        if state in ("verified", "exhausted"):
            # A verified individual work or award does not certify an entire search.
            if ((key == "scope" and profile["publication_coverage"] != "complete") or
                    (key == "reading" and state == "verified" and not readings.intersection(refs)) or
                    (key == "funding" and state == "exhausted" and
                     profile["funding_summary"]["search_coverage"] != "complete") or
                    (key in conflicts and state == "verified")):
                state, note, refs = "open", "", []
        rows.append(dict(branch=key, status=state, label=TOPICS[key][zh], section=TOPICS[key][2],
                         caption=STATES[state][zh], text=note,
                         evidence_refs=list(dict.fromkeys(sources[r][1] for r in refs))))
    pending = [r for r in rows if r["status"] == "open"]
    blocked = [r for r in rows if r["status"] == "blocked"]
    if not sources or inputs.get("identity_status", "verified") != "verified":
        status, text = "failed", ("缺少可核实的调查基础。" if zh else "No verified basis for this investigation.")
    elif not pending and "identity_status" not in inputs:
        status, text = "interim", ("阶段性调查，需确认课题组身份" if zh else "Interim · confirm group identity")
    elif pending:
        status, text = "interim", ("阶段性调查，待核查" if zh else "Interim · still to check")
    elif blocked:
        status, text = "limited", ("有限调查，访问受限" if zh else "Limited · access constraints")
    else:
        status, text = "complete", ("已完成指定范围调查" if zh else "Reviewed within the stated scope")
    if status != "failed" and (pending or "identity_status" in inputs):
        def labels(items):
            return ("、" if zh else ", ").join(r["label"] for r in items)

        text += " · " + labels(pending or blocked or rows)
        if pending and blocked:
            text += ("。访问受限 · " if zh else ". Limited access · ") + labels(blocked)
    return {"status": status, "summary": text, "items": rows}


def _scope_hint(sources):
    """Use the latest author search in scope, independently of a successful work lookup."""
    primary = {s["source"]: s for s in sources if s.get("tier") == 1 and s.get("source") in INDEXES}
    for key, label in INDEXES.items():
        if key not in primary:
            continue
        row = primary[key]
        if row.get("author_search_outcome", "not_activated") != "not_activated":
            continue
        if row.get("work_lookup_outcome") in UNAVAILABLE or row.get("outcome") in UNAVAILABLE:
            continue
        return (f"Check the verified PI in {label} across the report window and relevant affiliations. "
                "Log the author search separately. A work lookup or imported paper cannot establish coverage.")
    return HINTS["scope"]


def recommend(profile, works, signals, review):
    """Return one advisory branch and action. Do not print or retain the private notes."""
    today = profile["as_of"]
    leads = review.get("leads", [])
    closed = {item["branch"] for item in leads if item["status"] == "blocked" or (
        item["status"] in ("verified", "exhausted") and item.get("as_of", review.get("as_of", today)) == today)}
    hints = dict(HINTS)
    hints["scope"] = _scope_hint(profile.get("publication_sources", []))
    funding = profile.get("funding_summary", {})
    if any(s["outcome"] in ("failed", "privacy_skipped", "rate_limited") for s in funding.get("sources", [])):
        hints["funding"] = ("Leave the unavailable registry alone. Compare any award ID with a separate "
                            "public institutional award notice. Keep the search gap explicit.")
    elif not funding.get("has_any_funding"):
        hints["funding"] = ("Check a relevant public registry for the PI and institution. Record the "
                            "window and outcome. An unsearched source cannot support a zero count.")

    if not signals:
        hints["notice"] = ("Check the institution's public vacancies for a dated group-specific notice. "
                           "A missing posting leaves current availability unknown.")

    def first(branch, rows, field="candidate_id"):
        """Point to the local row without repeating its title, URL, or free-text notes."""
        item = next(rows, None)
        if item is None:
            return False
        number = item.get(field)
        if type(number) is int and number > 0:
            hints[branch] = f"See {field} {number}. " + hints[branch]
        return True

    # A closed search path cannot clear a stale review of changed evidence.
    if profile.get("pending_review"):
        return "review", hints["review"]

    def options():
        for item in leads:
            if item["status"] == "open":
                yield item["branch"]
        if any(f.get("kind") == "conflict" for f in profile.get("findings", [])):
            yield "conflict"
        if first("notice", filter(_notice_disputed, signals), "signal_id"):
            yield "notice"
        if first("version", filter(_version_disputed, works)):
            yield "version"
        if profile.get("publication_coverage") != "complete":
            yield "scope"
        uncertain = [w for w in works if w.get("match_tier") == "ambiguous"]
        if first("identity", (w for w in uncertain if w.get("author_identity") != "confirmed")):
            yield "identity"
        if first("origin", (w for w in uncertain if w.get("author_identity") == "confirmed")):
            yield "origin"
        eligible = [w for w in works if w.get("match_tier") in ("confirmed", "likely")]
        if first("version", (w for w in eligible if w.get("preprint_date_status") in ("year_only", "unknown"))):
            yield "version"
        if first("origin", (w for w in eligible if w.get("research_stage", "unknown") == "unknown"
                            or w.get("lab_contribution", "unknown") == "unknown")):
            yield "origin"
        if first("notice", (s for s in signals if s.get("application_status") in
                            ("unknown", "rolling", "conditional")), "signal_id"):
            yield "notice"
        if funding.get("unknown_grants") or (funding.get("has_any_funding")
                                              and funding.get("search_coverage") != "complete"):
            yield "funding"
        if profile.get("open_questions"):
            yield "question"
        if first("reading", (p for p in profile.get("important_publications", [])
                             if p.get("evidence_gaps") or p.get("reading_level") in ("unreviewed", "metadata_only"))):
            yield "reading"
        if any(m.get("ownership") == "unknown" for m in profile.get("methods_and_models", {}).get("items", [])):
            yield "methods"
        if not profile.get("pi_career") or any(c.get("issues") for c in profile["pi_career"]):
            yield "career"
        team = profile.get("team_summary", {})
        if team.get("unresolved_people") or not team.get("total_current_observed"):
            yield "team"
        if funding.get("search_coverage") != "complete":
            yield "funding"
        if not signals:
            yield "notice"

    assessment = profile.get("investigation")
    if assessment and assessment["status"] == "failed":
        return "review", "Verify the official group identity and obtain reliable public evidence before delivery."
    unfinished = [r["branch"] for r in assessment["items"] if r["status"] == "open"] if assessment else None
    if unfinished and "review" in unfinished:
        return "review", hints["review"]
    if assessment and not unfinished and assessment["status"] == "interim":
        return "review", "Confirm the PI and institution in the official record before setting identity_status."
    for branch in options():
        if branch not in closed and (unfinished is None or branch in unfinished):
            return branch, hints[branch]
    if unfinished:
        for branch in unfinished:
            if branch not in closed:
                return branch, hints[branch]
        return "review", ("Review the unresolved scope. Check dates, evidence and public notes. "
                           "Keep blocked paths closed unless access changes.")
    return "finish", ("Compare the brief with the cited originals. Disclose unresolved limits and stop "
                      "unless a new source could change the conclusion.")
