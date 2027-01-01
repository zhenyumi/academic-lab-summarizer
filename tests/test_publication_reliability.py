"""Offline checks on synthetic bylines, linked versions and search histories."""
from itertools import permutations
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "academic-lab-summarizer/scripts"))
from publications import curate

LAB = {"lab_id": "synthetic", "pi_name": "Wren Al", "as_of": "2031-01-01", "current_lab_start": "2028-08-15"}
PAGE = "https://example.org/papers/1"
RESOURCE = {"kind": "dataset", "url": "https://example.org/data/1", "source_url": PAGE,
            "version": "preprint", "status": "verified"}
MATCH = {"pi_name_match": True, "affiliation_match": "confirmed", "topic_overlap": True}


def paper(i=1, **changes):
    return {"candidate_id": i, "source_db": "openalex", "source_id": f"EXAMPLE_{i}",
            "source_url": f"https://example.org/work/{i}", "source_validation_status": "verified",
            "year": 2029, "doi": f"10.0000/example.{i}", "title": "Synthetic model",
            "authors": ["Alice Example", "Wren Al"], "publication_type": "peer_reviewed",
            "match_evidence": MATCH.copy(), **changes}


def early(**changes):
    return dict(paper(2, year=2028, publication_type="preprint", source_db="biorxiv",
                      preprint_date="2028-08-14", preprint_date_source_url=PAGE,
                      published_doi=paper()["doi"]), **changes)


def work(*rows):
    item, = curate(LAB, rows, [])
    return item


class PublicationReliability(unittest.TestCase):
    def test_namesakes_and_contradictory_duplicates(self):
        for names in (["W. Al"], ["Wren Al", "Wren Al"], ["Alice Example"]):
            self.assertEqual(work(paper(authors=names))["match_tier"], "ambiguous")
        self.assertEqual(work(paper(authors=["Al, Wren"]))["match_tier"], "confirmed")
        for field in ("pi_name_match", "orcid_match", "author_id_match"):
            other = paper(2, source_db="pubmed", doi="https://doi.org/10.0000/EXAMPLE.1")
            other["match_evidence"][field] = False
            for rows in permutations([paper(), other]):
                self.assertEqual(work(*rows)["match_tier"], "rejected")
        self.assertEqual(len(curate(LAB, [paper(), paper(2)], [])), 2)

    def test_team_credit_requires_a_single_complete_observation(self):
        row = paper(authors=["Alice Example"], team_only=True, reviewed=True, lab_contribution="collaboration",
                    research_stage="current_lab", match_evidence={
                        "authors_complete": True, "pi_name_match": False, "team_contribution_url": PAGE,
                        "team_contribution_quote": "Example Lab supplied the synthetic data."})
        item = work(row)
        self.assertTrue(item["team_only"])
        self.assertEqual(item["author_identity"], "rejected")
        self.assertNotIn("author_rank", item)
        for change in (dict(authors=["W. Al"]), dict(research_stage="postdoc"), dict(reviewed=False)):
            self.assertFalse(work(dict(row, **change)).get("team_only"))
        a = dict(row, match_evidence=dict(row["match_evidence"], team_contribution_quote=""))
        b = dict(row, candidate_id=2, source_db="pubmed", reviewed=False)
        self.assertFalse(work(a, b).get("team_only"))

    def test_only_verified_same_version_credits_apply(self):
        main = paper(match_evidence=dict(MATCH, author_roles=["equal_contribution"]))
        self.assertEqual(work(main)["author_roles"], ["equal_contribution"])
        other = paper(3, doi=main["doi"], match_evidence=dict(MATCH, co_first_author=True))
        unchecked = paper(4, doi=main["doi"], source_validation_status="unverified",
                          match_evidence=dict(MATCH, corresponding_author=True))
        row = work(main, other, unchecked, early(match_evidence=dict(MATCH, co_corresponding_author=True)))
        self.assertEqual(row["author_rank"], 2)
        self.assertEqual(set(row["author_roles"]), {"equal_contribution", "co_first"})
        for change in (dict(author_rank=1), dict(equal_contribution=False), dict(author_roles=["led"])):
            with self.assertRaises(ValueError):
                work(main, dict(other, match_evidence=dict(MATCH, **change)))

    def test_linked_versions_keep_their_own_attribution_and_text(self):
        old = early(abstract="Earlier result", lab_contribution="led", resources=[RESOURCE])
        duplicate = early(candidate_id=3, source_id="EXAMPLE_3", published_doi=None)
        for order in permutations([paper(), old, duplicate]):
            item = work(*order)
            self.assertEqual(item["work_id"], "doi:" + paper()["doi"])
            self.assertEqual(item["preprint_date"], "2028-08-14")
            self.assertEqual(item["match_tier"], "ambiguous")
            self.assertEqual(item["resources"][0]["version_id"], "doi:" + old["doi"])
            self.assertNotIn("abstract", item)
        self.assertEqual(work(paper(lab_contribution="co_led"), old)["match_tier"], "confirmed")
        for rows in ([paper(), early(doi=paper()["doi"])], [paper(preprint_doi=paper(4)["doi"]), old],
                     [early(resources=[dict(RESOURCE, version="peer_reviewed")])],
                     [early(resources=[dict(RESOURCE, url="https://example.org/?token=MOCK")])]):
            with self.assertRaises(ValueError):
                work(*rows)

    def test_date_precision_and_previous_appointments(self):
        for when, tier in (("2028-08-14", "historical"), ("2028-08-15", "confirmed"), ("2028-08", "ambiguous")):
            self.assertEqual(work(paper(year=2028, online_date=when))["match_tier"], tier)
        for stage in ("phd", "postdoc", "previous_lab"):
            self.assertEqual(work(paper(research_stage=stage))["match_tier"], "historical")
        for change in (dict(year=2032), dict(online_date="2031-01-02"), dict(preprint_date="2028-02-30")):
            with self.assertRaises(ValueError):
                work(paper(**change))

    def test_source_mismatch_and_notices_override_positive_records(self):
        self.assertEqual(work(paper(source_validation_status="unverified"))["match_tier"], "ambiguous")
        row = paper(2, doi=paper()["doi"], source_validation_status="mismatch")
        self.assertNotIn("source_url", work(paper(), row))
        with self.assertRaises(ValueError):
            work(paper(source_url="https://doi.org/10.0000/other"))
        for kind in ("withdrawn", "retracted", "correction_pending", "corrected"):
            notice = dict(kind=kind, date="2030-02-01", source_url=PAGE)
            result = work(paper(), paper(2, doi=paper()["doi"], publication_notice=notice))
            self.assertEqual(result["match_tier"], "confirmed" if kind == "corrected" else "rejected")
        with self.assertRaises(ValueError):
            work(paper(publication_notice=dict(notice, date="2032-01-01")))

    def test_search_scope_provenance_and_raw_counts(self):
        attempt = dict(source="openalex", scope="work", run_id="new", search_id="lookup", accessed=LAB["as_of"],
                       channel="mcp", access_mode="authorized", outcome="success", result_count=2)
        rows = [paper(i, run_id="new", search_id="lookup", doi=paper()["doi"]) for i in (1, 2)]
        empty = dict(attempt, scope="author", search_id="all", outcome="no_results", result_count=0, scope_complete=True)
        self.assertEqual(len(curate(LAB, rows, [attempt, empty])), 1)
        for change in (dict(scope="invalid"), dict(result_count=1), dict(accessed="2031-01-02"),
                       dict(run_id="old"), dict(source="other"), dict(access_mode="unknown"),
                       dict(scope_complete=True, rate_limit_state={"failure_reason": "timeout"})):
            with self.assertRaises(ValueError):
                curate(LAB, rows, [dict(attempt, **change)])
        for log in ([], [attempt, attempt], [attempt, dict(empty, scope_complete=False)]):
            with self.assertRaises(ValueError):
                curate(LAB, rows, log)
