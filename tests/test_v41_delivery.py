"""Fictional evidence in a disposable workspace. No external requests."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1] / "academic-lab-summarizer"
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import build_dossier
    import investigation
    import reader
    import review
finally:
    sys.path.pop(0)

TODAY = "2030-01-15"
SITE = dict(evidence_id=1, source_url="https://example.org/team", claim_type="research_direction",
            extraction_status="extracted", evidence_quality="research_description", snippet="We study patterns.")
ANSWER = dict(branch="research", status="verified", public_note="The group studies patterns.", refs=["site:1"])


class Scope(unittest.TestCase):
    def setUp(self):
        self.inputs = dict(lab_id="fictional", as_of=TODAY, identity_status="verified")
        self.sources = review.catalog([SITE], {}, [])
        self.notes = review.template(self.inputs, self.sources)
        self.profile = dict(as_of=TODAY, publication_coverage="partial", funding_summary={"search_coverage": "partial"})

    def check(self, *items, scope=("research",), works=(), signals=()):
        self.inputs["investigation_scope"] = list(scope)
        self.notes["leads"] = list(items)
        resolved = review.resolve(self.notes, "fictional", TODAY, self.sources, {})
        result = investigation.assess(self.inputs, self.profile, self.notes, self.sources, resolved, works, signals)
        self.profile["investigation"] = result
        hint = investigation.recommend(self.profile, works, signals, self.notes)
        return result["status"], hint[0]

    def test_review_only_the_requested_scope_and_follow_new_leads(self):
        self.assertEqual(self.check(), ("interim", "research"))
        self.assertEqual(self.check(ANSWER), ("complete", "finish"))
        self.assertEqual(self.check(ANSWER, dict(branch="question", status="open")), ("interim", "question"))
        self.assertEqual(self.check(dict(branch="research", status="verified"))[0], "interim")
        self.assertEqual(self.check(ANSWER, scope=investigation.DEFAULT_SCOPE)[0], "interim")
        self.sources = {}
        self.assertEqual(self.check(ANSWER), ("failed", "review"))

    def test_interruption_and_blocked_access_are_distinct(self):
        stopped = dict(branch="funding", status="blocked", public_note="The public register was inaccessible.")
        more = dict(branch="notice", status="open", next_step="PRIVATE_EXAMPLE")
        self.assertEqual(self.check(stopped, more, scope=["funding", "notice"]), ("interim", "notice"))
        item = self.profile["investigation"]
        self.assertIn("Funding", item["summary"])
        self.assertIn("Openings", item["summary"])
        self.assertNotIn("PRIVATE_EXAMPLE", str(item))
        self.assertEqual(self.check(stopped, scope=["funding"]), ("limited", "finish"))
        self.assertEqual(self.check(dict(stopped, status="exhausted"), scope=["funding"])[0], "interim")
        self.profile["funding_summary"]["search_coverage"] = "complete"
        scoped = dict(branch="funding", status="exhausted", public_note="No awards in the checked registry window.")
        self.assertEqual(self.check(scoped, scope=["funding"]), ("complete", "finish"))

    def test_a_record_alone_cannot_verify_reading_or_group_identity(self):
        reading = dict(ANSWER, branch="reading")
        self.assertEqual(self.check(reading, scope=["reading"])[0], "interim")
        del self.inputs["identity_status"]
        self.assertEqual(self.check(ANSWER), ("interim", "review"))

    def test_disputed_version_reopens_even_after_a_complete_inventory(self):
        inventory = dict(ANSWER, branch="scope", public_note="The declared window was checked.")
        self.assertEqual(self.check(inventory, scope=["scope"])[0], "interim")
        self.profile["publication_coverage"] = "complete"
        self.assertEqual(self.check(inventory, scope=["scope"])[0], "complete")
        works = [dict(candidate_id=4, preprint_date_status="conflict")]
        self.assertEqual(self.check(inventory, scope=["scope"], works=works), ("interim", "version"))

    def test_new_record_reopens_even_an_uncited_negative_on_same_day(self):
        empty = dict(branch="notice", status="exhausted", public_note="No posting in the checked pages.")
        self.assertEqual(self.check(empty, scope=["notice"]), ("complete", "finish"))
        job = dict(SITE, evidence_id=2, claim_type="position_signal", snippet="One post advertised.")
        self.sources = review.catalog([SITE, job], {}, [])
        self.assertEqual(self.check(empty, scope=["notice"]), ("interim", "review"))
        self.assertNotIn(empty["public_note"], str(self.profile["investigation"]))

    def test_changed_passage_or_review_date_withholds_public_answer(self):
        self.assertEqual(self.check(dict(ANSWER, as_of="2029-07-01"))[0], "interim")
        self.sources = review.catalog([dict(SITE, snippet="New research.")], {}, [])
        self.assertEqual(self.check(ANSWER), ("interim", "review"))
        self.assertNotIn(ANSWER["public_note"], str(self.profile["investigation"]))

    def test_reject_invalid_scope_and_unsupported_notes_without_echo(self):
        for change in ({"refs": []}, {"refs": ["site:PRIVATE_EXAMPLE"]},
                       {"public_note": "https://example.org/PRIVATE_EXAMPLE"}):
            with self.assertRaises(ValueError) as error:
                self.check(dict(ANSWER, **change))
            self.assertNotIn("PRIVATE_EXAMPLE", str(error.exception))
        for axes in ([], ["notice", "notice"], ["PRIVATE_EXAMPLE"]):
            with self.assertRaises(ValueError):
                self.check(scope=axes)


class Delivery(unittest.TestCase):
    def test_investigation_status_is_shared_by_all_reader_views_and_replayed(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as capture:
            folder = Path(tmp) / "lab_summaries/example-lab-001"
            build_dossier.build(folder, example=True)
            path = folder / "lab_summary_input.json"
            data = json.loads(path.read_text())
            data.update(investigation_scope=["research"], report_language="zh", identity_status="verified")
            path.write_text(json.dumps(data))
            build_dossier.build(folder, prepare=True)
            notes = json.loads((folder / review.FILE).read_text())
            notes["leads"] = [dict(ANSWER, public_note="官网说明了研究方向。", reason="PRIVATE_EXAMPLE")]
            (folder / review.FILE).write_text(json.dumps(notes))
            build_dossier.build(folder, check=True)
            self.assertIn("Investigation: complete", capture.getvalue())
            build_dossier.build(folder)
            with ZipFile(reader.export_reader(folder, history=True)) as archive:
                for name in ("index.html", "report.md", "report.html"):
                    text = archive.read(name).decode()
                    self.assertIn("已完成指定范围调查", text)
                    self.assertNotIn("PRIVATE_EXAMPLE", text)
                    if name != "index.html":
                        self.assertIn("官网说明了研究方向。", text)
                self.assertIn("Interim", archive.read("history/01/report.html").decode())
            path = folder / "lab_profile.json"
            profile = json.loads(path.read_text())
            profile["investigation"]["status"] = "limited"
            path.write_text(json.dumps(profile))
            validate = runpy.run_path(str(ROOT / "modules/synthesis/scripts/validate_lab_summary_artifacts.py"))
            self.assertTrue(any("investigation" in e for e in validate["validate_artifacts"](folder)))
