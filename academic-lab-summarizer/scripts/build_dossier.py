"""Check, review or build one dossier from local, collected evidence."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

import review
from investigation import recommend
from inputs import OBSERVATIONS, check_inputs, prepare_review
from run_academic_lab_summarizer import ROOT, call, read_json, run_workflow
from privacy import MANIFEST, check_text, check_workspace, snapshot

EXAMPLES = {
    "lab_summary_input.json": "publications",
    "lab_pages.jsonl": "site",
    "lab_site_evidence.jsonl": "site",
    "publication_candidates.jsonl": "publications",
}


def prepare_stage(module: str, directory: Path) -> None:
    args = ("--input", directory / "lab_summary_input.json", "--out", directory)
    if module == "site":
        call(module, "run_lab_site_extraction", *args)
        call(module, "audit_lab_site_evidence", directory)
    elif module == "publications":
        call(module, "run_publication_profile", *args)
    elif module == "synthesis":
        call(module, "run_lab_profile_synthesis", *args)
    else:
        raise ValueError(f"Unrecognized stage {module}")


def guard_changes(directory, before, finalize_only):
    if MANIFEST not in before:
        if finalize_only:
            raise ValueError("No previous validated run. Run a full build first.")
        return
    previous = read_json(directory / MANIFEST)
    validated = previous.get("validated_files") or {}
    if finalize_only:
        if not validated or previous.get("overall_status") not in ("completed", "partial"):
            raise ValueError("No verified snapshot. Run a full build first.")
        protected = OBSERVATIONS | {"research_theme_profile.json", "publications.curated.json",
                                     "publication_evidence.jsonl", "discipline_context.json"}
        changed = sorted(name for name in protected if before.get(name) != validated.get(name))
        if changed:
            raise ValueError(f"Changed {', '.join(changed)}. Run a full build without --finalize-only.")
    themes = "research_theme_profile.json"
    if (themes in before and themes in validated and before[themes] != validated[themes]
            and "theme_review.json" not in before):
        raise ValueError("Edited generated themes. Use --prepare-review to preserve the edits, "
                         "verify theme_review.json, then run a full build.")


def generate(directory: Path, finalize_only: bool, context: dict, *, checking=False) -> Path:
    if not finalize_only:
        (directory / "discipline_context.json").write_text(
            json.dumps(context, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = run_workflow(directory, None if finalize_only else prepare_stage)
    call("synthesis", "build_lab_summary_html", directory)
    reports = directory.parents[1] / "reports/lab-summaries"
    report, = (folder for folder in reports.iterdir() if (folder / "report_manifest.json").is_file())
    call("synthesis", "validate_lab_summary_artifacts", "--report-package", report)
    print(f"Evidence status: {manifest['overall_status']} | publication coverage: "
          f"{manifest['publication_coverage']} | funding: {manifest['funding_coverage']}")
    assessment = read_json(directory / "lab_profile.json").get("investigation")
    if assessment:
        print("Investigation:", assessment["status"])
        unfinished = [r["branch"] for r in assessment["items"] if r["status"] == "open"]
        if unfinished:
            print("Review remaining:", ", ".join(unfinished))
            print("Continue if a meaningful check is possible. If interrupted, save a next step and label the result interim.")
    for step in manifest["steps"]:
        if step["status"] == "partial":
            audit_name = next(f for f in step["artifacts"] if f.endswith("_audit.json"))
            audit = read_json(directory / audit_name)
            print(f"Review gaps ({audit_name}):")
            warnings = audit.get("warnings") or ["Check the source coverage."]
            for warning in warnings[:3]:
                print(" -", warning)
            if len(warnings) > 3:
                print(f" - {len(warnings) - 3} more in the saved audit after building.")
            if not checking:
                for hint in audit.get("repair_hints", [])[:2]:
                    print("Next:", hint.get("suggestion", hint) if isinstance(hint, dict) else hint)
    return report


def prepare_dossier(directory: Path, staged: Path, before: dict):
    """Seed durable source bindings from a dry run. Never silently refresh an old stamp."""
    inputs = read_json(staged / "lab_summary_input.json")

    def rows(name):
        path = staged / name
        if path.exists():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                if line.strip():
                    yield json.loads(line)

    sources = review.catalog(rows("lab_site_evidence.jsonl"),
                             read_json(staged / "publications.curated.json"), rows("funding_records.jsonl"),
                             evidence=rows("publication_evidence.jsonl"))
    seed = review.template(inputs, sources)
    path = directory / review.FILE
    if snapshot(directory) != before:
        raise ValueError("Workspace changed. Retry review preparation.")
    if path.exists():
        print("Existing dossier_review.json preserved. Recheck before replacing any changed stamp.")
        previous = read_json(path).get("sources", {})
        for key, digest in seed["sources"].items():
            if previous.get(key) != digest:
                check_text(key, review.FILE)
                print("Current source:", key, digest)
        for key in previous.keys() - seed["sources"].keys():
            check_text(key, review.FILE)
            print("Removed source:", key)
    else:
        content = json.dumps(seed, ensure_ascii=False, indent=2) + "\n"
        check_text(content, review.FILE)
        with path.open("x", encoding="utf-8") as handle:
            handle.write(content)
        print("Created dossier_review.json with", len(sources), "source bindings.")
    print("See references/review.md for public scope decisions and private next steps.")


def next_step(staged):
    profile = read_json(staged / "lab_profile.json")
    plan = read_json(staged / "publication_search_plan.json")
    planned = {s["source"] for s in plan["search_sources"] if s["tier"] == 1}
    profile["publication_sources"] = [s for s in profile["publication_sources"] if s["source"] in planned]
    works = read_json(staged / "publications.curated.json")["publications"]
    signals = read_json(staged / "position_signals.json")["signals"]
    path = staged / review.FILE
    branch, hint = recommend(profile, works, signals, read_json(path) if path.exists() else {})
    print("Next:", f"[{branch}]", hint)
    print("Choose a more relevant check if needed. A hint grants no access. See references/review.md.")
    print("Self-check: trace a decisive passage into the report, then read the shortest claim "
          "against its source. Keep the same qualifiers, version and scope.")


def build(directory: Path, *, example: bool = False, finalize_only: bool = False, check: bool = False, prepare: bool = False):
    directory = directory.resolve()
    if directory.parent.name != "lab_summaries":
        raise ValueError("Expected <workspace>/lab_summaries/<lab_id>")
    workspace = directory.parents[1]
    if example:
        if directory.name != "example-lab-001" or (directory.exists() and any(directory.iterdir())):
            raise ValueError("--example needs an empty lab_summaries/example-lab-001 directory")
        directory.parent.mkdir(parents=True, exist_ok=True)
    elif not directory.is_dir():
        raise ValueError("Create the private lab directory and lab_summary_input.json. See references/input.md.")

    reports = workspace / "reports/lab-summaries"
    before = check_workspace(directory)
    if not example:
        context = check_inputs(directory, set(before))
        guard_changes(directory, before, finalize_only)
    # Run against a private copy. Checks discard all outputs, even on success.
    with tempfile.TemporaryDirectory(dir=None if check else workspace) as temporary:
        staged = Path(temporary) / "lab_summaries" / directory.name
        staged.mkdir(parents=True)
        if example:
            for filename, module in EXAMPLES.items():
                base, _, ext = filename.rpartition(".")
                source = ROOT / "modules" / module / "examples" / f"{base}.sample.{ext}"
                shutil.copyfile(source, staged / filename)
            context = check_inputs(staged, set(EXAMPLES))
        else:
            for filename in before:
                shutil.copyfile(directory / filename, staged / filename)
            if before != snapshot(staged):
                raise ValueError("Inputs changed during staging. Retry with a consistent snapshot.")
        if check or prepare:
            generate(staged, False, context, checking=True)
            next_step(staged)
            if prepare:
                prepare_dossier(directory, staged, before)
                return None
            print("READY to build. This checks the files only. Review investigation status before delivery.")
            return None

        # Reserve existing package names so fast consecutive builds get distinct IDs.
        for existing in reports.iterdir() if reports.is_dir() else ():
            (Path(temporary) / "reports/lab-summaries" / existing.name).mkdir(parents=True)

        package = generate(staged, finalize_only, context)
        target = reports / package.name
        after = snapshot(staged)
        if target.exists() or snapshot(directory) != before:
            raise ValueError("The workspace changed during the build. Retry using the updated files.")
        changed = [name for name in after if after[name] != before.get(name)]
        if (directory / "review-backups").is_symlink() or reports.is_symlink() or reports.parent.is_symlink():
            raise ValueError("Linked report or backup directory. Restore local directories.")
        replaced = [name for name in changed if name in before and name != "lab_summary_manifest.json"]
        if replaced:
            # Includes any reviewed fields the deterministic workers could not carry forward.
            archive = directory / "review-backups" / package.name
            archive.mkdir(parents=True)
            for name in replaced:
                shutil.copy2(directory / name, archive / name)
            print(f"Previous versions saved in {archive}")

        directory.mkdir(parents=True, exist_ok=True)
        reports.mkdir(parents=True, exist_ok=True)
        rollback = staged.parent / "rollback"
        rollback.mkdir()
        applied = []
        published = False
        try:
            for name in changed:
                if name in before:
                    shutil.copy2(directory / name, rollback / name)
                (staged / name).replace(directory / name)
                applied.append(name)
            package.rename(target)
            published = True
            call("", "build_report_index", workspace)
        except BaseException:
            if published:
                target.rename(package)
            for name in reversed(applied):
                if name in before:
                    (rollback / name).replace(directory / name)
                else:
                    (directory / name).unlink()
            if replaced:
                shutil.rmtree(archive)
            raise
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path, help="<workspace>/lab_summaries/<lab_id>")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Dry run in disposable storage and show the next step")
    mode.add_argument("--example", action="store_true", help="Run the synthetic demo in a new example-lab-001 folder")
    mode.add_argument("--prepare-review", action="store_true", help="Create an editable theme_review.json once")
    mode.add_argument("--finalize-only", action="store_true", help="Check and package an already reviewed report")
    mode.add_argument("--prepare-dossier-review", action="store_true", help="Prepare durable evidence bindings")
    mode.add_argument("--export-reader", action="store_true", help="Export the selected group's checked reading copy")
    parser.add_argument("--history", action="store_true", help="Include prior snapshots of this group in reader export")
    args = parser.parse_args()
    if args.history and not args.export_reader:
        parser.error("--history requires --export-reader")
    try:
        if args.artifact_dir.is_symlink() or args.artifact_dir.parent.is_symlink():
            raise ValueError("Select a private local dossier directory.")
        if args.export_reader:
            from reader import export_reader
            print("Reader:", export_reader(args.artifact_dir.resolve(), history=args.history))
            return
        if args.prepare_review:
            directory = args.artifact_dir.resolve()
            if directory.parent.name != "lab_summaries":
                raise ValueError("Expected <workspace>/lab_summaries/<lab_id>")
            check_workspace(directory)
            print("Edit", prepare_review(directory), "then rerun without --prepare-review.")
            return
        report = build(args.artifact_dir, example=args.example, finalize_only=args.finalize_only, check=args.check, prepare=args.prepare_dossier_review)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        diagnostic = str(exc)
        try:
            check_text(diagnostic, "diagnostic")
            if isinstance(exc, OSError):
                diagnostic = "Local file operation failed. Check private paths and permissions."
        except ValueError:
            diagnostic = "Privacy check: diagnostic suppressed. Inspect the indicated stage locally."
        parser.exit(2, f"STOP. {diagnostic}\nFix the indicated input and rerun --check. Keep existing evidence.\n")
    if report:
        print(f"Report: {report / 'report.html'}")
        print(f"Markdown: {report / 'report.md'}")
        print(f"Index: {report.parents[1] / 'index.html'}")


if __name__ == "__main__":
    main()
