"""Offline fidelity checks with synthetic records and reserved domains."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / "academic-lab-summarizer"
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import build_dossier
    import reader
    import review
    import investigation
finally:
    sys.path.pop(0)

PUB = runpy.run_path(str(ROOT / "modules/publications/scripts/run_publication_profile.py"))
SYN = runpy.run_path(str(ROOT / "modules/synthesis/scripts/run_lab_profile_synthesis.py"))
LAB = dict(lab_id="example", pi_name="Example Author", institution="Fictional Institute",
           lab_name="Example Group", lab_url="https://example.org", as_of="2030-01-01")
WORK = dict(candidate_id=1, work_id="test", match_tier="confirmed", title="Fictional simulation",
            year=2029, authors=["Example Author"], source_url="https://example.org/list")
EXTRACT = dict(candidate_id=1, source_url="https://example.org/article", description="Model A only.")


class Evidence(unittest.TestCase):
    def test_observations_change_stamps_independently_of_row_numbers(self):
        def stamp(number=1, rows=(EXTRACT,)):
            return review.catalog([], {"publications": [dict(WORK, candidate_id=number)]}, [],
                                  evidence=[dict(r, candidate_id=number) for r in rows])["work:test"][0]
        self.assertEqual(stamp(), stamp(4, [dict(EXTRACT, evidence_id=2), dict(EXTRACT, generated=True)]))
        self.assertNotEqual(stamp(), stamp(rows=[dict(EXTRACT, description="Model B only.")]))
        self.assertNotEqual(stamp(), stamp(rows=[]))
        hint = investigation.recommend(dict(as_of=LAB["as_of"], pending_review=["papers item 1"]), [], [],
                                        {"leads": [{"branch": "review", "status": "blocked"}]})
        self.assertEqual(hint[0], "review")

    def test_passage_keeps_its_source_version_across_renumbering(self):
        pre = dict(WORK, source_db="openalex", source_id="test", publication_type="preprint",
                   doi="10.0000/sample.early", match_evidence={"pi_name_match": True})
        final = dict(pre, candidate_id=2, source_id="later", publication_type="peer_reviewed",
                     doi="10.0000/sample.final", preprint_doi=pre["doi"])
        def derive(raw, passage):
            merged, _ = PUB["deduplicate_candidates"](raw)
            return PUB["build_curated_and_themes"](merged, [passage], LAB, source_rows=raw)[2][0]
        row = derive([pre, final], EXTRACT)
        self.assertEqual(2, row["candidate_id"])
        self.assertEqual("preprint", row["source_kind"])
        updated = derive([dict(final, candidate_id=7), dict(pre, candidate_id=2)], row)
        self.assertEqual(7, updated["candidate_id"])
        self.assertEqual(row["source_version"], updated["source_version"])
        with self.assertRaisesRegex(ValueError, "source version"):
            derive([final], row)

    def test_shared_page_retains_separate_markers_and_inference_limit(self):
        sites = [dict(evidence_id=i, claim_type="research_direction", extraction_status="extracted",
                      snippet=f"Passage {i}", source_url=LAB["lab_url"]) for i in (1, 2)]
        notes = review.template(LAB, review.catalog(sites, {}, []))
        notes["findings"] = [dict(title="Attribution", finding="Two passages.", refs=["site:1", "site:2"],
                                  kind="inference", interpretation="Possible use.", limitations="No ownership data.")]
        signals, assessment, profile = SYN["derive_profile"](LAB, sites, {}, [], {}, as_of=LAB["as_of"],
            discipline=None, funding_records=None, publication_audit={}, plan={}, review=notes)
        text = SYN["build_report"](LAB["lab_name"], LAB["pi_name"], LAB["institution"], {}, {},
                                   signals, assessment, profile, sites)
        self.assertRegex(text, r"Inference · Two passages.*No ownership data.*〔1〕 〔2〕")
        for i in (1, 2):
            self.assertIn(f"〔{i}〕 Passage {i}", text)

    def test_per_cell_citations_cannot_move_to_an_adjacent_claim(self):
        page = reader._Page()
        page.feed('<section id="brief"><dl><dt>A</dt><dd>X</dd><dt>B</dt><dd>Y'
                  '<a class="ref" href="#evidence-site-1">[1]</a></dd></dl></section>')
        with self.assertRaisesRegex(ValueError, "citations"):
            page.check_summary(dict(reading_layout=3, brief=[
                dict(label="A", text="X", evidence_refs=["site:1"]), dict(label="B", text="Y")], work_links={}))

    def test_grant_and_reading_links_survive_export_and_swaps_fail_safely(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            out = Path(tmp) / "lab_summaries/example-lab-001"
            build_dossier.build(out, example=True)
            raw = out / "publication_candidates.jsonl"
            works = [json.loads(line) for line in raw.read_text().splitlines()]
            works[0]["match_evidence"]["co_corresponding_author"] = True
            raw.write_text("".join(json.dumps(work) + "\n" for work in works))
            grant = dict(record_id="EX-private-key", source_db="example", funder="Example fund",
                         award_id="A", title="Synthetic mapping", status="unknown", pi_role="PI",
                         funding_type="government_grant", source_url="https://example.org/award")
            (out / "funding_records.jsonl").write_text(json.dumps(grant) + "\n")
            observations = out / "publication_evidence.jsonl"
            rows = [dict(EXTRACT, evidence_type="other", source_url=f"https://example.org/source/{i}",
                         description=f"Evidence passage {i}") for i in (1, 2)]
            observations.write_text("".join(json.dumps(row) + "\n" for row in rows))
            build_dossier.build(out, prepare=True)
            path = out / review.FILE
            notes = json.loads(path.read_text())
            notes["findings"] = [dict(title="Award notice", finding="Duration unverified.",
                                      refs=["grant:EX-private-key"])]
            notes["papers"] = [dict(work_id="doi:10.0000/example.1", access_level="partial_text",
                                    reading_level="partial_text", locator="Supplement, table B",
                                    source_url="https://doi.org/10.0000/example.1")]
            path.write_text(json.dumps(notes))
            build_dossier.build(out)
            data = json.loads((out / "lab_profile.json").read_text())
            self.assertFalse(data["pending_review"])
            self.assertIn("grant:1", next(b for b in data["brief"] if b["label"] == "Award notice")["evidence_refs"])
            archive = reader.export_reader(out)
            previous = archive.read_bytes()
            with ZipFile(archive) as bundle:
                for name in ("report.html", "report.md"):
                    text = bundle.read(name).decode()
                    self.assertNotIn("EX-private-key", text)
                    self.assertIn(grant["source_url"], text)
                    self.assertIn("Supplement, table B", text)
                    self.assertIn("Co-corresponding author", text)
                    for row in rows:
                        self.assertRegex(text, row["description"] + r".{1,100}" + re.escape(row["source_url"]))
            render = reader.BUILDER["render_snapshot"]
            def swap(*args, **kwargs):
                doc = render(*args, **kwargs)
                a, b = [r["source_url"] for r in rows]
                return doc.replace(a, "TEMP").replace(b, a).replace("TEMP", b)
            with patch.dict(reader.BUILDER, render_snapshot=swap), self.assertRaisesRegex(ValueError, "citation"):
                reader.export_reader(out)
            self.assertEqual(archive.read_bytes(), previous)
            observations.write_text(observations.read_text().replace("Evidence passage 2", "Revised passage"))
            build_dossier.build(out)
            updated = json.loads((out / "lab_profile.json").read_text())
            self.assertEqual(["papers item 1"], updated["pending_review"])
            self.assertNotIn("Supplement, table B", (out / "report.md").read_text())
            self.assertIn("Award notice", (out / "report.md").read_text())
