"""Plan a scoped site visit and import agent-collected JSONL or explicit fixtures.

No network requests. Run with --plan-only before collection.
"""

from __future__ import annotations

import argparse
import json
from tempfile import NamedTemporaryFile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_if_changed(path: Path, data: Any, *, lines: bool = False) -> None:
    """Preserve unchanged input bytes. Never truncate an in-place import."""
    if path.is_file() and (read_jsonl(path) if lines else read_json(path, {})) == data:
        return
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as fh:
        temp = Path(fh.name)
    try:
        if lines:
            text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in data)
        else:
            text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        temp.write_text(text, encoding="utf-8")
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
    existing = read_json(path, {})
    if not isinstance(existing, dict) or any(existing.get(k) != identity[k] for k in IDENTITY):
        raise ValueError(f"Lab identity mismatch in {path}")


def import_rows(path: Path, key: str, lab_id: str) -> list[dict[str, Any]]:
    rows = read_jsonl(path)
    if not rows:
        raise ValueError(f"Missing or empty site input: {path}")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or row.get("lab_id", lab_id) != lab_id:
            raise ValueError(f"Invalid row or foreign lab_id in {path}")
        if key in row:
            n = row[key]
            if type(n) is not int or n < 1 or n in seen:
                raise ValueError(f"Invalid or duplicate {key} in {path}")
            seen.add(n)
        if key == "evidence_id":
            row["lab_id"] = lab_id
            row.setdefault("confidence", "unknown")
            fields = ("source_url", "claim_type", "evidence_quality", "extraction_status", "snippet")
            if any(not isinstance(row.get(field), str) for field in fields):
                raise ValueError(f"Incomplete evidence row in {path}")
        else:
            row.setdefault("depth", 0)
        url = row.get("url" if key == "page_id" else "source_url")
        parsed = urlparse(url) if isinstance(url, str) else None
        if not parsed or parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Expected a source URL in {path}")
    # Keep all provenance and reviewed fields. Allocate IDs only for unlabeled rows.
    n = max(seen, default=0)
    for row in rows:
        if key not in row:
            n += 1
            row[key] = n
    return rows


def run(input_path: Path, output_dir: Path, fixture_dir: Path | None = None,
        *, plan_only: bool = False) -> None:
    data = read_json(input_path, {})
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
        pages = import_rows(source / f"lab_pages{suffix}.jsonl", "page_id", data["lab_id"])
        evidence = import_rows(source / f"lab_site_evidence{suffix}.jsonl", "evidence_id", data["lab_id"])

    output_dir.mkdir(parents=True, exist_ok=True)
    write_if_changed(output_dir / "lab_summary_input.json", data)
    write_if_changed(output_dir / "lab_site_plan.json", plan)
    if plan_only:
        print(f"Wrote site plan to {output_dir}")
        return
    write_if_changed(output_dir / "lab_pages.jsonl", pages, lines=True)
    write_if_changed(output_dir / "lab_site_evidence.jsonl", evidence, lines=True)
    print(f"Imported {len(pages)} pages and {len(evidence)} evidence items in {output_dir}")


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
