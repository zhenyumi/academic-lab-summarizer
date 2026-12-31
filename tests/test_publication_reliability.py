"""Offline publication attribution and handoff regressions. All data are synthetic."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules/publications"


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = load(ROOT / "scripts/run_publication_profile.py")
validator = load(ROOT / "scripts/validate_publication_profile_artifacts.py")
LAB = {"lab_id": "synthetic", "pi_name": "Wren Al", "institution": "Example University",
       "lab_name": "Example Lab", "as_of": "2030-01-01", "current_lab_start": "2028-01"}


def paper(i=1, **kwargs):
    return {
        "candidate_id": i, "source_id": f"EXAMPLE_{i}", "source_db": "openalex",
        "source_url": f"https://example.org/work/{i}", "doi": f"10.0000/example.{i}",
        "year": 2029, "title": "ZX7 simulation", "authors": ["Wren Al", "Alice Example"],
        "publication_type": "peer_reviewed", "match_evidence": {
            "pi_name_match": True, "affiliation_match": "confirmed", "topic_overlap": True,
        }, **kwargs,
    }


def classify(row):
    curated, _, _ = runner.build_curated_and_themes([row], [], LAB)
    return curated["publications"][0]


class PublicationReliability(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.identity = self.d / "lab_summary_input.json"
        self.identity.write_text(json.dumps(LAB))
        self.raw = self.d / "publication_candidates.jsonl"

    def execute(self, rows):
        original = "".join(json.dumps(row) + "\n" for row in rows)
        self.raw.write_text(original)
        runner.run(self.identity, self.d)
        self.assertEqual(self.raw.read_text(), original)
        self.assertEqual(validator.validate_dir(self.d), [])
        return self.read("publication_audit.json")

    def read(self, filename):
        return json.loads((self.d / filename).read_text())

    def review(self, **changes):
        theme = {
            "name": "Synthetic direction", "description": "Review of the example model.",
            "confidence": "medium", "supporting_work_ids": ["doi:10.0000/example.1"],
            **changes,
        }
        review = self.d / "theme_review.json"
        review.write_text(json.dumps({"lab_id": LAB["lab_id"], "themes": [theme]}))
        return review

    def test_theme_review_tracks_stable_work_after_candidate_renumbering(self):
        review = self.review()
        original = review.read_bytes()
        self.execute([paper(), paper(2)])
        result = self.read("research_theme_profile.json")
        self.assertEqual("reviewed", result["theme_source"])
        self.assertEqual([1], result["research_themes"][0]["supporting_publications"])
        self.execute([paper(2, candidate_id=1), paper(1, candidate_id=27)])
        theme = self.read("research_theme_profile.json")["research_themes"][0]
        self.assertEqual("Synthetic direction", theme["name"])
        self.assertEqual(1, theme["theme_id"])
        self.assertEqual([27], theme["supporting_publications"])
        self.assertEqual(original, review.read_bytes())

    def test_review_rejects_stale_identity_and_any_ineligible_work(self):
        self.review()
        self.execute([paper()])
        original = (self.d / "research_theme_profile.json").read_bytes()
        for row in (paper(2), paper(research_stage="postdoc"), paper(year=2027),
                    paper(research_stage="cross_stage"), paper(lab_contribution="none"),
                    paper(match_tier="rejected"), paper(authors=["W. Al"])):
            self.raw.write_text(json.dumps(row))
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "theme_review.json"):
                runner.run(self.identity, self.d)
            self.assertEqual(original, (self.d / "research_theme_profile.json").read_bytes())
        self.raw.write_text(json.dumps(paper()))
        reviewed = self.read("publications.curated.json")
        reviewed["publications"][0].update(match_tier="rejected", reviewed=True)
        (self.d / "publications.curated.json").write_text(json.dumps(reviewed))
        with self.assertRaisesRegex(ValueError, "ineligible work"):
            runner.run(self.identity, self.d)

    def test_previous_review_cannot_erase_a_newly_verified_training_stage(self):
        self.review()
        self.execute([paper(research_stage="current_lab", reviewed=True)])
        self.raw.write_text(json.dumps(paper(research_stage="phd")))
        with self.assertRaisesRegex(ValueError, "ineligible work"):
            runner.run(self.identity, self.d)

    def test_site_only_theme_is_a_plan_without_publication_credit(self):
        site = self.d / "lab_site_evidence.jsonl"
        observation = {
            "lab_id": LAB["lab_id"], "evidence_id": 7, "claim_type": "research_direction",
            "source_url": "https://example.org/group", "evidence_quality": "research_description",
            "extraction_status": "extracted", "snippet": "Our group plans to study synthetic models.",
        }
        site.write_text(json.dumps(observation))
        self.review(supporting_work_ids=[], supporting_site_evidence_ids=[7])
        audit = self.execute([])
        self.assertEqual("partial", audit["status"])
        self.assertFalse(audit["metrics"]["sufficient"])
        result = self.read("research_theme_profile.json")
        self.assertTrue(result["insufficient_evidence"])
        self.assertEqual([], result["research_themes"][0]["supporting_publications"])
        self.assertEqual([7], result["research_themes"][0]["supporting_site_evidence_ids"])
        for change in ({"lab_id": "another-group"}, {"evidence_id": 9}, {"snippet": " "},
                       {"claim_type": "pi_info"}, {"extraction_status": "unavailable"},
                       {"evidence_quality": "link_text_only"}, {"research_stage": "previous_lab"},
                       {"section_path": "Previous research"}):
            site.write_text(json.dumps(dict(observation, **change)))
            with self.subTest(change=change):
                self.assertTrue(validator.validate_dir(self.d))
                with self.assertRaises(ValueError):
                    runner.run(self.identity, self.d)

    def test_review_needs_valid_supported_themes(self):
        self.raw.write_text(json.dumps(paper()))
        for invalid in ({"name": " "}, {"description": None}, {"confidence": "possibly"},
                        {"supporting_work_ids": [1]}, {"supporting_work_ids": []},
                        {"supporting_work_ids": ["doi:10.0000/example.1"] * 2},
                        {"supporting_work_ids": [None]}, {"supporting_site_evidence_ids": [True]},
                        {"supporting_publications": [1]}):
            self.review(**invalid)
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "theme_review.json"):
                runner.run(self.identity, self.d)
        for value in (None, [], {}, {"lab_id": "other", "themes": []}, {"lab_id": LAB["lab_id"]}):
            (self.d / "theme_review.json").write_text(json.dumps(value))
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "theme_review.json"):
                runner.run(self.identity, self.d)
        self.assertFalse((self.d / "publications.curated.json").exists())

    def test_validation_recomputes_automatic_and_reviewed_themes(self):
        for reviewed in (False, True):
            if reviewed:
                self.review()
            self.execute([paper()])
            result = self.read("research_theme_profile.json")
            result["research_themes"][0]["description"] = "Unreviewed replacement"
            (self.d / "research_theme_profile.json").write_text(json.dumps(result))
            self.assertTrue(any("theme_review.json" in msg for msg in validator.validate_dir(self.d)))
        self.execute([paper()])
        review = self.review(name="Changed on disk")
        self.assertTrue(validator.validate_dir(self.d))
        review.unlink()
        self.assertTrue(validator.validate_dir(self.d))

    def test_stale_publication_audit_cannot_omit_limitations_or_stop_checks(self):
        self.execute([paper()])
        path = self.d / "publication_audit.json"
        actual = self.read(path.name)
        for change in ({"warnings": []}, {"status": "pass"}, {"repair_hints": []},
                       {"observations_sha256": None}, {"blocking_failures": ["Invented"]}):
            path.write_text(json.dumps(dict(actual, **change)))
            with self.subTest(change=change):
                self.assertTrue(validator.validate_dir(self.d))
        self.assertEqual(runner.build_publication_audit(
            self.read("publication_search_plan.json"), [paper()], self.read("publications.curated.json"),
            runner.read_jsonl(self.d / "publication_evidence.jsonl"), []
        ), actual)

    def test_short_surname_and_same_name_need_corroboration(self):
        self.assertEqual(classify(paper(authors=["Alice Example"]))["author_identity"], "ambiguous")
        for names in (["Wren Al"], ["Wren Al", "Wren Al"], ["W. Al"]):
            row = paper(authors=names, match_evidence={"pi_name_match": True, "topic_overlap": True})
            self.assertEqual(classify(row)["match_tier"], "ambiguous")
        self.assertEqual(classify(paper(authors=["Al, Wren"]))["match_tier"], "confirmed")

    def test_complete_list_rejects_absent_pi_but_keeps_compatible_initials(self):
        absent = paper(authors=["Alice Example"])
        absent["match_evidence"]["authors_complete"] = True
        self.assertEqual(classify(absent)["author_identity"], "rejected")
        self.assertEqual(classify(dict(absent, authors=["W. Al"]))["match_tier"], "ambiguous")
        self.assertEqual(classify(dict(absent, authors=["Al W"]))["match_tier"], "ambiguous")
        absent["match_evidence"]["authors_truncated"] = True
        self.assertEqual(classify(absent)["match_tier"], "ambiguous")
        absent["match_evidence"]["authors_truncated"] = False
        for field, value in (("verified_alias", "Alice Example"), ("orcid_match", "confirmed")):
            verified = dict(absent, match_evidence={**absent["match_evidence"], field: value})
            self.assertEqual(classify(verified)["match_tier"], "confirmed")
        # An affirmative duplicate cannot silently erase the complete list.
        self.execute([absent, paper(2, source_db="pubmed", doi=absent["doi"])])
        merged = self.read("publications.curated.json")["publications"][0]
        self.assertEqual(merged["author_identity"], "rejected")

    def test_reviewed_team_contribution_has_no_pi_credit(self):
        row = paper(authors=["Alice Example"], reviewed=True, lab_contribution="collaboration",
                    research_stage="current_lab", match_evidence={
                        "authors_complete": True, "pi_name_match": False,
                        "team_contribution_url": "https://example.org/contributions",
                        "team_contribution_quote": "Example Lab supplied the synthetic data.",
                    })
        result = self.execute([row])
        self.assertEqual(result["metrics"]["confirmed"], 0)
        self.assertEqual(result["metrics"]["peer_reviewed"], 0)
        curated = self.read("publications.curated.json")
        team = curated["publications"][0]
        self.assertTrue(team["team_only"])
        self.assertEqual(team["author_identity"], "rejected")
        self.assertEqual(team["match_tier"], "rejected")
        self.assertFalse(team["pi_is_senior_author"])
        self.assertEqual(team["match_evidence"], row["match_evidence"])
        team["match_evidence"]["team_contribution_quote"] = "Edited without source support"
        (self.d / "publications.curated.json").write_text(json.dumps(curated))
        self.assertTrue(any("team_only" in e for e in validator.validate_dir(self.d)))

    def test_team_only_cannot_be_forged_or_assembled_from_incomplete_evidence(self):
        row = paper(authors=["Alice Example"], team_only=True, reviewed=True, lab_contribution="led",
                    research_stage="current_lab", match_evidence={
                        "authors_complete": True, "team_contribution_url": "https://example.org/contributions",
                        "team_contribution_quote": "Example Lab supplied the synthetic data.",
                    })
        for updated in ({"reviewed": False}, {"authors": ["Wren Al"]}, {"authors": ["W. Al"]},
                        {"research_stage": "postdoc"}, {"lab_contribution": "unknown"}):
            self.assertFalse(classify({**row, **updated}).get("team_only"))
        for field, value in (("team_contribution_url", "file:///no"), ("team_contribution_url", "https://"),
                             ("team_contribution_quote", "  "), ("authors_complete", False),
                             ("authors_truncated", True), ("orcid_match", "confirmed")):
            invalid = dict(row, match_evidence={**row["match_evidence"], field: value})
            self.assertFalse(classify(invalid).get("team_only"))
        a = dict(row, match_evidence={**row["match_evidence"], "team_contribution_quote": ""})
        b = dict(row, candidate_id=2, source_db="pubmed", reviewed=False)
        self.execute([a, b])
        self.assertFalse(self.read("publications.curated.json")["publications"][0].get("team_only"))

    def test_stale_raw_or_search_log_requires_a_fresh_audit(self):
        self.execute([paper()])
        log = self.d / "publication_search_log.jsonl"
        log.write_text(json.dumps({"source": "pubmed", "outcome": "timeout"}))
        self.assertTrue(any("Stale" in e for e in validator.validate_dir(self.d)))
        self.execute([paper()])
        self.raw.write_text(json.dumps(paper(title="Different synthetic study")))
        self.assertTrue(any("Stale" in e for e in validator.validate_dir(self.d)))

    def test_negative_evidence_survives_duplicate(self):
        for field in ("pi_name_match", "orcid_match", "author_id_match"):
            other = paper(2, source_db="pubmed", doi="https://doi.org/10.0000/EXAMPLE.1")
            other["match_evidence"][field] = False
            for rows in ([paper(), other], [other, paper()]):
                merged, count = runner.deduplicate_candidates(rows)
                self.assertEqual(count, 1)
                self.assertEqual(classify(merged[0])["match_tier"], "rejected")

    def test_order_and_correspondence_are_independent(self):
        row = paper(authors=["Alice Example", "Wren Al"])
        row["match_evidence"]["alphabetical_authorship"] = True
        result = classify(row)
        self.assertEqual(result["author_position"], "last")
        self.assertFalse(result["pi_is_senior_author"])
        self.assertIsNone(result["corresponding_author"])
        row["authors"].reverse()
        row["match_evidence"]["co_corresponding_author"] = True
        result = classify(row)
        self.assertEqual(result["author_position"], "first")
        self.assertTrue(result["corresponding_author"])

    def test_stage_and_contribution_separate_history(self):
        for stage in ("phd", "postdoc", "previous_lab"):
            row = paper(research_stage=stage, methods=["Synthetic assay"])
            result = classify(row)
            self.assertEqual(result["author_identity"], "confirmed")
            self.assertEqual(result["match_tier"], "rejected")
            self.assertEqual(result["methods"], row["methods"])
        self.assertEqual(classify(paper(year=2026))["match_tier"], "rejected")
        self.assertEqual(classify(paper(research_stage="cross_stage"))["match_tier"], "ambiguous")
        self.assertEqual(classify(paper(research_stage="cross_stage", lab_contribution="co_led"))["match_tier"], "confirmed")

    def test_historical_affiliation_after_move(self):
        row = paper(year=2027, research_stage="postdoc", match_evidence={
            "orcid_match": "confirmed", "affiliation_match": "unknown"})
        audit = self.execute([row])
        self.assertEqual(audit["status"], "partial")
        self.assertFalse(audit["metrics"]["sufficient"])
        self.assertEqual(audit["metrics"]["peer_reviewed"], 0)
        self.assertEqual(self.read("research_theme_profile.json")["research_themes"], [])
        self.assertEqual(self.read("publications.curated.json")["publications"][0]["author_identity"], "confirmed")

    def test_preprint_across_years_with_different_title(self):
        row = paper(2, year=2027, preprint_date="2027-09-01", publication_type="preprint",
                    title="A different title", published_doi=paper()["doi"], source_db="biorxiv")
        audit = self.execute([row, paper()])
        self.assertEqual(audit["metrics"]["duplicates_merged"], 1)
        self.assertEqual(audit["metrics"]["sources_returning_results"], ["biorxiv", "openalex"])
        work = self.read("publications.curated.json")["publications"][0]
        self.assertEqual(work["year"], 2029)
        self.assertEqual(work["preprint_doi"], row["doi"])
        self.assertEqual(work["research_stage"], "cross_stage")
        self.assertEqual(work["match_tier"], "ambiguous")

    def test_different_dois_are_distinct_even_if_titles_equal(self):
        audit = self.execute([paper(i) for i in range(3)])
        self.assertEqual(audit["metrics"]["confirmed"], 3)
        self.assertIn("zx7", runner._tokenize_terms("ZX7"))
        self.assertEqual(len(self.read("research_theme_profile.json")["research_themes"]), 1)

    def test_review_survives_renumbering(self):
        self.execute([paper(), paper(2)])
        result = self.read("publications.curated.json")
        result["publications"][0].update(match_tier="rejected", match_rationale="Excluded by reviewer.")
        (self.d / "publications.curated.json").write_text(json.dumps(result))
        for _ in range(2):
            self.execute([paper(2, candidate_id=1), paper(1, candidate_id=2)])
            rows = self.read("publications.curated.json")["publications"]
            rejected = [r for r in rows if r["match_tier"] == "rejected"]
            self.assertEqual([r["doi"] for r in rejected], [paper()["doi"]])
            self.assertEqual(rejected[0]["match_rationale"], "Excluded by reviewer.")

    def test_missing_results_cannot_become_a_verified_empty_search(self):
        log = self.d / "publication_search_log.jsonl"
        log.write_text(json.dumps({"source": "openalex", "outcome": "success"}) + "\n")
        with self.assertRaisesRegex(ValueError, "openalex reports success"):
            self.execute([])
        self.assertEqual(self.execute([paper()])["metrics"]["sources_returning_no_results"], [])

    def test_log_prevents_fabricated_search_outcomes(self):
        audit = self.execute([])
        self.assertEqual(audit["year_range"], [2025, 2030])
        self.assertEqual(audit["source_status"]["coverage"], "unverified")
        log = [{"source": "openalex", "outcome": "no_results"},
               {"source": "semantic_scholar", "outcome": "timeout"},
               {"source": "crossref", "outcome": "rate_limited"}]
        (self.d / "publication_search_log.jsonl").write_text("".join(json.dumps(r) + "\n" for r in log))
        audit = self.execute([])
        self.assertEqual(audit["status"], "partial")
        self.assertEqual(audit["source_status"]["coverage"], "partial")
        self.assertEqual(audit["metrics"]["sources_returning_no_results"], ["openalex"])
        sources = {s["source"]: s["outcome"] for s in audit["source_status"]["sources"]}
        self.assertEqual(sources["semantic_scholar"], "timeout")
        self.assertEqual(sources["crossref"], "rate_limited")
        self.assertEqual(sources["lab_website"], "not_activated")

    def test_missing_input_does_not_substitute_samples(self):
        with self.assertRaises(FileNotFoundError):
            runner.run(self.identity, self.d)
        self.raw.write_text(json.dumps(paper(lab_id="another")))
        with self.assertRaises(ValueError):
            runner.run(self.identity, self.d)
        self.assertFalse((self.d / "publication_search_plan.json").exists())

    def test_explicit_samples_and_validator(self):
        fixtures = ROOT / "examples"
        self.identity.unlink()
        runner.run(fixtures / "lab_summary_input.sample.json", self.d, fixtures)
        self.assertEqual(validator.validate_dir(self.d), [])
        result = self.read("publications.curated.json")
        result["publications"][0]["research_stage"] = "postdoc"
        (self.d / "publications.curated.json").write_text(json.dumps(result))
        self.assertTrue(validator.validate_dir(self.d))
