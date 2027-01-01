"""Validate local evidence, bind an authored draft and export one lab's reading files."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile

from inputs import collect, digest, header, snapshot
from privacy import check_text
from reader import export, render

ROOT = Path(__file__).resolve().parents[1]
IDENTITY = ("lab_id", "pi_name", "institution", "lab_url")
STALE = "Evidence or draft changed. Recheck affected claims, rebuild and read the new report."


def write_files(directory, files):
    for name, data in files.items():
        (directory / name).write_bytes(data)


def example(directory):
    if directory.name != "example-lab-001" or (directory.exists() and any(directory.iterdir())):
        raise ValueError("--example needs an empty lab_summaries/example-lab-001 directory")
    files = {p.name.replace(".sample.", "."): p.read_bytes() for p in (ROOT / "examples").glob("*.sample.*")}
    files["draft.md"] = (header(files) + "\n").encode() + files["draft.md"]
    directory.mkdir(parents=True, exist_ok=True)
    write_files(directory, files)


def citation_review(sources, works, spans):
    """Index private evidence keys, never the deduplicated reader links."""
    lines = {key: set() for key in sources}
    for marker in spans:
        for key in marker["keys"]:
            lines[key].add(marker["line"])
    papers = [{"candidates": w["source_candidate_ids"],
               "draft_lines": {key: sorted(lines[key]) for key in w["passages"]}}
              for w in works if "passages" in w]
    return {"uncited": [key for key in sources if not lines[key]], "papers": papers,
            "spans": [[s["line"], s["keys"]] for s in spans]}


def compile_report(files, lab_id, *, mode=None):
    lab, sources, checks = collect(files, lab_id)
    if mode == "check":
        print(json.dumps(checks, ensure_ascii=False, indent=2))
        print("First line of draft.md after reviewing the evidence:")
        print(header(files))
        if "draft.md" not in files:
            print("No draft yet. Write the report from the cited passages.")
            return
    if "draft.md" not in files:
        raise ValueError("Missing draft.md. Run --check, then write the report.")
    first, _, body = files["draft.md"].decode("utf-8-sig").partition("\n")
    if first.strip() != header(files):
        raise ValueError(STALE)
    documents, citations, spans = render(lab, sources, body)
    if mode in ("check", "build"):
        print("Review uncited evidence and reread each cited paper for missing findings and limits.")
        print(json.dumps(citation_review(sources, checks["works"], spans)))
    record = {"format": 2, "inputs": digest(files), "outputs": digest(documents), "citations": citations}
    fields = ("source_url", "candidate_id", "source_version", "reading_level", "locator",
              "selector_or_offset", "posted_date", "last_verified_date", "snippet")
    evidence = {key: {f: row[f] for f in fields if f in row} for key, (_, _, row) in sources.items()}
    record["review"] = {"spans": spans, "evidence": evidence}
    return lab, documents, record


def save(directory, files, *, mode=None):
    _, documents, record = compile_report(files, directory.name, mode=mode)
    versions = directory / "snapshots"
    versions.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        stage = Path(tmp) / "snapshot"
        (stage / "evidence").mkdir(parents=True)
        write_files(stage / "evidence", files)
        write_files(stage, documents)
        (stage / "bindings.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if snapshot(directory) != files:
            raise ValueError(STALE)
        target = versions / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        stage.rename(target)
    return target


def versions(directory, history):
    root = directory / "snapshots"
    if not root.is_dir() or root.is_symlink():
        raise ValueError("Build and read the report before export")
    chosen = sorted((p for p in root.iterdir() if re.fullmatch(r"\d{8}T\d{12}Z", p.name)), reverse=True)
    if not chosen:
        raise ValueError("No saved versions to export")
    return chosen if history else chosen[:1]


def export_reader(directory, files, history):
    lab = None
    chosen = versions(directory, history)
    reports = []
    for folder in chosen:
        evidence = folder / "evidence"
        paths = [folder / p for p in ("bindings.json", "report.html", "report.md")]
        if folder.is_symlink() or evidence.is_symlink() or any(p.is_symlink() for p in paths):
            raise ValueError("Linked snapshot files cannot be exported")
        saved = snapshot(evidence)
        if not reports and files != saved:
            raise ValueError(STALE)
        # Regenerate from the archived draft. Only the inspected, unchanged export may leave.
        previous, documents, record = compile_report(saved, directory.name)
        if lab is None:
            lab = previous
        elif any(previous[k] != lab[k] for k in IDENTITY):
            raise ValueError("Different lab in report history")
        archived = json.loads(paths[0].read_text(encoding="utf-8"))
        if "format" not in archived:  # V5.0 snapshots predate the passage review.
            record.pop("format")
            record.pop("review")
        if (archived != record
                or digest({p.name: p.read_bytes() for p in paths[1:]}) != record["outputs"]):
            raise ValueError("Snapshot changed. Rebuild from the private observations and draft")
        reports.append((previous["as_of"], documents))
    if snapshot(directory) != files or chosen != versions(directory, history):
        raise ValueError(STALE)
    return export(directory.parents[1] / "reader" / directory.name, lab, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="<private workspace>/lab_summaries/<lab_id>")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Inspect evidence and any draft without writing")
    mode.add_argument("--example", action="store_true", help="Build the offline fictional example")
    mode.add_argument("--export-reader", action="store_true", help="Export the latest inspected reading files")
    parser.add_argument("--history", action="store_true", help="Include earlier snapshots of the same lab")
    args = parser.parse_args()
    if args.history and not args.export_reader:
        parser.error("--history requires --export-reader")
    try:
        folder = args.directory.absolute()
        if (folder.parent.name != "lab_summaries" or not re.fullmatch(r"[A-Za-z0-9][\w.-]*", folder.name)
                or any(p.is_symlink() for p in (folder, folder.parent, folder / "snapshots"))):
            raise ValueError("Use a private local lab_summaries/<lab_id> directory")
        if args.example:
            example(folder)
        files = snapshot(folder)
        if args.check:
            compile_report(files, folder.name, mode="check")
        elif args.export_reader:
            archive = export_reader(folder, files, args.history)
            print("Reader:", archive)
            for path in (archive.with_name("report.md"), archive.with_name("report.html"), archive):
                print(sha256(path.read_bytes()).hexdigest(), path.name)
        else:
            report = save(folder, files, mode="build")
            print("Read before export:", report / "bindings.json", report / "report.md", report / "report.html", sep="\n")
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        message = "Check local paths, input types and required fields."
        if type(exc) is ValueError:
            try:
                check_text(str(exc), "diagnostic")
                message = str(exc)
            except ValueError:
                pass
        parser.exit(2, f"STOP. {message}\n")


if __name__ == "__main__":
    main()
