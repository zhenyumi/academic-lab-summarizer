"""Export a single lab's checked snapshots as a standalone, offline reader bundle."""
from __future__ import annotations

from datetime import datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import re
import runpy
import stat
import sys
import shutil
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

import build_report_index
from privacy import MANIFEST, check_text, check_workspace, safe_public_url, snapshot
from run_academic_lab_summarizer import ROOT, read_json
from validate_lab_summary_manifest import validate_manifest

SYNTHESIS = ROOT / "modules/synthesis/scripts"
FORMAT = runpy.run_path(str(SYNTHESIS / "dossier_sections.py"))
BUILDER = runpy.run_path(str(SYNTHESIS / "build_lab_summary_html.py"))
UNSAFE = re.compile(
    r"(?:^|[\s('\"<])(?:/(?:workspace|tmp|mnt|var|Users|home|root)/|[a-z]:[\\/]|~[/\\]|\.\.[/\\])"
    r"|(?:^|[\s('\"<\\/])(?:artifacts|lab_summaries|review-backups|reports/lab-summaries)[\\/]"
    r"|(?:report_manifest|lab_summary_input|dossier_review|lab_profile)\.json\b"
    r"|\b(?:javascript|vbscript|file|mailto|tel):|data:(?:text|image|application)/", re.I
)
REBUILD = "The current evidence or report differs from the latest validated snapshot. Run a full build."


def _check_prose(text: str) -> None:
    check_text(text, "reader content")
    if UNSAFE.search(unescape(text)):
        raise ValueError("Remove private paths, internal filenames or unsafe links before export.")


def _select(directory: Path, history: bool, *, warn=True) -> list[tuple[Path, dict]]:
    root = directory.parents[1] / "reports/lab-summaries"
    if root.parent.is_symlink() or root.is_symlink() or not root.is_dir():
        raise ValueError("No local report snapshots. Run a full build first.")
    candidates = []
    for folder in root.iterdir():
        path = folder / "report_manifest.json"
        if folder.is_symlink() or path.is_symlink() or not path.is_file():
            continue
        metadata = read_json(path)
        if metadata.get("lab_id") != directory.name:
            continue
        if metadata.get("schema_version", 1) not in (1, 2) or metadata.get("reading_layout", 2) not in (2, 3):
            raise ValueError("Unknown report version. Verify the saved report before export.")
        if metadata.get("schema_version", 1) == 1 and not metadata.get("created_at"):
            if history and warn:
                print("Skipped an undated legacy report without a validated snapshot.", file=sys.stderr)
            continue
        if metadata.get("status") in ("partial", "completed"):
            try:
                created = datetime.fromisoformat(metadata["created_at"])
            except (ValueError, TypeError, KeyError):
                raise ValueError("Invalid report creation date.") from None
            if created.tzinfo is None:
                raise ValueError("Missing report creation time zone.")
            candidates.append((created, folder, metadata))
    if not candidates:
        raise ValueError("No validated report for this lab. Run a full build first.")
    candidates.sort(key=lambda row: (row[0], row[1].name), reverse=True)

    def modern(data):
        return data.get("schema_version") == 2 and "brief" in data

    if not modern(candidates[0][2]):
        raise ValueError("Latest report uses a legacy format. Run a full build before reader export.")
    if history and warn and any(not modern(data) for _, _, data in candidates):
        print("Skipped historical reports without verified summary metadata.", file=sys.stderr)
    return [(folder, data) for _, folder, data in (candidates if history else candidates[:1]) if modern(data)]


def _sources(artifacts: Path, checked: dict) -> tuple[set[str], dict]:
    """Only destinations recorded in the evidence, never arbitrary links from notes."""
    allowed, refs = set(), {}

    def collect(value, key=""):
        if isinstance(value, list):
            for item in value:
                collect(item, key)
        elif isinstance(value, dict):
            for name, item in value.items():
                if name == "resources" and isinstance(item, list):
                    item = [r for r in item if r.get("status") == "verified"]
                collect(item, name)
        elif isinstance(value, str):
            if key in {"doi", "preprint_doi"}:
                value = "https://doi.org/" + value
            elif key not in {"url", "source_url", "source_urls", "lab_url", "profile_url",
                              "full_text_url", "open_access_url", "pdf_url", "abstract_source_url", "preprint_date_source_url", "team_contribution_url"}:
                return
            if safe_public_url(value):
                allowed.add(value)

    for name in ("lab_summary_input.json", "lab_pages.jsonl", "lab_site_evidence.jsonl",
                 "publications.curated.json", "publication_evidence.jsonl", "funding_records.jsonl"):
        if name not in checked:
            continue
        if name.endswith(".jsonl"):
            data = BUILDER["read_jsonl"](artifacts / name)
        else:
            data = read_json(artifacts / name)
        collect(data)
        if name == "lab_site_evidence.jsonl":
            refs.update({f'site:{row["evidence_id"]}': row.get("source_url") for row in data})
        if name == "publications.curated.json":
            refs.update({f'pub:{row.get("candidate_id")}': row.get("source_url")
                         for row in BUILDER["_flatten_curated"](data)})
    return allowed, refs


def _check_markdown(markdown: str, allowed: set[str], refs: dict) -> set[str]:
    _check_prose(markdown)
    urls = set()
    for match in BUILDER["MD_LINK"].finditer(markdown):
        label, url = BUILDER["link_parts"](match)
        if url not in allowed or (re.fullmatch(r"(?:site|pub):\d+", label) and refs.get(label) != url):
            raise ValueError("Markdown link does not match a checked public source.")
        urls.add(url)
    rest = BUILDER["MD_LINK"].sub(lambda m: m["label"] or "", markdown)
    # Markdown also opens in third-party viewers. Exclude raw HTML, images,
    # reference-style definitions, and link syntax outside the supported subset.
    if (re.search(r"\]\(|^\s*\[[^\n]*\]\s*:|<[/!?a-z][^>]*>", rest, re.I | re.M)
            or "![" in markdown):
        raise ValueError("Reader Markdown contains embedded content or unsupported links.")
    return urls


class _Page(HTMLParser):
    """Check the extracted HTML independently from the report builder."""
    tags = set(("html head title meta style body nav header main section article h1 h2 h3 div p "
                "span strong sup a dl dt dd ul ol li table thead tbody tr th td details summary br hr").split())

    def __init__(self):
        super().__init__()
        self.anchors, self.links, self.prose = set(), [], []
        self.css = ""
        self.in_style = False
        self.articles = 0
        self.entries = []
        self.summary = []
        self.brief_cells = []
        self.cell = None
        self.in_brief = self.in_article = False
        self.work_links = {}
        self.brief_refs = []
        self.current_work = None
        self.link_key = None
        self.link_text = []
        self.in_ref = False

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if (tag not in self.tags or len(fields) != len(attrs)
                or any(key not in {"id", "class", "lang", "charset", "name", "content", "aria-label",
                                   "tabindex", "href", "rel", "open", "data-work", "data-resource"} for key in fields)
                or ("href" in fields and tag != "a")):
            raise ValueError("Unexpected markup or embedded resource in reader HTML.")
        if fields.get("id") == "brief":
            self.in_brief = True
        if tag in ("dt", "dd") and (self.in_article or self.in_brief):
            self.cell = []
            if self.in_brief and tag == "dd":
                self.brief_refs.append([])
            cells = self.entries[-1][2] if self.in_article else self.brief_cells
            cells.append((tag, self.cell))
        if tag == "h3" and fields.get("id", "").startswith("paper-"):
            self.current_work = fields["id"][6:]
        if tag == "li" and fields.get("id", "").startswith("work-"):
            self.current_work = fields["id"][5:]
        if tag == "a" and fields.get("class") == "ref":
            self.in_ref = True
            if self.in_brief:
                if self.cell is None or self.brief_cells[-1][0] != "dd":
                    raise ValueError("Misplaced reader summary citation.")
                self.brief_refs[-1].append(fields.get("href"))
        if "data-work" in fields or "data-resource" in fields:
            key = (fields.get("data-work"), fields.get("data-resource"))
            if tag != "a" or not key[0] or self.current_work != key[0] or key in self.work_links:
                raise ValueError("Misplaced or repeated work destination.")
            self.link_key = key
            self.link_text = []
            self.work_links[key] = (self.link_text, fields.get("href"))
        if tag == "style":
            self.in_style = True
        if tag == "article":
            self.articles += 1
            self.in_article = True
            self.entries.append(([], [], []))
        if "id" in fields:
            if fields["id"] in self.anchors:
                raise ValueError("Duplicate reader anchor.")
            self.anchors.add(fields["id"])
        if tag == "a":
            self.links.append(fields.get("href", ""))
            if self.in_article:
                self.entries[-1][1].append(fields.get("href", ""))

    def handle_endtag(self, tag):
        if tag in ("dt", "dd"):
            self.cell = None
        if tag == "section":
            self.in_brief = False
        if tag == "article":
            self.in_article = False
        if tag in ("li", "h3"):
            self.current_work = None
        if tag == "a":
            self.link_key = None
            self.in_ref = False
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.css += data
        else:
            self.prose.append(data)
            if self.cell is not None and not self.in_ref:
                self.cell.append(data)
            if self.in_brief and not self.in_ref:
                self.summary.append(data)
            if self.in_article:
                self.entries[-1][0].append(data)
            if self.link_key is not None:
                self.link_text.append(data)

    def check_summary(self, item, article=None):
        # Compare only this version and surface. A sentence in a different version
        # or a hidden appendix must not satisfy a missing qualification.
        rows = item["brief"]
        words, cells = self.summary, self.brief_cells
        if article is not None:
            words, links, cells = self.entries[article]
            rows = item.get("index_brief") or rows
            if links != [item["href"], item["markdown_href"]]:
                raise ValueError("Reader index points to the wrong version.")
        elif item.get("reading_layout") == 3:
            expected_refs = [["#evidence-" + r.replace(":", "-") for r in b.get("evidence_refs", [])]
                             for b in rows]
            if expected_refs != self.brief_refs:
                raise ValueError("Reader summary citations differ from the selected report.")
            actual = {k: ("".join(text), url) for k, (text, url) in self.work_links.items()}
            if actual != item["work_links"]:
                raise ValueError("A title or resource points to the wrong work or version.")
        normal = lambda text: " ".join(text.split())
        prose = normal(" ".join(words))
        if article is not None:
            for key in ("label", "pi_name", "institution", "as_of"):
                if item.get(key) and normal(item[key]) not in prose:
                    raise ValueError("Reader index identity differs from the selected report.")
        if item.get("reading_layout") == 3:
            expected = []
            for row in rows:
                body = _Page()
                body.feed(BUILDER["inline_html"](row["text"]))
                body.close()
                expected.extend([("dt", normal(row["label"])), ("dd", normal("".join(body.prose)))])
            if expected != [(tag, normal("".join(value))) for tag, value in cells]:
                raise ValueError("Reader summary differs from the selected report.")
            return
        for row in rows:
            for key in ("label", "text"):
                expected = normal(row[key])
                if expected and expected not in prose:
                    raise ValueError("Reader summary differs from the selected report.")

    def verify(self, document: str, expected_css: str, allowed: set[str], required: set[str]) -> None:
        self.feed(document)
        self.close()
        if (not self.css or self.css != expected_css or re.search(r"@import|url\s*\(", self.css, re.I)):
            raise ValueError("Missing or unsafe offline styles.")
        prose = " ".join(self.prose)
        _check_prose(prose)
        if re.search(r"\]\(", prose):
            raise ValueError("Unrendered Markdown link in reader HTML.")
        for url in self.links:
            if url.startswith("#") and url[1:] in self.anchors:
                continue
            if url not in allowed:
                raise ValueError("Broken anchor, unverified source or unexpected local link.")
        if not required.issubset(self.links):
            raise ValueError("A required report or source link is missing.")


def _verify_zip(archive: Path, output: Path, files: dict[str, bytes], versions: list) -> None:
    """Check the complete entry list before writing any bytes under a fresh root."""
    if any(not re.fullmatch(r"index\.html|(?:history/\d+/)?report\.(?:md|html)", name) for name in files):
        raise ValueError("Unexpected reader path.")
    with ZipFile(archive) as bundle:
        entries = bundle.infolist()
        if bundle.comment or len(entries) != len(files) or set(bundle.namelist()) != set(files):
            raise ValueError("Reader ZIP has missing, duplicate or unexpected entries.")
        for info in entries:
            if (info.orig_filename != info.filename or info.comment or info.extra or info.flag_bits
                    or info.file_size != len(files[info.filename]) or info.compress_type != ZIP_DEFLATED
                    or not stat.S_ISREG(info.external_attr >> 16)):
                raise ValueError("Unexpected ZIP entry metadata.")
        output.mkdir()
        for name, expected in files.items():
            path = output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bundle.read(name))
            if path.read_bytes() != expected:
                raise ValueError("Reader ZIP bytes differ from the selected report.")
    targets = set(files) - {"index.html"}
    index = (output / "index.html").read_text(encoding="utf-8")
    index_sources = set()
    for prefix, allowed, refs, item in versions:
        report = (output / prefix / "report.html").read_text(encoding="utf-8")
        markdown = (output / prefix / "report.md").read_text(encoding="utf-8")
        required = _check_markdown(markdown, allowed, refs)
        page = _Page()
        page.verify(report, BUILDER["styles"](item.get("reading_layout")), allowed, required)
        if not {"brief", "coverage", "evidence-sources", "report"} <= page.anchors:
            raise ValueError("Missing reader report section.")
        page.check_summary(item)
        index_sources.update(allowed)
    page = _Page()
    page.verify(index, build_report_index.styles(), targets | index_sources, targets)
    if page.articles != len(versions):
        raise ValueError("Reader index scope differs from the selected reports.")
    for i, (_, _, _, item) in enumerate(versions):
        page.check_summary(item, i)


def _render(folder, metadata, identity, current, prefix):
    artifacts = folder / "artifacts"
    if (any((folder / p).is_symlink() for p in ("report.md", "report.html", "assets", "artifacts"))
            or not artifacts.is_dir() or (folder / "assets/styles.css").is_symlink()
            or metadata.get("task_id") != folder.name
            or metadata.get("primary_report") != "report.html" or metadata.get("markdown_report") != "report.md"):
        raise ValueError("Invalid report layout. Restore the full package or rebuild.")
    checked = check_workspace(artifacts)
    if current is not None and checked != current:
        raise ValueError(REBUILD)
    if {p.name for p in artifacts.iterdir()} != set(checked):
        raise ValueError("Unexpected files in report artifacts.")
    profile = read_json(artifacts / "lab_profile.json")
    manifest = read_json(artifacts / MANIFEST)
    inputs = read_json(artifacts / "lab_summary_input.json")
    validator = runpy.run_path(str(SYNTHESIS / "validate_lab_summary_artifacts.py"))
    if (any(row.get(key) != value for row in (profile, manifest, inputs) for key, value in identity.items())
            or manifest.get("schema_version") != 2 or manifest.get("example_only")
            or validate_manifest(manifest) or validator["validate_report_package"](folder)
            or validator["validate_artifacts"](artifacts)):
        raise ValueError("Invalid or mismatched private report snapshot. Rebuild before export.")
    allowed, refs = _sources(artifacts, checked)
    markdown = (artifacts / "report.md").read_text(encoding="utf-8-sig")
    _check_markdown(markdown, allowed, refs)
    document = BUILDER["render_snapshot"](artifacts, markdown, profile, manifest, checked, reader=True)
    if profile.get("evidence_version"):
        parser = validator["ReportLinks"]()
        parser.feed(document)
        parser.close()
        parser.check_sources(artifacts, profile)
    if snapshot(artifacts) != checked:
        raise ValueError("Snapshot changed during export. Retry from a stable workspace.")
    label = profile["lab_name"]
    if prefix:
        label += (" · 历史版本 " if profile.get("report_language") == "zh" else " · Earlier version ") + prefix.split("/")[1]
    item = {key: profile.get(key) for key in ("pi_name", "as_of", "report_language", "brief")}
    if profile.get("reading_layout") == 3:
        links = {}
        zh = profile.get("report_language") == "zh"
        selected = {p["candidate_id"] for p in profile.get("important_publications", [])}
        for work in BUILDER["_flatten_curated"](read_json(artifacts / "publications.curated.json")):
            if work.get("match_tier") == "rejected":
                continue
            cid = str(work["candidate_id"])
            name, url = FORMAT["work_link"](work, zh)
            if url:
                links[cid, None] = (name, url)
                if work["candidate_id"] in selected:
                    links[cid, "title"] = (name, url)
            for i, pair in enumerate(FORMAT["resource_links"](work, zh)):
                links[cid, str(i)] = pair
        item.update(reading_layout=3, work_links=links, index_brief=profile["index_brief"],
                    institution=profile["institution"])
    item.update(label=label, href=prefix + "report.html", markdown_href=prefix + "report.md")
    return item, document, markdown, allowed, refs


def _install(stage: Path, destination: Path) -> None:
    # Keep the previous directory outside temporary storage until the rename
    # succeeds. Even interruption of the rollback cannot erase the old copy.
    previous = destination.with_name("." + destination.name + ".previous")
    if previous.exists() or previous.is_symlink():
        raise ValueError("Previous reader backup still exists. Check the interrupted export before retrying.")
    if destination.exists():
        if any(destination.iterdir()) and not (destination / "reader.zip").is_file():
            raise ValueError("Reader destination already contains other files.")
        for path in destination.rglob("*"):
            name = path.relative_to(destination).as_posix()
            pattern = r"history(?:/\d+)?" if path.is_dir() else r"(?:reader\.zip|index\.html|(?:history/\d+/)?report\.(?:md|html))"
            if path.is_symlink() or not re.fullmatch(pattern, name):
                raise ValueError("Unexpected files at the reader destination. Preserve them separately.")
        destination.rename(previous)
    try:
        stage.rename(destination)
    except BaseException:
        if previous.exists():
            previous.rename(destination)
        raise
    if previous.exists():
        shutil.rmtree(previous)


def export_reader(directory: Path, history: bool = False) -> Path:
    """Return reader.zip and publish the exact verified extraction alongside it."""
    directory = directory.absolute()
    if (directory.parent.name != "lab_summaries" or directory.is_symlink()
            or directory.parent.is_symlink() or not directory.is_dir()):
        raise ValueError("Expected a local lab_summaries/<lab_id> directory.")
    before = check_workspace(directory)
    if MANIFEST not in before or "lab_summary_input.json" not in before:
        raise ValueError(REBUILD)
    inputs = read_json(directory / "lab_summary_input.json")
    identity = {key: inputs[key] for key in ("lab_id", "pi_name", "institution", "lab_url")}
    if identity["lab_id"] != directory.name:
        raise ValueError("Mismatched lab identity.")
    chosen = _select(directory, history)
    parent = directory.parents[1] / "reader"
    destination = parent / directory.name
    if parent.is_symlink() or destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        raise ValueError("Expected a local reader destination.")
    items, versions, files = [], [], {}
    for i, (folder, metadata) in enumerate(chosen):
        prefix = f"history/{i:02d}/" if i else ""
        item, document, markdown, allowed, refs = _render(folder, metadata, identity, before if not i else None, prefix)
        items.append(item)
        versions.append((prefix, allowed, refs, item))
        files[prefix + "report.html"] = document.encode()
        files[prefix + "report.md"] = markdown.encode()
    files["index.html"] = build_report_index.render_index(items, reader=True).encode()
    parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        archive = Path(tmp) / "reader.zip"
        stage = Path(tmp) / "verified"
        try:
            with ZipFile(archive, "x") as bundle:
                for name, data in files.items():
                    info = ZipInfo(name)
                    info.external_attr = (stat.S_IFREG | 0o600) << 16
                    bundle.writestr(info, data, compress_type=ZIP_DEFLATED)
            _verify_zip(archive, stage, files, versions)
        except BadZipFile:
            raise ValueError("Reader ZIP could not be verified.") from None
        archive.rename(stage / archive.name)
        if snapshot(directory) != before or _select(directory, history, warn=False) != chosen:
            raise ValueError(REBUILD)
        _install(stage, destination)
    return destination / "reader.zip"
