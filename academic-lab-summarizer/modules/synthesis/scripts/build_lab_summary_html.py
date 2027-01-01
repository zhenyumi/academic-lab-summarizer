"""Build the HTML and Markdown package from validated local artifacts."""

from __future__ import annotations

import argparse
import html
import json
import re
import runpy
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
try:
    from privacy import check_workspace, safe_public_url
finally:
    sys.path.pop(0)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8-sig")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    items: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def slugify(value: str, fallback: str = "lab-summary") -> str:
    text = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return text[:80] or fallback


def workspace_for_lab_summaries(lab_summaries_dir: Path) -> Path:
    resolved = lab_summaries_dir.resolve()
    if resolved.name == "artifacts" and len(resolved.parents) >= 4:
        if resolved.parents[1].name == "lab-summaries" and resolved.parents[2].name == "reports":
            return resolved.parents[3]
    if resolved.parent.name == "lab_summaries":
        if resolved.parent.parent.name == "runs":
            return resolved.parent.parent.parent
        return resolved.parent.parent
    return resolved.parent


def reserve_task_dir(base_dir: Path, preferred_task_id: str) -> Path:
    task_dir = base_dir / preferred_task_id
    if not task_dir.exists():
        return task_dir
    for i in range(2, 100):
        candidate = base_dir / f"{preferred_task_id}-{i:02d}"
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Unable to reserve report directory under {base_dir}")


def report_dir_for_lab_summaries(lab_summaries_dir: Path, profile: dict[str, Any], manifest: dict[str, Any]) -> Path:
    # Rebuilding an older package must not inherit unrelated files or overwrite the original.
    workspace = workspace_for_lab_summaries(lab_summaries_dir)
    label = (
        profile.get("lab_name")
        or manifest.get("lab_name")
        or profile.get("pi_name")
        or manifest.get("pi_name")
        or urlparse(profile.get("lab_url") or manifest.get("lab_url") or "").netloc
        or "lab-summary"
    )
    task_id = f"{utc_timestamp()}-{slugify(str(label))}"
    return reserve_task_dir(workspace / "reports" / "lab-summaries", task_id)


def relpath(path: Path, base: Path) -> str:
    return path.resolve().relative_to(base.resolve()).as_posix()


# The report generator emits a small Markdown subset. Handle links before
# formatting text so untrusted labels can never become tags or attributes.
MD_LINK = re.compile(
    r"\[(?P<label>(?:[^\[\]\n\\]|\\.|\[[^\[\]\n]*\])*)\]\("
    r"(?:<(?P<angle>[^<>\s]+)>|(?P<plain>(?:[^\s<>()]|\([^\s<>()]*\))+))\)"
    r"|<(?P<auto>https?://[^<>\s]+)>", re.I
)


def link_parts(match):
    url = match["auto"] or match["angle"] or match["plain"]
    return match["label"] or url, url


def inline_html(text: str, render_ref=None) -> str:
    def prose(s):
        escaped = e(s.replace("&#124;", "|"))
        escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
        if render_ref:
            escaped = re.sub(r"\[((?:pub|site):\d+)\]", lambda m: render_ref(m[1]), escaped)
        return escaped

    result, start = [], 0
    for match in MD_LINK.finditer(text):
        label, url = link_parts(match)
        result.append(prose(text[start:match.start()]))
        if safe_public_url(url):
            result.append(f'<a href="{e(url)}" rel="noreferrer">{e(label)}</a>')
        elif match["label"]:
            result.append(e(label))
        start = match.end()
    return "".join(result) + prose(text[start:])


def md_to_html(text: str, render_ref=None) -> str:
    out, block = [], ""
    lines = text.splitlines()
    for i, line in enumerate(lines + [""]):
        line = line.strip()
        target = ""
        if line.startswith("|") and line.endswith("|"):
            target = "table"
        elif line.startswith(("- ", "* ")):
            target = "ul"
        elif re.match(r"^\d+\. ", line):
            target = "ol"
        if target != block:
            if block:
                out.append("</table></div>" if block == "table" else f"</{block}>")
            if target:
                out.append('<div class="table-scroll" tabindex="0"><table class="md-table">'
                           if target == "table" else f"<{target}>")
            block = target
        if not line or re.fullmatch(r"\|[-\s|:]+\|", line):
            continue
        if block == "table":
            heading = i + 1 < len(lines) and re.fullmatch(r"\|[-\s|:]+\|", lines[i + 1].strip())
            tag = "th" if heading else "td"
            cells = re.split(r"(?<!\\)\|", line[1:-1])
            row = "".join(f"<{tag}>{inline_html(c.strip(), render_ref)}</{tag}>" for c in cells)
            out.append(f"<tr>{row}</tr>")
        elif block in ("ul", "ol"):
            out.append(f"<li>{inline_html(line.split(' ', 1)[1], render_ref)}</li>")
        elif line == "---":
            out.append("<hr>")
        elif match := re.match(r"^(#{1,3}) (.*)", line):
            level = len(match[1])
            out.append(f"<h{level}>{inline_html(match[2], render_ref)}</h{level}>")
        else:
            out.append(f"<p>{inline_html(line, render_ref)}</p>")
    return "\n".join(out)


def styles(layout=None) -> str:
    if layout == 3:
        return READING_STYLES
    return """
:root {
  color-scheme: light;
  --ink: oklch(20% 0.018 250);
  --muted: oklch(48% 0.014 250);
  --border: oklch(90% 0.008 250);
  --bg: oklch(97.5% 0.004 250);
  --surface: oklch(99.5% 0.003 250);
  --accent: oklch(48% 0.15 260);
  --accent-hover: oklch(40% 0.17 260);
  --accent-subtle: oklch(94% 0.02 260);
  --ok: oklch(52% 0.13 150);
  --ok-text: oklch(28% 0.08 150);
  --ok-bg: oklch(95% 0.025 150);
  --warn: oklch(78% 0.11 80);
  --warn-text: oklch(35% 0.1 80);
  --warn-bg: oklch(96% 0.025 80);
  --err: oklch(72% 0.1 25);
  --err-text: oklch(35% 0.13 25);
  --err-bg: oklch(96% 0.025 25);
  --tint-bg: oklch(95% 0.008 250);
  --nav-bg: oklch(99% 0.004 250);
  --nav-shadow: oklch(80% 0.005 250 / 12%);

  --text-xs: 0.75rem;
  --text-sm: 0.875rem;
  --text-base: 1.0625rem;
  --text-lg: 1.3125rem;
  --text-xl: 1.625rem;
  --text-2xl: 2rem;

  --space-1: 4px;
  --space-2: 8px;
  --space-3: 12px;
  --space-4: 16px;
  --space-5: 20px;
  --space-6: 24px;
  --space-8: 32px;
  --space-10: 40px;
  --space-12: 48px;

  --nav-height: 48px;
  --radius-sm: 4px;
  --radius-md: 8px;
  --radius-full: 999px;
}

[data-text-size="sm"] {
  --text-xs: 0.6875rem;
  --text-sm: 0.8125rem;
  --text-base: 0.9375rem;
  --text-lg: 1.1875rem;
  --text-xl: 1.4375rem;
  --text-2xl: 1.75rem;
}
[data-text-size="lg"] {
  --text-xs: 0.8125rem;
  --text-sm: 0.9375rem;
  --text-base: 1.1875rem;
  --text-lg: 1.5rem;
  --text-xl: 1.875rem;
  --text-2xl: 2.375rem;
}

*, *::before, *::after { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif;
  font-size: var(--text-base);
  line-height: 1.6;
  color: var(--ink);
  background: var(--bg);
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  font-kerning: normal;
}
h1, h2, h3 { text-wrap: balance; margin: 0; }

.sticky-nav {
  position: sticky;
  top: 0;
  z-index: 100;
  background: var(--nav-bg);
  border-bottom: 1px solid var(--border);
  box-shadow: 0 1px 3px var(--nav-shadow);
  height: var(--nav-height);
  display: flex;
  align-items: center;
  padding: 0 var(--space-6);
  gap: var(--space-2);
}
.sticky-nav .nav-links {
  display: flex;
  gap: var(--space-1);
  flex: 1;
  overflow-x: auto;
  scrollbar-width: none;
}
.sticky-nav .nav-links::-webkit-scrollbar { display: none; }
.sticky-nav a {
  display: inline-flex;
  align-items: center;
  padding: var(--space-1) var(--space-3);
  border-radius: var(--radius-sm);
  font-size: var(--text-sm);
  font-weight: 500;
  color: var(--muted);
  text-decoration: none;
  white-space: nowrap;
  transition: background 0.15s, color 0.15s;
}
.sticky-nav a:hover { background: var(--tint-bg); color: var(--ink); }
.sticky-nav a:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.sticky-nav a.active { background: var(--accent-subtle); color: var(--accent); font-weight: 600; }

.font-toggle {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  margin-left: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: hidden;
  flex-shrink: 0;
}
.font-toggle button {
  border: none;
  background: transparent;
  padding: var(--space-1) var(--space-2);
  font-size: var(--text-sm);
  font-weight: 500;
  color: var(--muted);
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
  line-height: 1;
  font-family: inherit;
}
.font-toggle button:hover { background: var(--tint-bg); color: var(--ink); }
.font-toggle button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.font-toggle button.active { background: var(--accent); color: oklch(99% 0.003 260); }

header {
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  padding: var(--space-8) var(--space-6);
}
header h1 {
  font-size: var(--text-2xl);
  font-weight: 700;
  margin-bottom: var(--space-2);
  line-height: 1.25;
  letter-spacing: -0.01em;
}
header p { margin: 0 0 var(--space-1); font-size: var(--text-base); color: var(--muted); }
header .lab-url { color: var(--accent); }

.badge-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: var(--space-3);
}

main {
  max-width: 72rem;
  margin: 0 auto;
  padding: var(--space-8) var(--space-6);
}

a {
  color: var(--accent);
  overflow-wrap: anywhere;
  text-decoration: none;
}
a:hover { color: var(--accent-hover); text-decoration: underline; }
a:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 2px; }

.muted { color: var(--muted); }

.status {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: var(--radius-full);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.02em;
  background: var(--tint-bg);
  color: var(--muted);
}
.status.pass, .status.completed, .status.review, .status.assessed { background: var(--ok-bg); color: var(--ok-text); }
.status.partial { background: var(--warn-bg); color: var(--warn-text); }
.status.fail, .status.unavailable { background: var(--err-bg); color: var(--err-text); }
.status.unknown, .status.skipped { background: var(--tint-bg); color: var(--muted); }

.fit-badge {
  display: inline-flex;
  align-items: center;
  padding: 5px 14px;
  border-radius: var(--radius-full);
  font-size: var(--text-sm);
  font-weight: 600;
  background: var(--tint-bg);
  color: var(--muted);
}
.fit-badge.strong_profile, .fit-badge.excellent, .fit-badge.promising { background: var(--ok-bg); color: var(--ok-text); }
.fit-badge.usable_profile, .fit-badge.possible { background: var(--warn-bg); color: var(--warn-text); }
.fit-badge.limited_profile, .fit-badge.unlikely { background: var(--err-bg); color: var(--err-text); }
.fit-badge.unknown { background: var(--tint-bg); color: var(--muted); }

section {
  margin-bottom: var(--space-10);
  scroll-margin-top: 64px;
}
section h2 {
  font-size: var(--text-xl);
  font-weight: 700;
  margin-bottom: var(--space-5);
  line-height: 1.3;
  letter-spacing: -0.005em;
  padding-bottom: var(--space-2);
  border-bottom: 2px solid var(--border);
}

.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: var(--space-5);
  margin-bottom: var(--space-3);
}
.card h3 {
  font-size: var(--text-lg);
  font-weight: 600;
  margin-bottom: var(--space-2);
}

.theme {
  margin-bottom: var(--space-4);
  padding-bottom: var(--space-4);
  border-bottom: 1px solid var(--border);
}
.theme:last-child { border-bottom: none; }
.theme-title { font-weight: 600; font-size: var(--text-base); }
.theme-description { font-size: var(--text-sm); color: var(--ink); margin-top: var(--space-1); line-height: 1.5; }
.theme-detail { font-size: var(--text-sm); color: var(--muted); margin-top: var(--space-1); }

.pill-list { display: flex; flex-wrap: wrap; gap: var(--space-2); margin: var(--space-2) 0 var(--space-3); }
.pill {
  display: inline-flex;
  align-items: center;
  padding: 4px 12px;
  border-radius: var(--radius-full);
  font-size: var(--text-sm);
  font-weight: 500;
  background: var(--accent-subtle);
  color: var(--accent);
}
.pill.neutral { background: var(--tint-bg); color: var(--ink); }
.pill.ok { background: var(--ok-bg); color: var(--ok-text); }
.pill.warn { background: var(--warn-bg); color: var(--warn-text); }
.research-summary { margin-top: var(--space-3); font-size: var(--text-base); color: var(--ink); max-width: 72ch; line-height: 1.55; }
.funding-group-title { font-size: var(--text-sm); font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); margin: var(--space-4) 0 var(--space-2); }
.funding-group-title:first-child { margin-top: 0; }

.confidence {
  font-size: var(--text-xs);
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: var(--tint-bg);
  color: var(--muted);
  margin-left: var(--space-2);
  font-weight: 500;
}
.confidence.high { background: var(--ok-bg); color: var(--ok-text); }
.confidence.medium { background: var(--warn-bg); color: var(--warn-text); }
.confidence.low { background: var(--err-bg); color: var(--err-text); }

.ref {
  font-family: "SF Mono", "Cascadia Code", "Consolas", monospace;
  font-size: var(--text-xs);
  color: var(--accent);
  text-decoration: none;
  border-bottom: 1px dashed var(--accent);
  transition: color 150ms, border-color 150ms;
}
.ref:hover { color: var(--accent-hover); border-bottom-style: solid; text-decoration: none; }
.ref:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-bottom: none; border-radius: 2px; }

.md-table {
  border-collapse: collapse;
  width: 100%;
  margin: var(--space-4) 0;
  font-size: var(--text-sm);
}
.md-table th, .md-table td {
  border: 1px solid var(--border);
  padding: var(--space-3) var(--space-4);
  text-align: left;
}
.md-table th {
  background: var(--tint-bg);
  font-weight: 600;
  font-size: var(--text-xs);
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--muted);
}
.md-table td { vertical-align: top; font-size: var(--text-base); }
.md-table tr:hover td { background: oklch(98% 0.005 250); }

.limitations {
  background: var(--err-bg);
  border: 1px solid var(--err);
  border-radius: var(--radius-md);
  padding: var(--space-5);
}
.limitations h2 { color: var(--err-text); border-bottom-color: oklch(85% 0.04 25); }
.limitations li { margin-bottom: var(--space-2); font-size: var(--text-base); }

.audit-section {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: var(--space-4);
}
.audit-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: var(--space-5);
}
.audit-card h3 { font-size: var(--text-base); font-weight: 600; margin-bottom: var(--space-3); }
.audit-card .audit-metrics { font-size: var(--text-sm); display: flex; flex-wrap: wrap; gap: var(--space-3); align-items: flex-start; }
.audit-card .audit-metrics .muted { white-space: normal; }
.audit-card .audit-warnings { font-size: var(--text-sm); margin-top: var(--space-3); }

.artifacts { margin-bottom: var(--space-8); }
.artifacts a {
  display: block;
  padding: var(--space-1) 0;
  font-size: var(--text-sm);
}

.pub-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 3px solid var(--accent);
  border-radius: var(--radius-md);
  padding: var(--space-5);
  margin-bottom: var(--space-4);
}
.pub-card-header {
  display: flex;
  align-items: baseline;
  gap: var(--space-3);
  margin-bottom: var(--space-2);
}
.pub-number {
  font-size: var(--text-xl);
  font-weight: 800;
  color: var(--accent);
  line-height: 1;
  flex-shrink: 0;
}
.pub-title {
  font-size: var(--text-lg);
  font-weight: 700;
  color: var(--ink);
  line-height: 1.35;
}
.pub-year-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: var(--radius-full);
  font-size: var(--text-xs);
  font-weight: 600;
  background: var(--accent-subtle);
  color: var(--accent);
  flex-shrink: 0;
}
.pub-overview { margin-top: var(--space-4); }
.pub-field { margin-top: var(--space-3); }
.pub-field-label {
  font-weight: 600;
  font-size: var(--text-sm);
  color: var(--accent);
  text-transform: uppercase;
  letter-spacing: 0.04em;
  margin-bottom: 2px;
}
.pub-field-value { font-size: var(--text-base); color: var(--ink); line-height: 1.6; }
.pub-overview-limited { font-size: var(--text-sm); font-style: italic; color: var(--muted); }
.pub-one-line { font-size: var(--text-base); margin-top: var(--space-1); }
.pub-authors { font-size: var(--text-sm); color: var(--muted); margin-top: var(--space-1); line-height: 1.5; }
.pi-author { font-weight: 700; color: var(--accent); }
.pub-meta { font-size: var(--text-sm); color: var(--muted); margin-top: var(--space-1); }
.pub-refs { font-size: var(--text-xs); margin-top: var(--space-2); }

.position-detail { font-size: var(--text-base); }
.position-refs { font-size: var(--text-xs); color: var(--muted); }
.fit-refs { font-size: var(--text-xs); }
.fit-status { margin-left: var(--space-2); }
.overall-status { margin-left: var(--space-2); }

.evidence-panel { margin-top: var(--space-4); }
.evidence-group-title { font-size: var(--text-base); font-weight: 600; margin: var(--space-5) 0 var(--space-2); }
.evidence-group-title:first-child { margin-top: 0; }
.evidence-item {
  padding: var(--space-3) var(--space-4);
  border-left: 3px solid transparent;
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  margin-bottom: var(--space-1);
  transition: border-color 200ms, background 200ms;
  scroll-margin-top: 64px;
}
.evidence-item:target {
  border-left-color: var(--accent);
  background: var(--accent-subtle);
  animation: evidence-highlight 2.5s ease-out;
}
.evidence-item-header {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-bottom: var(--space-1);
}
.evidence-id {
  font-family: "SF Mono", "Cascadia Code", "Consolas", monospace;
  font-size: var(--text-xs);
  font-weight: 600;
  color: var(--accent);
}
.evidence-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: var(--radius-full);
  font-size: var(--text-xs);
  font-weight: 500;
  background: var(--tint-bg);
  color: var(--muted);
}
.evidence-badge.research_description { background: var(--ok-bg); color: var(--ok-text); }
.evidence-badge.confirmed { background: var(--ok-bg); color: var(--ok-text); }
.evidence-badge.profile_snippet { background: var(--warn-bg); color: var(--warn-text); }
.evidence-badge.likely { background: var(--warn-bg); color: var(--warn-text); }
.evidence-badge.link_text_only { background: var(--err-bg); color: var(--err-text); }
.evidence-snippet { font-size: var(--text-base); color: var(--ink); line-height: 1.6; margin-bottom: var(--space-1); }
.evidence-url { font-size: var(--text-sm); color: var(--accent); word-break: break-all; }

@keyframes evidence-highlight {
  0% { background: oklch(94% 0.06 250); }
  100% { background: transparent; }
}

details { margin-bottom: var(--space-4); }
details > summary {
  cursor: pointer;
  font-weight: 600;
  font-size: var(--text-base);
  padding: var(--space-3) 0;
  list-style: none;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  user-select: none;
  color: var(--ink);
}
details > summary::before {
  content: '\\25B8';
  font-size: var(--text-sm);
  transition: transform 150ms cubic-bezier(0.25, 1, 0.5, 1);
  display: inline-block;
  flex-shrink: 0;
}
details[open] > summary::before {
  transform: rotate(90deg);
}
details > summary:hover { color: var(--accent); }
details > summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 2px; }
details > .details-content { padding: var(--space-2) 0 var(--space-2) var(--space-5); }

.all-pubs-item {
  padding: var(--space-2) 0;
  border-bottom: 1px solid var(--border);
  font-size: var(--text-base);
  line-height: 1.6;
}
.all-pubs-item:last-child { border-bottom: none; }
.all-pubs-year { font-weight: 600; color: var(--muted); margin-right: var(--space-2); }
.all-pubs-authors { font-size: var(--text-sm); color: var(--muted); margin-left: var(--space-1); }
.all-pubs-venue { font-style: italic; color: var(--muted); }
.all-pubs-doi { font-size: var(--text-sm); }

.report-body {
  font-size: var(--text-base);
  line-height: 1.7;
  max-width: 72ch;
}
.report-body h1 { font-size: var(--text-xl); margin: var(--space-6) 0 var(--space-3); }
.report-body h2 { font-size: var(--text-lg); margin: var(--space-5) 0 var(--space-3); border: none; padding: 0; }
.report-body h3 { font-size: var(--text-base); margin: var(--space-4) 0 var(--space-2); }
.report-body p { margin: var(--space-2) 0; }
.report-body ul { margin: var(--space-2) 0; padding-left: var(--space-5); }

body { overflow-wrap: break-word; overflow-wrap: anywhere; }
:lang(zh) { line-height: 1.75; }
header, main { max-width: 64rem; margin-inline: auto; }
.pub-title, .nav-links, .card { min-width: 0; }
.pub-card-header, .evidence-item-header { flex-wrap: wrap; }
.pub-title { flex: 1 1 65%; }
.table-scroll { overflow-x: auto; max-width: 100%; }
.table-scroll table { min-width: 36rem; }
.brief { margin-bottom: var(--space-6); }
.brief dl { margin: 0; }
.brief div { display: grid; grid-template-columns: minmax(8rem, 22%) 1fr; gap: var(--space-3);
  border-bottom: 1px solid var(--border); padding-block: var(--space-3); }
.brief dt { color: var(--accent); font-weight: 650; }
.brief dd { margin: 0; }
.brief h2 { margin-bottom: var(--space-1); }
main a, header a { text-underline-offset: .18em; text-decoration: underline; }

@media (max-width: 640px) {
  .brief div { grid-template-columns: 1fr; gap: 2px; }
  .pub-card, .card, .limitations { padding: var(--space-3); }
  details > .details-content { padding-left: 0; }
  header, main { padding: var(--space-4); }

  .audit-section { grid-template-columns: 1fr; }
  .sticky-nav { padding: 0 var(--space-3); }
  header h1 { font-size: var(--text-xl); }
}

@media (prefers-reduced-motion: reduce) {
  .evidence-item:target { animation: none; background: var(--accent-subtle); }
  details > summary::before { transition: none; }
  .ref { transition: none; }
  #ref-back-btn { transition: none; }
}

#ref-back-btn {
  position: fixed;
  bottom: var(--space-6);
  right: var(--space-6);
  z-index: 200;
  display: none;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-4);
  border: 1px solid var(--border);
  border-radius: var(--radius-full);
  background: var(--surface);
  color: var(--accent);
  font-size: var(--text-sm);
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 2px 8px oklch(60% 0.01 250 / 18%);
  transition: background 0.15s, box-shadow 0.15s;
  font-family: inherit;
}
#ref-back-btn:hover { background: var(--accent-subtle); box-shadow: 0 4px 12px oklch(60% 0.01 250 / 24%); }
#ref-back-btn:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }

@media print {
  #ref-back-btn { display: none !important; }
  .sticky-nav, .font-toggle { display: none !important; }
  body { font-size: 11pt; line-height: 1.4; color: oklch(10% 0 0); background: oklch(100% 0 0); }
  header { padding: 0 0 var(--space-4); background: none; border-bottom: 2px solid oklch(70% 0 0); }
  main { padding: var(--space-4) 0; max-width: none; }
  a { color: oklch(10% 0 0); text-decoration: underline; }
  .status, .fit-badge, .confidence { border: 1px solid oklch(60% 0 0); }
  .table-scroll { overflow: visible; }
  .table-scroll table { min-width: 0; table-layout: fixed; }
  .md-table th, .md-table td { padding: 4px; font-size: 9pt; }
  details::details-content { content-visibility: visible; }
  section { scroll-margin-top: 0; margin-bottom: var(--space-6); }
  section h2 { break-after: avoid; }
  .card { break-inside: avoid; border: 1px solid oklch(80% 0 0); background: none; }
  .pub-card { break-inside: avoid; background: none; border: 1px solid oklch(80% 0 0); border-left-color: oklch(70% 0 0); }
  .pub-field-label { color: oklch(40% 0 0); }
  .audit-card { break-inside: avoid; background: none; border: 1px solid oklch(80% 0 0); }
  .limitations { background: none; border: 1px solid oklch(60% 0 0); }
  .md-table th { background: oklch(93% 0 0); }
  .md-table tr:hover td { background: none; }
  details > summary::before { display: none; }
  .evidence-item { break-inside: avoid; border-left-color: oklch(70% 0 0); }
  .evidence-item:target { animation: none; background: none; }
}
""".strip() + "\n"


READING_STYLES = """
:root {
  --ink: #182d39; --soft: #526775; --accent: #006657; --rule: #d6e1e1;
  --wash: #eef6f3; --target: #fff4d6;
  font: 106.25%/1.65 system-ui, "PingFang SC", "Microsoft YaHei", sans-serif;
  color: var(--ink); background: white;
}
:root:lang(zh) { line-height: 1.8; }
* { box-sizing: border-box; }
body { margin: auto; max-width: 69rem; padding: 0 2rem; overflow-wrap: anywhere; }
body :where(p, h1, h2, h3, dl, dd, ul, ol) { margin: 0; }
ul, ol { padding-inline-start: 1.4rem; }
li { padding: .2rem 0; }
li::marker { color: var(--accent); }
a { color: var(--accent); text-underline-offset: .21em; text-decoration-thickness: .06em; }
a:hover { text-decoration-thickness: .14em; color: #004439; }
:focus-visible { outline: 3px solid #145dbe; outline-offset: 3px; border-radius: 2px; }
[id], :focus { scroll-margin-block: 1rem; }
h1, h2, h3 { text-wrap: balance; line-height: 1.35; }
h1 { font: bold clamp(1.85rem, 5vw, 2.6rem)/1.23 Georgia, "Songti SC", serif; margin: .4rem 0; }
h2 { font-size: 1.38rem; margin-bottom: .75rem; }
h3 { font-size: 1.07rem; }
header { margin: 2rem 0 1.5rem; padding: 1rem 0 1.3rem;
  border-block: 4px solid var(--accent); border-bottom: 1px solid var(--rule); }
.kicker, .meta, .links, .backlinks, .muted, nav, .source, .pub-authors { font-size: .88rem; color: var(--soft); }
.kicker, dt { font-weight: 650; color: var(--accent); }
.kicker { display: flex; justify-content: space-between; flex-wrap: wrap; gap: .25rem 1rem; }
.kicker span { font-variant-numeric: tabular-nums; color: var(--soft); font-weight: 500; }
.skip { position: absolute; left: -100rem; }
.skip:focus { position: fixed; left: 1rem; top: 1rem; padding: .5rem; background: white; z-index: 3; }
.layout { display: grid; grid-template-columns: 13rem minmax(0, 46rem); gap: 3rem; align-items: start; }
#contents { position: sticky; top: 1rem; max-height: calc(100vh - 2rem); overflow: auto;
  padding: .35rem .5rem; border-left: 1px solid var(--rule); }
nav a { display: block; text-decoration: none; padding: .32rem .55rem; }
nav a:hover, nav a:focus { background: var(--wash); text-decoration: underline; }
nav strong { display: block; padding: 0 .55rem .5rem; }
.shortcuts { display: none; }
section { margin-bottom: 2rem; border-top: 1px solid var(--rule); padding: 1.1rem 0 0; }
section:target h2, #report:target > section:first-child h2 { color: var(--accent); }
#brief { background: var(--wash); padding: 1.15rem 1.4rem; border-top: none; }
#brief h2 { margin-bottom: .3rem; }
dl > div { display: grid; grid-template-columns: minmax(7.5rem, 24%) 1fr; gap: 1rem;
  padding: .55rem 0; border-bottom: 1px solid var(--rule); }
dl > div:last-child { border: 0; }
.entry + .entry, .source + .source { border-top: 1px solid var(--rule); margin-top: .8rem; padding-top: .8rem; }
.entry > p, .notes p { margin-top: .35rem; }
.entry .meta, .links { margin: .25rem 0; }
.ref, .backlinks a, .links a { display: inline-block; max-width: 100%; padding-inline: .15rem; margin-right: .24rem; }
.ref { font-size: .82rem; font-weight: 600; font-variant-numeric: tabular-nums; }
.ref:target, .source:target, .work:target { background: var(--target); outline: 2px solid #927330; }
.source { padding: .55rem; }
.source p { color: var(--ink); }
.source strong { color: var(--accent); margin-right: .6rem; }
.paper { margin-block: 1rem 1.5rem; border-top: 2px solid var(--accent); padding-top: .85rem; }
.paper h3 { font-size: 1.15rem; }
.paper dl { font-size: .94rem; margin-top: .45rem; }
.paper dt { font-size: .9em; color: var(--soft); }
.paper dl > div { padding-block: .3rem; }
.provenance { font-size: .84rem; color: var(--soft); margin: .4rem 0; }
#assessment .entry { font-size: .91rem; padding-block: .35rem; margin: 0; }
#assessment .links { display: inline; margin-left: .5rem; }
.group { font-size: 1rem; margin: 1.3rem 0 .55rem; }
.unresolved, #limitations { border-color: #c49749; }
.unresolved h3, #limitations h2 { color: #775318; }
.work { padding-block: .45rem; }
.work + .work { border-top: 1px solid var(--rule); }
.notes :is(h1, h2, h3) { margin-block: 1rem .45rem; font-size: 1.08rem; }
.table-scroll { overflow: auto; }
table { border-collapse: collapse; font-size: .9rem; width: 100%; min-width: 32rem; }
td, th { border: 1px solid var(--rule); text-align: left; vertical-align: top; padding: .45rem; }
summary { cursor: pointer; font-weight: 650; padding-block: .6rem; }
@media screen and (max-width: 55rem) {
  body { max-width: 48rem; padding-inline: 1.15rem; }
  .layout { display: block; }
  .shortcuts { display: flex; justify-content: space-around; position: sticky; top: 0; z-index: 2;
    background: white; border-bottom: 1px solid var(--rule); padding: .25rem 0; font-size: .82rem; }
  .shortcuts a { padding: .55rem .25rem; }
  [id], :focus { scroll-margin-top: 4rem; }
  #contents { display: none; }
  #contents:target { display: grid; position: static; grid-template-columns: 1fr 1fr;
    max-height: none; margin-bottom: 1rem; padding: .5rem 0; border: 0; }
  #contents strong { grid-column: 1 / -1; }
  #contents a { padding: .6rem .4rem; }
  header { margin: .5rem 0 1rem; padding-top: .7rem; border-top: 0; }
}
@media screen and (max-width: 640px) {
  body { padding-inline: .95rem; }
  h2 { font-size: 1.22rem; }
  #brief { padding: .8rem; }
  dl > div { display: block; }
  dt { font-size: .9rem; }
  .paper dt { margin-bottom: .15rem; }
  .source { padding-inline: .15rem; }
}
@media screen and (max-width: 290px) {
  .shortcuts a { padding-inline: 0; }
  .shortcuts a:nth-child(n+3) { display: none; }
  #contents:target { grid-template-columns: 1fr; }
  body { padding-inline: .55rem; }
  h1 { font-size: 1.45rem; }
}
@media print {
  @page { margin: 14mm; }
  :root { font-size: 10.5pt; --soft: #333; --accent: #163d37; }
  body, .layout { display: block; max-width: none; }
  body { padding: 0 5mm; }
  header { margin-top: 0; }
  nav, #contents, .skip, .backlinks, .private { display: none; }
  #brief { padding: .6rem; }
  #brief a { color: inherit; text-decoration: none; }
  h1, h2, h3, dt, summary { break-after: avoid; }
  .section-start, .entry, .work, .source, .paper, dl > div, li, tr { break-inside: avoid; }
  .table-scroll { overflow: visible; }
  table { min-width: 0; table-layout: fixed; }
  details::details-content { content-visibility: visible; }
  .ref:target, .source:target, .work:target { outline: none; background: none; }
  .work a::after { content: " (" attr(href) ")"; font-size: 8pt; }
  .source .links a { font-size: 0; }
  .source .links a::after { content: attr(href); font-size: 8pt; }
  p { orphans: 3; widows: 3; }
}
""".strip() + "\n"


def normalize_report_md(lab_summaries_dir: Path, profile: dict[str, Any]) -> str:
    report_md = read_text(lab_summaries_dir / "report.md")
    if report_md:
        return report_md
    lab_name = profile.get("lab_name", "Unknown Lab")
    pi_name = profile.get("pi_name", "Unknown PI")
    institution = profile.get("institution", "")
    return f"# Lab Profile: {lab_name}\n\n## PI: {pi_name}\n\n## Institution: {institution}\n\nNo report.md was available.\n"


def render_html(
    lab_summaries_dir: Path,
    report_md: str,
    profile: dict[str, Any],
    fit_assessment: dict[str, Any],
    positions: dict[str, Any],
    site_audit: dict[str, Any],
    pub_audit: dict[str, Any],
    fit_audit: dict[str, Any],
    manifest: dict[str, Any],
    artifact_prefix: str,
    asset_prefix: str,
    site_ev_map: dict[int, dict[str, Any]] | None = None,
    pub_ev_map: dict[int, dict[str, Any]] | None = None,
    all_pubs: list[dict[str, Any]] | None = None,
    pi_name: str = "",
    curated_map: dict[str, dict[str, Any]] | None = None,
    checked_artifacts: dict[str, str] | None = None,
    reader: bool = False,
) -> str:
    _site_ev = site_ev_map or {}
    _pub_ev = pub_ev_map or {}
    _all_pubs = all_pubs or []
    _curated_map = curated_map or {}

    lab_name = profile.get("lab_name", manifest.get("lab_name", "Unknown Lab"))
    pi_name_resolved = pi_name or profile.get("pi_name", manifest.get("pi_name", ""))

    shared = runpy.run_path(str(Path(__file__).with_name("dossier_sections.py")))
    def web_url(url):
        return url if safe_public_url(url) else ""

    zh = profile.get("report_language") == "zh"
    def tr(english, chinese):
        return chinese if zh else english

    def status(value):
        labels = {"unknown": "未核实", "confirmed": "已确认", "likely": "可能匹配", "partial": "部分核实",
                  "low": "低", "medium": "中", "high": "高", "available": "可访问", "unavailable": "未获取",
                  "unverified": "未核实", "complete": "完整", "assessed": "已评估", "peer_reviewed": "同行评审",
                  "preprint": "预印本", "completed": "完成", "pass": "通过", "fail": "失败"}
        return e(labels.get(value, value) if zh else value)

    pi_full = " ".join(pi_name_resolved.casefold().split())

    def format_authors(authors: list[str] | None) -> str:
        if not authors:
            return ""
        def _highlight(author: str) -> str:
            if pi_full and pi_full == " ".join(author.casefold().split()):
                return f'<strong class="pi-author">{e(author)}</strong>'
            return e(author)
        if len(authors) <= 2:
            return ", ".join(_highlight(a) for a in authors)
        return f'{_highlight(authors[0])} ... {_highlight(authors[-1])}'
    pi_name = pi_name_resolved
    institution = profile.get("institution", manifest.get("institution", ""))
    lab_url = web_url(profile.get("lab_url", manifest.get("lab_url", "")))
    themes = profile.get("research_themes", [])
    limitations = profile.get("limitations", [])

    def render_ref(ref_str: str) -> str:
        display = e(ref_str)
        parts = ref_str.split(":", 1)
        if len(parts) == 2 and parts[1].isdigit():
            prefix = parts[0]
            idx = int(parts[1])
            if idx not in {"site": _site_ev, "pub": _pub_ev}.get(prefix, {}):
                return f'<span class="ref">[{display}]</span>'
            anchor = f"evidence-{e(prefix)}-{idx}"
            return f'<a href="#{anchor}" class="ref">[{display}]</a>'
        return f'<span class="ref">[{display}]</span>'

    def render_refs(refs: list[str]) -> str:
        return " ".join(render_ref(r) for r in refs)

    report_html = md_to_html(report_md, render_ref)
    brief_html = "".join(
        f'<div><dt>{e(item["label"])}</dt><dd>{inline_html(item["text"])} '
        f'{render_refs(item.get("evidence_refs", []))}</dd></div>'
        for item in profile.get("brief", [])
    )
    themes_html = ""
    for t in themes:
        if not t.get("evidence_refs") or "pending review" in t.get("theme", "").casefold():
            continue
        conf = t.get("confidence", "unknown")
        refs_str = render_refs(t.get("evidence_refs", []))
        desc = t.get("description", "")
        desc_html = f'<div class="theme-description">{inline_html(desc)}</div>' if desc else ""
        themes_html += f"""
        <div class="theme">
          <div><span class="theme-title">{e(t.get("theme", ""))}</span><span class="confidence {e(conf)}">{status(conf)}</span></div>
          {desc_html}
          <div class="theme-detail">{refs_str}</div>
        </div>"""

    rows_for_pub = None
    important_pubs_html = ""
    for i, pub in enumerate(profile.get("important_publications", []), 1):
        refs_str = render_refs(pub.get("evidence_refs", []))
        ov = pub.get("publication_overview", {})
        evidence_level = str(pub.get("evidence_level", "metadata_only") or "metadata_only")
        evidence_label = evidence_level.replace("_", " ").title()
        summary_source = pub.get("summary_source") if isinstance(pub.get("summary_source"), dict) else {}
        source_type = summary_source.get("type", evidence_level)
        retrieval_status = summary_source.get("retrieval_status", "unknown")
        source_url = web_url(summary_source.get("source_url", ""))
        source_html = (f'<a href="{e(source_url)}" rel="noreferrer">{tr("open", "查看")}</a>'
                       if source_url else "")
        if "reading_level" in pub:
            if rows_for_pub is None:
                rows_for_pub = runpy.run_path(str(Path(__file__).with_name("publication_reading.py")))["publication_rows"]
            rows = rows_for_pub(pub, "zh" if zh else "en")
            evidence_meta_html = source_html
        else:
            rows = [(label, ov.get(key)) for key, label in (
                ("one_line", tr("Overview", "概述")), ("research_question", tr("Research Question", "研究问题")),
                ("key_finding", tr("Key Finding", "主要发现")), ("methods", tr("Methods", "方法")),
                ("significance", tr("Significance", "意义")))]
            evidence_meta_html = (
                f'<div class="pub-evidence-level">{tr("Evidence", "材料")}: {e(evidence_label)} | '
                f'{tr("Source", "来源")}: {e(source_type)} {source_html} | {status(retrieval_status)}</div>'
            )
        ov_fields = "".join(
            f'<div class="pub-field"><div class="pub-field-label">{e(label)}</div>'
            f'<div class="pub-field-value">{inline_html(str(val))}</div></div>'
            for label, val in rows if val
        )
        ov_detail_html = f'<div class="pub-overview">{ov_fields}</div>' if ov_fields else ""
        doi_key = (pub.get("doi") or "").lower()
        cid = pub.get("candidate_id") or pub.get("curated_id")
        curated_rec = _curated_map.get(doi_key) if doi_key else None
        if not curated_rec and cid is not None:
            curated_rec = _curated_map.get(f"cid:{cid}")
        curated_rec = curated_rec or {}
        authors = curated_rec.get("authors", pub.get("authors"))
        authors_html = f'<div class="pub-authors">{format_authors(authors)}</div>' if authors else ""
        venue_val = pub.get("venue") or pub.get("journal", "")
        important_pubs_html += f"""
        <div class="pub-card">
          <div class="pub-card-header">
            <span class="pub-number">{i}</span>
            <span class="pub-title">{e(pub.get("title", "Untitled"))}</span>
            <span class="pub-year-badge">{e(pub.get("year", "?"))}</span>
          </div>
          {authors_html}
          <div class="pub-meta">{e(venue_val)} · {status(pub.get("publication_type", ""))} · {status(pub.get("match_tier", ""))}</div>
          {evidence_meta_html}
          {ov_detail_html}
          <div class="pub-refs">{refs_str}</div>
        </div>"""
    if profile.get("selection_gap"):
        important_pubs_html += f'<p class="muted">{e(profile["selection_gap"])}</p>'

    all_pubs_html = ""
    if _all_pubs:
        items_html = ""
        for i, pub in enumerate(_all_pubs, 1):
            title = e(pub.get("title", "Untitled"))
            year = e(pub.get("year", ""))
            venue = e(pub.get("venue") or pub.get("journal", ""))
            doi = pub.get("doi", "")
            authors = pub.get("authors")
            authors_line = f' <span class="all-pubs-authors">{format_authors(authors)}</span>' if authors else ""
            target = web_url(pub.get("source_url", "")) or (web_url(f"https://doi.org/{doi}") if doi else "")
            if target:
                title = f'<a href="{e(target)}" rel="noreferrer">{title}</a>'
            tier = status(pub.get("match_tier", "unknown"))
            venue_part = f' <span class="all-pubs-venue">{e(venue)}</span>' if venue else ""
            items_html += f'<div class="all-pubs-item"><span class="all-pubs-year">{year}</span>{title}{authors_line}{venue_part} · {tier}</div>'
        all_pubs_html = f"""
    <details id="all-publications">
      <summary>{tr("Current group matches, confirmed or likely", "本组已确认或可能匹配的论文")} ({len(_all_pubs)})</summary>
      <div class="details-content">{items_html}
      </div>
    </details>"""

    signals = positions.get("signals", []) if isinstance(positions, dict) else positions
    section_data = shared["sections"](profile, signals or [])

    def section_title(key):
        title = section_data[key][0]
        return shared["localize"]("## " + title)[3:] if zh else title

    def section(key):
        title = section_title(key)
        rows = section_data[key][1]
        if not rows:
            return ""
        blocks = []
        for label, details, refs, urls in rows:
            links = " ".join(f'<a href="{e(url)}" rel="noreferrer">{tr("Source", "来源")} {i}</a>'
                             for i, url in enumerate(urls, 1) if web_url(url))
            body = f'<div>{inline_html(details)}</div>' if details else ""
            sources = f'<div class="position-refs">{render_refs(refs)} {links}</div>' if refs or links else ""
            blocks.append(f'<div class="card"><strong>{inline_html(str(label))}</strong>{body}{sources}</div>')
        content = "".join(blocks)
        return f'<section id="{key}"><h2>{e(title)}</h2>{content}</section>'

    fit_html = ""
    dimensions = fit_assessment.get("dimensions", [])
    if isinstance(dimensions, dict):
        dimensions = [
            {"dimension": name, **data}
            for name, data in dimensions.items()
            if isinstance(data, dict)
        ]
    for dim in dimensions if isinstance(dimensions, list) else []:
        if not isinstance(dim, dict):
            continue
        dim_name = dim.get("dimension") or dim.get("name", "unknown")
        dimensions_zh = {"research_focus": "研究方向", "publication_profile": "成果",
                         "position_availability": "招聘", "lab_activity_and_trajectory": "团队进展",
                         "methods_and_approaches": "方法与资源", "funding_indicators": "经费与支持"}
        dim_title = dimensions_zh.get(dim_name, dim_name) if zh else str(dim_name).replace("_", " ").title()
        status_val = dim.get("status", "unknown")
        conf = dim.get("confidence", "unknown")
        assessment = dim.get("assessment", "")
        refs_str = render_refs(dim.get("evidence_refs", []))
        fit_html += f"""
        <tr>
          <td>{e(dim_title)}</td>
          <td><span class="status {e(status_val)}">{status(status_val)}</span></td>
          <td>{status(conf)}</td>
          <td>{e(assessment)}<br><span class="fit-refs">{refs_str}</span></td>
        </tr>"""

    def audit_card(title: str, audit_data: dict[str, Any]) -> str:
        st = audit_data.get("status") or audit_data.get("audit_status", "unknown")
        raw_metrics = audit_data.get("metrics") or audit_data.get("checks") or {}
        if isinstance(raw_metrics, dict):
            metrics_items = []
            for k, v in raw_metrics.items():
                if isinstance(v, (str, int, float, bool)):
                    metrics_items.append((k, v))
                elif isinstance(v, dict):
                    check_name = k.replace("_", " ")
                    check_status = v.get("status", "")
                    check_note = v.get("note", "")
                    if check_note:
                        display_val = f"{check_status} \u2014 {check_note}" if check_status else check_note
                    else:
                        display_val = check_status or str(v)
                    metrics_items.append((check_name, display_val))
                if len(metrics_items) >= 6:
                    break
        else:
            metrics_items = []
        warnings = (audit_data.get("warnings") or [])[:3]
        metrics_html = " ".join(f'<span class="muted">{e(k)}: {e(v)}</span>' for k, v in metrics_items)
        warn_html = "".join(f"<li>{e(w)}</li>" for w in warnings)
        return f"""
        <div class="audit-card">
          <h3>{e(title)} <span class="status {e(st)}">{e(st)}</span></h3>
          <div class="audit-metrics">{metrics_html}</div>
          {"<ul class='audit-warnings'>" + warn_html + "</ul>" if warn_html else ""}
        </div>"""

    site_evidence_count = len(_site_ev)
    pub_evidence_count = len(_pub_ev)
    total_evidence = site_evidence_count + pub_evidence_count

    evidence_site_html = ""
    for eid in sorted(_site_ev.keys()):
        item = _site_ev[eid]
        snippet = e(item.get("snippet", ""))
        source_url = web_url(item.get("source_url", ""))
        claim_type = e(item.get("claim_type", ""))
        quality = e(item.get("evidence_quality", ""))
        url_link = f'<a class="evidence-url" href="{e(source_url)}" rel="noreferrer">{e(source_url)}</a>' if source_url else ""
        evidence_site_html += f"""
          <div class="evidence-item" id="evidence-site-{e(eid)}">
            <div class="evidence-item-header">
              <span class="evidence-id">site:{e(eid)}</span>
              <span class="evidence-badge {e(claim_type)}">{e(claim_type)}</span>
              <span class="evidence-badge {e(quality)}">{e(quality)}</span>
            </div>
            <div class="evidence-snippet">{snippet}</div>
            {url_link}
          </div>"""

    evidence_pub_html = ""
    for cid in sorted(_pub_ev.keys()):
        item = _pub_ev[cid]
        description = e(item.get("description", ""))
        evidence_type = e(item.get("evidence_type", ""))
        confidence = e(item.get("confidence", ""))
        curated_rec = _curated_map.get(f"cid:{cid}") or {}
        pub_title = e(curated_rec.get("title", f"Candidate {cid}"))
        source_url = web_url(curated_rec.get("source_url")) or web_url(item.get("source_url"))
        pub_doi = curated_rec.get("doi", "")
        url_link = f'<a class="evidence-url" href="{e(source_url)}" rel="noreferrer">{e(source_url)}</a>' if source_url else ""
        doi_link = f'<a class="evidence-url" href="https://doi.org/{e(pub_doi)}" rel="noreferrer">{e(pub_doi)}</a>' if pub_doi and web_url(f"https://doi.org/{pub_doi}") else ""
        evidence_pub_html += f"""
          <div class="evidence-item" id="evidence-pub-{e(cid)}">
            <div class="evidence-item-header">
              <span class="evidence-id">pub:{e(cid)}</span>
              <span class="evidence-badge {e(evidence_type)}">{e(evidence_type)}</span>
              <span class="evidence-badge {e(confidence)}">{e(confidence)}</span>
            </div>
            <div class="evidence-pub-title">{pub_title}</div>
            <div class="evidence-snippet">{description}</div>
            {doi_link}{url_link}
          </div>"""

    evidence_sources_html = ""
    if total_evidence > 0:
        evidence_inner = ""
        if evidence_site_html:
            evidence_inner += f'<div class="evidence-group-title">{tr("Site Evidence", "网站资料")} ({e(site_evidence_count)})</div>' + evidence_site_html
        if evidence_pub_html:
            evidence_inner += f'<div class="evidence-group-title">{tr("Publication Evidence", "论文资料")} ({e(pub_evidence_count)})</div>' + evidence_pub_html
        evidence_sources_html = f"""
    <details open id="evidence-sources" class="evidence-panel">
      <summary>{tr("Evidence Sources", "证据来源")} ({e(total_evidence)})</summary>
      <div class="details-content">{evidence_inner}
      </div>
    </details>"""

    if reader:
        checked_artifacts = {}
    elif checked_artifacts is None:
        checked_artifacts = check_workspace(lab_summaries_dir)
    artifacts_html = "".join(
        f'<a href="{artifact_prefix}{e(name)}">{e(name)}</a>\n'
        for name in sorted(checked_artifacts) if name.endswith((".json", ".jsonl"))
    )
    limitations_items = "".join(f"<li>{inline_html(lim)}</li>" for lim in limitations)
    if not limitations_items:
        limitations_items = f'<li class="muted">{tr("No limitations recorded.", "未记录局限。")}</li>'

    pi_title = profile.get("pi_title", "")
    pi_meta_parts = [f'{tr("PI", "负责人")} · {e(pi_name)}' + (f" ({e(pi_title)})" if pi_title else "")]
    if institution:
        pi_meta_parts.append(e(institution))
    if not reader and profile.get("pi_email"):
        pi_meta_parts.append(e(profile["pi_email"]))

    contents, navigation = [], []

    def add(key, label, body):
        if body:
            navigation.append(f'<a href="#{key}">{e(label)}</a>')
            contents.append(body)

    brief_title = tr("At a glance", "要点")
    if brief_html:
        add("brief", brief_title, f'<section class="brief" id="brief"><h2>{brief_title}</h2><dl>{brief_html}</dl></section>')
    priority = profile.get("section_order", [])
    for key in priority:
        if key in section_data:
            add(key, section_title(key), section(key))
    if "findings" in section_data and "findings" not in priority:
        add("findings", tr("Findings", "发现"), section("findings"))
    if themes_html:
        add("themes", tr("Themes", "研究方向"),
            f'<section id="themes"><h2>{tr("Research Themes", "研究主题")}</h2>{themes_html}</section>')
    if important_pubs_html or all_pubs_html:
        add("publications", tr("Publications", "论文"),
            f'<section id="publications"><h2>{tr("Representative Publications", "代表作")}</h2>'
            f'{important_pubs_html}{all_pubs_html}</section>')
    for key in ("positions", "funding", "career", "trajectory", "team", "methods", "questions", "coverage"):
        if key in section_data and key not in priority:
            add(key, section_title(key), section(key))
    if fit_html:
        assessment = tr("Evidence assessment", "证据评估")
        columns = ("维度", "状态", "可信度", "评估") if zh else ("Dimension", "Status", "Confidence", "Assessment")
        headings = "".join(f"<th>{text}</th>" for text in columns)
        add("assessment", assessment, f"""
          <section id="assessment"><h2>{assessment}</h2>
            <div class="table-scroll" tabindex="0"><table class="md-table">
              <thead><tr>{headings}</tr></thead><tbody>{fit_html}</tbody>
            </table></div>
          </section>""")
    if limitations or not reader:
        add("limitations", tr("Limitations", "局限"),
            f'<section id="limitations" class="limitations"><h2>{tr("Limitations", "局限")}</h2><ul>{limitations_items}</ul></section>')
    add("evidence-sources", tr("Sources", "来源"), evidence_sources_html)
    if report_html:
        add("report", tr("Full report", "全文"), f"""
          <section id="report">
            <details><summary>{tr("Full report and editorial notes", "报告全文及附注")}</summary>
              <div class="details-content"><div class="report-body">{report_html}</div></div>
            </details>
          </section>""")
    if not reader:
        add("audits", tr("Audits", "校验"), f"""
          <section id="audits"><h2>{tr("Audits", "校验")}</h2>
            <div class="audit-section">
              {audit_card(tr("Site Audit", "网站资料"), site_audit)}
              {audit_card(tr("Publication Audit", "论文资料"), pub_audit)}
              {audit_card(tr("Lab Summary Audit", "报告"), fit_audit)}
            </div>
          </section>""")
        contents.append(f'<section class="artifacts"><h2>{tr("Raw Artifacts", "原始记录")}</h2>{artifacts_html}</section>')

    controls = "" if reader else f"""
    <div class="font-toggle" role="radiogroup" aria-label="{tr("Text size", "字号")}">
      <button data-size="sm" role="radio" aria-checked="false" aria-label="{tr("Small", "小")}">A<sup>-</sup></button>
      <button data-size="md" class="active" role="radio" aria-checked="true" aria-label="{tr("Default", "默认")}">A</button>
      <button data-size="lg" role="radio" aria-checked="false" aria-label="{tr("Large", "大")}">A<sup>+</sup></button>
    </div>"""
    css = f"<style>{styles()}</style>" if reader else f'<link rel="stylesheet" href="{e(asset_prefix)}assets/styles.css">'
    as_of = profile.get("as_of") or tr("unverified", "未核实")
    coverage = status(profile.get("publication_coverage") or "unverified")
    return f"""<!doctype html>
<html lang="{tr("en", "zh")}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <title>{tr("Lab Summary", "实验室报告")} · {e(lab_name)}</title>
  {css}
</head>
<body>
  <nav class="sticky-nav" aria-label="{tr("Section navigation", "章节导航")}">
    <div class="nav-links">{"".join(navigation)}</div>{controls}
  </nav>
  <header>
    <h1>{e(lab_name)}</h1>
    <p>{tr("As of", "核查日期")} {e(as_of)} · {tr("Publication coverage", "论文检索覆盖")} {coverage}</p>
    <p>{" · ".join(pi_meta_parts)}</p>
    {f'<p><a class="lab-url" rel="noreferrer" href="{e(lab_url)}">{e(lab_url)}</a></p>' if lab_url else ""}
  </header>
  <main>{"".join(contents)}</main>
  {"" if reader else PRIVATE_CONTROLS}
</body>
</html>
"""


PRIVATE_CONTROLS = """<button id="ref-back-btn" type="button" aria-label="Return to previous position">&larr; Back</button>

<script>
(function(){
  var root=document.documentElement;
  var btns=document.querySelectorAll('.font-toggle button');
  btns.forEach(function(b){
    b.addEventListener('click',function(){
      var sz=b.getAttribute('data-size');
      btns.forEach(function(x){
        x.classList.remove('active');
        x.setAttribute('aria-checked','false');
      });
      b.classList.add('active');
      b.setAttribute('aria-checked','true');
      if(sz==='sm') root.setAttribute('data-text-size','sm');
      else if(sz==='lg') root.setAttribute('data-text-size','lg');
      else root.removeAttribute('data-text-size');
      try{localStorage.setItem('lab-text-size',sz);}catch(e){}
    });
  });
  try{
    var saved=localStorage.getItem('lab-text-size');
    if(saved){
      var match=document.querySelector('.font-toggle button[data-size="'+saved+'"]');
      if(match) match.click();
    }
  }catch(e){}

  var navLinks=document.querySelectorAll('.sticky-nav .nav-links a');
  var sections=Array.from(navLinks).map(function(a){
    var id=a.getAttribute('href').slice(1);
    return document.getElementById(id);
  }).filter(Boolean);

  function onScroll(){
    var scrollY=window.scrollY;
    var current=null;
    for(var i=sections.length-1;i>=0;i--){
      if(sections[i].getBoundingClientRect().top<=120){
        current=sections[i];break;
      }
    }
    navLinks.forEach(function(a){
      var id=a.getAttribute('href').slice(1);
      if(current&&current.id===id) a.classList.add('active');
      else a.classList.remove('active');
    });
  }
  var ticking=false;
  window.addEventListener('scroll',function(){
    if(!ticking){window.requestAnimationFrame(function(){onScroll();ticking=false;});ticking=true;}
  });
  onScroll();

  document.addEventListener('click',function(ev){
    var a=ev.target.closest('a.ref');
    if(!a) return;
    var href=a.getAttribute('href');
    if(!href||href.charAt(0)!=='#') return;
    var target=document.getElementById(href.slice(1));
    if(!target) return;
    window._refOrigin=window.scrollY;
    var backBtn=document.getElementById('ref-back-btn');
    if(backBtn) backBtn.style.display='inline-flex';
    var details=target.closest('details');
    if(details&&!details.open){
      details.open=true;
    }
    setTimeout(function(){
      target.scrollIntoView({behavior:'smooth',block:'center'});
    },50);
  });

  var backBtn=document.getElementById('ref-back-btn');
  if(backBtn){
    backBtn.addEventListener('click',function(){
      var origin=window._refOrigin;
      window._refOrigin=null;
      backBtn.style.display='none';
      if(typeof origin==='number'){
        window.scrollTo({top:origin,behavior:'smooth'});
      }
    });
    var hideTimer=null;
    window.addEventListener('scroll',function(){
      if(!window._refOrigin||backBtn.style.display==='none') return;
      if(hideTimer) clearTimeout(hideTimer);
      hideTimer=setTimeout(function(){
        if(Math.abs(window.scrollY-window._refOrigin)<60){
          backBtn.style.display='none';
          window._refOrigin=null;
        }
      },100);
    });
  }
})();
</script>"""


def _flatten_curated(curated_data: dict[str, Any]) -> list[dict[str, Any]]:
    pubs = curated_data.get("publications", curated_data.get("candidates", []))
    if pubs:
        return pubs
    tier_keys = ("confirmed", "likely", "ambiguous", "rejected")
    has_tier_key = any(k in curated_data for k in tier_keys)
    if not has_tier_key:
        return []
    result: list[dict[str, Any]] = []
    for tier in tier_keys:
        for entry in curated_data.get(tier, []):
            entry = dict(entry)
            entry.setdefault("match_tier", tier)
            result.append(entry)
    return result


def _candidate_is_confirmed(candidate: dict[str, Any]) -> bool:
    if candidate.get("match_tier") in ("confirmed", "likely"):
        return True
    if candidate.get("match_status") in ("confirmed", "likely"):
        return True
    me = candidate.get("match_evidence", {})
    if isinstance(me, dict):
        pi_match = me.get("pi_name_match")
        aff_match = me.get("affiliation_match")
        pi_ok = pi_match is True or pi_match == "confirmed"
        aff_ok = aff_match in ("confirmed", "likely", True)
        if pi_ok and aff_ok:
            return True
    return False


def _pi_last_name(pi_name: str) -> str:
    if not pi_name:
        return ""
    if "," in pi_name:
        return pi_name.split(",", 1)[0].strip()
    parts = pi_name.strip().split()
    return parts[-1] if parts else ""


def _external(label, url, *, work=None, resource=None):
    if not safe_public_url(url):
        return e(label)
    attrs = f' data-work="{e(work)}"' if work is not None else ""
    if resource is not None:
        attrs += f' data-resource="{e(resource)}"'
    return f'<a href="{e(url)}"{attrs} rel="noreferrer">{e(label)}</a>'


def _directory(works, current, shared, tr, zh):
    """One canonical, machine-checkable destination per work and resource."""
    groups = [
        tr("Current group · confirmed or likely", "现团队成果 · 已确认或可能匹配"),
        tr("Other work excluded from current totals", "其他成果 · 未计入现团队统计"),
        tr("Unresolved matches excluded from totals", "归属待核实，未计入统计"),
    ]
    rows = [[], [], []]
    for cid, work in works.items():
        if work.get("match_tier") == "rejected":
            continue
        group = 2 if work.get("match_tier") == "ambiguous" else 0 if cid in current else 1
        label, url = shared["work_link"](work, zh)
        title = _external(label, url, work=cid)
        resources = [_external(name, destination, work=cid, resource=i)
                     for i, (name, destination) in enumerate(shared["resource_links"](work, zh))]
        meta = [work.get("year"), work.get("venue") or work.get("journal")]
        if work.get("preprint_date"):
            meta.append(tr("Preprint", "预印本") + " " + str(work["preprint_date"]))
        meta.append({"peer_reviewed": tr("Peer reviewed", "同行评议论文"),
                     "preprint": tr("Preprint", "预印本")}.get(work.get("publication_type")))
        if group == 0:
            meta.append(tr("Confirmed", "归属已确认") if work.get("match_tier") == "confirmed"
                        else tr("Likely", "可能属于本组"))
        if work.get("source_validation_status") == "mismatch":
            meta.append(tr("Source mismatch", "来源与论文不符"))
        detail = " · ".join(e(value) for value in meta if value)
        links = f'<div class="links">{" · ".join(resources)}</div>' if resources else ""
        rows[group].append(f'<li class="work" id="work-{e(cid)}" tabindex="-1">{title}'
                           f'<div class="meta">{detail}</div>{links}</li>')
    return "".join(f'<div class="{"unresolved" if i == 2 else "catalogue"}">'
                   f'<h3 class="group">{groups[i]} ({len(group)})</h3><ol>{"".join(group)}</ol></div>'
                   for i, group in enumerate(rows) if group)


def _reading_html(profile, positions, assessment, sites, evidence, works, current, notes, *, private=None):
    """Render the shared evidence rows once. Only trailing editorial prose comes from Markdown."""
    shared = runpy.run_path(str(Path(__file__).with_name("dossier_sections.py")))
    pub_rows = runpy.run_path(str(Path(__file__).with_name("publication_reading.py")))["publication_rows"]
    zh = profile.get("report_language") == "zh"

    def tr(en, cn):
        return cn if zh else en

    def status(value):
        labels = {"high": "高", "medium": "中", "low": "低", "assessed": "已评估", "partial": "部分核实",
                  "unavailable": "未获取", "unknown": "未核实", "complete": "完整", "unverified": "未核实",
                  "peer_reviewed": "同行评议论文", "preprint": "预印本", "likely": "可能属于本组",
                  "confirmed": "归属已确认", "pass": "通过", "fail": "未通过"}
        return e(labels.get(value) if zh and value in labels else str(value or "").replace("_", " "))

    sections = shared["sections"](profile, positions.get("signals", []))
    # Use human-readable section names for every return link, including repeated citations.
    labels = {"brief": tr("At a glance", "要点"), "themes": tr("Research", "研究方向"),
              "publications": tr("Selected papers", "代表作"), "all-publications": tr("Publication record", "论文目录"),
              "assessment": tr("Evidence assessment", "证据评估"), "limitations": tr("Limitations", "局限"),
              "notes": tr("Editorial notes", "编辑附注"), "evidence-sources": tr("Sources", "证据来源"),
              "audits": tr("Audits and files", "校验与文件")}
    for key, (title, _, _) in sections.items():
        labels[key] = shared["localize"]("## " + title)[3:] if zh else title
    source_rows = {f'site:{s["evidence_id"]}': s for s in sites}
    sources = {ref: row.get("source_url") for ref, row in source_rows.items()}
    for record in evidence:
        cid = record["candidate_id"]
        if works.get(cid, {}).get("match_tier") == "rejected":
            continue
        row = source_rows.setdefault(f"pub:{cid}", {"descriptions": [], "urls": []})
        if record.get("description"):
            row["descriptions"].append(record["description"])
        if record.get("source_url"):
            row["urls"].append(record["source_url"])
    for cid, work in works.items():
        if work.get("match_tier") != "rejected":
            source_rows.setdefault(f"pub:{cid}", {"descriptions": [], "urls": []})
            sources[f"pub:{cid}"] = work.get("source_url")

    origins = {}
    def cite(key, ref):
        if ref not in source_rows:
            return e(f"[{ref}]")
        prefix, number = ref.split(":")
        name = tr("Site", "网页") if prefix == "site" else tr("Paper", "论文")
        visits = origins.setdefault(ref, [])
        anchor = f'cite-{prefix}-{number}-{len(visits) + 1}'
        visits.append((anchor, key))
        return (f'<a class="ref" id="{e(anchor)}" href="#evidence-{e(prefix)}-{e(number)}" '
                f'aria-label="{name} {e(number)}">[{name} {e(number)}]</a>')

    def references(key, refs, urls=()):
        refs = list(dict.fromkeys(refs))
        links = [cite(key, ref) for ref in refs]
        shown = {sources.get(r) for r in refs}
        for url in dict.fromkeys(urls):
            if url not in shown and safe_public_url(url):
                links.append(_external(shared["url_label"](url), url))
        return f'<div class="links">{" ".join(links)}</div>' if links else ""

    blocks = {}
    def add(key, content, css="", *, first_item=""):
        if first_item or content:
            heading = f'<h2>{e(labels[key])}</h2>'
            if first_item:
                # Older print engines may ignore break-after on a heading before a large block.
                heading = f'<div class="section-start">{heading}{first_item}</div>'
            blocks[key] = (f'<section id="{key}" tabindex="-1" class="{css}">'
                           f'{heading}{content}</section>')

    def section(key):
        if key not in sections or key in blocks:
            return
        _, rows, empty = sections[key]
        if key == "questions" and rows:
            add(key, "<ol>" + "".join(f"<li>{inline_html(label)}</li>" for label, *_ in rows) + "</ol>")
            return
        items = []
        for label, details, refs, urls in rows:
            text = f'<p>{inline_html(details)}</p>' if details else ""
            items.append(f'<div class="entry"><strong>{inline_html(str(label))}</strong>{text}'
                         f'{references(key, refs, urls)}</div>')
        if not items and empty and key != "findings":
            items.append(f'<p class="muted">{e(empty)}</p>')
        add(key, "".join(items))

    for key in [*profile.get("section_order", []), "findings"]:
        section(key)

    research = []
    summary = profile.get("research_summary")
    if summary and not any(row["text"] == summary for row in profile.get("brief", [])):
        research.append(f'<div class="entry"><strong>{tr("Website excerpt", "网站摘录")}</strong>'
                        f'<p>{inline_html(summary)}</p>{references("themes", profile.get("research_refs", []))}</div>')
    for theme in profile.get("research_themes", []):
        if not theme.get("evidence_refs") or "pending review" in theme["theme"].casefold():
            continue
        confidence = status(theme.get("confidence", "unknown"))
        body = inline_html(theme.get("description", ""))
        research.append(f'<div class="entry"><h3>{e(theme["theme"])}</h3>'
                        f'<p class="meta">{tr("Confidence", "可信度")} · {confidence}</p>'
                        f'{f"<p>{body}</p>" if body else ""}{references("themes", theme["evidence_refs"])}</div>')
    add("themes", "".join(research))
    papers = []
    for paper in profile.get("important_publications", []):
        cid = paper["candidate_id"]
        work = works.get(cid) or {}
        meta = " · ".join(status(x) for x in (paper.get("year"), paper.get("venue"),
                           paper.get("publication_type"), paper.get("match_tier")) if x)
        authors = work.get("authors") or paper.get("authors") or []
        byline = ", ".join(f'<strong class="pi-author">{e(author)}</strong>'
                           if author.casefold() == profile.get("pi_name", "").casefold() else e(author)
                           for author in authors)
        if len(authors) > 6:
            byline = f'<details open><summary>{tr("Authors", "作者")} ({len(authors)})</summary>{byline}</details>'
        fields, context = [], []
        for label, value in pub_rows(paper, tr("en", "zh"), compact=True):
            if label in {"DOI", "Preprint", "预印本", "PI authorship", "PI 署名",
                         "Research theme", "研究主题", "Research stage", "研究阶段"}:
                context.append(f'<strong>{e(label)}</strong> {inline_html(str(value))}')
            else:
                fields.append(f'<div><dt>{e(label)}</dt><dd>{inline_html(str(value))}</dd></div>')
        provenance = f'<p class="provenance">{" · ".join(context)}</p>' if context else ""
        links = references("publications", paper.get("evidence_refs", []),
                           [(paper.get("summary_source") or {}).get("source_url")])
        directory = (f'<a href="#work-{e(cid)}">{tr("Record and resources", "题录与资源")}</a>'
                     if cid in current else "")
        name, target = shared["work_link"](work, zh)
        title = _external(name, target, work=cid, resource="title") if work else e(paper["title"])
        papers.append(f'<div class="paper"><h3 id="paper-{e(cid)}">{title}</h3>'
                      f'<p class="meta">{meta}</p><div class="pub-authors">{byline}</div>'
                      f'<dl>{"".join(fields)}</dl>{provenance}{links}<div class="links">{directory}</div></div>')
    if not papers:
        papers.append(f'<p class="muted">{tr("No representative works selected.", "本次未选取代表作。")}</p>')
    add("publications", "".join(papers[1:]), first_item=papers[0])
    directory = _directory(works, current, shared, tr, zh)
    if not current:
        empty = (tr("No attributable records in the checked scope.", "在列明范围内未找到可归属本组的论文。")
                 if profile.get("publication_coverage") == "complete" else
                 tr("Coverage incomplete. Group output remains unknown.", "检索范围不完整，本组成果待核实。"))
        directory = f'<p class="muted">{empty}</p>' + directory
    add("all-publications", directory)

    for key in ("positions", "funding", "career", "trajectory", "team", "methods", "questions", "coverage"):
        section(key)
    entries = []
    for dim in assessment.get("dimensions", []):
        label, assessment_status = shared["assessment_label"](dim, zh)
        entries.append(f'<div class="entry"><strong>{e(label)}</strong> · {e(assessment_status)}'
                       f'{references("assessment", dim.get("evidence_refs", []))}</div>')
    add("assessment", "".join(entries))
    limits = list(profile.get("limitations", []))
    if profile.get("selection_gap"):
        limits.append(profile["selection_gap"])
    if limits:
        add("limitations", "<ul>" + "".join(f'<li>{inline_html(x)}</li>' for x in dict.fromkeys(limits)) + "</ul>")
    if notes:
        # Preserve the single document title and nest editorial headings under Notes.
        notes = re.sub(r"^#{1,2} ", "### ", notes, flags=re.M)
        add("notes", md_to_html(notes, lambda ref: cite("notes", ref)), "notes")

    brief = []
    for item in profile.get("brief", []):
        label, target = e(item["label"]), item.get("section")
        if target in blocks:
            label = f'<a href="#{e(target)}">{label}</a>'
        links = references("brief", item.get("evidence_refs", []))
        brief.append(f'<div><dt>{label}</dt><dd>{inline_html(item["text"])}{links}</dd></div>')
    add("brief", "<dl>" + "".join(brief) + "</dl>")
    first = blocks.pop("brief")

    evidence_items = []
    for ref, row in source_rows.items():
        kind, number = ref.split(":")
        if kind == "site":
            name = tr("Site", "网页")
            description = row.get("snippet")
            urls = [row.get("source_url")]
            detail = ""
        else:
            if ref not in origins and not row["descriptions"] and not row["urls"]:
                continue
            name = tr("Paper", "论文")
            work = works.get(int(number)) or {}
            description = " · ".join(dict.fromkeys(row["descriptions"]))
            urls = [sources.get(ref), *row["urls"]]
            detail = e(work.get("title"))
        links = " · ".join(_external(shared["url_label"](url), url) for url in dict.fromkeys(urls)
                           if safe_public_url(url))
        visits = origins.get(ref, [])
        returns = ""
        if visits:
            counts = {}
            backlinks = []
            for anchor, key in visits:
                counts[key] = counts.get(key, 0) + 1
                suffix = f" {counts[key]}" if counts[key] > 1 else ""
                backlinks.append(f'<a href="#{e(anchor)}">{e(labels[key])}{suffix}</a>')
            returns = f'<div class="backlinks">{tr("Return to", "返回")} {" · ".join(backlinks)}</div>'
        evidence_items.append(f'<div class="source" id="evidence-{kind}-{e(number)}" tabindex="-1">'
                              f'<strong>{name} {e(number)}</strong>{detail}<p>{e(description)}</p>'
                              f'<div class="links">{links}</div>{returns}</div>')
    add("evidence-sources", "".join(evidence_items) or f'<p>{tr("No sources recorded.", "未记录来源。")}</p>')

    if private is not None:
        audits, files = private
        audit_rows = []
        for label, audit in zip((tr("Site", "网站"), tr("Publications", "论文"), tr("Report", "报告")), audits):
            warnings = "".join(f'<li>{e(w)}</li>' for w in audit.get("warnings", []))
            audit_rows.append(f'<p><strong>{label}</strong> · {status(audit.get("status"))}</p><ul>{warnings}</ul>')
        links = "".join(f'<li><a href="artifacts/{e(name)}">{e(name)}</a></li>'
                        for name in sorted(files) if name.endswith((".json", ".jsonl")))
        add("audits", f'{"".join(audit_rows)}<details><summary>{tr("Raw Artifacts", "原始记录")}</summary>'
                      f'<ul>{links}</ul></details>', "private")

    def nav(keys):
        return "".join(f'<a href="#{key}">{e(labels[key])}</a>' for key in keys)
    contents = tr("Contents", "目录")
    lab = e(profile["lab_name"])
    heading = tr("Lab report", "实验室报告")
    date_line = f'{tr("As of", "核查日期")} {e(profile.get("as_of"))}'
    metadata = " · ".join(e(s) for s in (profile.get("pi_name"), profile.get("pi_title"), profile.get("institution")) if s)
    website = _external(tr("Lab website", "实验室主页"), profile.get("lab_url")) if safe_public_url(profile.get("lab_url")) else ""
    css = '<link rel="stylesheet" href="assets/styles.css">' if private is not None else f'<style>{styles(3)}</style>'
    return f"""<!doctype html>
<html lang="{tr("en", "zh")}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <title>{lab} · {heading}</title>
  {css}
</head>
<body>
  <a class="skip" href="#brief">{tr("Skip to summary", "跳至要点")}</a>
  <nav class="shortcuts" aria-label="{tr("Shortcuts", "快捷导航")}">
    <a href="#contents">{contents}</a><a href="#brief">{tr("Brief", "要点")}</a>
    <a href="#publications">{tr("Papers", "论文")}</a><a href="#evidence-sources">{tr("Sources", "来源")}</a>
  </nav>
  <header>
    <div class="kicker">{heading}<span>{date_line}</span></div>
    <h1>{lab}</h1>
    <p>{tr("PI", "负责人")} · {metadata}</p>
    {website}
  </header>
  <div class="layout">
    <nav id="contents" tabindex="-1" aria-label="{contents}">
      <strong>{contents}</strong>{nav(["brief", *blocks])}
    </nav>
    <main>{first}<div id="report" tabindex="-1">{"".join(blocks.values())}</div></main>
  </div>
</body>
</html>
"""



def render_snapshot(lab_summaries_dir, report_md, profile, manifest, checked_artifacts, *, reader=False):
    """Render both views from the same checked evidence, without copying a private page."""
    site_ev_items = read_jsonl(lab_summaries_dir / "lab_site_evidence.jsonl")
    pub_ev_items = read_jsonl(lab_summaries_dir / "publication_evidence.jsonl")
    curated_data = read_json(lab_summaries_dir / "publications.curated.json", None)
    if profile.get("reading_layout") == 3:
        synthesis = runpy.run_path(str(Path(__file__).with_name("run_lab_profile_synthesis.py")))
        positions = read_json(lab_summaries_dir / "position_signals.json", {})
        assessment = read_json(lab_summaries_dir / "lab_summary_assessment.json", {})
        themes = read_json(lab_summaries_dir / "research_theme_profile.json", {})
        core = synthesis["build_report"](profile["lab_name"], profile["pi_name"], profile["institution"],
                                         curated_data, themes, positions, assessment, profile, site_ev_items).rstrip()
        if not report_md.startswith(core) or (report_md != core and report_md[len(core)] != "\n"):
            raise ValueError("Markdown differs from the checked report. Rebuild before rendering.")
        works = {row["candidate_id"]: row for row in _flatten_curated(curated_data)}
        current = {cid for cid, row in works.items() if synthesis["_current_paper"](row)}
        private = None
        if not reader:
            audits = [read_json(lab_summaries_dir / name, {}) for name in
                      ("lab_site_audit.json", "publication_audit.json", "lab_summary_audit.json")]
            private = audits, checked_artifacts
        return _reading_html(profile, positions, assessment, site_ev_items, pub_ev_items, works, current,
                             report_md[len(core):].strip(), private=private)

    site_ev_map: dict[int, dict[str, Any]] = {item.get("evidence_id", i): item for i, item in enumerate(site_ev_items)}
    pub_ev_by_candidate: dict[int, list[dict[str, Any]]] = {}
    for item in pub_ev_items:
        cid = item.get("candidate_id")
        if isinstance(cid, int):
            pub_ev_by_candidate.setdefault(cid, []).append(item)
    pub_ev_map: dict[int, dict[str, Any]] = {}
    for cid, items in pub_ev_by_candidate.items():
        descriptions = [it.get("description", "") for it in items if it.get("description")]
        source_urls = [it.get("source_url", "") for it in items if it.get("source_url")]
        combined = {
            "candidate_id": cid,
            "evidence_type": ",".join(sorted(set(it.get("evidence_type", "") for it in items))),
            "description": " | ".join(descriptions),
            "source_url": source_urls[0] if source_urls else "",
            "confidence": items[0].get("confidence", "medium"),
            "_count": len(items),
        }
        pub_ev_map[cid] = combined

    pi_name = profile.get("pi_name", manifest.get("pi_name", ""))
    if curated_data:
        curated_pubs = _flatten_curated(curated_data)
        curated_map: dict[str, dict[str, Any]] = {}
        for c in curated_pubs:
            doi_key = (c.get("doi") or "").lower()
            if doi_key:
                curated_map[doi_key] = c
            cid = c.get("candidate_id") or c.get("curated_id")
            if cid is not None:
                curated_map[f"cid:{cid}"] = c
        current = runpy.run_path(str(Path(__file__).with_name("run_lab_profile_synthesis.py")))["_current_paper"]
        all_pubs = [c for c in curated_pubs if current(c)]
    else:
        pub_candidates = read_jsonl(lab_summaries_dir / "publication_candidates.jsonl")
        curated_map = {}
        for c in pub_candidates:
            doi_key = (c.get("doi") or "").lower()
            if doi_key:
                curated_map[doi_key] = c
            cid = c.get("candidate_id") or c.get("curated_id")
            if cid is not None:
                curated_map[f"cid:{cid}"] = c
        all_pubs = [
            c for c in pub_candidates
            if _candidate_is_confirmed(c)
        ]

    return render_html(
        lab_summaries_dir,
        report_md,
        profile,
        read_json(lab_summaries_dir / "lab_summary_assessment.json", {}),
        read_json(lab_summaries_dir / "position_signals.json", {}),
        read_json(lab_summaries_dir / "lab_site_audit.json", {}),
        read_json(lab_summaries_dir / "publication_audit.json", {}),
        read_json(lab_summaries_dir / "lab_summary_audit.json", {}),
        manifest,
        artifact_prefix="artifacts/",
        asset_prefix="",
        site_ev_map=site_ev_map,
        pub_ev_map=pub_ev_map,
        all_pubs=all_pubs,
        pi_name=pi_name,
        curated_map=curated_map,
        checked_artifacts=checked_artifacts,
        reader=reader,
    )


def build(lab_summaries_dir: Path) -> Path:
    checked_artifacts = check_workspace(lab_summaries_dir)
    profile = read_json(lab_summaries_dir / "lab_profile.json", {})
    site_audit = read_json(lab_summaries_dir / "lab_site_audit.json", {})
    pub_audit = read_json(lab_summaries_dir / "publication_audit.json", {})
    fit_audit = read_json(lab_summaries_dir / "lab_summary_audit.json", {})
    manifest = read_json(lab_summaries_dir / "lab_summary_manifest.json", {})
    if manifest.get("overall_status") == "failed" or manifest.get("example_only") or any(
        audit.get("status") == "fail" for audit in (site_audit, pub_audit, fit_audit)
    ):
        raise ValueError("Cannot publish a failed run or a fixture-only manifest")
    if ("validated_files" in manifest or "discipline_context" in profile
            or "discipline_context.json" in checked_artifacts
            or profile.get("schema_version") == 2 or manifest.get("schema_version") == 2):
        if profile.get("schema_version") != 2 or manifest.get("schema_version") != 2:
            raise ValueError("Rebuild the current dossier with matching schema versions before publishing")
        actual = checked_artifacts.copy()
        actual.pop("lab_summary_manifest.json", None)
        if (manifest.get("validated_files") != actual or len(manifest.get("steps", [])) != 3
                or manifest.get("overall_status") not in {"completed", "partial"}
                or any(step.get("validation_status") != "pass" for step in manifest["steps"])):
            raise ValueError("Run the manifest validator workflow again before publishing changed artifacts")
    report_md = normalize_report_md(lab_summaries_dir, profile)

    report_dir = report_dir_for_lab_summaries(lab_summaries_dir, profile, manifest)
    artifacts_dir = report_dir / "artifacts"
    assets_dir = report_dir / "assets"
    artifacts_dir.mkdir(parents=True)
    for name in checked_artifacts:
        shutil.copyfile(lab_summaries_dir / name, artifacts_dir / name)
    write_text(assets_dir / "styles.css", styles(profile.get("reading_layout")))
    write_text(report_dir / "report.md", report_md)

    html_doc = render_snapshot(lab_summaries_dir, report_md, profile, manifest, checked_artifacts)
    write_text(report_dir / "report.html", html_doc)

    workspace = workspace_for_lab_summaries(lab_summaries_dir)
    warnings_count = (
        len(site_audit.get("warnings", []))
        + len(pub_audit.get("warnings", []))
        + len(fit_audit.get("warnings", []))
    )
    report_manifest = {
        "task_id": report_dir.name,
        "task_type": "lab-summary",
        "label": profile.get("lab_name") or manifest.get("lab_name") or report_dir.name,
        "source_url": profile.get("lab_url") or manifest.get("lab_url", ""),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "primary_report": "report.html",
        "markdown_report": "report.md",
        "artifact_dir": "artifacts",
        "status": manifest.get("overall_status") or fit_audit.get("status") or fit_audit.get("audit_status", "unknown"),
        "audit_status": fit_audit.get("status") or fit_audit.get("audit_status", "unknown"),
        "warnings_count": warnings_count,
        "lab_id": profile.get("lab_id") or manifest.get("lab_id", ""),
        "pi_name": profile.get("pi_name") or manifest.get("pi_name", ""),
        "overall_assessment": profile.get("overall_assessment", "unknown"),
        "postdoc_position_signal": profile.get("postdoc_position_signal", ""),
        "schema_version": profile.get("schema_version", 1),
        "as_of": profile.get("as_of"),
        "brief": profile.get("brief", []),
        "report_language": profile.get("report_language", "en"),
        "pi_id": profile.get("pi_id"),
        "publication_window": profile.get("publication_window"),
        "publication_coverage": profile.get("publication_coverage", "unverified"),
        "disciplines": profile.get("discipline_context", {}).get("guides", []),
        "funding_coverage": (profile.get("funding_summary") or {}).get("coverage", "unknown"),
        "active_funding_count": (profile.get("funding_summary") or {}).get("active_count"),
        "senior_author_count": (profile.get("publication_trajectory") or {}).get("senior_author_count"),
        "report_path": relpath(report_dir / "report.html", workspace),
        "markdown_path": relpath(report_dir / "report.md", workspace),
    }
    if profile.get("reading_layout") == 3:
        report_manifest.update(reading_layout=3, index_brief=profile["index_brief"])
    write_json(report_dir / "report_manifest.json", report_manifest)

    return report_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Lab Summary reports from artifacts.")
    parser.add_argument("lab_summaries_dir", type=Path)
    args = parser.parse_args()
    report_dir = build(args.lab_summaries_dir)
    print(f"Lab Summary report written to {report_dir / 'report.html'}")
    print(f"Markdown report written to {report_dir / 'report.md'}")
    print(f"Report manifest written to {report_dir / 'report_manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
