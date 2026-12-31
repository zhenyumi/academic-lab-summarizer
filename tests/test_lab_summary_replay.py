"""The synthesis CLI, independent audit and validator must agree on one dossier."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules/synthesis/scripts"
VALIDATE = runpy.run_path(str(SCRIPTS / "validate_lab_summary_artifacts.py"))["validate_artifacts"]


class TestSynthesisReplay(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.write("lab_summary_input.json", {
            "lab_id": "sample-a", "lab_name": "Example Group", "pi_name": "Example Author A",
            "lab_url": "https://example.org/group", "institution": "Example Institute", "as_of": "2030-03-04",
        })
        common = {"lab_id": "sample-a", "source_url": "https://example.org/group",
                  "extraction_status": "extracted", "evidence_quality": "research_description"}
        quote = "The group performs route simulation."
        rows = [
            dict(common, evidence_id=1, claim_type="research_direction", snippet=quote,
                 methods=[dict(name="Route simulation", quote=quote, ownership="in_house", verified=True)]),
            dict(common, evidence_id=2, claim_type="position_signal",
                 snippet="Postdoctoral opening. Apply online by 2030-05-01."),
            dict(common, evidence_id=3, claim_type="funding_signal", snippet="Example agency supported this project."),
        ]
        (self.folder / "lab_site_evidence.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        self.write("publication_evidence.jsonl", {"candidate_id": 1, "source_url": "https://example.org/1"})
        self.write("publications.curated.json", {"lab_id": "sample-a", "publications": [{
            "candidate_id": 1, "title": "A review of synthetic routes", "year": 2029,
            "publication_type": "peer_reviewed", "match_tier": "confirmed", "research_stage": "current_lab",
            "source_url": "https://example.org/1",
            "abstract": ("We investigate the impact of routes on networks. We found agreement with the baseline. "
                         "Our methods include simulation experiments and model validation."),
        }]})
        self.write("research_theme_profile.json", {"lab_id": "sample-a", "research_themes": [{
            "name": "Synthetic routes", "description": "Route simulation on example maps.",
            "confidence": "medium", "supporting_publications": [1], "supporting_site_evidence_ids": [1],
        }]})
        self.run_script("run_lab_profile_synthesis", "--input", self.folder / "lab_summary_input.json",
                        "--out", self.folder)
        self.assertEqual([], VALIDATE(self.folder))

    def run_script(self, name, *args):
        result = subprocess.run([sys.executable, SCRIPTS / (name + ".py"), *args],
                                text=True, capture_output=True)
        self.assertEqual(0, result.returncode, result.stderr)

    def read(self, name):
        return json.loads((self.folder / name).read_text(encoding="utf-8"))

    def write(self, name, value):
        (self.folder / name).write_text(json.dumps(value) + "\n", encoding="utf-8")

    def test_review_only_audit_and_cli_agree(self):
        before = self.read("lab_summary_audit.json")
        self.assertEqual("partial", before["status"])
        self.assertTrue(any("review-heavy" in w for w in before["warnings"]))
        self.run_script("audit_lab_summary", self.folder)
        self.assertEqual(before, self.read("lab_summary_audit.json"))

    def test_rejects_stale_metrics_and_status_even_with_legacy_markers(self):
        audit = self.read("lab_summary_audit.json")
        for altered in (dict(audit, status="pass"), dict(audit, warnings=[]),
                        dict(audit, metrics=dict(audit["metrics"], confirmed_position_signals=999))):
            self.write("lab_summary_audit.json", altered)
            self.assertIn("lab_summary_audit.json: stale", str(VALIDATE(self.folder)))
        profile = self.read("lab_profile.json")
        del profile["schema_version"]
        self.write("lab_profile.json", profile)
        self.assertIn("schema_version", str(VALIDATE(self.folder)))

    def test_rejects_stale_theme_claims_and_references(self):
        for key, value in (("theme", "Wrong topic"), ("description", "Wrong detail"),
                           ("confidence", "high"), ("evidence_refs", ["site:2", "pub:1"])):
            with self.subTest(field=key):
                profile = self.read("lab_profile.json")
                original = profile["research_themes"][0][key]
                profile["research_themes"][0][key] = value
                self.write("lab_profile.json", profile)
                self.assertIn("research_themes differs", str(VALIDATE(self.folder)))
                profile["research_themes"][0][key] = original
                self.write("lab_profile.json", profile)
        upstream = self.read("research_theme_profile.json")
        upstream["research_themes"][0]["description"] = "Revised theme description."
        self.write("research_theme_profile.json", upstream)
        self.assertIn("research_themes differs", str(VALIDATE(self.folder)))

    def test_stale_profile_and_assessment_cannot_be_reaudited_into_validity(self):
        profile = self.read("lab_profile.json")
        profile["important_publications"][0]["theme"] = "Outdated topic"
        profile["evidence_summary"]["site_evidence_count"] = 999
        self.write("lab_profile.json", profile)
        assessment = self.read("lab_summary_assessment.json")
        assessment["dimensions"][0]["confidence"] = "unknown"
        self.write("lab_summary_assessment.json", assessment)
        self.run_script("audit_lab_summary", self.folder)
        errors = str(VALIDATE(self.folder))
        self.assertIn("evidence_summary differs", errors)
        self.assertIn("important publication 1 theme differs", errors)
        self.assertIn("research_focus confidence differs", errors)

    def test_allows_review_notes_but_checks_the_markdown_theme_block(self):
        report = self.folder / "report.md"
        text = report.read_text(encoding="utf-8") + "\n## Review notes\n\nReviewed against sources.\n"
        report.write_text(text, encoding="utf-8")
        self.assertEqual([], VALIDATE(self.folder))
        report.write_text(text.replace("Route simulation on example maps.", "Old claim."), encoding="utf-8")
        self.assertIn("report.md: Research Themes differs", str(VALIDATE(self.folder)))
