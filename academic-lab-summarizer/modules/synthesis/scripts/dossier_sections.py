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


def authorship_label(item, zh=False):
    """Show byline order and documented credits once each in both reading views."""
    rank = item.get("author_rank")
    roles = set(item.get("author_roles", ()))
    roles.add(item.get("author_position"))
    if item.get("co_corresponding_author") is True:
        roles.add("co_corresponding")
    if item.get("corresponding_author") is True:
        roles.add("corresponding")
    if "co_corresponding" in roles:
        roles.discard("corresponding")
    if "co_first" in roles:
        roles.difference_update(("first", "middle", "last"))
    labels = {
        "first": ("First author", "第一作者"), "middle": ("Middle author", "中间作者"),
        "last": ("Last author", "末位作者"), "co_first": ("Co-first author", "共同第一作者"),
        "equal_contribution": ("Equal contribution", "同等贡献"),
        "corresponding": ("Corresponding author", "通讯作者"),
        "co_corresponding": ("Co-corresponding author", "共同通讯作者"),
    }
    parts = [label[zh] for role, label in labels.items() if role in roles]
    if rank and not (rank == 1 and "first" in roles):
        parts.append(f"署名第 {rank} 位" if zh else f"Byline position {rank}")
    return join(*parts)


def sections(profile, positions):
    result = {}
    modern = profile.get("reading_layout") == 3
    zh = profile.get("report_language") == "zh"

    def section(key, title, empty):
        rows = []
        empty = ZH.get(empty, empty) if zh else empty
        result[key] = (title, rows, empty)

        def add(label, details="", refs=(), urls=()):
            if zh:
                label = translation(label) if modern else ZH.get(label, label)
                details = translation(details) if modern else ZH.get(details, details)
            rows.append((label, details, list(refs), list(filter(None, map(web_url, urls)))))
        return add

    if profile.get("brief"):
        add = section("brief", "At a glance", "")
        for item in profile["brief"]:
            add(item["label"], item["text"], item["evidence_refs"])
    if profile.get("findings"):
        zh = profile.get("report_language") == "zh"
        add = section("findings", "Reviewed findings", "")
        for row in profile["findings"]:
            add(row["title"], join(ZH.get(row["kind"], row["kind"]) if zh else row["kind"], row["finding"],
                ("解读 · " if zh else "Interpretation · ") + row["interpretation"] if row.get("interpretation") else "",
                ("局限 · " if zh else "Limit · ") + row["limitations"] if row.get("limitations") else "",
                ZH.get(row["reviewer"], row["reviewer"]) if zh else row["reviewer"], row["as_of"]), row["evidence_refs"], row["urls"])

    add = section("coverage", "Evidence coverage", "")
    coverage = profile.get("publication_coverage", "unverified")
    window = profile.get("publication_window") or []
    add("Publications", join(coverage, "–".join(map(str, window)),
        "Current-group output remains unknown." if coverage != "complete"
        and not (profile.get("confirmed_publication_count") or profile.get("likely_publication_count")) else ""))
    for item in profile.get("publication_notices", []):
        kind = {"correction_pending": ("Correction pending", "更正待核"), "corrected": ("Corrected", "已核对更正版"),
                "retracted": ("Retracted", "已撤稿"), "withdrawn": ("Withdrawn", "已撤回")}[item["kind"]][zh]
        add(join(kind, item["date"]), item["title"], urls=[item["source_url"]])
    for item in profile.get("publication_sources", []):
        if item.get("activated") or item.get("outcome") == "skipped":
            if modern:
                status = item.get("outcome", "unknown").replace("_", " ")
                detail = [status, ("记录 " if zh else "Records ") + str(item.get("candidates", 0))]
                scope = item.get("author_search_outcome")
                if scope:
                    detail.append(("作者检索　" + translation(scope.replace("_", " ")) if zh else
                                   "Author search — " + scope.replace("_", " ")))
                if scope == "success" and item.get("scope_complete") is False:
                    detail.append("作者范围未查完" if zh else "Author scope incomplete")
                if item.get("discovery_searches"):
                    detail.append(("线索检索 " if zh else "Discovery searches ") + str(item["discovery_searches"]))
                if item.get("work_lookups"):
                    detail.append(("单篇查询 " if zh else "Work lookups ") + str(item["work_lookups"]))
                add(item["source"].replace("_", " ").title(), join(*detail))
            else:
                add(item["source"], join(item.get("outcome"), f'Records retrieved {item.get("candidates", 0)}'))
    context = profile.get("discipline_context", {})
    for guide in ([] if modern else context.get("guides", [])):
        add(f'{guide["id"]} v{guide["version"]}', guide.get("reason"))
    for warning in context.get("warnings", []):
        add("Guide selection", warning)

    trajectory = profile.get("publication_trajectory") or {}
    add = section("career", "PI career and earlier work", "No training or previous appointments verified.")
    for item in profile.get("pi_career", []):
        mentor = (("导师　" if modern and zh else "Mentor ") + item["mentor"]) if item.get("mentor") else ""
        add(join(period(item), item["stage"], item.get("role")),
            join(item.get("institution"), item.get("lab"), mentor, item.get("focus"), *item.get("issues", [])),
            item.get("evidence_refs", []))
    for item in trajectory.get("prior_work", []):
        preprint = join(item.get("preprint_date"), item.get("preprint_doi"))
        if modern:
            role = item.get("author_position", "")
            if profile.get("evidence_version") or "author_rank" in item or "author_roles" in item:
                role = authorship_label(item, zh)
            elif zh:
                role = {"first": "第一作者", "last": "末位作者", "middle": "中间作者",
                        "co_first": "共同第一作者", "corresponding": "通讯作者"}.get(role, role)
            add(join(item.get("year"), item.get("research_stage"), item["title"]),
                join(role, ("预印本　" if zh else "Preprint — ") + preprint if preprint else ""),
                urls=list(dict.fromkeys((item.get("work_url"), item.get("source_url")))))
            continue
        add(join(item.get("year"), item.get("research_stage"), item["title"]),
            join(f'Current group contribution — {item.get("lab_contribution") or "unknown"}',
                 f"Preprint — {preprint}" if preprint else ""), urls=[item.get("source_url")])

    add = section("trajectory", "Current group research over time", "No attributable work in the available records.")
    if trajectory.get("total_confirmed_likely"):
        roles = trajectory.get("contribution_counts", {})
        if not modern:
            add("Project contributions", join(*(f'{k.replace("_", " ")} {v}' for k, v in roles.items())))
            add("Last or corresponding author",
            f'{trajectory.get("senior_author_count", 0)} of {trajectory["total_confirmed_likely"]} papers. '
            "Author order alone cannot establish leadership.")
        for item in trajectory.get("evolution", []):
            count = item["count"]
            amount = (f"{count} 项" if zh else f"{count} " + ("work" if count == 1 else "works"))
            add(join(item["year"], amount if modern else f'{count} work(s)'), join(*item["themes"]), item["evidence_refs"])

    for item in trajectory.get("team_only", []):
        add(join("Team work without PI authorship · excluded from PI totals", item.get("year"), item["title"]),
            join(item.get("lab_contribution"), item.get("quote")), urls=[item.get("source_url")])

    team = profile.get("team_summary") or {}
    add = section("team", "Team and alumni", "No verified roster available.")
    if team.get("alumni"):
        add("Documented destinations", (f'{team["alumni_destinations_known"]} / {len(team["alumni"])} 位已列校友'
            if modern and zh else f'{team["alumni_destinations_known"]} of {len(team["alumni"])} observed alumni'))
    for group, label in (("members", "Current"), ("alumni", "Former"), ("unresolved_people", "Conflicting records")):
        for person in team.get(group, []):
            destination = person.get("destination") or ("Destination unknown" if group == "alumni" else "")
            add(join(label, person["name"], person.get("role")), join(period(person), destination),
                person.get("evidence_refs", []), [person.get("profile_url")])

    zh = profile.get("report_language") == "zh"
    add = section("positions", "Position Signals", "已查阅网页中未见明确公告。" if zh else
                  "No explicit announcement found on the pages reviewed.")
    for signal in positions:
        current = signal.get("observations") or [signal]
        if signal.get("application_status"):
            heading = signal.get("details_zh") if zh else signal["details"]
            term = ("合同期限 · " if zh else "Contract term — ") + signal["contract_term"] if signal.get("contract_term") else ""
            add(heading or signal["details"], join("" if modern else signal.get("classification_reason", "").replace("_", " "), term),
                signal.get("evidence_refs", []))
        for earlier, items in ((False, current), (True, signal.get("prior_observations", []))):
            for item in items:
                dates = [f'{label} {item[key]}' for key, label in (
                    ("posted_date", "Posted"), ("application_deadline", "Deadline"),
                    ("last_verified_date", "Checked")) if item.get(key)]
                review = item.get("notice_review") or {}
                scope = "Full notice reviewed" if review.get("scope") == "full_notice" else "Excerpt"
                if modern and zh:
                    dates = [d.replace("Posted ", "发布于 ").replace("Deadline ", "申请截止 ").replace("Checked ", "核查于 ") for d in dates]
                add(join("Earlier notice" if earlier else "Source", item.get("position_category"),
                         "" if modern else item.get("position_id"), scope),
                    join(item.get("snippet") or item.get("details"), *dates,
                         item.get("application_method"), item.get("funding_requirement")),
                    item.get("evidence_refs", []), [item.get("source_url")])

    add = section("methods", "Methods and Approaches", "No supported methods identified.")
    methods = profile.get("methods_and_models") or {}
    verified = [m for m in methods.get("items", []) if m["verified"]]
    for item in sorted(methods.get("items", []), key=lambda v: not v["verified"]):
        if modern and not item["verified"] and any(
                item.get("quote") and item["quote"].casefold() in m.get("quote", "").casefold()
                and set(item.get("evidence_refs", [])) == set(m.get("evidence_refs", []))
                for m in verified):
            continue
        ownership = item["ownership"].replace("_", " ") if item["verified"] else "Unverified mention"
        add(join(item["name"], ownership), item["quote"], item.get("evidence_refs", []))
    if not methods.get("items"):
        for key in ("model_systems", "core_techniques"):
            if methods.get(key):
                add(key.replace("_", " ").title(), join(*methods[key]))

    funding = profile.get("funding_summary") or {}
    add = section("funding", "Funding/Resource Indicators", "")
    legacy = {"not_searched": "Not searched", "records": "Records retrieved. Search coverage unverified."}
    summary = funding.get("summary_zh" if zh else "summary") or funding.get("summary")
    add(summary or legacy.get(funding.get("coverage"), "Funding search coverage unverified."),
        "项目记录无法单独证明招聘预算、薪资或续约保障。" if zh else
        "Award records alone cannot establish a hiring budget, salary or renewal.")
    for item in funding.get("sources", []):
        window = "–".join(map(str, item.get("window", [])))
        ids = ", ".join(map(str, item.get("record_ids", [])))
        if modern and zh:
            add(item["source"], join(item["outcome"].replace("_", " "), window,
                f'核查于 {item["checked_date"]}' if item.get("checked_date") else ""))
            continue
        add(item["source"], join(item["outcome"].replace("_", " "), window,
            f'Checked {item["checked_date"]}' if item.get("checked_date") else "",
            f"Records {ids}" if ids else ""))
    for item in funding.get("timeline", []):
        amount = join(item.get("amount"), item.get("currency")) if item.get("amount") is not None else ""
        add(join(item.get("status"), item.get("funder"), item.get("award_id"), item.get("title")),
            join(period(item, "start_date", "end_date"), item.get("funding_type"),
                 ("负责人角色　" + translation(item.get("pi_role") or "待核") if modern and zh else
                  f'PI role — {item.get("pi_role") or "unknown"}'), amount,
                 "Records " + ", ".join(map(str, item["record_ids"])) if item.get("record_ids") and not modern else "",
                 *item.get("issues", [])),
            refs=item.get("evidence_refs", []), urls=item.get("source_urls", []))
    for item in funding.get("site_funding_signals", []):
        add("Website mention", item.get("snippet"), [item["evidence_ref"]])
    for item in funding.get("publication_acknowledged_funders", []):
        add("Acknowledgment", join(item.get("funder"), *item.get("years", [])), item.get("pub_refs", []))

    add = section("questions", "Questions to ask", "No additional questions generated.")
    for question in profile.get("follow_up_questions", []):
        add(question)
    if modern and profile.get("findings"):
        routed = {}
        for row, rendered in zip(profile["findings"], result["findings"][1]):
            routed.setdefault(row.get("section", "findings"), []).append(rendered)
        result["findings"][1][:] = routed.pop("findings", [])
        for target, rows in routed.items():
            result[target][1][:0] = rows
    for item in profile.get("investigation", {}).get("items", []):
        if item["text"]:
            result[item["section"]][1].append((join(item["label"], item["caption"]), item["text"],
                                                 item["evidence_refs"], []))
    return result


HEADINGS = {
    "# Lab Profile:": "# 实验室概况 ·", "## Institution:": "## 机构 ·",
    "## At a glance": "## 要点", "## Research Themes": "## 研究主题",
    "## Reviewed findings": "## 复核发现", "## Evidence coverage": "## 证据覆盖",
    "## PI career and earlier work": "## PI 履历与早期工作",
    "## Current group research over time": "## 团队研究进展",
    "## Recent Publications": "## 论文目录", "## Important Recent Publications": "## 代表作",
    "## Position Signals": "## 招聘", "## Lab Summary Assessment": "## 证据评估",
    "## Methods and Approaches": "## 方法与资源", "## Team and alumni": "## 团队与往届成员",
    "## Funding/Resource Indicators": "## 经费与支持", "## Limitations": "## 局限",
    "## Questions to ask": "## 待确认问题", "### Peer-reviewed": "### 同行评议论文",
    "### Preprints": "### 预印本", "### Excluded": "### 排除条目", "Evidence as of": "资料截至",
}


def localize(line):
    for heading, translation in HEADINGS.items():
        if line.lstrip("\n").startswith(heading):
            return line.replace(heading, translation, 1)
    return line


TOPICS = ("findings", "positions", "funding", "career", "trajectory", "team", "methods")

ZH = {
    "observation": "观察", "inference": "推断", "conflict": "来源冲突", "agent": "模型复核",
    "independent": "独立复核", "confirmed": "用户确认", "Publications": "论文",
    "Website mention": "网站提及", "Acknowledgment": "论文致谢", "Guide selection": "学科指南",
    "Project contributions": "项目贡献", "Last or corresponding author": "末位或通讯作者",
    "Which positions are open now, and when could work start?": "目前有哪些空缺，预计何时可以到岗？",
    "Which positions are currently open, and what would fund them?": "目前还有哪些空缺，分别由什么经费支持？",
    "Which awards or extensions currently support the proposed project?": "哪些在研资助或续期项目可以支持拟开展的工作？",
    "Which techniques are taught in the group and which require a collaborator or facility?": "哪些技术由组内培训，哪些依赖合作方或公共平台？",
    "Which projects have started in the independent group?": "独立建组后启动了哪些项目？",
    "What career paths have former trainees pursued?": "往届成员的后续去向如何？",
    "No training or previous appointments verified.": "尚未核实培训或过往任职记录。",
    "No attributable work in the available records.": "已有记录中未核实到可归属的工作。",
    "No verified roster available.": "尚未核实名册。",
    "No supported methods identified.": "尚未核实可用方法。",
    "No additional questions generated.": "暂无其他问题。",
    "No explicit announcement found on the pages reviewed.": "已阅读页面中未找到明确公告。",
    "Search coverage is incomplete. Current-group output is unknown.": "检索不完整，现团队成果尚无法确定。",
    "Active grant details or end dates could not be fully verified from available funding sources.": "在研项目详情或结束日期尚未完全核实。",
    "One or more position signals are generic recruitment language, not confirmed openings.": "部分招聘信息只有一般邀请，无法确认空缺。",
    "No explicit open position posting was found on reviewed lab website pages.": "已核页面中未见明确在招的公告。",
    "Current lab size and member roles were not directly observed in extracted site evidence.": "公开页面不足以确认当前人数和人员分工。",
    "Automated synthesis relies on public website text, open metadata, and open-access abstracts.": "自动分析依赖公开网页、题录和可查摘要。",
    "Public funding records cannot establish the budget for a particular hire.": "公开经费记录无法确认特定岗位的预算。",
}


def work_link(work, zh=False):
    """Return a destination for the cited version, keeping the attribution URL intact."""
    title = work.get("title") or ("未命名作品" if zh else "Untitled")
    if work.get("source_validation_status") in {"unverified", "unavailable", "mismatch"}:
        return title, ""
    doi = work.get("doi")
    if doi and doi.startswith("10.") and "/" in doi and web_url("https://doi.org/" + doi):
        return title, "https://doi.org/" + doi
    for field in ("full_text_url", "open_access_url", "pdf_url", "abstract_source_url"):
        if web_url(work.get(field)):
            return title, work[field]
    # An unspecified catalog link need not be a landing page for this work.
    url = web_url(work.get("source_url"))
    if url:
        title = ("来源列表 · " if zh else "Source listing · ") + title
    return title, url


def evidence_rows(profile, sites, works, observations):
    """Each reference owns ordered (description, URL) pairs, including shared pages."""
    zh = profile.get("report_language") == "zh"
    rows = {f'site:{s["evidence_id"]}': [(s.get("snippet") or "", s.get("source_url"))] for s in sites}
    observed = {r["candidate_id"] for r in observations}
    for cid, work in works.items():
        if work.get("match_tier") == "rejected" or (work.get("match_tier") == "ambiguous" and cid not in observed):
            continue
        title, url = work_link(work, zh)
        items = rows[f"pub:{cid}"] = [(title, url)]
        if work.get("source_url") and work["source_url"] != url:
            items.append(("归属来源" if zh else "Attribution", work["source_url"]))
    for paper in profile.get("important_publications", []):
        key = f'pub:{paper["candidate_id"]}'
        if key in rows and paper.get("locator"):
            label = ("阅读位置 · " if zh else "Reading location · ") + paper["locator"]
            rows[key].append((label, paper["summary_source"].get("source_url")))
    for entry in observations:
        key = f'pub:{entry["candidate_id"]}'
        if key in rows:
            label = entry.get("description") or ""
            if entry.get("source_kind") == "preprint":
                label = join("预印本" if zh else "Preprint", label)
            pair = (label, entry.get("source_url"))
            if pair not in rows[key]:
                rows[key].append(pair)
    for ref, grant in profile.get("grant_sources", {}).items():
        rows[ref] = [(grant.get("title") or "", grant["source_url"])]
    return rows


def resource_links(work, zh=False):
    """Show verified destinations only, attached to their original version."""
    entries = []
    if web_url(work.get("preprint_date_source_url")) and work.get("preprint_date"):
        entries.append(("预印本日期依据" if zh else "Preprint date record", work["preprint_date_source_url"]))
    if work.get("preprint_doi") and work.get("preprint_doi") != work.get("doi"):
        target = web_url("https://doi.org/" + work["preprint_doi"])
        if target:
            entries.append(("预印本" if zh else "Preprint", target))
    names = {"dataset": ("数据", "Data"), "code": ("代码", "Code"),
             "supplement": ("补充材料", "Supplement")}
    for row in work.get("resources", []):
        if (row.get("kind") not in names or row.get("status") != "verified"
                or row.get("work_id") != work.get("work_id") or not web_url(row.get("url"))):
            continue
        version = (("预印本" if zh else "Preprint") if row.get("version") == "preprint"
                   else ("期刊版" if zh else "Published"))
        entries.append((join(version, names[row["kind"]][0 if zh else 1]), row["url"]))
    return list(dict.fromkeys(entries))


def url_label(url):
    parts = urlsplit(url)
    return parts.hostname + (parts.path.rstrip("/") or "")


_TERMS = {
    "facility": "公共平台", "Unknown": "待核",
    "The target investigator's award role is unverified.": "尚未核实该研究者在项目中的角色。",
    "Check investigator and institution identity.": "需要核对项目负责人及所属机构。",
    "Award verification date needs review.": "资助核查日期待确认。",
    "Invalid date.": "日期无效。", "Start follows end.": "开始日期晚于结束日期。",
    "Marked active after end date. Verify renewal or extension.": "已过结束日期，需核实是否续期。",
    "Project has not started.": "项目尚未开始。",
    "No end date or explicit active-status confirmation.": "未核实项目结束日期或当前在研状态。",
    "Date precision does not establish current activity.": "日期精度不足，无法确认目前是否在研。",
    "Current": "现任", "Former": "曾任", "Conflicting records": "记录有分歧",
    "Destination unknown": "后续去向待核", "Dates unknown": "日期待核",
    "postdoc": "博士后", "phd": "博士", "medical_training": "医学训练",
    "previous_lab": "先前团队", "first_independent": "独立建组", "current_lab": "本组",
    "cross_stage": "跨阶段", "other": "其他", "none": "未列明",
    "in house": "组内平台", "shared": "共享平台", "collaborator": "合作方",
    "mentioned": "公开资料提及", "Unverified mention": "未经核实的线索",
    "Source": "依据", "Earlier notice": "早期公告", "Full notice reviewed": "已核对公告全文",
    "Excerpt": "仅摘录", "partial": "部分核实", "complete": "指定范围已查完",
    "unverified": "未核实", "unknown": "待核", "historical": "既往", "active": "在研",
    "records": "有记录", "no results": "范围内未找到", "not searched": "未检索",
    "skipped": "跳过", "privacy skipped": "因隐私跳过", "rate limited": "受限流影响",
    "timeout": "访问超时", "failed": "访问失败", "error": "访问失败",
    "success": "检索有结果", "not activated": "未启用", "found sufficient": "已核对到相关记录",
    "found insufficient": "有记录，归属待核", "Documented destinations": "已核实去向",
    "fellowship_support": "个人资助", "institutional_intramural": "机构内部资助",
    "government_grant": "政府项目", "publication_acknowledgment": "论文致谢",
    "Funding coverage is incomplete. Award counts cover only the records reviewed.":
        "资助检索尚未完成，已列数量仅反映此次核对的记录。",
    "Some award records have unresolved dates, status or attribution.":
        "部分资助记录的起止时间、在研状态或项目归属仍待核实。",
    "General invitations leave current vacancies unverified.":
        "一般性的加入邀请无法证明目前仍有可申请的空缺。",
    "Current-group output remains unknown.": "当前团队成果待核实。",
    "No current-group papers found in the checked sources.": "在本轮已检索范围内未找到能归属当前团队的作品。",
    "A publication acknowledgment cannot establish an active award.": "论文致谢不能证明项目仍在研。",
    "Active status has not been verified.": "尚未核实当前在研状态。",
}


def translation(text):
    if text.endswith(" publication(s) ambiguous and excluded from research themes."):
        return f"{text.split()[0]} 项成果归属待核，未纳入研究主题的证据范围。"
    return " · ".join(_TERMS.get(v, ZH.get(v, v)) for v in text.split(" · "))


def assessment_label(dim, zh):
    names = {"research_focus": "研究方向", "publication_profile": "成果归属",
             "position_availability": "招聘", "lab_activity_and_trajectory": "团队进展",
             "methods_and_approaches": "方法与资源", "funding_indicators": "经费与支持"}
    status = dim.get("status", "unknown")
    confidence = dim.get("confidence", "unknown")
    if not zh:
        return dim["dimension"].replace("_", " ").capitalize(), join(status, "Confidence — " + confidence)
    return names.get(dim["dimension"], dim["dimension"]), join(
        {"assessed": "已评估", "partial": "部分核实", "unavailable": "证据不足"}.get(status, "待核"),
        "可信度" + {"high": "高", "medium": "中", "low": "低"}.get(confidence, "待核"))
