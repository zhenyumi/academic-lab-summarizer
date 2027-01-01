"""Reading notes keyed to curated works, shared by the report and audit."""
from __future__ import annotations

from pathlib import Path
import runpy

_authorship = runpy.run_path(str(Path(__file__).with_name("dossier_sections.py")))["authorship_label"]


LEVELS = ("metadata_only", "abstract_excerpt", "abstract", "partial_text", "full_text")
KINDS = ("original", "viewpoint", "review", "unknown")


def overview_fields(kind):
    if kind in ("viewpoint", "review"):
        return ("thesis", "author_contribution", "open_questions", "significance")
    return ("research_question", "key_finding", "methods", "significance")


def index_reviews(reviews, candidates, plain):
    """Validate even omitted papers. Source changes are checked by dossier replay."""
    if not isinstance(reviews, (list, tuple)):
        raise ValueError("dossier_review.json: papers must be a list")
    result = {}
    for i, row in enumerate(reviews):
        where = f"dossier_review.json: papers[{i}]"
        if not isinstance(row, dict):
            raise ValueError(f"{where} must be an object")
        work = row.get("work_id")
        if (not isinstance(work, str) or not work.strip() or work in result
                or sum(c.get("work_id") == work for c in candidates) != 1):
            raise ValueError(f"{where} requires a unique, attributable work_id")
        kind = row.get("article_kind", "unknown")
        if kind not in KINDS:
            raise ValueError(f"{where} invalid article_kind")
        access, read = row.get("access_level"), row.get("reading_level")
        if access not in LEVELS or read not in LEVELS or LEVELS.index(read) > LEVELS.index(access):
            raise ValueError(f"{where} invalid access_level or reading_level exceeds access")
        if "selected" in row and type(row["selected"]) is not bool:
            raise ValueError(f"{where} selected must be a boolean")
        for key in ("locator", "selection_reason"):
            if key in row and not plain(row[key]):
                raise ValueError(f"{where} invalid {key}")
        if "source_url" in row and (not isinstance(row["source_url"], str) or not row["source_url"].strip()):
            raise ValueError(f"{where} invalid source_url")
        if read != "metadata_only" and not row.get("locator"):
            raise ValueError(f"{where} locator required for the material read")
        overview = row.get("publication_overview", {})
        allowed = {"one_line", "limitations", *overview_fields(kind)}
        if (not isinstance(overview, dict) or set(overview) - allowed
                or not all(value == "" or plain(value) for value in overview.values())):
            raise ValueError(f"{where} invalid publication_overview for article_kind")
        if read == "metadata_only" and any(value.strip() for value in overview.values()):
            raise ValueError(f"{where} metadata alone cannot support a publication_overview")
        result[work] = row
    return result


def describe_fields(item):
    """Record written details independently of access and actual reading depth."""
    kind = item.get("article_kind")
    overview = item["publication_overview"]
    fields = (*overview_fields(kind), "limitations")
    filled = [key for key in ("one_line", *fields) if (overview.get(key) or "").strip()]
    missing = [key for key in fields if key not in filled]
    item["filled_fields"] = filled
    if missing:
        item["evidence_gaps"] = missing
        item["repair_hint"] = "Check the unverified details against the cited version."
    else:
        item.pop("evidence_gaps", None)
        item.pop("repair_hint", None)


_VALUES = {
    "metadata_only": ("Metadata only", "仅题录"),
    "abstract_excerpt": ("Abstract excerpt", "摘要片段"),
    "abstract": ("Complete abstract", "完整摘要"),
    "partial_text": ("Selected sections or figures", "部分正文或图表"),
    "full_text": ("Full text", "全文"),
    "unreviewed": ("No reading review recorded", "未记录阅读复核"),
    "original": ("Original research", "原创研究"),
    "viewpoint": ("Viewpoint", "观点文章"),
    "review": ("Review", "综述"),
    "unknown": ("Unverified", "未核实"),
    "phd": ("Doctoral training", "博士阶段"),
    "postdoc": ("Postdoctoral training", "博士后阶段"),
    "previous_lab": ("Previous group", "原团队"),
    "current_lab": ("Current group", "本组"),
    "cross_stage": ("Across research stages", "跨阶段项目"),
    "led": ("Led", "主导"),
    "co_led": ("Co-led", "共同主导"),
    "collaboration": ("Collaborated", "参与合作"),
    "first": ("First", "第一作者"),
    "middle": ("Middle", "中间作者"),
    "last": ("Last", "末位作者"),
    "corresponding": ("Corresponding", "通讯作者"),
    "co_corresponding": ("Co-corresponding", "共同通讯作者"),
}

_LABELS = {
    "one_line": ("Overview", "概述"),
    "research_question": ("Research question", "研究问题"),
    "key_finding": ("Key finding", "主要结果"),
    "methods": ("Methods or study system", "方法或研究对象"),
    "significance": ("Relevance to the group", "与团队研究的关联"),
    "limitations": ("Limitations", "局限"),
    "thesis": ("Thesis", "主要主张"),
    "author_contribution": ("Authors’ contribution", "作者贡献"),
    "open_questions": ("Open questions", "待解问题"),
}


def publication_rows(pub: dict, language: str = "en", *, compact=False) -> list[tuple[str, str]]:
    """Plain text for both renderers. Each renderer handles its own escaping and links."""
    zh = language.startswith("zh")
    rows = []
    pending = []

    def add(en, cn, text):
        if compact and en in ("Article type", "Research stage", "Group contribution", "PI authorship") and text == _VALUES["unknown"][zh]:
            pending.append(cn if zh else en)
        elif text:
            rows.append((cn if zh else en, text))

    def label(value):
        value = value or "unknown"
        return _VALUES[value][zh] if value in _VALUES else value.replace("_", " ")

    if "reading_level" in pub:
        add("Material available", "可获取材料", label(pub["access_level"]))
        add("Material reviewed", "实际阅读", label(pub["reading_level"]))
        add("Source location", "出处定位", pub.get("locator"))
        add("Article type", "文章体裁", label(pub.get("article_kind")))
    add("Research stage", "研究阶段", label(pub.get("research_stage")))
    add("Group contribution", "本组贡献", label(pub.get("lab_contribution")))
    authorship = [label(pub.get("author_position"))]
    if pub.get("co_corresponding_author") is True:
        authorship.append(label("co_corresponding"))
    elif pub.get("corresponding_author") is True and pub.get("author_position") != "corresponding":
        authorship.append(label("corresponding"))
    role = (_authorship(pub, zh) if "author_rank" in pub or "author_roles" in pub
            else " · ".join(authorship))
    add("PI authorship", "PI 署名", role or label("unknown"))
    add("Preprint", "预印本", " · ".join(filter(None, [pub.get("preprint_date"), pub.get("preprint_doi")])))
    if pub.get("preprint_date_status") == "conflict":
        add("Preprint date", "预印本日期", "来源冲突，日期待核" if zh else "Conflicting dates, verification pending")
    add("DOI", "DOI", pub.get("doi"))
    add("Reason for selection", "入选理由", pub.get("selection_reason"))
    add("Research theme", "研究主题", pub.get("theme"))
    overview = pub.get("publication_overview", {})
    source = pub.get("summary_source") or {}
    automatic = source.get("extract_status") if pub.get("reading_level") == "unreviewed" else None
    if automatic == "intact":
        # Several field hints may point to the same passage. Quote it only once.
        add("Unverified extract", "未经复核的摘录", overview["one_line"])
    elif automatic == "source_only":
        if source.get("source_url"):
            add("Follow-up", "待核实", "请打开来源核对结果及适用范围。" if zh else
                "Open the linked source to check the results and their scope.")
        else:
            add("Follow-up", "待核实", "请查阅原文核对结果及适用范围。" if zh else
                "Check the results and their scope in the original work.")
    else:
        if pub.get("reading_level") == "unreviewed" and pub.get("filled_fields"):
            add("Summary basis", "概述依据", "自动摘录，未经复核" if zh else "Automated extracts, unverified")
        for key in ("one_line", *overview_fields(pub.get("article_kind")), "limitations"):
            add(*_LABELS[key], overview.get(key))
    if pub.get("evidence_gaps"):
        gaps = [_LABELS[k][zh] for k in pub["evidence_gaps"] if k in _LABELS]
        if compact and pub.get("access_level") == "metadata_only":
            gaps = ["研究内容（仅有题录）" if zh else "Study details (metadata only)"]
        pending.extend(gaps)
    elif pub.get("repair_hint"):
        add("Follow-up", "待核实", pub["repair_hint"])
    if pending:
        add("Unverified details", "未核实内容", ("、" if zh else ", ").join(pending))
    return rows
