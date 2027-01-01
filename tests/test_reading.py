"""Offline tests for accessible material, reviewed sections and representative works."""
from pathlib import Path
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[1] / "academic-lab-summarizer"
SYN = runpy.run_path(str(ROOT / "modules/synthesis/scripts/run_lab_profile_synthesis.py"))
PUB = runpy.run_path(str(ROOT / "modules/publications/scripts/run_publication_profile.py"))
REVIEW = SYN["_REVIEW"]
ROWS = SYN["_READING"]["publication_rows"]
LAB = {"lab_id": "sample", "lab_name": "Example Group", "institution": "Example Institute",
       "lab_url": "https://example.org/group", "as_of": "2030-01-01", "pi_name": "Example Author"}


def work(i=1, **values):
    return {
        "candidate_id": i, "work_id": f"doi:10.0000/sample.{i}", "doi": f"10.0000/sample.{i}",
        "source_url": f"https://example.org/{i}", "title": f"Mapping synthetic pathways {i}",
        "match_tier": "confirmed", "year": 2029, "publication_type": "peer_reviewed",
        "author_identity": "confirmed", "research_stage": "current_lab", "lab_contribution": "led",
        "authors": ["Example Author"], "match_evidence": {"pi_name_match": True, "affiliation_match": "confirmed", "topic_overlap": True},
        **values,
    }


def note(i=1, **values):
    return {
        "work_id": work(i)["work_id"], "article_kind": "original", "access_level": "full_text",
        "reading_level": "partial_text", "locator": "Figure 3, panel B",
        "publication_overview": {"research_question": "Which paths persist?",
                                 "key_finding": "Two routes persisted.", "methods": "Model comparison",
                                 "limitations": "Only one map was tested.", "significance": "Tests route stability."},
        **values,
    }


def select(items, reviews=(), count=6, themes=None):
    return SYN["build_important_publications"](
        {"publications": items}, themes or {}, count, current_year=2030, paper_reviews=reviews)


def audit(items):
    return SYN["build_audit"]("sample", [], [], {}, {}, {"signals": []}, {"dimensions": []},
                              {"important_publications": items, "as_of": "2030-01-01"})


def derive(works, review, **settings):
    return SYN["derive_profile"](
        {**LAB, **settings}, [], {"publications": works}, [], {}, as_of=LAB["as_of"],
        discipline=None, funding_records=None, publication_audit={}, plan={}, review=review)


class TestReading(unittest.TestCase):
    def test_figure_conclusion_requires_a_locator_and_keeps_caveats(self):
        pub = select([work()], [note()])[0]
        self.assertEqual("full_text", pub["access_level"])
        self.assertEqual("partial_text", pub["reading_level"])
        self.assertIn("key_finding", pub["filled_fields"])
        self.assertNotIn("methods", pub.get("evidence_gaps", []))
        self.assertEqual("Figure 3, panel B", dict(ROWS(pub))["Source location"])
        self.assertEqual("Only one map was tested.", dict(ROWS(pub, "zh"))["局限"])
        metrics = audit([pub])["metrics"]
        self.assertEqual(1, metrics["important_publication_access_counts"]["full_text"])
        self.assertEqual(0, metrics["important_publication_reading_counts"]["full_text"])
        self.assertEqual(1, metrics["important_publication_reading_counts"]["partial_text"])
        with self.assertRaisesRegex(ValueError, "locator"):
            select([work()], [note(locator="")])

    def test_excerpt_survives_curation_without_claiming_a_reading(self):
        curated, _, _ = PUB["build_curated_and_themes"]([work(abstract="A short fragment.")], [], LAB)
        pub = select(curated["publications"])[0]
        self.assertEqual("abstract_excerpt", pub["access_level"])
        self.assertEqual("unreviewed", pub["reading_level"])
        self.assertEqual([], pub["filled_fields"])
        self.assertNotIn("no abstract", str(ROWS(pub)).lower())
        complete = note(access_level="abstract", reading_level="abstract", locator="Abstract",
                        publication_overview={})
        pub = select([work()], [complete])[0]
        self.assertEqual("abstract", pub["reading_level"])
        self.assertEqual([], pub["filled_fields"])
        self.assertIn("Complete abstract", str(ROWS(pub)))

    def test_retrieval_alone_never_claims_review_or_replaces_reviewed_interpretation(self):
        records = [{"candidate_id": 1, "text": "A text fragment.", "access_level": "full_text",
                    "retrieval_status": "available", "source_url": "https://example.org/1"}]
        enrich = SYN["enrich_important_publications_with_full_text"]
        pub = enrich(select([work()]), records)[0]
        self.assertEqual(("full_text", "unreviewed"), (pub["access_level"], pub["reading_level"]))
        reviewed = select([work()], [note()])
        self.assertEqual(reviewed, enrich(reviewed, records))

    def test_viewpoint_and_review_have_no_experimental_method_gap(self):
        overview = {"thesis": "Retain alternative routes.", "author_contribution": "Compares prior models.",
                    "open_questions": "Which routes generalize?", "significance": "Frames future tests."}
        for kind in ("viewpoint", "review"):
            reviewed = note(article_kind=kind, publication_overview=overview)
            pub = select([work()], [reviewed])[0]
            self.assertEqual("Retain alternative routes.", dict(ROWS(pub))["Thesis"])
            self.assertNotIn("methods", pub.get("evidence_gaps", []))
            self.assertNotIn("methods", pub["publication_overview"])
            self.assertEqual(0, audit([pub])["metrics"]["important_publication_missing_overview_field_count"])

    def test_invalid_attribution_depth_and_unchecked_claims_are_rejected(self):
        for reviews in ([note(reading_level="full_text", access_level="abstract")],
                        [note(reading_level="metadata_only")], [note(), note()],
                        [note(2)], [note(article_kind="viewpoint")],
                        [note(selected=False, publication_overview={"bad_field": "text"})],
                        [note(locator="[label](https://example.org/another)")]):
            with self.subTest(reviews=reviews), self.assertRaises(ValueError):
                select([work()], reviews)
        with self.assertRaisesRegex(ValueError, "work_id"):
            select([work(research_stage="postdoc")], [note()])

    def test_count_is_a_display_preference_and_stable_after_reordering(self):
        works = [work(i) for i in range(1, 10)]
        self.assertEqual(9, len(select(works, count=None)))
        self.assertEqual(8, len(select(works, count=8)))
        self.assertEqual(0, len(select(works, count=0)))
        self.assertEqual(select(works), select(list(reversed(works))))
        self.assertFalse(any("at most" in w for w in audit(select(works, count=8))["warnings"]))
        selected = [note(i, selected=True) for i in range(1, 9)] + [note(9, selected=False)]
        self.assertEqual(8, len(select(works, selected, count=2)))
        for count in (False, -1, 2.5):
            with self.assertRaisesRegex(ValueError, "representative_count"):
                select(works, count=count)

    def test_theme_and_explicit_historical_selection_preserve_version_and_stage(self):
        works = [work(1, year=2019, research_stage="cross_stage", lab_contribution="collaboration",
                      preprint_doi="10.0000/sample.earlier", author_position="last"), work(2), work(3)]
        themes = {"themes": [{"theme": "Route choice", "supporting_publications": [2]}]}
        self.assertEqual([2], [p["candidate_id"] for p in select(works, count=1, themes=themes)])
        pub = select(works, [note(selected=True, selection_reason="First model")], count=1)[0]
        self.assertEqual("First model", pub["selection_reason"])
        self.assertEqual("cross_stage", pub["research_stage"])
        self.assertEqual("collaboration", pub["lab_contribution"])
        self.assertEqual("10.0000/sample.earlier", dict(ROWS(pub))["Preprint"])
        self.assertEqual("Last", dict(ROWS(pub))["PI authorship"])

    def test_stable_review_in_report_and_stale_version_exclusion(self):
        works = [work(), work(2)]
        review = REVIEW["template"](LAB, REVIEW["catalog"]([], {"publications": works}, []))
        review["papers"] = [note(selected=True)]
        works[0]["candidate_id"] = 42
        signals, assessment, profile = derive(works, review, representative_count=1)
        self.assertEqual(["pub:42"], profile["important_publications"][0]["evidence_refs"])
        report = SYN["build_report"]("Example Group", "Example Author", "Example Institute",
            {"publications": works}, {}, signals, assessment, profile)
        for text in ("Figure 3, panel B", "Two routes persisted.", "Only one map was tested.",
                     "Mapping synthetic pathways 2", "1 of 2"):
            self.assertIn(text, report)
        works[0]["publication_type"] = "preprint"
        _, _, profile = derive(works, review)
        self.assertTrue(profile["pending_review"])
        self.assertNotIn("Two routes persisted.", str(profile))


if __name__ == "__main__":
    unittest.main()
