"""Curate publication evidence in memory. The author chooses what to discuss."""
from datetime import date
import re
from urllib.parse import unquote, urlsplit

from privacy import safe_public_url
from publication_searches import reconcile
from publication_versions import bind_version_evidence, date_range, normalize_doi, timing, version_groups, version_id

KINDS = ("unknown", "preprint", "peer_reviewed")
HISTORY = ("phd", "postdoc", "previous_lab")
ROLES = ("led", "co_led", "collaboration")
IDENTIFIERS = ("orcid_match", "author_id_match")


def _validate(row, as_of):
    authors = row.get("authors")
    if (not isinstance(row.get("title"), str) or not row["title"].strip()
            or not isinstance(row.get("source_id"), str) or not row["source_id"].strip()
            or not safe_public_url(row.get("source_url"))
            or row.get("source_validation_status") not in ("verified", "unverified", "unavailable", "mismatch")
            or not isinstance(authors, list) or any(not isinstance(a, str) or not a.strip() for a in authors)
            or not isinstance(row.get("match_evidence"), dict)
            or row.get("publication_type") not in KINDS or type(row.get("year")) is not int
            or row.get("research_stage", "unknown") not in (*HISTORY, "current_lab", "cross_stage", "unknown")
            or row.get("lab_contribution", "unknown") not in (*ROLES, "none", "unknown")):
        raise ValueError("Check publication source, verification status, byline, year and attribution")
    for key in ("year", "preprint_date", "online_date", "metadata_date"):
        if key in row and date_range(row[key], key)[0] > as_of:
            raise ValueError(f"Publication {key} postdates as_of")
    url = urlsplit(row["source_url"])
    if row.get("doi") and url.hostname in ("doi.org", "dx.doi.org"):
        if normalize_doi(row["doi"]) != normalize_doi(unquote(url.path[1:])):
            raise ValueError("Publication DOI does not match the source URL")


_ROLE_FLAGS = {
    "co_first": "co_first_author", "equal_contribution": "equal_contribution",
    "corresponding": "corresponding_author", "co_corresponding": "co_corresponding_author",
}


def _author_roles(records):
    """Keep only explicit PI credits, in a stable order independent of the source."""
    roles, denied = set(), set()
    for record in records:
        for source in (record, record["match_evidence"]):
            stated = source.get("author_roles", [])
            if not isinstance(stated, list) or any(
                    not isinstance(r, str) or r not in _ROLE_FLAGS for r in stated):
                raise ValueError("author_roles must list documented authorship roles")
            roles.update(stated)
            for role, flag in _ROLE_FLAGS.items():
                if source.get(flag) is False:
                    denied.add(role)
                if source.get(flag) is True or source.get("author_position") == role:
                    roles.add(role)
    if roles & denied or ("co_corresponding" in roles and "corresponding" in denied):
        raise ValueError("Conflicting authorship credits. Check the byline and author notes.")
    return [role for role in _ROLE_FLAGS if role in roles]


def _name_key(name):
    if not isinstance(name, str):
        return ()
    if "," in name:
        family, given = name.split(",", 1)
        name = given + " " + family
    return tuple(re.findall(r"[^\W_]+", name.casefold()))


def _pi_indices(authors, pi_name):
    key = _name_key(pi_name)
    if len(key) < 2:
        return []
    return [i for i, name in enumerate(authors) if _name_key(name) == key]


def _identifier_match(evidence):
    return any(evidence.get(key) is True or evidence.get(key) == "confirmed" for key in IDENTIFIERS)


def _pi_possible(row, pi_name):
    """Do not rule out the PI if a full name, verified alias, ID or compatible initials occur."""
    me = row["match_evidence"]
    if _identifier_match(me):
        return True
    key = _name_key(pi_name)
    authors = row.get("authors", [])
    if len(key) < 2 or _pi_indices(authors, me.get("verified_alias")):
        return True
    for author in authors:
        name = _name_key(author)
        if not name or name == key or name == (key[-1],):
            return True
        if len(name) > 1:
            given, surname = name[0], name[-1]
            if given == key[-1]:  # family name followed by initials, no comma
                given, surname = surname, given
            if (surname == key[-1] and given[0] == key[0][0]
                    and (len(given) == 1 or len(key[0]) == 1 or given == key[0])):
                return True
    return False


def _pi_absent(row, pi_name):
    me = row["match_evidence"]
    return (me.get("authors_complete") is True and not me.get("authors_truncated")
            and bool(row.get("authors")) and not _pi_possible(row, pi_name))


def _pi_author_rank(authors, pi_name, match_evidence):
    """Return one-based byline order. Shared credit cannot determine numeric rank."""
    rank = match_evidence.get("author_rank")
    if rank is not None and (type(rank) is not int or rank < 1):
        raise ValueError("author_rank must be a positive integer")
    indices = _pi_indices(authors, pi_name) or _pi_indices(authors, match_evidence.get("verified_alias"))
    if len(indices) != 1 or match_evidence.get("authors_truncated"):
        return rank
    if rank is not None and rank != indices[0] + 1:
        raise ValueError("author_rank disagrees with the author list")
    return indices[0] + 1


def _byline(rows, pi):
    """An equal-contribution note does not establish shared first authorship."""
    ranks = {_pi_author_rank(r["authors"], pi, r["match_evidence"]) for r in rows}
    ranks.discard(None)
    if len(ranks) > 1:
        raise ValueError("Conflicting PI ranks on the same version")
    fields = {"author_roles": _author_roles(rows)}
    if ranks:
        fields["author_rank"] = ranks.pop()
    return fields


def _team(row, lab):
    """Credit the team without PI authorship only on one complete observation."""
    ev = row["match_evidence"]
    quote = ev.get("team_contribution_quote")
    return (row.get("reviewed") is True and _pi_absent(row, lab["pi_name"])
            and row.get("research_stage") == "current_lab" and row.get("lab_contribution") in ROLES
            and safe_public_url(ev.get("team_contribution_url")) and isinstance(quote, str) and bool(quote.strip()))


def _identity(row, pi):
    ev = row["match_evidence"]
    if _identifier_match(ev) or len(_pi_indices(row["authors"], ev.get("verified_alias"))) == 1:
        return True
    return (len(_pi_indices(row["authors"], pi)) == 1 and ev.get("pi_name_match") != "partial"
            and (ev.get("affiliation_match") in ("confirmed", "likely")
                 or ev.get("lab_page_overlap") is True or ev.get("coauthor_overlap") is True))


def _curate_group(key, group, lab, as_of):
    pi = lab["pi_name"]
    # Choose one primary observation. Do not assemble a positive attribution
    # from identity in one record and a research claim in another.
    def priority(row):
        ev = row["match_evidence"]
        return (row["source_validation_status"] == "verified", KINDS.index(row["publication_type"]),
                _team(row, lab), _identity(row, pi), ev.get("affiliation_match") == "confirmed",
                ev.get("topic_overlap") is True or ev.get("lab_page_overlap") is True,
                row.get("lab_contribution") in ROLES, row["source_db"], row["source_id"], row["candidate_id"])

    primary = max(group, key=priority)
    work = {field: primary[field] for field in (
        "candidate_id", "source_id", "source_db", "source_validation_status", "year", "publication_type",
        "authors", "title", "online_date", "research_stage", "lab_contribution") if field in primary}
    work.update(work_id=key, source_candidate_ids=sorted(r["candidate_id"] for r in group),
                match_tier="rejected", author_identity="rejected")
    bind_version_evidence(group, work, as_of)
    if any(r["source_validation_status"] == "mismatch" for r in group):
        work.pop("resources", None)
        work["source_validation_status"] = "mismatch"
        return work
    if work["source_validation_status"] != "verified":
        work.update(match_tier="ambiguous", author_identity="ambiguous")
        return work
    work.update({field: primary[field] for field in (
        "source_url", "doi", "match_evidence", "venue", "abstract", "published_doi") if field in primary})
    if (("publication_notice" in work and work["publication_notice"]["kind"] != "corrected")
            or any(r.get("match_tier") == "rejected" for r in group)):
        return work
    verified = [r for r in group if r["source_validation_status"] == "verified"]
    same = [r for r in verified if version_id(r) == version_id(primary)]
    when = timing(work, lab)
    historical = (when == "before" or any(r.get("research_stage") in HISTORY or r.get("lab_contribution") == "none"
                                          or timing(r, lab) == "before" for r in same))
    if not historical and _team(primary, lab) and not any(_pi_possible(r, pi) for r in same):
        work["team_only"] = True
        return work
    if any(_pi_absent(r, pi) or any(r["match_evidence"].get(field) in (False, "rejected", "mismatch")
                                   for field in ("pi_name_match", *IDENTIFIERS)) for r in group):
        return work
    if not historical and (when == "cross_stage" or any(
            r.get("research_stage") in (*HISTORY, "cross_stage") for r in verified)):
        work["research_stage"] = "cross_stage"
    if not _identity(primary, pi):
        work.update(match_tier="ambiguous", author_identity="ambiguous")
        return work
    work.update(author_identity="confirmed", **_byline([r for r in same if _identity(r, pi)], pi))
    if historical:
        work["match_tier"] = "historical"
        return work
    work["match_tier"] = "ambiguous"
    if ((when == "uncertain" or work.get("research_stage") == "cross_stage")
            and work.get("lab_contribution") not in ROLES):
        return work
    ev = primary["match_evidence"]
    if ev.get("topic_overlap") is True or ev.get("lab_page_overlap") is True:
        work["match_tier"] = "confirmed" if ev.get("affiliation_match") == "confirmed" else "likely"
    return work


def curate(lab, candidates, log):
    """Return all tiers, including rejected leads. Only confirmed or team_only works support current output."""
    as_of = date.fromisoformat(lab["as_of"])
    if lab.get("current_lab_start") and date_range(lab["current_lab_start"], "current_lab_start")[0] > as_of:
        raise ValueError("Current group start postdates as_of")
    for row in candidates:
        _validate(row, as_of)
    reconcile(candidates, log, as_of)
    return [_curate_group(key, group, lab, as_of) for key, group in sorted(version_groups(candidates).items())]
