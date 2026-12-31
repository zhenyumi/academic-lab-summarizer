"""Offline publication attribution and handoff regressions. All data are synthetic."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1] / "lab-publication-profile"


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = load(ROOT / "templates/scripts/run_publication_profile.py")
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
