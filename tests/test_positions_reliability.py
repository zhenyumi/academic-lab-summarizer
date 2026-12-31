"""Regression checks for site imports and dated, role-specific recruitment signals."""
from __future__ import annotations

import json
from pathlib import Path
import runpy
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "academic-lab-summarizer/modules/site"
IMPORT = runpy.run_path(str(SITE / "scripts/run_lab_site_extraction.py"))["run"]
AUDIT = runpy.run_path(str(SITE / "scripts/audit_lab_site_evidence.py"))["audit"]
CHECK = runpy.run_path(str(SITE / "scripts/validate_lab_site_artifacts.py"))["validate_dir"]
POSITIONS = runpy.run_path(str(
    ROOT / "academic-lab-summarizer/modules/synthesis/scripts/run_lab_profile_synthesis.py"
))["build_position_signals"]
TODAY = "2027-01-01"


def row(snippet, eid=1, **fields):
    return {
        "evidence_id": eid, "lab_id": "alpha", "source_url": "https://example.org/join",
        "snippet": snippet, "claim_type": "position_signal",
        "evidence_quality": "profile_snippet", "extraction_status": "extracted", **fields,
    }


def classify(*items):
    return POSITIONS(list(items), "alpha", TODAY)


class PositionSignals(unittest.TestCase):
    def test_no_openings_and_old_deadlines(self):
        for text in ("We have no postdoc openings at this time.",
                     "We are not accepting applications for postdocs.",
                     "Postdoc opening. Please apply by January 1, 2022.",
                     "Postdoc opening. Deadline: 2 Jul 2026.",
                     "Postdoc opening. Closing date 2026-12-31."):
            with self.subTest(text=text):
                self.assertEqual(classify(row(text))["postdoc_position_signal"], "closed_or_past")

    def test_multiple_roles_and_degree_requirement(self):
        result = classify(row("PhD applications welcome, no openings for postdocs."))
        self.assertEqual(result["postdoc_position_signal"], "closed_or_past")
        self.assertEqual(result["overall_position_signal"], "likely_opening")
        multi = classify(row("Postdoc and PhD positions open until filled."))
        self.assertEqual([s["signal_strength"] for s in multi["signals"]], ["likely_opening"] * 2)
        result = classify(row("Postdoctoral opening. Applicants must hold a Ph.D."))
        self.assertEqual(len(result["signals"]), 1)

    def test_rolling_funding_and_application_conditions(self):
        rolling = "Postdoc position open until filled. Please send your CV."
        self.assertEqual(classify(row(rolling))["postdoc_position_signal"], "likely_opening")
        self.assertEqual(classify(row(rolling, last_verified_date=TODAY))["postdoc_position_signal"],
                         "confirmed_opening")
        conditional = classify(row("Postdocs with their own funding may apply by June 2, 2027."))
        self.assertEqual(conditional["postdoc_position_signal"], "likely_opening")
        self.assertTrue(conditional["signals"][0]["funding_requirement"])
        self.assertEqual(classify(row("Join our team!"))["overall_position_signal"], "generic_recruitment")

    def test_insufficient_or_conflicting_evidence(self):
        text = "Postdoc opening. Apply by 2027-01-01."
        self.assertEqual(classify(row(text))["postdoc_position_signal"], "confirmed_opening")
        for fields in ({"extraction_status": "unavailable"}, {"application_deadline": "2027-01-02"},
                       {"posted_date": "2028-11-01"}, {"evidence_quality": "link_text_only"}):
            self.assertEqual(classify(row(text, **fields))["postdoc_position_signal"], "unknown")
        self.assertEqual(classify(row(text), row("Postdoc position closed.", 2))["postdoc_position_signal"],
                         "unknown")

    def test_same_posting_superseded_across_sources(self):
        advertisement = row("Postdoc opening. Apply by 2027-02-01.",
                            posted_date="2026-11-07", position_id="123")
        closure = row("Position filled.", 2, posted_date="2026-12-31", position_id="123",
                      source_url="https://example.org/hr")
        for items in ((advertisement, closure), (closure, advertisement)):
            result = classify(*items)
            self.assertEqual(result["postdoc_position_signal"], "closed_or_past")
            self.assertEqual(result["signals"][0]["prior_observations"][0]["evidence_refs"], ["site:1"])
        active = row("Postdoc opening. Apply by 2027-03-01.", 3, position_id="124")
        self.assertEqual(classify(advertisement, closure, active)["postdoc_position_signal"],
                         "confirmed_opening")


class SiteImport(unittest.TestCase):
    def test_real_input_and_rerun_preserve_fields_and_stable_ids(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            inp = SITE / "examples/lab_summary_input.sample.json"
            IMPORT(inp, out, SITE / "examples")
            evidence = out / "lab_site_evidence.jsonl"
            rows = [json.loads(line) for line in evidence.read_text().splitlines()]
            rows[1].update(evidence_id=102, career_event={"stage": "phd", "end": "2023"},
                           section_path=["People", "Training"])
            rows[3].update(application_deadline="2026-05-15", position_id="RA123")
            evidence.write_text("".join(json.dumps(r) + "\n" for r in reversed(rows)))
            raw = evidence.read_bytes()
            IMPORT(inp, out)
            self.assertEqual(evidence.read_bytes(), raw)
            audit = out / "lab_site_audit.json"
            audit.write_bytes((SITE / "examples/lab_site_audit.sample.json").read_bytes())
            self.assertIn("observations_sha256", " ".join(CHECK(out)))
            audit.write_text(json.dumps(AUDIT(out)))
            self.assertEqual(CHECK(out), [])
            rows[0]["evidence_id"] = 102
            rows[3]["application_deadline"] = "2027-02-30"
            evidence.write_text("".join(json.dumps(r) + "\n" for r in rows))
            errors = " ".join(CHECK(out))
            self.assertIn("duplicate evidence_id", errors)
            self.assertIn("application_deadline", errors)

    def test_missing_input_and_mismatched_labs_do_not_erase_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            inp = SITE / "examples/lab_summary_input.sample.json"
            IMPORT(inp, out, plan_only=True)
            evidence = out / "lab_site_evidence.jsonl"
            self.assertFalse(evidence.exists())
            raw = json.dumps(row("Postdoc opening."))
            evidence.write_text(raw)
            with self.assertRaises(ValueError):
                IMPORT(inp, out)
            (out / "lab_pages.jsonl").write_text('{"page_id": 1, "url": "https://example.org"}')
            with self.assertRaisesRegex(ValueError, "foreign lab_id"):
                IMPORT(inp, out)
            self.assertEqual(evidence.read_text(), raw)
