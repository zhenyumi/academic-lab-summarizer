"""Offline checks for qualified claims in fictional site and publication records."""
from pathlib import Path
import runpy
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules/synthesis/scripts"
RUN = runpy.run_path(str(SCRIPTS / "run_lab_profile_synthesis.py"))
HTML = runpy.run_path(str(SCRIPTS / "build_lab_summary_html.py"))["_reading_html"]
ROWS = RUN["_READING"]["publication_rows"]
PAPER = dict(candidate_id=1, title="Fictional route comparison", year=2029, match_tier="confirmed",
             source_url="https://example.org/work", abstract_source_url="https://example.org/abstract")


def site(i, kind, text):
    return dict(evidence_id=i, claim_type=kind, snippet=text, extraction_status="extracted",
                source_url=f"https://example.org/page/{i}", evidence_quality="profile_snippet")


def render(text, language):
    lab = dict(lab_id="example", pi_name="Example", institution="Example Institute", lab_name="Example Group",
               lab_url="https://example.org/", report_language=language)
    paper = dict(PAPER, abstract=text)
    curated = {"publications": [paper]}
    signals, assessment, profile = RUN["derive_profile"](
        lab, [], curated, [], {}, as_of="2030-01-01", discipline=None,
        funding_records=None, publication_audit={}, plan={})
    markdown = RUN["build_report"](lab["lab_name"], lab["pi_name"], lab["institution"], curated, {},
                                   signals, assessment, profile)
    html = HTML(profile, signals, assessment, [], [], {1: paper}, {1}, "")
    return markdown, html


class CompleteExcerpts(unittest.TestCase):
    def test_site_qualifications_survive_all_old_widths(self):
        text = "Example observations. " * 24 + "These results do not cover the new project."
        research = [site(1, "research_direction", text)]
        alumni = [site(2, "alumni", text)]
        funding = [site(3, "funding_signal", text)]

        def excerpts():
            summary = RUN["build_funding_summary"](funding, {}, None, 2030)
            return (RUN["extract_research_summary"](research),
                    RUN["extract_team_summary"](alumni)["alumni_highlights"][0],
                    summary["site_funding_signals"][0]["snippet"])

        with RUN["legacy_excerpts"]():
            self.assertEqual((text[:447].rstrip() + "...", text[:180], text[:220]), excerpts())
        self.assertEqual((text, text, text), excerpts())

    def test_short_passage_appears_once_with_qualifications_across_sentences(self):
        prefix = "We found a route using a model of " + "synthetic maps and " * 13 + "cities"
        for ending in (", but no real route exists", "? No. This was a simulation.",
                       ". This did not replicate!", "。未在真实城市中复现。"):
            text = prefix + ending
            with self.subTest(ending=ending):
                for output in render(text, "zh" if "。" in ending else "en"):
                    self.assertEqual(output.count(text), 1)
                    self.assertEqual(output.count(prefix[:250]), 1)

    def test_long_text_links_to_source_without_asserting_a_prefix(self):
        text = "We found a route. " + "Synthetic route example. " * 30 + "This finding was withdrawn."
        for language in ("en", "zh"):
            for output in render(text, language):
                self.assertNotIn("We found a route", output)
                self.assertIn(PAPER["abstract_source_url"], output)
                self.assertIn("适用范围" if language == "zh" else "their scope", output)
        item = RUN["_publication_item"](dict(PAPER, abstract=text), "", {})
        self.assertIn("key_finding", item["evidence_gaps"])
        self.assertTrue(item["repair_hint"])
        review = {"reading_level": "abstract", "access_level": "abstract",
                  "publication_overview": {"key_finding": text}}
        self.assertEqual(dict(ROWS(RUN["_publication_item"](PAPER, "", review)))["Key finding"], text)

    def test_full_text_retrieval_does_not_export_an_article_or_infer_review(self):
        text = "We found a route using a simulation. The route does not exist outside the model."
        record = dict(candidate_id=1, retrieval_status="available", access_level="full_text",
                      source_url="https://example.org/article", text=text)
        item = RUN["_publication_item"](dict(PAPER, abstract=text), "", {})
        updated, = RUN["enrich_important_publications_with_full_text"]([item], [record])
        self.assertEqual(updated["summary_source"]["source_url"], record["source_url"])
        self.assertEqual(updated["reading_level"], "unreviewed")
        self.assertNotIn("We found a route", str(updated))

    def test_replay_preserves_old_sentence_and_width_rules_without_leaking(self):
        text = "We found " + "possible paths in " * 16 + "maps. No route was verified."
        with self.assertRaises(RuntimeError), RUN["legacy_excerpts"]():
            item = RUN["_publication_item"](dict(PAPER, abstract=text), "", {})
            self.assertEqual(dict(ROWS(item))["Key finding"], text[:250].strip())
            self.assertNotIn("extract_status", item["summary_source"])
            raise RuntimeError("interrupted replay")
        item = RUN["_publication_item"](dict(PAPER, abstract=text), "", {})
        self.assertEqual(dict(ROWS(item))["Unverified extract"], text)
