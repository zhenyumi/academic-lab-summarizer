"""Exercise the shipped commands with fresh outputs. No network or credentials."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SITE = "lab-site-evidence-extraction"
PUB = "lab-publication-profile"
SYN = "lab-profile-synthesis"
MAIN = "academic-lab-summarizer"


class DossierPipeline(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = Path(td.name)
        self.directory = self.home / "lab_summaries" / "example-lab-001"
        self.directory.mkdir(parents=True)
        self.inp = self.directory / "lab_summary_input.json"
        shutil.copy(ROOT / PUB / "examples/lab_summary_input.sample.json", self.inp)
        self.args = ("--input", self.inp, "--out", self.directory)

    def call(self, skill, name, *args, fail=False):
        folder = "scripts" if name.startswith("validate_") else "templates/scripts"
        cmd = [sys.executable, ROOT / skill / folder / (name + ".py"), *args]
        result = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(fail, result.returncode != 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def read(self, name):
        return json.loads((self.directory / name).read_text(encoding="utf-8-sig"))

    def write(self, name, value):
        (self.directory / name).write_text(json.dumps(value), encoding="utf-8")

    def prepare(self):
        self.call(SITE, "run_lab_site_extraction", *self.args, "--fixtures", ROOT / SITE / "examples")
        self.call(SITE, "audit_lab_site_evidence", self.directory)
        self.call(PUB, "run_publication_profile", *self.args, "--fixtures", ROOT / PUB / "examples")
        self.call(PUB, "audit_publication_profile", self.directory)

    def synthesize(self):
        self.call(SYN, "run_lab_profile_synthesis", *self.args)
        self.call(SYN, "audit_lab_summary", self.directory)

    def test_canonical_inputs_to_report_and_index(self):
        self.prepare()
        self.synthesize()
        profile = self.read("lab_profile.json")
        self.assertTrue(profile["research_themes"])
        self.assertTrue(self.read("position_signals.json")["signals"])
        self.assertTrue(any(p.get("evidence_gaps") for p in profile["important_publications"]))
        self.call(MAIN, "run_academic_lab_summarizer", *self.args)
        self.call(MAIN, "validate_lab_summary_manifest", self.directory)
        self.assertEqual("partial", self.read("lab_summary_manifest.json")["overall_status"])
        self.call(SYN, "build_lab_summary_html", self.directory)
        report = next((self.home / "reports/lab-summaries").iterdir())
        self.call(SYN, "validate_lab_summary_artifacts", "--report-package", report)
        self.call(MAIN, "build_report_index", self.home)
        self.assertIn(report.name, (self.home / "reports/index.html").read_text())
        snapshot = report / "artifacts/lab_profile.json"
        snapshot.write_text("{}")
        self.assertIn("Packaged evidence differs", self.call(
            SYN, "validate_lab_summary_artifacts", "--report-package", report, fail=True))
        # Altering data requires fresh validation, even with unchanged audit files.
        profile["important_publications"][0]["candidate_id"] = 999999
        self.write("lab_profile.json", profile)
        self.call(SYN, "build_lab_summary_html", self.directory, fail=True)
        self.call(MAIN, "run_academic_lab_summarizer", *self.args, fail=True)
        self.assertEqual("failed", self.read("lab_summary_manifest.json")["overall_status"])
        self.call(SYN, "build_lab_summary_html", self.directory, fail=True)

    def test_incomplete_or_foreign_upstream_preserves_previous_outputs(self):
        self.write("lab_profile.json", {"previous": True})
        self.call(SYN, "run_lab_profile_synthesis", *self.args, fail=True)
        self.prepare()
        self.write("research_theme_profile.json", {"lab_id": "different", "themes": []})
        self.assertIn("mismatched lab_id", self.call(SYN, "run_lab_profile_synthesis", *self.args, fail=True))
        self.assertEqual({"previous": True}, self.read("lab_profile.json"))

    def test_rejects_a_positive_that_disagrees_with_source(self):
        self.prepare()
        record = self.directory / "lab_site_evidence.jsonl"
        rows = [json.loads(line) for line in record.read_text().splitlines()]
        for row in rows:
            if row["claim_type"] == "position_signal":
                row["snippet"] = "There are no postdoc openings at this time."
        record.write_text("".join(json.dumps(r) + "\n" for r in rows))
        self.synthesize()
        signals = self.read("position_signals.json")
        self.assertEqual("closed_or_past", signals["postdoc_position_signal"])
        signals["signals"][0]["signal_strength"] = "confirmed_opening"
        self.write("position_signals.json", signals)
        self.assertIn("differs from dated site", self.call(
            SYN, "validate_lab_summary_artifacts", self.directory, fail=True))

    def test_new_group_complete_empty_search_and_sourced_career(self):
        self.prepare()
        source = self.directory / "lab_site_evidence.jsonl"
        row = json.loads(source.read_text(encoding="utf-8-sig").splitlines()[1])
        row.update(evidence_id=88, claim_type="pi_info", snippet="Postdoctoral training at Example Institute.",
                   career_event={"stage": "postdoc", "institution": "Example Institute", "end": "2023"})
        with source.open("a") as stream:
            stream.write("\n" + json.dumps(row) + "\n")
        self.call(SITE, "audit_lab_site_evidence", self.directory)
        (self.directory / "publication_candidates.jsonl").write_text("")
        log = self.directory / "publication_search_log.jsonl"
        for coverage in ("unverified", "complete"):
            sources = [] if coverage == "unverified" else ["openalex", "semantic_scholar", "pubmed", "biorxiv"]
            log.write_text("".join(json.dumps({"source": name, "outcome": "no_results"}) + "\n"
                                   for name in sources))
            self.call(PUB, "run_publication_profile", *self.args)
            self.call(PUB, "audit_publication_profile", self.directory)
            self.synthesize()
            profile = self.read("lab_profile.json")
            self.assertEqual(coverage, profile["publication_coverage"])
            self.assertEqual([], profile["important_publications"])
            self.assertEqual("postdoc", profile["pi_career"][0]["stage"])
            self.assertIsNone(profile["funding_summary"]["active_count"])
            self.assertIsNone(profile["publication_trajectory"]["senior_author_ratio"])
            self.call(MAIN, "run_academic_lab_summarizer", *self.args)
            self.assertEqual("partial", self.read("lab_summary_manifest.json")["overall_status"])
            self.call(SYN, "build_lab_summary_html", self.directory)
        profile["pi_career"][0]["mentor"] = "Unsupported Example"
        self.write("lab_profile.json", profile)
        self.assertIn("pi_career differs", self.call(SYN, "validate_lab_summary_artifacts", self.directory, fail=True))

    def test_discipline_selection_is_bound_to_the_report(self):
        self.prepare()
        data = self.read(self.inp.name)
        data.update(disciplines=["engineering", "computer-science"], discipline_reason="Shared software.")
        self.write(self.inp.name, data)
        subprocess.run([sys.executable, ROOT / MAIN / "scripts/select_disciplines.py", self.directory],
                       capture_output=True, check=True)
        self.synthesize()
        self.call(MAIN, "run_academic_lab_summarizer", *self.args)
        manifest = self.read("lab_summary_manifest.json")
        self.assertEqual([g["id"] for g in manifest["disciplines"]], ["general", *data["disciplines"]])
        self.assertEqual("not_searched", manifest["funding_coverage"])
        data.update(disciplines=["mathematics"])
        self.write(self.inp.name, data)
        self.assertIn("Stale discipline", self.call(MAIN, "run_academic_lab_summarizer", *self.args, fail=True))
