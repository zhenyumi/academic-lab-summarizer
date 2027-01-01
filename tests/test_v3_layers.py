"""Fictional regressions for reader layers and decision-specific follow-up."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1] / "academic-lab-summarizer"
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import build_dossier
    import reader
finally:
    sys.path.pop(0)
RUN = runpy.run_path(str(ROOT / "modules/synthesis/scripts/run_lab_profile_synthesis.py"))
REVIEW = RUN["_REVIEW"]
ADVICE = runpy.run_path(str(ROOT / "scripts/investigation.py"))
TODAY = "2030-02-01"
INPUT = dict(lab_id="demo", lab_name="Example team", pi_name="Example PI", as_of=TODAY,
             institution="Fictional institute", lab_url="https://example.org/lab", report_language="zh")
SITE = dict(evidence_id=1, source_url=INPUT["lab_url"], claim_type="research_direction",
            extraction_status="extracted", evidence_quality="profile_snippet", snippet="虚构资料整理。")


def profile(site=None, review=None, logs=None, layout=3):
    return RUN["derive_profile"](INPUT, site or [SITE], {}, [], {}, as_of=TODAY, discipline=None,
                                 funding_records=[], funding_search_log=logs, review=review,
                                 publication_audit={}, plan={}, reading_layout=layout)


class Layers(unittest.TestCase):
    def test_reviewed_questions_and_one_home_per_finding(self):
        review = REVIEW["template"](INPUT, REVIEW["catalog"]([SITE], {}, []))
        review["findings"] = [dict(title="重点", refs=["site:1"], section="methods", finding="专题细节",
                                   takeaway="简短结论", limitations="尚待复核", follow_up="谁负责？", question_key="owner")]
        review["questions"] = [dict(question="由谁维护？", reason="归属影响使用", next_step="查公开说明",
                                    question_key="owner")]
        _, _, data = profile(review=review)
        self.assertEqual(data["follow_up_questions"], ["由谁维护？ — 归属影响使用 — 查公开说明"])
        self.assertNotIn("专题细节", str(data["brief"]))
        self.assertIn("简短结论", str(data["brief"]))
        self.assertIn("尚待复核", str(data["brief"]))
        self.assertNotIn("简短结论", str(data["index_brief"]))
        sections = RUN["_FORMAT"]["sections"](data, [])
        self.assertEqual(sections["findings"][1], [])
        self.assertIn("专题细节", str(sections["methods"]))
        self.assertIn("网站自述", str(data["brief"]))
        self.assertIn("site:1", str(data["index_brief"]))
        self.assertIn("尚未核实", RUN["markdown_themes"]([], {}, zh=True, modern=True))

    def test_conflict_and_stale_source_visible_at_each_level(self):
        site = [SITE, dict(SITE, evidence_id=2, source_url="https://example.org/other", snippet="另一份记录。")]
        review = REVIEW["template"](INPUT, REVIEW["catalog"](site, {}, []))
        review["findings"] = [dict(title="两份记录", finding="不一致", limitations="待核",
                                   kind="conflict", refs=["site:1", "site:2"])]
        data = profile(site, review)[2]
        stale = profile([SITE, dict(site[1], snippet="已修改。")], review)[2]
        for key in ("brief", "index_brief"):
            self.assertIn("来源冲突", str(data[key]))
            self.assertIn("待复核", str(stale[key]))
        self.assertFalse(stale["findings"])

    def test_date_and_resource_updates_invalidate_old_reading(self):
        work = dict(work_id="example", source_url="https://example.org/work", candidate_id=7, match_tier="confirmed")
        def stamp(layout=3, **changes):
            return REVIEW["catalog"]([], {"publications": [dict(work, **changes)]}, [], layout=layout)["work:example"][0]
        for changes in [dict(preprint_date_source_url="https://example.org/version"),
                        dict(resources=[{"url": "https://example.org/data"}]), dict(author_position="first")]:
            self.assertNotEqual(stamp(), stamp(**changes))
            self.assertEqual(stamp(2), stamp(2, **changes))

    def test_funding_search_requires_current_observation_for_new_layout(self):
        old = dict(checked_date="2030-01-01", window=[2027, 2030], source="sample", outcome="no_results")
        def search(rows, layout=3):
            return profile(logs=rows, layout=layout)[2]["funding_summary"]["search_coverage"]
        self.assertEqual(search([old], 2), "complete")
        self.assertEqual(search([old]), "not_searched")
        self.assertEqual(search([old, dict(old, checked_date=TODAY)]), "complete")
        self.assertEqual(search([old, dict(old, checked_date=TODAY, source="other")]), "partial")

    def test_confirmed_author_can_still_need_attribution(self):
        for identity, expected in [("confirmed", "origin"), ("ambiguous", "identity")]:
            work = dict(author_identity=identity, match_tier="ambiguous", candidate_id=4)
            hint = ADVICE["recommend"](dict(as_of=TODAY, publication_coverage="complete"), [work], [], {})
            self.assertEqual(hint[0], expected)
            self.assertIn("candidate_id 4", hint[1])

    def test_different_roles_do_not_share_an_undifferentiated_status(self):
        site = [dict(SITE, claim_type="position_signal", position_id=f"CODE-{i}", position_category=role,
                     evidence_id=i, posted_date="2030-01-01", snippet="Applications closed.",
                     notice_review=dict(status="closed", scope="full_notice", basis="Applications closed."))
                for i, role in enumerate(("postdoc", "technician"), 1)]
        data = profile(site)[2]
        for key in ("brief", "index_brief"):
            self.assertIn("博士后", str(data[key]))
            self.assertIn("技术员", str(data[key]))
            self.assertNotIn("CODE-", str(data[key]))
        self.assertNotIn("空缺", str(data["follow_up_questions"]))


class ReaderBindings(unittest.TestCase):
    def test_independent_cells_and_version_boundaries(self):
        entry = dict(reading_layout=3, brief=[dict(label="Terms", text="Remaining places unverified")],
                     index_brief=[dict(label="Terms", text="Unverified")], work_links={},
                     href="report.html", markdown_href="report.md")
        page = reader._Page()
        page.feed('<section id="brief"><dl><dt>Terms</dt><dd>Filled. Remaining places unverified</dd></dl></section>')
        with self.assertRaisesRegex(ValueError, "summary"):
            page.check_summary(entry)
        page = reader._Page()
        for value in ["Filled", "Unverified"]:
            page.feed('<article><a href="report.html">Read</a><a href="report.md">MD</a>'
                      f'<dl><dt>Terms</dt><dd>{value}</dd></dl></article>')
        with self.assertRaisesRegex(ValueError, "summary"):
            page.check_summary(entry, 0)
        page.check_summary(entry, 1)

    def test_notice_invalidates_review_and_preserves_the_previous_version(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            out = Path(tmp) / "lab_summaries/example-lab-001"
            build_dossier.build(out, example=True)
            raw = out / "publication_candidates.jsonl"
            rows = [json.loads(s) for s in raw.read_text().splitlines()]
            curated = json.loads((out / "publications.curated.json").read_text())
            data = json.loads((out / "lab_summary_input.json").read_text())
            review = REVIEW["template"](data, REVIEW["catalog"]([], curated, []))
            review["findings"] = [dict(title="Prior observation", finding="Superseded result",
                                       refs=["work:doi:10.0000/example.1"])]
            (out / "dossier_review.json").write_text(json.dumps(review))
            build_dossier.build(out)
            rows[0]["publication_notice"] = dict(kind="retracted", date="2026-01-01",
                                                  source_url="https://example.org/notices/1")
            raw.write_text("".join(json.dumps(row) + "\n" for row in rows))
            build_dossier.build(out)
            folder = reader.export_reader(out, True).parent
            for name in ("report.html", "report.md"):
                self.assertIn("Superseded result", (folder / "history/01" / name).read_text())
                doc = (folder / name).read_text()
                self.assertNotIn("Superseded result", doc)
                self.assertIn("Retracted", doc)
                self.assertIn("https://example.org/notices/1", doc)
            self.assertIn("Publication notice", (folder / "index.html").read_text())

    def test_swap_valid_public_links_or_remove_resource_rejects_whole_export(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            out = Path(tmp) / "lab_summaries/example-lab-001"
            build_dossier.build(out, example=True)
            path = out / "publication_candidates.jsonl"
            rows = [json.loads(s) for s in path.read_text().splitlines()]
            for row in rows[:2]:
                row["resources"] = [dict(kind="code", url=f'https://example.org/code/{row["candidate_id"]}',
                                         version="peer_reviewed", source_url=row["source_url"], status="verified")]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            build_dossier.build(out)
            archive = reader.export_reader(out, True)
            good = archive.read_bytes()
            original = reader.BUILDER["render_snapshot"]
            first, second = ("https://example.org/code/" + str(i) for i in (1, 2))
            dois = ["https://doi.org/" + r["doi"] for r in rows[:2]]
            for a, b in [(first, second), tuple(dois), (first, "")]:
                def tamper(*args, **kwargs):
                    html = original(*args, **kwargs)
                    if a not in html:
                        return html
                    return html.replace(a, "PLACEHOLDER").replace(b, a).replace("PLACEHOLDER", b) if b else html.replace(a, "")
                with self.subTest(a=a, b=b), patch.dict(reader.BUILDER, render_snapshot=tamper):
                    with self.assertRaises(ValueError):
                        reader.export_reader(out)
                    self.assertEqual(archive.read_bytes(), good)
