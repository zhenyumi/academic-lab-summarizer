"""Offline triage of a validated snapshot. Advice never changes evidence or eligibility."""
from datetime import date


# Only controlled text and validated integer row references can reach the diagnostic.
# A page, free-text review or source name must never turn into an instruction.
HINTS = {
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


def validate_leads(leads, as_of):
    """Keep one small, private reminder per topic. Never interpolate untrusted values."""
    if not isinstance(leads, list):
        raise ValueError("dossier_review.json leads: expected a list")
    seen = set()
    for number, item in enumerate(leads, 1):
        prefix = f"dossier_review.json leads item {number}: "
        if not isinstance(item, dict) or item.keys() - {"branch", "status", "reason", "next_step", "as_of"}:
            raise ValueError(prefix + "check fields in references/review.md")
        branch = item.get("branch")
        if not isinstance(branch, str) or branch not in HINTS or branch in seen:
            raise ValueError(prefix + "use one entry per branch from references/review.md")
        seen.add(branch)
        if item.get("status") not in ("open", "verified", "exhausted", "blocked"):
            raise ValueError(prefix + "use open, verified, exhausted or blocked")
        when = item.get("as_of", as_of)
        try:
            valid = date.fromisoformat(when).isoformat() == when and when <= as_of
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise ValueError(prefix + "check the date against the observation date")
        for key in ("reason", "next_step"):
            if key in item:
                text = item[key]
                if (not isinstance(text, str) or not text.strip() or not text.isprintable()
                        or len(text) > 240 or any(c in text for c in ("://", "<", ">", "](", "@"))):
                    raise ValueError(prefix + "keep only a short plain public note without links or contacts")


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
        if first("notice", (s for s in signals if s.get("classification_reason") in
                            ("conflicting_evidence", "ambiguous_identity")), "signal_id"):
            yield "notice"
        if first("version", (w for w in works if w.get("preprint_date_status") == "conflict"
                             or w.get("publication_notice", {}).get("kind") == "correction_pending")):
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

    for branch in options():
        if branch not in closed:
            return branch, hints[branch]
    return "finish", ("Compare the brief with the cited originals. Disclose unresolved limits and stop "
                      "unless a new source could change the conclusion.")
