"""The actual offline CLI and the evidence contract, with the bundled fictional lab."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "academic-lab-summarizer"
sys.path.insert(0, str(SKILL / "scripts"))
from build_dossier import compile_report, example, save
from inputs import header, snapshot


class DossierCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="example workspace ")
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        self.folder = self.workspace / "lab_summaries/example-lab-001"
        self.reader = self.workspace / "reader" / self.folder.name
        self.cli = SKILL / "scripts/build_dossier.py"
        example(self.folder)
        self.files = snapshot(self.folder)

    def invoke(self, *flags, fail=False):
        run = subprocess.run([sys.executable, self.cli, self.folder, *flags], cwd=self.workspace,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 2 if fail else 0, run.stdout + run.stderr)
        return run.stdout + run.stderr

    def compose(self, files, body):
        return dict(files, **{"draft.md": (header(files) + "\n" + body).encode()})

    def compile(self, files):
        return compile_report(files, self.folder.name)

    def alter(self, name, index=0, **fields):
        lines = self.files[name].splitlines()
        lines[index] = json.dumps(dict(json.loads(lines[index]), **fields)).encode()
        return dict(self.files, **{name: b"\n".join(lines) + b"\n"})


class BuildDossier(DossierCase):
    def review(self, *flags):
        return next(json.loads(line) for line in self.invoke(*flags).splitlines() if '"uncited"' in line)

    def test_portable_cli_and_read_only_check(self):
        self.cli = shutil.copytree(SKILL, self.workspace / "skill") / "scripts/build_dossier.py"
        shutil.rmtree(self.folder)
        self.invoke("--example")
        self.invoke("--example", fail=True)
        before = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        review = self.review("--check")
        self.assertFalse(review["uncited"])
        self.assertTrue(review["papers"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()})
        receipt = self.invoke("--export-reader")
        self.assertEqual(snapshot(self.folder), self.files)
        for name in ("report.md", "report.html", "reader.zip"):
            self.assertIn(sha256((self.reader / name).read_bytes()).hexdigest(), receipt)

    def test_private_review_distinguishes_papers_and_individual_passages(self):
        body = "Origins. {{paper:1 paper:1}}\nRoles. {{paper:1}}\nOpenings. {{site:4}}"
        (self.folder / "draft.md").write_bytes(self.compose(self.files, body)["draft.md"])
        review = self.review("--check")
        self.assertCountEqual(review["uncited"], ["site:1", "site:2", "site:3", "site:5",
                                                  "paper:2", "paper:3", "grant:1"])
        lines = {tuple(w["candidates"]): w["draft_lines"] for w in review["papers"]}
        self.assertEqual(lines, {(1,): {"paper:1": [2, 3], "paper:2": []}, (2,): {"paper:3": []}})
        self.assertEqual(review, self.review())
        self.invoke("--export-reader")

    def test_rewrite_reorder_and_focus_without_model_fields(self):
        first = "Rolling review. {{site:4 site:5}}"
        second = "This work describes a change in direction. {{paper:3}}"
        for body in (first, f"## Research\n{second}\n\n{first}", f"{first}\n### Results\n- {second}"):
            _, docs, _ = self.compile(self.compose(self.files, body))
            for data in docs.values():
                self.assertIn(b"Rolling review.", data)
                self.assertEqual(b"example.org/papers/2" in data, second in body)
        site_only = {k: v for k, v in self.files.items() if k.startswith("lab_")}
        self.compile(self.compose(site_only, "An imaging and tracking role. {{site:4}}"))
        for bad in ("", "## Heading", "Unsupported claim.", "X {{site:6}}", "X {{paper:999}}",
                    "X {{site:4}}\nUncited.", "X {{site:4}} {{missing}}", "Question?{{note}}",
                    "X {{site:4}}\nNo.{{note site:4}}", "X {{site:4}}\nName@{{note}}example.org"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.compile(self.compose(self.files, bad))

    def test_missing_foreign_invalid_or_unvisited_records_do_not_overwrite(self):
        target = save(self.folder, self.files)
        for change in ({"lab_id": "another"}, {"evidence_id": 2}, {"evidence_id": True},
                       {"source_url": "https://example.org/other"},
                       {"methods": [{"verified": True, "quote": "unsupported"}]},
                       {"career_event": {"start": "2025", "end": "2024"}}):
            files = self.alter("lab_site_evidence.jsonl", **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                save(self.folder, self.compose(files, "Observation. {{site:1}}"))
        for change in ({"identity_status": "unresolved"}, {"as_of": "2025-02-29"}, {"as_of": "2024-01-01"}):
            name = "lab_summary_input.json"
            files = self.files | {name: json.dumps(dict(json.loads(self.files[name]), **change)).encode()}
            with self.assertRaises(ValueError):
                self.compile(self.compose(files, "Observation. {{site:1}}"))
        self.assertEqual([target], list(target.parent.iterdir()))

    def test_passage_requires_its_own_version_and_reading(self):
        for change in ({"candidate_id": 2}, {"source_version": "doi:10.0000/example.2"},
                       {"source_url": "https://example.org/papers/2"}, {"reading_level": "metadata_only"},
                       {"access_level": "abstract"}, {"locator": ""}, {"snippet": ""}):
            files = self.alter("publication_evidence.jsonl", **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.compile(self.compose(files, "Result. {{paper:1}}"))
        files = {k: raw.replace(b"example.org/papers/2", b"example.org/papers/1")
                 for k, raw in self.files.items()}
        with self.assertRaises(ValueError):
            self.compile(self.compose(files, "Different works. {{paper:1 paper:3}}"))
        for change in ({"source_validation_status": "unverified"}, {"match_evidence": {}},
                       {"publication_notice": {"kind": "withdrawn", "date": "2025-01-01",
                                               "source_url": "https://example.org/notice"}}):
            files = self.alter("publication_candidates.jsonl", **change)
            with self.assertRaises(ValueError):
                self.compile(self.compose(files, "Result. {{paper:1}}"))

    def test_new_counterevidence_and_changed_dates_invalidate_a_draft(self):
        site = "lab_site_evidence.jsonl"
        closing = self.alter(site, 3, evidence_id=7, posted_date="2026-05-15", snippet="Filled.",
                             notice_review=dict(scope="full_notice", status="filled", basis="Filled."))
        new = self.files[site] + closing[site].splitlines()[3] + b"\n"
        for files in (self.files | {site: new}, self.alter("publication_evidence.jsonl", snippet="Revised."),
                      self.files | {"lab_summary_input.json": self.files["lab_summary_input.json"].replace(
                          b"2026-05-15", b"2026-05-16")}):
            with self.assertRaises(ValueError):
                self.compile(files)
