"""One authored text, two reading formats. Only resolved citations can create links."""
from html import escape
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from privacy import check_text, safe_public_url

STYLE = """
:root{color-scheme:light;color:#182e37;background:white;font:18px/1.78 system-ui,sans-serif}
body{margin:clamp(1rem,5vw,4rem) auto;max-width:39em;padding:0 1.2rem;overflow-wrap:anywhere}
h1,h2,h3{line-height:1.35;text-wrap:balance}h1{font-size:1.85rem;margin-bottom:.35em}
h2{font-size:1.32rem;margin:1.9em 0 .65em}h3{font-size:1.06rem;margin-top:1.6em}
p{margin:.85em 0}header{border-top:4px solid #14675d;padding-top:.5em;margin-bottom:1.5em}
header p,footer{color:#4b6269;font-size:.88rem}footer{border-top:1px solid #c4d4d7;margin-top:2.2em}
footer h2{font-size:1rem;margin-top:1.4em}li{padding:.2em 0}ul,ol{padding-left:1.6em}
a{color:#075f60;text-underline-offset:.18em}sup{line-height:0;font-size:.72em;margin-left:.15em}
sup a{text-decoration:none;font-weight:600}a:hover,a:focus{text-decoration:underline}
time{white-space:nowrap}sup{white-space:nowrap}
@media(max-width:520px){:root{font-size:17px}h1{font-size:1.53rem}header time{display:block}}
@media print{body{margin:0 auto;font-size:11pt}h2,h3{break-after:avoid}li{break-inside:avoid}}
"""


def page(title, lang, body):
    return f"""<!doctype html>
<html lang="{lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(title)}</title><style>{STYLE}</style>
<body><main>{body}</main></body></html>
"""


def plain(text):
    if (not isinstance(text, str) or not text.strip() or len(text.splitlines()) != 1
            or re.search(r"(?i)://|\bwww\.|<[/!a-z]|\]\s*[(\[]|!\[|^\s*\[.*?\]:|\{\{|\}\}", text)):
        raise ValueError("Use plain prose and evidence keys. Remove markup and manual links")
    check_text(text, "reader text")
    return text


def md(text):
    return re.sub(r"([\\`*_\[\]<>~|!])", r"\\\1", text.replace("&", "&amp;"))


def render(lab, sources, body):
    """Keep private passage keys per marker, even when several resolve to one public URL."""
    lang = lab.get("report_language", "en")
    title = plain(lab["lab_name"])
    date = ("截至 " if lang == "zh" else "As of ") + lab["as_of"]
    byline = " · ".join([plain(lab["pi_name"]), plain(lab["institution"])])
    markdown = ["# " + md(title), md(byline + " · " + date)]
    html = [f"<header><h1>{escape(title)}</h1><p>{escape(byline)}　<time>{date}</time></p></header>"]
    refs, bindings, spans = {}, [], []

    def cite(keys, line):
        if not keys or any(key not in sources for key in keys):
            raise ValueError(f"draft.md line {line}: missing or ineligible citation. Check the source inventory")
        ids = {}
        for key in keys:
            url, label, _ = sources[key]
            if not safe_public_url(url):
                raise ValueError("Unsafe citation destination")
            number, _ = refs.setdefault(url, (len(refs) + 1, plain(label)))
            ids[number] = url
        bindings.append(dict(line=line, keys=keys, numbers=list(ids)))
        links = [f'<a href="{escape(url)}">{i}</a>' for i, url in ids.items()]
        return "〔" + ", ".join(f"[{i}]" for i in ids) + "〕", "<sup>" + ", ".join(links) + "</sup>"

    listing = False
    for n, block in enumerate(body.splitlines(), 2):
        block = block.strip()
        if not block:
            continue
        prefix = next((p for p in ("## ", "### ", "- ") if block.startswith(p)), "")
        bullet = prefix == "- "
        if listing != bullet:
            html.append("<ul>" if bullet else "</ul>")
            listing = bullet
        content = block[len(prefix):].strip()
        if prefix.startswith("#"):
            plain(content)
            level = len(prefix) - 1
            markdown.append(prefix + md(content))
            html.append(f"<h{level}>{escape(content)}</h{level}>")
            continue
        parts = re.split(r"\{\{([^{}]*)\}\}", content)
        if len(parts) == 1 or not parts[0].strip():
            raise ValueError(f"draft.md line {n}: write a passage with its supporting citation")
        # Only a terminal note can disappear without joining unchecked text.
        if not parts[-1] and parts[-2].strip() == "note" and parts[-3].strip():
            parts = parts[:-2]
        m, h = [], []
        for i, part in enumerate(parts):
            if i % 2:
                keys = part.split()
                a, b = cite(keys, n)
                spans[-1]["keys"].extend(keys)
            else:
                if part.strip():
                    plain(part)
                    spans.append(dict(line=n, text=part.strip(), keys=[]))
                a, b = md(part), escape(part)
            m.append(a)
            h.append(b)
        tag = "li" if bullet else "p"
        markdown.append(prefix + "".join(m))
        html.append(f"<{tag}>{''.join(h)}</{tag}>")
    if listing:
        html.append("</ul>")
    if not refs:
        raise ValueError("Write at least one supported passage in draft.md")

    label = "来源" if lang == "zh" else "Sources"
    html.append(f"<footer><h2>{label}</h2><ol>")
    items, definitions = [], []
    for url, (i, name) in refs.items():
        html.append(f'<li><a href="{escape(url)}">{escape(name)}</a></li>')
        items.append(f"{i}. [{md(name)}][{i}]")
        definitions.append(f"[{i}]: <{url}>")
    html.append("</ol></footer>")
    markdown.extend(["## " + label, "\n".join(items), "\n".join(definitions)])
    outputs = {"report.md": "\n\n".join(markdown) + "\n", "report.html": page(title, lang, "\n".join(html))}
    return {k: v.encode() for k, v in outputs.items()}, bindings, spans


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


def export(destination, lab, reports):
    """Stage only reading files. Never copy a directory from the workspace."""
    parent = destination.parent
    if parent.is_symlink() or destination.is_symlink():
        raise ValueError("Reader destination must be local")
    parent.mkdir(exist_ok=True)
    files, links = {}, []
    for i, (as_of, documents) in enumerate(reports):
        prefix = f"history/{i:02d}/" if i else ""
        for name in ("report.md", "report.html"):
            files[prefix + name] = documents[name]
        links.append(f'<li><a href="{prefix}report.html">{as_of}</a> · <a href="{prefix}report.md">Markdown</a></li>')
    title = lab["lab_name"]
    body = f"<h1>{escape(title)}</h1><ol>{''.join(links)}</ol>"
    files["index.html"] = page(title, lab.get("report_language", "en"), body).encode()
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp) / "reader"
        stage.mkdir()
        archive = stage / "reader.zip"
        with ZipFile(archive, "x", compression=ZIP_DEFLATED) as bundle:
            for name, data in files.items():
                path = stage / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                bundle.writestr(name, data)
        with ZipFile(archive) as bundle:
            if bundle.namelist() != list(files) or any(
                    bundle.read(k) != v or (stage / k).read_bytes() != v for k, v in files.items()):
                raise ValueError("Reader file verification failed")
        _install(stage, destination)
    return destination / "reader.zip"
