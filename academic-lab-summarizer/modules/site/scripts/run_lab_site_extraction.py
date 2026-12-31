"""Plan a scoped site visit and import agent-collected JSONL or explicit fixtures.

No network requests. Run with --plan-only before collection.
"""

from __future__ import annotations

import argparse
from codecs import BOM_UTF8
import json
from tempfile import NamedTemporaryFile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def write_if_changed(path: Path, content: bytes) -> None:
    """Never truncate an in-place import."""
    if path.is_file() and path.read_bytes() == content:
        return
    with NamedTemporaryFile("wb", dir=path.parent, delete=False) as fh:
        temp = Path(fh.name)
    try:
        temp.write_bytes(content)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def build_lab_site_plan(input_data: dict[str, Any]) -> dict[str, Any]:
    lab_url = input_data.get("lab_url", "")
    extra_urls_raw = input_data.get("extra_urls", [])
    entry_urls: list[str] = []
    allowed_domains: list[str] = []

    def _add_url(url: str) -> None:
        if not isinstance(url, str) or not url.strip():
            return
        u = url.strip()
        parsed = urlparse(u)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return
        if u not in entry_urls:
            entry_urls.append(u)
        domain = parsed.netloc.lower().removeprefix("www.")
        if domain and domain not in allowed_domains:
            allowed_domains.append(domain)

    _add_url(lab_url)
    if isinstance(extra_urls_raw, list):
        for extra in extra_urls_raw:
            _add_url(extra)

    return {
        "lab_url": lab_url,
        "allowed_domains": allowed_domains,
        "entry_urls": entry_urls,
        "crawl_limits": {
            "max_pages": 30,
            "max_depth": 2,
            "request_delay_seconds": 0.5,
        },
        "extraction_focus": [
            "research_direction",
            "pi_info",
            "lab_member",
            "alumni",
            "publication_ref",
            "position_signal",
            "funding_signal",
        ],
        "known_risks": [],
    }


IDENTITY = ("lab_id", "lab_name", "pi_name", "institution", "lab_url")


def check_identity(path: Path, identity: dict[str, Any]) -> None:
    if not path.exists():
        return
    existing = json.loads(path.read_bytes())
    if not isinstance(existing, dict) or any(existing.get(k) != identity[k] for k in IDENTITY):
        raise ValueError(f"Lab identity mismatch in {path}")


def prepare_rows(path: Path, key: str, lab_id: str) -> tuple[bytes, int]:
    """Validate before writing and reserialize only lines that need required fields."""
    raw = path.read_bytes() if path.is_file() else b""
    bom = BOM_UTF8 if raw.startswith(BOM_UTF8) else b""
    lines = raw[len(bom):].splitlines(keepends=True)
    rows = [(i, json.loads(line)) for i, line in enumerate(lines) if line.strip()]
    if not rows:
        raise ValueError(f"Missing or empty site input: {path}")
    seen = set()
    for _, row in rows:
        if not isinstance(row, dict) or row.get("lab_id", lab_id) != lab_id:
            raise ValueError(f"Invalid row or foreign lab_id in {path}")
        if key in row:
            n = row[key]
            if type(n) is not int or n < 1 or n in seen:
                raise ValueError(f"Invalid or duplicate {key} in {path}")
            seen.add(n)
        if key == "evidence_id":
            fields = ("source_url", "claim_type", "evidence_quality", "extraction_status", "snippet")
            if any(not isinstance(row.get(field), str) for field in fields):
                raise ValueError(f"Incomplete evidence row in {path}")
        url = row.get("url" if key == "page_id" else "source_url")
        parsed = urlparse(url) if isinstance(url, str) else None
        if not parsed or parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Expected a source URL in {path}")

    next_id = max(seen, default=0) + 1
    required, default = ("lab_id", lab_id) if key == "evidence_id" else ("depth", 0)
    for index, row in rows:
        if key in row and required in row:
            continue
        if key not in row:
            row[key] = next_id
            next_id += 1
        row.setdefault(required, default)
        original = lines[index]
        ending = original[len(original.rstrip(b"\r\n")):]
        lines[index] = json.dumps(row, ensure_ascii=False).encode("utf-8") + ending
    return bom + b"".join(lines), len(rows)


def run(input_path: Path, output_dir: Path, fixture_dir: Path | None = None,
        *, plan_only: bool = False) -> None:
    identity_bytes = input_path.read_bytes() if input_path.is_file() else b"{}"
    data = json.loads(identity_bytes)
    if not isinstance(data, dict) or any(
        not isinstance(data.get(k), str) or not data[k].strip() for k in IDENTITY
    ):
        raise ValueError(f"Missing required lab identity in {input_path}")
    plan = build_lab_site_plan(data)
    if data["lab_url"] not in plan["entry_urls"]:
        raise ValueError("Expected an http(s) lab_url")
    check_identity(output_dir / "lab_summary_input.json", data)
    if not plan_only:
        source = fixture_dir or output_dir
        suffix = ""
        if fixture_dir is not None and not any(
            (source / f"{name}.jsonl").exists() for name in ("lab_pages", "lab_site_evidence")
        ):
            suffix = ".sample"
        check_identity(source / f"lab_summary_input{suffix}.json", data)
        pages, page_count = prepare_rows(source / f"lab_pages{suffix}.jsonl", "page_id", data["lab_id"])
        evidence, evidence_count = prepare_rows(
            source / f"lab_site_evidence{suffix}.jsonl", "evidence_id", data["lab_id"]
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    write_if_changed(output_dir / "lab_summary_input.json", identity_bytes)
    plan_json = json.dumps(plan, indent=2, ensure_ascii=False) + "\n"
    write_if_changed(output_dir / "lab_site_plan.json", plan_json.encode("utf-8"))
    if plan_only:
        print(f"Wrote site plan to {output_dir}")
        return
    write_if_changed(output_dir / "lab_pages.jsonl", pages)
    write_if_changed(output_dir / "lab_site_evidence.jsonl", evidence)
    print(f"Imported {page_count} pages and {evidence_count} evidence items in {output_dir}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__
    )
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Path to lab_summary_input.json.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output directory for artifacts.",
    )
    parser.add_argument(
        "--fixtures",
        type=Path,
        default=None,
        help="Explicit import directory (default: canonical JSONL in --out).",
    )
    parser.add_argument("--plan-only", action="store_true", help="Write identity and scope before gathering evidence.")
    args = parser.parse_args()
    try:
        run(args.input, args.out, args.fixtures, plan_only=args.plan_only)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
