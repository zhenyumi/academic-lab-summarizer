"""Exercise the installed-style CLI with an isolated fictional workspace."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "academic-lab-summarizer/scripts/build_dossier.py"


class BuildDossier(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="example workspace ")
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        self.folder = self.workspace / "lab_summaries/example-lab-001"
        self.reports = self.workspace / "reports/lab-summaries"

    def invoke(self, *flags, fail=False):
        run = subprocess.run([sys.executable, CLI, self.folder, *flags], cwd=self.workspace,
                             capture_output=True, text=True)
        self.assertEqual(bool(run.returncode), fail, run.stdout + run.stderr)
        return run.stderr if fail else run.stdout

    def read(self, name):
        return json.loads((self.folder / name).read_text(encoding="utf-8-sig"))

    def write(self, name, data):
        (self.folder / name).write_text(json.dumps(data) + "\n", encoding="utf-8")

    def test_example_and_rerun_preserve_observations_and_review(self):
        self.invoke("--example")
        self.assertTrue(self.read("discipline_context.json")["guides"])
        self.assertTrue(all(step["validation_status"] == "pass"
                            for step in self.read("lab_summary_manifest.json")["steps"]))
        self.write("publication_search_log.jsonl", {"source": "arxiv", "outcome": "timeout"})
        self.write("funding_records.jsonl", {
            "source_db": "other", "title": "Example support", "funder": "Example Funder",
            "source_url": "https://example.org/support", "funding_type": "other", "status": "unknown",
        })
        raw = {name: (self.folder / name).read_bytes() for name in (
            "lab_summary_input.json", "lab_pages.jsonl", "lab_site_evidence.jsonl",
            "publication_candidates.jsonl", "publication_search_log.jsonl", "funding_records.jsonl",
        )}
        curated = self.read("publications.curated.json")
        curated["publications"][0].update(match_tier="rejected", reviewed=True,
                                          match_rationale="Manually excluded synthetic item.")
        self.write("publications.curated.json", curated)
        (self.folder / "private-notes.md").write_text("Exclude this file from the synthetic package.")
        report = self.folder / "report.md"
        report.write_text(report.read_text() + "\nA personal review note.\n")
        self.invoke()
        self.assertEqual("rejected", self.read("publications.curated.json")["publications"][0]["match_tier"])
        for name, content in raw.items():
            self.assertEqual(content, (self.folder / name).read_bytes(), name)
        archived = next((self.folder / "review-backups").glob("*/report.md"))
        self.assertIn("A personal review note.", archived.read_text())
        self.assertEqual(2, len(list(self.reports.iterdir())))
        index = (self.workspace / "reports/index.html").read_text()
        for package in self.reports.iterdir():
            self.assertTrue((package / "report.html").is_file())
            self.assertIn(package.name, index)
            self.assertFalse((package / "artifacts/private-notes.md").exists())

    def test_finalize_only_preserves_review_and_rejects_broken_artifacts(self):
        self.invoke("--example")
        report = self.folder / "report.md"
        original = report.read_text()
        report.write_text(original + "\nReviewed synthetic report.\n")
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()
                  if p.is_file() and p.name != "lab_summary_manifest.json"}
        self.invoke("--finalize-only")
        for filename, content in before.items():
            self.assertEqual(content, (self.folder / filename).read_bytes(), filename)
        self.assertTrue(any("Reviewed synthetic report." in (p / "report.md").read_text()
                            for p in self.reports.iterdir()))

        manifest = (self.folder / "lab_summary_manifest.json").read_bytes()
        self.write("lab_profile.json", {"lab_id": self.folder.name})
        self.invoke("--finalize-only", fail=True)
        self.assertEqual(manifest, (self.folder / "lab_summary_manifest.json").read_bytes())
        self.assertEqual(2, len(list(self.reports.iterdir())))

    def test_finalization_requires_fresh_observations(self):
        self.invoke("--example")
        data = self.read("lab_summary_input.json")
        self.write("lab_summary_input.json", dict(data, current_lab_start="2030"))
        self.assertIn("full build", self.invoke("--finalize-only", fail=True))
        self.assertEqual(1, len(list(self.reports.iterdir())))

    def test_missing_foreign_or_invalid_inputs_cannot_overwrite_a_run(self):
        self.folder.mkdir(parents=True)
        self.assertIn("Missing required input", self.invoke(fail=True))
        self.assertFalse(self.reports.exists())
        self.invoke("--example")
        self.assertIn("empty", self.invoke("--example", fail=True))
        original = (self.folder / "lab_profile.json").read_bytes()
        self.write("funding_records.jsonl", {"lab_id": "different-lab"})
        self.assertIn("lab_id", self.invoke(fail=True))
        (self.folder / "funding_records.jsonl").unlink()
        self.write("publication_candidates.jsonl", {"candidate_id": 1})
        self.invoke(fail=True)
        self.assertEqual(original, (self.folder / "lab_profile.json").read_bytes())
        self.assertEqual(1, len(list(self.reports.iterdir())))

    def test_new_group_with_no_current_papers_produces_partial_report(self):
        self.folder = self.workspace / "lab_summaries/synthetic-new-group"
        self.folder.mkdir(parents=True)
        url = "https://example.org/new-group"
        self.write("lab_summary_input.json", {
            "lab_id": self.folder.name, "pi_name": "A. Example", "institution": "Example University",
            "lab_name": "Example Group", "lab_url": url, "disciplines": ["mathematics"],
            "as_of": "2030-05-01", "current_lab_start": "2030",
        })
        self.write("lab_pages.jsonl", {"page_id": 1, "url": url, "depth": 0})
        self.write("lab_site_evidence.jsonl", {
            "evidence_id": 1, "lab_id": self.folder.name, "source_url": url,
            "claim_type": "research_direction", "evidence_quality": "research_description",
            "snippet": "The group studies synthetic patterns.", "extraction_status": "extracted",
        })
        candidates = self.folder / "publication_candidates.jsonl"
        candidates.write_bytes(b"")
        (self.folder / "publication_search_log.jsonl").write_text("".join(
            json.dumps({"source": source, "outcome": "no_results"}) + "\n"
            for source in ("openalex", "semantic_scholar")))
        observed = (self.folder / "lab_site_evidence.jsonl").read_bytes()
        self.invoke()
        self.assertEqual(candidates.read_bytes(), b"")
        self.assertEqual((self.folder / "lab_site_evidence.jsonl").read_bytes(), observed)
        self.assertEqual(self.read("lab_summary_manifest.json")["overall_status"], "partial")
        profile = self.read("lab_profile.json")
        self.assertEqual(profile["confirmed_publication_count"], 0)
        self.assertEqual(profile["publication_coverage"], "complete")
        self.assertEqual(len(list(self.reports.glob("*/report.html"))), 1)

    def test_examples_are_scoped_to_the_synthetic_directory(self):
        self.folder = self.workspace / "lab_summaries/not-the-example"
        self.invoke("--example", fail=True)
        self.assertFalse(self.folder.exists())
        self.folder.mkdir(parents=True)
        for name in ("lab_summary_input.json", "lab_pages.jsonl", "lab_site_evidence.jsonl",
                     "publication_candidates.jsonl"):
            self.write(name, {"lab_id": "foreign"})
        self.assertIn("lab_id", self.invoke(fail=True))
        self.assertFalse(self.reports.exists())
