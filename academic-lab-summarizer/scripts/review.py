"""Bind interpretations to public evidence, independently of report layout and row order."""
from datetime import date
from hashlib import sha256
import json

FILE = "dossier_review.json"
PAPER_FIELDS = {"work_id", "article_kind", "access_level", "reading_level", "source_url",
                "locator", "selected", "selection_reason", "publication_overview"}
REVIEWERS = ("agent", "independent", "confirmed")


def require(condition, field, action):
    if not condition:
        raise ValueError(f"{FILE} {field}: {action}")


def plain(value):
    # Reviews use plain text. Links are resolved only from checked evidence.
    return (isinstance(value, str) and bool(value.strip()) and "\n" not in value
            and not any(mark in value for mark in ("](", "<script", "://")))


def catalog(site, curated, funding):
    """Return stable key -> (content stamp, current reference, URL, date-sensitive)."""
    rows = {}

    def add(key, data, ref, url, temporal=False):
        require(key not in rows, "sources", "resolve duplicate evidence identities")
        raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        rows[key] = sha256(raw.encode()).hexdigest(), ref, url, temporal

    # A newly posted closure invalidates older prose about that job even on the same day.
    # Bind to the relevant observation set, independent of ordering or other roles.
    notices = {}
    def posting_id(row):
        return row.get("position_id") or row.get("source_url")

    site = list(site)
    for row in site:
        if row.get("claim_type") == "position_signal":
            notices.setdefault(posting_id(row), []).append(row)
    for row in site:
        if (not row.get("source_url") or not row.get("snippet")
                or row.get("extraction_status") in ("unavailable", "skipped")
                or row.get("evidence_quality") in ("none", "link_text_only")):
            continue
        key = f"site:{row['evidence_id']}"
        data = row
        if row.get("claim_type") == "position_signal":
            data = sorted(notices[posting_id(row)], key=lambda v: v["evidence_id"])
        add(key, data, key, row["source_url"], row.get("claim_type") in
            ("position_signal", "funding_signal", "lab_member", "alumni"))
    for work in curated.get("publications", curated.get("candidates", [])):
        if (not work.get("work_id") or not work.get("source_url")
                or work.get("match_tier") not in ("confirmed", "likely")):
            continue
        keys = ("work_id", "doi", "preprint_doi", "title", "authors", "year", "publication_type",
                "source_url", "full_text_url", "open_access_url", "pdf_url", "abstract_source_url",
                "abstract", "abstract_excerpt", "match_tier", "research_stage",
                "lab_contribution", "author_identity", "match_evidence", "preprint_date")
        add("work:" + work["work_id"], {k: work.get(k) for k in keys},
            f"pub:{work['candidate_id']}", work["source_url"])
    for row in funding or []:
        if row.get("record_id") and row.get("source_url"):
            add("grant:" + str(row["record_id"]), row, None, row["source_url"], True)
    return rows


def template(inputs, sources):
    return {"version": 1, "lab_id": inputs["lab_id"],
            "as_of": inputs.get("as_of") or date.today().isoformat(), "reviewer": "agent",
            "sources": {k: v[0] for k, v in sources.items()},
            "findings": [], "papers": [], "questions": []}


def resolve(review, lab_id, as_of, sources, curated):
    """Reject broken bindings. Preserve superseded interpretations only in private input."""
    result = {"papers": [], "findings": [], "questions": [], "stale": []}
    if review is None:
        return result
    allowed = {"version", "lab_id", "as_of", "reviewer", "sources", "findings", "papers", "questions"}
    require(isinstance(review, dict) and not review.keys() - allowed and
            type(review.get("version")) is int and review["version"] == 1
            and review.get("lab_id") == lab_id, "header", "check v1 fields and lab_id")
    stamps = review.get("sources", {})
    require(isinstance(stamps, dict) and all(isinstance(v, str) for v in stamps.values()),
            "sources", "use stamps from --prepare-dossier-review")

    def meta(item, path):
        when = item.get("as_of", review.get("as_of", ""))
        reviewer = item.get("reviewer", review.get("reviewer", "agent"))
        try:
            valid = when == date.fromisoformat(when).isoformat() and when <= as_of
        except (TypeError, ValueError):
            valid = False
        require(valid and reviewer in REVIEWERS, path, "check reviewer and observation date")
        return {"reviewer": reviewer, "as_of": when}

    meta({}, "header")
    for group in ("papers", "findings", "questions"):
        require(isinstance(review.get(group, []), list), group, "expected a list")
    seen = set()
    for group in ("papers", "findings"):
        for number, item in enumerate(review.get(group, []), 1):
            path = f"{group} item {number}"
            require(isinstance(item, dict), path, "expected an object")
            tag = meta(item, path)
            fields = set(item) - {"reviewer", "as_of"}
            if group == "papers":
                key = item.get("work_id")
                require(not fields - PAPER_FIELDS and plain(key) and key not in seen, path,
                        "supply one reading per stable work_id")
                seen.add(key)
                keys = ["work:" + key]
            else:
                keys = item.get("refs")
                require(not fields - {"title", "finding", "interpretation", "limitations", "follow_up",
                                      "refs", "highlight", "time_sensitive", "kind"}, path,
                        "unknown finding field; facts and counts belong in source records")
                require(isinstance(keys, list) and keys and all(plain(k) for k in keys), path,
                        "supply source keys in refs or move the item to questions")
                require(all(plain(item.get(k)) for k in ("title", "finding"))
                        and all(plain(item[k]) for k in ("interpretation", "limitations", "follow_up") if k in item)
                        and all(type(item[k]) is bool for k in ("highlight", "time_sensitive") if k in item),
                        path, "use plain text and boolean flags")
                kind = item.get("kind", "observation")
                require(kind in ("observation", "inference", "conflict") and
                        (kind != "conflict" or len(set(keys)) > 1) and
                        (kind == "observation" or item.get("limitations")) and
                        (kind != "inference" or item.get("interpretation")),
                        path, "explain uncertainties and cite both sides of a conflict")
            require(all(k in stamps for k in keys), path, "unbound citation; check source keys")
            if any(k not in sources or stamps[k] != sources[k][0] or
                   ((sources[k][3] or item.get("time_sensitive")) and tag["as_of"] != as_of)
                   for k in keys):
                result["stale"].append(path)
                continue
            if group == "papers":
                work = next(w for w in curated.get("publications", curated.get("candidates", []))
                            if w.get("work_id") == key)
                urls = {work.get(k) for k in ("source_url", "full_text_url", "open_access_url", "pdf_url", "abstract_source_url")}
                if work.get("doi"):
                    urls.add("https://doi.org/" + work["doi"])
                require("source_url" not in item or item["source_url"] in urls, path,
                        "link a URL recorded for this work")
                result[group].append({k: item[k] for k in fields})
            else:
                finding = {k: item[k] for k in fields - {"refs", "time_sensitive"}}
                finding.update(tag, kind=kind, evidence_refs=list(dict.fromkeys(
                    sources[k][1] for k in keys if sources[k][1])),
                    urls=list(dict.fromkeys(sources[k][2] for k in keys)))
                result[group].append(finding)
    for number, item in enumerate(review.get("questions", []), 1):
        path = f"questions item {number}"
        require(isinstance(item, dict) and not set(item) - {"question", "reason", "next_step"}
                and all(plain(item.get(k)) for k in ("question", "reason"))
                and ("next_step" not in item or plain(item["next_step"])), path,
                "record a question, reason and optional next_step")
        result["questions"].append(item)
    return result


def integrate(profile, positions, resolved, language):
    """Render a single conservative projection shared by the report and the index."""
    zh = language == "zh"
    profile["report_language"] = language
    profile["findings"] = resolved["findings"]
    profile["pending_review"] = resolved["stale"]
    profile["open_questions"] = resolved["questions"]
    if resolved["stale"]:
        profile["limitations"].append("部分复核所依据的证据已变化，旧判断未计入本次结论。" if zh else
                                      "Some reviews require rechecking. Superseded claims were omitted.")
    prompts = [f["follow_up"] for f in resolved["findings"] if f.get("follow_up")]
    prompts += [" — ".join(q[k] for k in ("question", "reason", "next_step") if k in q) for q in resolved["questions"]]
    profile["follow_up_questions"] = list(dict.fromkeys(prompts + profile["follow_up_questions"]))
    brief = profile["brief"] = []

    def add(label, text, refs=()):
        brief.append({"label": label, "text": text, "evidence_refs": list(refs)})

    for row in resolved["findings"]:
        if row.get("highlight", True):
            add(row["title"], describe(row, zh), row["evidence_refs"])
    if resolved["stale"]:
        add("待复核" if zh else "Review pending",
            "证据已变化，旧判断已排除。" if zh else "Changed evidence. Prior interpretations omitted.")
    themes = profile.get("research_themes") or []
    for topic in themes[:1]:
        title = topic.get("theme") or ""
        if title and "pending review" not in title.casefold():
            label = "研究方向" if zh else "Research"
            if profile.get("theme_source") == "automatic":
                label = "候选主题 · 待复核" if zh else "Suggested theme · unreviewed"
            add(label, title, topic["evidence_refs"])
    count = profile["confirmed_publication_count"]
    coverage = profile["publication_coverage"]
    status = ("已覆盖指定范围" if coverage == "complete" else "检索覆盖不完整") if zh else (
        "checked scope complete" if coverage == "complete" else "coverage incomplete")
    add("成果" if zh else "Works",
        (f"已核实 {count} 项 · {status}。署名不能证明独立主导。" if zh else
         f"{count} verified in supplied records · {status}. Authorship alone cannot establish leadership."))
    for item in profile["important_publications"]:
        overview = item["publication_overview"]
        key = overview.get("thesis") or overview.get("key_finding")
        if key and item.get("reading_level") not in (None, "unreviewed", "metadata_only"):
            detail = [key, overview.get("limitations"), item.get("locator")]
            add(item["title"], " · ".join(x for x in detail if x), item["evidence_refs"])
    refs = list(dict.fromkeys(ref for row in positions["signals"] for ref in row["evidence_refs"]))
    add("招聘" if zh else "Positions", positions.get("summary_zh" if zh else "summary") or positions.get("summary") or
        ("当前空缺未核实" if zh else "Current vacancies unverified."), refs)
    fund = profile["funding_summary"]
    add("经费" if zh else "Funding", fund.get("summary_zh" if zh else "summary") or fund.get("summary") or
        ("在研项目未核实" if zh else "Current awards unverified."))
    if prompts:
        add("待确认" if zh else "Follow-up", prompts[0])


def describe(row, zh):
    values = [row["finding"]]
    if row["kind"] == "conflict":
        values.insert(0, "来源冲突" if zh else "Conflicting sources")
    if row.get("interpretation"):
        values.append(("解读 · " if zh else "Interpretation · ") + row["interpretation"])
    if row.get("limitations"):
        values.append(("局限 · " if zh else "Limit · ") + row["limitations"])
    return " — ".join(values)
