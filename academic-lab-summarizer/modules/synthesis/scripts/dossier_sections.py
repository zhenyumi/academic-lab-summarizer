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
    zh = profile.get("report_language") == "zh"

    def section(key, title, empty):
        rows = []
        empty = ZH.get(empty, empty) if zh else empty
        result[key] = (title, rows, empty)

        def add(label, details="", refs=(), urls=()):
            if zh:
                label = ZH.get(label, label)
                details = ZH.get(details, details)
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

    zh = profile.get("report_language") == "zh"
    add = section("positions", "Position Signals", "已查阅网页中未见明确公告。" if zh else
                  "No explicit announcement found on the pages reviewed.")
    for signal in positions:
        current = signal.get("observations") or [signal]
        if signal.get("application_status"):
            heading = signal.get("details_zh") if zh else signal["details"]
            term = ("合同期限 · " if zh else "Contract term — ") + signal["contract_term"] if signal.get("contract_term") else ""
            add(heading or signal["details"], join(signal.get("classification_reason", "").replace("_", " "), term),
                signal.get("evidence_refs", []))
        for earlier, items in ((False, current), (True, signal.get("prior_observations", []))):
            for item in items:
                dates = [f'{label} {item[key]}' for key, label in (
                    ("posted_date", "Posted"), ("application_deadline", "Deadline"),
                    ("last_verified_date", "Checked")) if item.get(key)]
                review = item.get("notice_review") or {}
                scope = "Full notice reviewed" if review.get("scope") == "full_notice" else "Excerpt"
                add(join("Earlier notice" if earlier else "Source", item.get("position_category"),
                         item.get("position_id"), scope),
                    join(item.get("snippet") or item.get("details"), *dates,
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
    legacy = {"not_searched": "Not searched", "records": "Records retrieved. Search coverage unverified."}
    summary = funding.get("summary_zh" if zh else "summary") or funding.get("summary")
    add(summary or legacy.get(funding.get("coverage"), "Funding search coverage unverified."),
        "项目记录无法单独证明招聘预算、薪资或续约保障。" if zh else
        "Award records alone cannot establish a hiring budget, salary or renewal.")
    for item in funding.get("sources", []):
        window = "–".join(map(str, item.get("window", [])))
        ids = ", ".join(map(str, item.get("record_ids", [])))
        add(item["source"], join(item["outcome"].replace("_", " "), window,
            f'Checked {item["checked_date"]}' if item.get("checked_date") else "",
            f"Records {ids}" if ids else ""))
    for item in funding.get("timeline", []):
        amount = join(item.get("amount"), item.get("currency")) if item.get("amount") is not None else ""
        add(join(item.get("status"), item.get("funder"), item.get("award_id"), item.get("title")),
            join(period(item, "start_date", "end_date"), item.get("funding_type"),
                 f'PI role — {item.get("pi_role") or "unknown"}', amount,
                 "Records " + ", ".join(map(str, item["record_ids"])) if item.get("record_ids") else "",
                 *item.get("issues", [])),
            urls=item.get("source_urls", []))
    for item in funding.get("site_funding_signals", []):
        add("Website mention", item.get("snippet"), [item["evidence_ref"]])
    for item in funding.get("publication_acknowledged_funders", []):
        add("Acknowledgment", join(item.get("funder"), *item.get("years", [])), item.get("pub_refs", []))

    add = section("questions", "Questions to ask", "No additional questions generated.")
    for question in profile.get("follow_up_questions", []):
        add(question)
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
