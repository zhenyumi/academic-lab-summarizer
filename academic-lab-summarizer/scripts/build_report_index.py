"""Build an index of private reports, or render a supplied selection for readers."""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from privacy import check_text
finally:
    sys.path.pop(0)


def e(value):
    return html.escape(str(value or ""))


def scan_lab_summary_reports(reports_dir: Path) -> list[dict]:
    results = []
    base = reports_dir / "lab-summaries"
    if base.is_symlink():
        raise ValueError("The report directory must be local.")
    for folder in sorted(base.iterdir()) if base.is_dir() else ():
        path = folder / "report_manifest.json"
        if folder.is_symlink() or path.is_symlink() or not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or data.get("schema_version", 1) not in (1, 2):
            raise ValueError("Unrecognized report format. Keep the previous index and verify report metadata.")
        if data.get("reading_layout", 2) not in (2, 3):
            raise ValueError("Unknown reading layout. Keep the last validated index.")
        if data.get("reading_layout") == 3:
            source = folder / "artifacts" / "lab_profile.json"
            if source.parent.is_symlink() or source.is_symlink() or not source.is_file():
                raise ValueError("Missing profile for the index. Check the saved report.")
            profile = json.loads(source.read_text(encoding="utf-8"))
            for field in ("brief", "index_brief", "reading_layout", "as_of", "lab_id", "pi_name"):
                if data.get(field) != profile.get(field):
                    raise ValueError("Index differs from its report. Rebuild from verified evidence.")
        if any((folder / name).is_symlink() for name in ("report.md", "report.html")):
            raise ValueError("Linked report files cannot be indexed.")
        if not (folder / "report.html").is_file():
            continue
        # Never turn an arbitrary manifest path into an index link.
        prefix = "lab-summaries/" + quote(folder.name, safe="") + "/"
        check_text(folder.name, "report name")
        results.append({
            "label": data.get("label") or folder.name,
            "href": prefix + "report.html",
            "markdown_href": prefix + "report.md" if (folder / "report.md").is_file() else "",
            "pi_name": data.get("pi_name"),
            "as_of": data.get("as_of"),
            "created_at": data.get("created_at", ""),
            "brief": data.get("brief") or [],
            "index_brief": data.get("index_brief"),
            "institution": profile.get("institution") if data.get("reading_layout") == 3 else None,
            "report_language": data.get("report_language", "en"),
        })
    return sorted(results, key=lambda r: (r["created_at"], r["href"]), reverse=True)


def styles() -> str:
    return """
:root { color-scheme: light; --line: #d9e2ec; --muted: #465866; }
* { box-sizing: border-box; }
body { margin: 0; font: 1rem/1.6 system-ui, sans-serif; color: #1f2933; background: #f7fafc; overflow-wrap: anywhere; }
main { max-width: 53rem; margin: auto; padding: clamp(1rem, 4vw, 3rem); }
a:focus-visible { outline: 3px solid #b56818; outline-offset: 4px; }
a { color: #125f57; text-underline-offset: .18em; }
h1, h2 { line-height: 1.25; margin: 0 0 .5em; }
h1 { font-size: clamp(1.5rem, 5vw, 2rem); }
h2 { font-size: 1.25rem; }
p { margin: .3em 0; color: var(--muted); }
article { margin: 1.5rem 0; padding: clamp(1rem, 3vw, 2rem); background: white; border: 1px solid var(--line); border-radius: .5rem; border-top: 4px solid #13665e; break-inside: avoid; }
dl { margin-bottom: 0; }
dl div { border-top: 1px solid var(--line); padding: .6rem 0; display: grid; gap: .5rem; grid-template-columns: 22% 1fr; }
dt { font-weight: 650; }
dd { margin: 0; }
@media (max-width: 640px) { dl div { grid-template-columns: 1fr; gap: 0; } }
@media print { main, article { padding: 0; } article { border: 0; } body { background: white; } h2 { break-after: avoid; } }
""".strip() + "\n"


def render_items(items: list[dict]) -> str:
    if not items:
        return "<p>No lab summary reports found.</p>"
    builder = Path(__file__).resolve().parents[1] / "modules/synthesis/scripts/build_lab_summary_html.py"
    inline = runpy.run_path(str(builder))["inline_html"]
    articles = []
    for item in items:
        zh = item.get("report_language") == "zh"
        brief = item.get("index_brief") or item.get("brief") or []
        for value in (item.get("label"), item.get("pi_name"), item.get("as_of"), item.get("institution"), brief):
            check_text(str(value or ""), "index entry")
        meta = []
        if item.get("pi_name"):
            meta.append(e(item["pi_name"]))
        if item.get("institution"):
            meta.append(e(item["institution"]))
        if item.get("as_of"):
            meta.append(("核查日期 " if zh else "As of ") + e(item["as_of"]))
        if item.get("markdown_href"):
            meta.append(f'<a href="{e(item["markdown_href"])}">Markdown</a>')
        rows = "".join(f'<div><dt>{e(b["label"])}</dt><dd>{inline(b["text"])}</dd></div>' for b in brief)
        fallback = "请打开报告核对证据与局限。" if zh else "Open the report for evidence and limitations."
        summary = f"<dl>{rows}</dl>" if rows else f"<p>{fallback}</p>"
        articles.append(f"""
        <article lang="{'zh' if zh else 'en'}">
          <h2><a href="{e(item['href'])}">{e(item['label'])}</a></h2>
          <p>{" · ".join(meta)}</p>
          {summary}
        </article>""")
    return "".join(articles)


def render_index(items: list[dict], *, reader: bool = False) -> str:
    zh = bool(items) and items[0].get("report_language") == "zh"
    title = "实验室报告" if zh else "Lab summary reports"
    css = f"<style>{styles()}</style>" if reader else '<link rel="stylesheet" href="assets/styles.css">'
    return f"""<!doctype html>
<html lang="{'zh' if zh else 'en'}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <title>{title}</title>
  {css}
</head>
<body><main>
  <h1>{title}</h1>
  {render_items(items)}
</main></body>
</html>
"""


def build(workspace_dir: Path) -> Path:
    reports = workspace_dir / "reports"
    assets = reports / "assets"
    if reports.is_symlink() or assets.is_symlink():
        raise ValueError("The report index must use local directories.")
    items = scan_lab_summary_reports(reports)
    title = "打开实验室报告" if items and items[0].get("report_language") == "zh" else "Open lab summary reports"
    outputs = {
        assets / "styles.css": styles(),
        reports / "index.html": render_index(items),
        workspace_dir / "academic-lab-summarizer-reports.html": f"""<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta http-equiv="refresh" content="0; url=reports/index.html">
<a href="reports/index.html">{title}</a>
""",
    }
    assets.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=workspace_dir) as tmp:
        stage = Path(tmp)
        for path, content in outputs.items():
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError("Expected regular files for report indexes.")
            (stage / path.name).write_text(content, encoding="utf-8")
        installed = []
        try:
            for path in outputs:
                backup = stage / ("old-" + path.name)
                if path.exists():
                    path.replace(backup)
                installed.append((path, backup))
                (stage / path.name).replace(path)
        except BaseException:
            for path, backup in reversed(installed):
                if backup.exists():
                    backup.replace(path)
                else:
                    path.unlink(missing_ok=True)
            raise
    return reports


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace_dir", type=Path, help="Workspace root containing reports/")
    args = parser.parse_args()
    build(args.workspace_dir)
    print("Report index written to reports/index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
