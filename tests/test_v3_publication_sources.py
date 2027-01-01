"""Fictional, offline source histories and version-specific public evidence."""
from __future__ import annotations

import itertools
import json
from pathlib import Path
import runpy
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules/publications/scripts"
RUN = runpy.run_path(str(SCRIPTS / "run_publication_profile.py"))
VALIDATE = runpy.run_path(str(SCRIPTS / "validate_publication_profile_artifacts.py"))["validate_dir"]
LAB = {"lab_id": "synthetic", "pi_name": "Finch Example", "lab_name": "Synthetic Group",
       "institution": "Example Institute", "as_of": "2031-01-01", "current_lab_start": "2028-08-15"}
PAGE = "https://example.org/postings/1"
RESOURCE = {"kind": "dataset", "url": "https://example.org/data/1", "source_url": PAGE,
            "version": "preprint", "status": "verified"}


def paper(i=1, **changes):
    return {"candidate_id": i, "source_id": f"EXAMPLE_{i}", "source_db": "openalex",
            "source_url": f"https://example.org/work/{i}", "doi": f"10.0000/example.{i}",
            "year": 2029, "title": "Synthetic model", "authors": [LAB["pi_name"]],
            "publication_type": "peer_reviewed", "match_evidence": {
                "pi_name_match": True, "affiliation_match": "confirmed", "topic_overlap": True,
            }, **changes}


def early(**changes):
    return dict(paper(2, year=2028, publication_type="preprint", source_db="biorxiv",
                      preprint_date="2028-08-14", preprint_date_source_url=PAGE,
                      published_doi=paper()["doi"]), **changes)


def attempt(search_id, outcome="success", **changes):
    return {"source": "openalex", "run_id": "new", "search_id": search_id, "outcome": outcome,
            "scope": "author", "accessed": "2031-01-01", **changes}


def audit(rows, log, lab=None):
    return RUN["_source_status"](RUN["build_search_plan"](lab or dict(LAB, publication_run_id="new")),
                                 rows, [dict(r, match_tier="confirmed") for r in rows], log)


def work(*rows):
    merged, _ = RUN["deduplicate_candidates"](list(rows))
    result, _, _ = RUN["build_curated_and_themes"](merged, [], LAB, source_rows=list(rows))
    entry, = result["publications"]
    return entry


class RetrievalHistory(unittest.TestCase):
    def test_new_zero_or_failure_is_independent_of_history_and_lookup(self):
        rows = [paper(run_id="old", search_id="a"), paper(2, run_id="new", search_id="b"), paper(3)]
        for outcome in ("no_results", "timeout", "rate_limited", "skipped", "error"):
            log = [attempt("c", outcome, result_count=0), attempt("a", run_id="old"),
                   attempt("b", scope="work"), attempt("d", "no_results", source="semantic_scholar")]
            result = audit(rows, log)
            source = result["sources"][0]
            self.assertEqual(source["outcome"], outcome)
            self.assertEqual(source["candidates"], 0)
            self.assertEqual(source["historical_candidates"], 2)
            self.assertEqual(source["work_lookup_outcome"], "success")
            self.assertEqual(result["coverage"], "complete" if outcome == "no_results" else "partial")
            self.assertFalse(result["tier1_sufficient"])

    def test_single_work_never_grants_author_coverage(self):
        rows = [paper(run_id="new", search_id="lookup")]
        result = audit(rows, [attempt("lookup", scope="work")])
        self.assertEqual(result["coverage"], "unverified")
        self.assertEqual(result["sources"][0]["author_search_outcome"], "not_activated")
        self.assertFalse(result["tier1_sufficient"])
        self.assertEqual(audit([paper()], [{"source": "openalex", "outcome": "success"}])["coverage"],
                         "unverified")

    def test_latest_dated_author_attempt_wins_regardless_of_arrival(self):
        rows = [paper(run_id="new", search_id="a")]
        log = [attempt("b", "error"), attempt("a", accessed="2030-12-31")]
        self.assertEqual(audit(rows, log)["sources"][0]["outcome"], "error")
        self.assertEqual(audit(rows, [*log, attempt("c", "no_results")])["sources"][0]["outcome"],
                         "no_results")

    def test_legacy_zero_or_failure_does_not_count_previous_rows(self):
        for outcome in ("timeout", "no_results"):
            result = audit([paper()], [{"source": "openalex", "outcome": "success"},
                                       {"source": "openalex", "outcome": outcome}], LAB)
            self.assertEqual(result["sources"][0]["outcome"], outcome)
            self.assertEqual(result["sources"][0]["candidates"], 0)

    def test_dated_legacy_log_respects_separate_scopes_and_chronology(self):
        log = [{"source": "openalex", "outcome": "timeout", "accessed": "2031-01-01"},
               {"source": "openalex", "outcome": "success", "accessed": "2030-12-31"},
               {"source": "openalex", "outcome": "success", "scope": "work"}]
        result = audit([paper()], log, LAB)["sources"][0]
        self.assertEqual(result["author_search_outcome"], "timeout")
        self.assertEqual(result["work_lookup_outcome"], "success")

    def test_tagged_results_are_reconciled_exactly(self):
        row = paper(run_id="new", search_id="a")
        self.assertEqual(audit([row], [attempt("a", result_count=1)])["sources"][0]["candidates"], 1)
        for rows, log in [
            ([row], []), ([paper()], [attempt("a")]), ([row], [attempt("a", source="pubmed")]),
            ([row], [attempt("a"), attempt("a")]), ([row], [attempt("a", "no_results")]),
            ([row], [attempt("a", scope="other")]), ([row], [attempt("a", accessed="2031-02-30")]),
            ([row], [attempt("a", accessed="2031-01-02")]), ([row], [attempt("a", result_count=True)]),
            ([row], [attempt("a", result_count=2)]), ([paper(search_id="a")], [attempt("a")]),
            ([row], [attempt("a", run_id="old")]), ([row], [attempt("a", run_id="private name")]),
        ]:
            with self.subTest(log=log), self.assertRaises(ValueError):
                audit(rows, log)
        with self.assertRaises(ValueError):
            audit([row], [attempt("a")], LAB)


class VersionEvidence(unittest.TestCase):
    def test_links_resolve_in_all_orders_and_do_not_lend_version_metadata(self):
        old = early(abstract="An earlier abstract. " * 8, venue="Archive", online_date="2028-08-14",
                    methods=["Synthetic analysis"], lab_contribution="led", funding_acknowledgments=["A"])
        duplicate = early(candidate_id=3, source_id="EXAMPLE_3", published_doi=None)
        rows = [paper(), old, duplicate]
        previous = work(*rows)
        for order in itertools.permutations(rows):
            self.assertEqual(previous, work(*order))
        self.assertEqual(previous["work_id"], "doi:" + paper()["doi"])
        self.assertEqual(previous["preprint_date"], "2028-08-14")
        self.assertEqual(previous["preprint_date_status"], "verified")
        self.assertEqual(previous["match_tier"], "ambiguous")
        self.assertEqual(previous["research_stage"], "cross_stage")
        self.assertEqual(previous["abstract"], "")
        for field in ("methods", "venue", "online_date", "funding_acknowledgments"):
            self.assertNotIn(field, previous)
        reverse = work(paper(preprint_doi=old["doi"]), duplicate)
        self.assertEqual(reverse["preprint_date_source_url"], PAGE)
        self.assertEqual(reverse["preprint_doi"], old["doi"])

    def test_reject_incompatible_identifiers(self):
        for rows in [
            [paper(), early(doi=paper()["doi"])],
            [early(), early(candidate_id=3, published_doi=paper(4)["doi"])],
            [paper(preprint_doi=paper(4)["doi"]), early()],
            [early(), paper(publication_type="preprint")],
            [paper(published_doi=early()["doi"])],
        ]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                RUN["deduplicate_candidates"](rows)

    def test_day_month_year_and_unsupported_precision(self):
        self.assertEqual(work(paper(year=2028, online_date="2028-08-14"))["match_tier"], "rejected")
        self.assertEqual(work(paper(year=2028, online_date="2028-08-15"))["match_tier"], "confirmed")
        self.assertEqual(work(paper(year=2028, online_date="2028-08"))["match_tier"], "ambiguous")
        self.assertEqual(work(paper(year=2028))["match_tier"], "ambiguous")
        self.assertEqual(work(paper(), early(preprint_date="2028-09"))["match_tier"], "confirmed")
        item = work(paper(), early(preprint_date_source_url=None))
        self.assertEqual(item["preprint_date_status"], "year_only")
        self.assertEqual(item["preprint_date"], "2028")
        self.assertEqual(item["match_tier"], "ambiguous")
        item = work(paper(preprint_doi="10.0000/2027.04.01", metadata_date="2027-04-01"))
        self.assertEqual(item["preprint_date_status"], "unknown")
        self.assertNotIn("preprint_date", item)
        item = work(paper(preprint_date="2028-07-23", preprint_date_source_url=PAGE), early())
        self.assertEqual(item["preprint_date_status"], "conflict")
        self.assertNotIn("preprint_date", item)
        with self.assertRaises(ValueError):
            work(early(preprint_date="2028-02-30"))

    def test_only_verified_public_resources_are_bound_to_their_observed_version(self):
        article = dict(RESOURCE, kind="code", version="peer_reviewed", url="https://example.org/code")
        row = work(paper(resources=[article]), early(resources=[RESOURCE, RESOURCE]))
        self.assertEqual(len(row["resources"]), 2)
        for item in row["resources"]:
            self.assertEqual(item["work_id"], row["work_id"])
            self.assertEqual(item["version_id"], "doi:" + (
                row["doi"] if item["kind"] == "code" else early()["doi"]))
        for status in ("unverified", "unavailable", "restricted"):
            item = work(early(resources=[RESOURCE, dict(RESOURCE, status=status)]))
            self.assertNotIn("resources", item)
        for change in ({"url": "file:///example"}, {"source_url": "https://localhost/"},
                       {"url": "https://example.org/?token=MOCK"}, {"url": "https://127.0.0.1/path"},
                       {"version": "peer_reviewed"}, {"status": "available"}, {"kind": "unrelated"},
                       {"private": "MOCK"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                work(early(resources=[dict(RESOURCE, **change)]))

    def test_unverified_duplicate_cannot_supply_methods_or_positive_evidence(self):
        unchecked = paper(source_validation_status="unverified", methods=["Unchecked analysis"])
        checked = paper(3, source_db="pubmed", doi=unchecked["doi"], source_validation_status="verified",
                        match_evidence={"pi_name_match": True, "affiliation_match": "confirmed"})
        item = work(unchecked, checked)
        self.assertEqual(item["source_id"], checked["source_id"])
        self.assertNotIn("methods", item)
        self.assertEqual(item["match_tier"], "ambiguous")
        self.assertEqual(work(unchecked)["match_tier"], "ambiguous")

    def test_mismatched_source_cannot_supply_links_or_credit(self):
        item = work(early(source_validation_status="mismatch", resources=[RESOURCE]))
        self.assertEqual(item["match_tier"], "rejected")
        for key in ("source_url", "doi", "resources", "published_doi", "preprint_date"):
            self.assertNotIn(key, item)
        for status in ("unverified", "unavailable"):
            item = work(early(source_validation_status=status, resources=[RESOURCE]))
            self.assertNotIn("published_doi", item)
            self.assertNotIn("resources", item)
            self.assertNotIn("preprint_date", item)
        with self.assertRaises(ValueError):
            work(early(source_validation_status="unsupported"))

    def test_publication_notice_on_secondary_source_overrides_prior_credit(self):
        correction = dict(kind="correction_pending", date="2030-02-01", source_url=PAGE)
        for kind in ("withdrawn", "retracted", "correction_pending"):
            update = paper(3, doi=paper()["doi"], publication_notice=dict(correction, kind=kind))
            for pair in [(paper(), update), (update, paper())]:
                result = work(*pair)
                self.assertEqual(result["match_tier"], "rejected")
                self.assertEqual(result["publication_notice"]["kind"], kind)
                self.assertNotIn("resources", result)
        self.assertEqual(work(paper(publication_notice=dict(correction, kind="corrected")))["match_tier"], "confirmed")
        for changes in [dict(date="2032-01-01"), dict(kind="rumour"), dict(source_url="file:///fictional")]:
            with self.assertRaises(ValueError):
                work(paper(publication_notice=dict(correction, **changes)))

    def test_validation_replays_dates_resources_and_run_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            identity = folder / "lab_summary_input.json"
            identity.write_text(json.dumps(dict(LAB, publication_run_id="new")))
            RUN["write_jsonl"](folder / "publication_candidates.jsonl", [early(resources=[RESOURCE]), paper()])
            RUN["run"](identity, folder)
            self.assertEqual(VALIDATE(folder), [])
            target = folder / "publications.curated.json"
            original = target.read_text()
            for field, forged in (("resources", []), ("preprint_date", "2028-08-16"),
                                  ("source_validation_status", "verified")):
                data = json.loads(original)
                data["publications"][0][field] = forged
                target.write_text(json.dumps(data))
                self.assertTrue(any(field in msg for msg in VALIDATE(folder)))
            target.write_text(original)
            identity.write_text(json.dumps(dict(LAB, publication_run_id="next")))
            self.assertTrue(any("publication_run_id" in msg for msg in VALIDATE(folder)))
