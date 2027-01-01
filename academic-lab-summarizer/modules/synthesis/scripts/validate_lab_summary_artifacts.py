from __future__ import annotations

import argparse
from contextlib import nullcontext
import hashlib
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
import runpy
import json
import re
import sys
from pathlib import Path

_FORMAT = runpy.run_path(str(Path(__file__).with_name("dossier_sections.py")))
_HEADINGS = _FORMAT["HEADINGS"]
_FIELDS = runpy.run_path(str(Path(__file__).with_name("publication_reading.py")))["overview_fields"]

SIGNAL_STRENGTHS = {
    "confirmed_opening", "likely_opening", "generic_recruitment",
    "closed_or_past", "none", "unknown",
}
POSITION_CATEGORIES = {
    "phd", "masters", "undergraduate", "postdoc", "research_assistant",
    "technician", "lab_manager", "staff_scientist", "other", "none",
}
CONFIDENCE_VALUES = {"high", "medium", "low", "unknown"}
DIMENSIONS = {
    "research_focus", "publication_profile", "position_availability",
    "lab_activity_and_trajectory", "methods_and_approaches", "funding_indicators",
}
DIMENSION_STATUSES = {"assessed", "partial", "unavailable", "skipped"}
OVERALL_ASSESSMENT = {"strong_profile", "usable_profile", "limited_profile", "insufficient_evidence", "unknown"}
AUDIT_STATUSES = {"pass", "partial", "fail"}
EVIDENCE_LEVELS = {"full_text", "abstract", "metadata_only"}

SAMPLE_NAME_MAP = {
    "lab_summary_input.json": "lab_summary_input.sample.json",
    "position_signals.json": "position_signals.sample.json",
    "lab_summary_assessment.json": "lab_summary_assessment.sample.json",
    "lab_profile.json": "lab_profile.sample.json",
    "lab_summary_audit.json": "lab_summary_audit.sample.json",
    "report.md": "report.sample.md",
    "lab_site_evidence.jsonl": "lab_site_evidence.sample.jsonl",
    "publications.curated.json": "publications.curated.sample.json",
    "publication_evidence.jsonl": "publication_evidence.sample.jsonl",
    "research_theme_profile.json": "research_theme_profile.sample.json",
}

EVIDENCE_REF_RE = re.compile(r"^(site|pub):(\d+)$")


def parse_evidence_ref(ref: str) -> tuple[str, int] | None:
    m = EVIDENCE_REF_RE.match(ref)
    if m:
        return m.group(1), int(m.group(2))
    return None


def load_json(path: Path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise ValueError(f"{path.name} line {i}: invalid JSON: {e}") from e
    return rows


def validate_position_signals(data: dict, site_evidence_ids: set[int], errors: list[str]) -> None:
    if "lab_id" not in data:
        errors.append("position_signals.json: missing lab_id")
    if "signals" not in data or not isinstance(data.get("signals"), list):
        errors.append("position_signals.json: missing or invalid signals array")
        return
    if "overall_position_signal" not in data:
        errors.append("position_signals.json: missing overall_position_signal")
    elif data["overall_position_signal"] not in SIGNAL_STRENGTHS:
        errors.append(f"position_signals.json: invalid overall_position_signal={data['overall_position_signal']}")
    for sig in data["signals"]:
        sid = sig.get("signal_id", "?")
        for field in ("signal_id", "source_url", "snippet", "position_category",
                      "signal_strength", "evidence_refs", "confidence",
                      "last_observed_or_posted_date"):
            if field not in sig:
                errors.append(f"position_signals.json: signal {sid}: missing {field}")
        if sig.get("position_category") not in POSITION_CATEGORIES:
            errors.append(f"position_signals.json: signal {sid}: invalid position_category={sig.get('position_category')}")
        if sig.get("signal_strength") not in SIGNAL_STRENGTHS:
            errors.append(f"position_signals.json: signal {sid}: invalid signal_strength={sig.get('signal_strength')}")
        if sig.get("confidence") not in CONFIDENCE_VALUES:
            errors.append(f"position_signals.json: signal {sid}: invalid confidence={sig.get('confidence')}")
        if sig.get("signal_strength") == "confirmed_opening" and sig.get("position_category") in {"other", "none"}:
            errors.append(f"position_signals.json: signal {sid}: generic/unknown role cannot be confirmed_opening")
        if sig.get("signal_strength") == "confirmed_opening" and (
            not sig.get("source_url") or not sig.get("snippet") or not sig.get("evidence_refs")
        ):
            errors.append(f"position_signals.json: signal {sid}: confirmation needs source evidence")
        for ref in sig.get("evidence_refs", []):
            parsed = parse_evidence_ref(ref)
            if parsed is None or parsed[0] != "site":
                errors.append(f"position_signals.json: signal {sid}: invalid evidence_ref format '{ref}'")
            elif parsed[0] == "site" and parsed[1] not in site_evidence_ids:
                errors.append(f"position_signals.json: signal {sid}: site:{parsed[1]} not in site evidence")


def validate_fit_assessment(data: dict, site_evidence_ids: set[int], pub_ids: set[int], errors: list[str]) -> None:
    if "lab_id" not in data:
        errors.append("lab_summary_assessment.json: missing lab_id")
    if "dimensions" not in data or not isinstance(data.get("dimensions"), list):
        errors.append("lab_summary_assessment.json: missing or invalid dimensions array")
        return
    if len(data.get("dimensions", [])) != len(DIMENSIONS):
        errors.append("lab_summary_assessment.json: must include exactly 6 dimensions")
    if "overall_assessment" not in data:
        errors.append("lab_summary_assessment.json: missing overall_assessment")
    elif data["overall_assessment"] not in OVERALL_ASSESSMENT:
        errors.append(f"lab_summary_assessment.json: invalid overall_assessment={data['overall_assessment']}")
    if "overall_confidence" not in data:
        errors.append("lab_summary_assessment.json: missing overall_confidence")
    elif data["overall_confidence"] not in CONFIDENCE_VALUES:
        errors.append(f"lab_summary_assessment.json: invalid overall_confidence={data['overall_confidence']}")
    for dim in data["dimensions"]:
        dname = dim.get("dimension", "?")
        if dname not in DIMENSIONS:
            errors.append(f"lab_summary_assessment.json: dimension {dname}: unknown dimension")
        for field in ("dimension", "description", "assessment", "confidence", "evidence_refs", "status"):
            if field not in dim:
                errors.append(f"lab_summary_assessment.json: dimension {dname}: missing {field}")
        if not str(dim.get("assessment", "")).strip():
            errors.append(f"lab_summary_assessment.json: dimension {dname}: empty assessment")
        if dim.get("status") not in DIMENSION_STATUSES:
            errors.append(f"lab_summary_assessment.json: dimension {dname}: invalid status={dim.get('status')}")
        if dim.get("confidence") not in CONFIDENCE_VALUES:
            errors.append(f"lab_summary_assessment.json: dimension {dname}: invalid confidence={dim.get('confidence')}")
        if "limitations" not in dim:
            errors.append(f"lab_summary_assessment.json: dimension {dname}: missing limitations")
        for ref in dim.get("evidence_refs", []):
            parsed = parse_evidence_ref(ref)
            if parsed is None:
                errors.append(f"lab_summary_assessment.json: dimension {dname}: invalid evidence_ref '{ref}'")
            elif parsed[0] == "site" and parsed[1] not in site_evidence_ids:
                errors.append(f"lab_summary_assessment.json: dimension {dname}: site:{parsed[1]} not in site evidence")
            elif parsed[0] == "pub" and parsed[1] not in pub_ids:
                errors.append(f"lab_summary_assessment.json: dimension {dname}: pub:{parsed[1]} not in confirmed/likely publications")


def validate_lab_profile(data: dict, confirmed_ids: set[int], likely_ids: set[int], errors: list[str]) -> None:
    for field in ("lab_id", "lab_name", "pi_name", "institution", "lab_url", "research_themes",
                  "confirmed_publication_count", "likely_publication_count", "position_signal",
                  "overall_assessment", "evidence_summary", "limitations"):
        if field not in data:
            errors.append(f"lab_profile.json: missing {field}")
    themes = data.get("research_themes", [])
    valid_pub_ids = confirmed_ids | likely_ids
    for theme in themes:
        if "theme" not in theme:
            errors.append("lab_profile.json: research theme missing 'theme'")
        if "confidence" not in theme:
            errors.append("lab_profile.json: research theme missing 'confidence'")
        for ref in theme.get("evidence_refs", []):
            parsed = parse_evidence_ref(ref)
            if parsed is None:
                errors.append(f"lab_profile.json: theme '{theme.get('theme', '?')}': invalid evidence_ref '{ref}'")
            elif parsed[0] == "pub" and parsed[1] not in valid_pub_ids:
                errors.append(f"lab_profile.json: theme '{theme.get('theme', '?')}': pub:{parsed[1]} not in confirmed/likely publications")

    important = data.get("important_publications", [])
    _ERRATUM_RE = re.compile(
        r"erratum|errata|correction|corrected|corrigendum|retraction|retracted|withdrawn|"
        r"additional file|supplementary material|supplemental file",
        re.IGNORECASE,
    )
    for i, pub in enumerate(important):
        if pub.get("candidate_id") not in valid_pub_ids:
            errors.append(f"lab_profile.json: important_publications[{i}] not in confirmed/likely publications")
        title = pub.get("title", "")
        if pub.get("evidence_level") == "metadata_only":
            if not title.strip() or not pub.get("repair_hint"):
                errors.append(f"lab_profile.json: metadata-only entry {i} needs a title and repair hint")
            if any(pub.get("publication_overview", {}).get(k) for k in ("methods", "key_finding", "research_question")):
                errors.append(f"lab_profile.json: metadata-only entry {i} asserts unsupported details")
        if _ERRATUM_RE.search(title):
            errors.append(
                f"lab_profile.json: important_publications[{i}] contains erratum/correction: '{title[:80]}'"
            )
        ov = pub.get("publication_overview", {})
        if not ov:
            errors.append(f"lab_profile.json: important_publications[{i}] missing publication_overview")
        else:
            for field in _FIELDS(pub.get("article_kind")):
                if field not in ov:
                    errors.append(
                        f"lab_profile.json: important_publications[{i}] publication_overview missing '{field}'"
                    )
                elif not str(ov.get(field, "")).strip() and not (
                    field in pub.get("evidence_gaps", []) and pub.get("repair_hint")
                ):
                    errors.append(
                        f"lab_profile.json: important_publications[{i}] publication_overview empty '{field}'"
                    )
        if "evidence_level" not in pub:
            errors.append(f"lab_profile.json: important_publications[{i}] missing evidence_level")
        elif pub.get("evidence_level") not in EVIDENCE_LEVELS:
            errors.append(f"lab_profile.json: important_publications[{i}] invalid evidence_level={pub.get('evidence_level')}")
        if "summary_source" not in pub or not isinstance(pub.get("summary_source"), dict):
            errors.append(f"lab_profile.json: important_publications[{i}] missing summary_source")

    limitations = data.get("limitations", [])
    specific_limitations = [lim for lim in limitations if len(str(lim).strip()) >= 20]
    if len(specific_limitations) < 2:
        errors.append("lab_profile.json: limitations must include at least 2 specific items")


def validate_report(path: Path, errors: list[str]) -> str:
    text = path.read_text(encoding="utf-8")
    required_sections = [
        "# Lab Profile:",
        "## PI:",
        "## Institution:",
        "## Research Themes",
        "## Important Recent Publications",
        "## Recent Publications",
        "## Position Signals",
        "## Lab Summary Assessment",
        "## Methods and Approaches",
        "## Funding/Resource Indicators",
        "## Limitations",
    ]
    for section in required_sections:
        if section not in text and _HEADINGS.get(section, section) not in text:
            errors.append(f"report.md: missing required section '{section}'")
    return text


class ReportLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.anchors = set()
        self.links = []
        self.sources = {}
        self.current_source = self.paragraph = None
        self.in_link = False
        self.citations, self.returns = {}, {}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.anchors.add(values["id"])
        if tag in ("link", "a") and values.get("href"):
            self.links.append(values["href"])
        if tag == "div" and values.get("class") == "source":
            self.current_source = values.get("id")
            self.sources[self.current_source] = []
        if tag == "p" and self.current_source:
            self.paragraph = [[], []]
            self.sources[self.current_source].append(self.paragraph)
        if tag == "a":
            self.in_link = True
            href = values.get("href", "")
            if self.paragraph is not None:
                self.paragraph[1].append(href)
            if values.get("class") == "ref":
                self.citations["#" + values.get("id", "")] = href
            if href.startswith("#cite-") and self.current_source:
                self.returns[href] = "#" + self.current_source

    def handle_data(self, data):
        if self.paragraph is not None and not self.in_link:
            self.paragraph[0].append(data)

    def handle_endtag(self, tag):
        if tag == "a":
            self.in_link = False
        elif tag == "p":
            self.paragraph = None
        elif tag == "section":
            self.current_source = None

    def check_sources(self, artifacts, profile):
        """An allowed URL can still be attached to the wrong passage or work."""
        curated = load_json(artifacts / "publications.curated.json")
        works = {r["candidate_id"]: r for r in curated.get("publications", curated.get("candidates", []))}
        rows = _FORMAT["evidence_rows"](profile, read_jsonl(artifacts / "lab_site_evidence.jsonl"),
                                        works, read_jsonl(artifacts / "publication_evidence.jsonl"))
        expected = {"evidence-" + ref.replace(":", "-"):
                    [(text.strip(), [url] if url else []) for text, url in pairs] for ref, pairs in rows.items()}
        actual = {key: [("".join(text).strip(), urls) for text, urls in pairs]
                  for key, pairs in self.sources.items()}
        if actual != expected or self.citations != self.returns:
            raise ValueError("A citation, source passage, destination or return link differs from the evidence.")


def check_package_files(folder, metadata, errors):
    """Check local navigation and the exact evidence snapshot used for the HTML."""
    parser = ReportLinks()
    parser.feed((folder / "report.html").read_text(encoding="utf-8"))
    parser.close()
    for href in parser.links:
        url = urlsplit(href)
        if url.scheme in ("http", "https", "mailto"):
            continue
        if url.scheme or url.netloc:
            errors.append(f"Unsupported link: {href}")
        elif url.path:
            target = (folder / unquote(url.path)).resolve()
            if folder.resolve() not in target.parents or not target.is_file():
                errors.append(f"Broken package link: {href}")
        elif url.fragment and unquote(url.fragment) not in parser.anchors:
            errors.append(f"Broken evidence link: {href}")

    artifacts = folder / "artifacts"
    source = artifacts / "lab_summary_manifest.json"
    if metadata.get("schema_version") != 2:
        if ((artifacts / "discipline_context.json").exists()
                or (source.is_file() and load_json(source).get("schema_version") == 2)):
            errors.append("Report schema version differs from validated dossier")
        return
    if not source.is_file():
        errors.append("Missing validated artifact manifest")
        return
    manifest = load_json(source)
    if (artifacts / "lab_profile.json").is_file():
        snapshot = load_json(artifacts / "lab_profile.json")
        if snapshot.get("evidence_version"):
            parser.check_sources(artifacts, snapshot)
        if "brief" in snapshot:
            for key in ("brief", "report_language", "reading_layout", "index_brief"):
                if metadata.get(key) != snapshot.get(key):
                    errors.append(f"Report metadata mismatch: {key}")
    if manifest.get("overall_status") != metadata.get("status") or metadata.get("status") not in ("completed", "partial"):
        errors.append("Report status differs from the validated run")
    for key in ("lab_id", "as_of", "pi_id", "publication_window", "publication_coverage",
                "funding_coverage", "disciplines"):
        if metadata.get(key) != manifest.get(key):
            errors.append(f"Report metadata mismatch: {key}")
    actual = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in artifacts.iterdir()
              if f.is_file() and f != source and f.suffix in (".json", ".jsonl", ".md")}
    if not actual or actual != manifest.get("validated_files"):
        errors.append("Packaged evidence differs from validated files")
    if hashlib.sha256((folder / "report.md").read_bytes()).hexdigest() != actual.get("report.md"):
        errors.append("Markdown differs from validated report")


def validate_report_package(report_dir: Path) -> list[str]:
    """Validate the canonical user-facing report package.

    Worker artifacts can include a Markdown report, but the final report package
    must be HTML-first so the index never points users at Markdown fallback only.
    """
    errors: list[str] = []

    html_path = report_dir / "report.html"
    markdown_path = report_dir / "report.md"
    manifest_path = report_dir / "report_manifest.json"
    assets_path = report_dir / "assets"
    artifacts_path = report_dir / "artifacts"

    if not html_path.is_file():
        errors.append("report.html: not found")
    if not markdown_path.is_file():
        errors.append("report.md: not found")
    if not assets_path.is_dir():
        errors.append("assets/: not found")
    if not artifacts_path.is_dir():
        errors.append("artifacts/: not found")

    if not manifest_path.is_file():
        errors.append("report_manifest.json: not found")
        return errors

    try:
        manifest = load_json(manifest_path)
    except json.JSONDecodeError as e:
        errors.append(f"report_manifest.json: invalid JSON: {e}")
        return errors

    primary_report = manifest.get("primary_report")
    markdown_report = manifest.get("markdown_report")
    if primary_report != "report.html":
        errors.append("report_manifest.json: primary_report must be report.html")
    if markdown_report != "report.md":
        errors.append("report_manifest.json: markdown_report must be report.md")
    if primary_report and not (report_dir / str(primary_report)).is_file():
        errors.append(f"report_manifest.json: primary_report target not found: {primary_report}")
    if markdown_report and not (report_dir / str(markdown_report)).is_file():
        errors.append(f"report_manifest.json: markdown_report target not found: {markdown_report}")

    if not errors:
        try:
            check_package_files(report_dir, manifest, errors)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            errors.append(f"Cannot verify report package: {exc}")
    return errors


def validate_audit(data: dict, errors: list[str]) -> None:
    if "lab_id" not in data:
        errors.append("lab_summary_audit.json: missing lab_id")
    if "status" not in data:
        errors.append("lab_summary_audit.json: missing status")
    elif data["status"] not in AUDIT_STATUSES:
        errors.append(f"lab_summary_audit.json: invalid status={data['status']}")
    for field in ("metrics", "blocking", "warnings", "repair_hints"):
        if field not in data:
            errors.append(f"lab_summary_audit.json: missing {field}")
    blocking = data.get("blocking", [])
    if blocking and data.get("status") != "fail":
        errors.append("lab_summary_audit.json: blocking issues present but status is not 'fail'")


def resolve_path(base: Path, name: str, sample_names: bool) -> Path | None:
    lookup = SAMPLE_NAME_MAP.get(name, name) if sample_names else name
    p = base / lookup
    return p if p.exists() else None


def _check_derived_data(data: dict, report: str, errors: list[str]) -> None:
    """Recompute claims from bound evidence and allow trailing editorial notes."""
    runner = runpy.run_path(str(Path(__file__).with_name("run_lab_profile_synthesis.py")))
    version = data["lab_profile.json"].get("evidence_version", 0)
    if type(version) is not int or version not in (0, 1):
        errors.append("Unsupported evidence version. Preserve the original package.")
        return
    with (nullcontext() if version else runner["legacy_excerpts"]()):
        _replay(runner, version, data, report, errors)


def _replay(runner, version, data, report, errors):
    inputs = data["lab_summary_input.json"]
    website = data["lab_site_evidence.jsonl"]
    papers = data["publications.curated.json"]
    evidence = data["publication_evidence.jsonl"]
    topics = data["research_theme_profile.json"]
    profile = data["lab_profile.json"]
    signals = data["position_signals.json"]
    assessment = data["lab_summary_assessment.json"]
    audit = data["lab_summary_audit.json"]
    if profile.get("schema_version") != 2:
        errors.append("lab_profile.json: expected schema_version 2. Run a full build.")
        return
    if "research_themes" not in topics and "themes" not in topics:
        errors.append("research_theme_profile.json: missing theme list")
        return
    observed = profile["as_of"]
    if inputs.get("as_of", observed) != observed:
        errors.append("lab_profile.json: as_of differs from input")

    layout = profile.get("reading_layout", 2)
    if type(layout) is not int or layout not in (2, 3):
        errors.append("Unsupported reading layout. Preserve the original report and check its version.")
        return
    expected_signals, expected_assessment, expected_profile = runner["derive_profile"](
        inputs, website, papers, evidence, topics, as_of=observed,
        discipline=data.get("discipline_context.json"), funding_records=data.get("funding_records.jsonl"),
        publication_audit=data.get("publication_audit.json", {}), plan=data.get("publication_search_plan.json", {}),
        review=data.get("dossier_review.json"), funding_search_log=data.get("funding_search_log.jsonl"),
        reading_layout=layout, evidence_version=version,
        assess_investigation="investigation" in profile or "investigation_scope" in inputs,
    )
    for key in ("signals", "summary", "summary_zh", "as_of", "overall_position_signal", "postdoc_position_signal"):
        if signals.get(key) != expected_signals[key]:
            errors.append(f"position_signals.json: {key} differs from dated site evidence")

    for key in ("overall_assessment", "overall_confidence"):
        if assessment.get(key) != expected_assessment[key]:
            errors.append(f"lab_summary_assessment.json: {key} differs from evidence")
    by_name = {row["dimension"]: row for row in assessment["dimensions"]}
    for expected in expected_assessment["dimensions"]:
        name = expected["dimension"]
        for key in ("status", "confidence", "evidence_refs", "funding_sources"):
            if name not in by_name or by_name[name].get(key) != expected.get(key):
                errors.append(f"lab_summary_assessment.json: {name} {key} differs from evidence")
                break

    if assessment != expected_assessment:
        errors.append("lab_summary_assessment.json differs from recomputed judgments")
    editable = {"important_publications"}
    optional_fields = {"pi_title", "pi_email", "research_summary", "selection_gap"}
    for key in sorted((expected_profile.keys() | optional_fields) - editable):
        if (key in profile) != (key in expected_profile) or profile.get(key) != expected_profile.get(key):
            errors.append(f"lab_profile.json: {key} differs from source artifacts")

    if profile["important_publications"] != expected_profile["important_publications"]:
        errors.append("lab_profile.json: reading details changed. Edit dossier_review.json and rebuild.")
    selected = {pub["candidate_id"]: pub for pub in expected_profile["important_publications"]}
    for pub in profile.get("important_publications", []):
        cid = pub["candidate_id"]
        expected = selected.pop(cid, None)
        if expected is None:
            errors.append(f"lab_profile.json: unexpected or duplicate important publication {cid}")
            continue
        for key in expected:
            if key in {"publication_overview", "evidence_level", "summary_source", "repair_hint", "evidence_gaps"}:
                continue
            if pub.get(key) != expected[key]:
                errors.append(f"lab_profile.json: important publication {cid} {key} differs from source")
    if selected:
        errors.append("lab_profile.json: missing selected important publications")

    generated = runner["build_report"](
        inputs["lab_name"], inputs["pi_name"], inputs["institution"], papers, topics,
        expected_signals, expected_assessment, expected_profile, website, evidence)
    if not report.startswith(generated.rstrip()) or not (
            report[len(generated.rstrip()):].startswith("\n") or report == generated.rstrip()):
        errors.append("report.md: generated conclusions changed. Rebuild from reviewed inputs.")

    baseline = runner["markdown_themes"](expected_profile["research_themes"],
                                         runner["evidence_urls"](website, papers),
                                         zh=layout == 3 and profile.get("report_language") == "zh", modern=layout == 3)
    actual = re.findall(r"^## (?:Research Themes|研究主题)[ \t]*\n(.*?)(?=^## |\Z)", report, re.M | re.S)
    if len(actual) != 1 or actual[0].strip() != baseline.strip():
        errors.append("report.md: Research Themes differs from research_theme_profile.json. Run a full build.")

    # The audit describes the reviewed overview fields, including editorial full-text enrichment.
    expected = runner["build_audit"](inputs["lab_id"], website, evidence, papers, topics,
                                     signals, assessment, profile)
    for key in ("status", "metrics", "blocking", "warnings"):
        if audit.get(key) != expected[key]:
            errors.append(f"lab_summary_audit.json: stale {key}. Recompute the synthesis audit.")


def validate_artifacts(artifact_dir: Path, sample_names: bool = False) -> list[str]:
    errors: list[str] = []
    data = {}
    optional = ("discipline_context.json", "funding_records.jsonl",
                "dossier_review.json", "funding_search_log.jsonl",
                "publication_audit.json", "publication_search_plan.json")
    try:
        for name in [*SAMPLE_NAME_MAP, *optional]:
            path = resolve_path(artifact_dir, name, sample_names)
            if path is None:
                if name not in optional:
                    errors.append(f"{name}: not found")
                continue
            if name == "report.md":
                data[name] = validate_report(path, errors)
            else:
                data[name] = read_jsonl(path) if name.endswith(".jsonl") else load_json(path)
        if errors:
            return errors

        lab_id = data["lab_summary_input.json"]["lab_id"]
        for name, value in data.items():
            if name == "report.md":
                continue
            rows = value if name.endswith(".jsonl") else [value]
            if any(not isinstance(row, dict) or row.get("lab_id", lab_id) != lab_id for row in rows):
                errors.append(f"{name}: invalid record or mismatched lab_id")
        if errors:
            return errors

        site_ids = {row["evidence_id"] for row in data["lab_site_evidence.jsonl"]}
        curated = data["publications.curated.json"]
        rows = curated.get("publications", curated.get("candidates", []))
        confirmed = {p["candidate_id"] for p in rows if p.get("match_tier") == "confirmed"}
        likely = {p["candidate_id"] for p in rows if p.get("match_tier") == "likely"}
        validate_position_signals(data["position_signals.json"], site_ids, errors)
        validate_fit_assessment(data["lab_summary_assessment.json"], site_ids, confirmed | likely, errors)
        validate_lab_profile(data["lab_profile.json"], confirmed, likely, errors)
        validate_audit(data["lab_summary_audit.json"], errors)
        # Only the explicit --examples path may use the legacy bundled sample schema.
        if not sample_names and not errors:
            _check_derived_data(data, data["report.md"], errors)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        errors.append(f"Invalid profile evidence: {exc}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate lab profile synthesis artifacts")
    parser.add_argument("artifact_dir", nargs="?", help="Directory containing artifacts")
    parser.add_argument("--examples", action="store_true", help="Validate .sample. files in examples/")
    parser.add_argument("--report-package", action="store_true", help="Validate final reports/lab-summaries/<task_id>/ package")
    args = parser.parse_args()

    if args.report_package:
        if not args.artifact_dir:
            parser.error("artifact_dir is required when --report-package is used")
        report_dir = Path(args.artifact_dir)
        if not report_dir.is_dir():
            print(f"INVALID report package: not a directory: {report_dir}", file=sys.stderr)
            return 1
        errors = validate_report_package(report_dir)
        if errors:
            print(f"INVALID report package: {report_dir}", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
            return 1
        print(f"VALID report package: {report_dir}")
        return 0

    if args.examples:
        base = Path(__file__).resolve().parent.parent / "examples"
        if not base.is_dir():
            print(f"INVALID: examples directory not found: {base}", file=sys.stderr)
            return 1
        errors = validate_artifacts(base, sample_names=True)
        if errors:
            print("INVALID: synthetic examples", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
            return 1
        print("VALID: synthetic examples")
        return 0

    if not args.artifact_dir:
        parser.error("artifact_dir is required when --examples is not used")

    artifact_dir = Path(args.artifact_dir)
    if not artifact_dir.is_dir():
        print(f"INVALID: not a directory: {artifact_dir}", file=sys.stderr)
        return 1

    errors = validate_artifacts(artifact_dir, sample_names=False)
    if errors:
        print(f"INVALID: {artifact_dir}", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"VALID: {artifact_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
