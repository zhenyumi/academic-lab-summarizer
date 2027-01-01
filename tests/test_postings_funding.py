"""Fictional notices and funding records. No live queries or external credentials."""
from pathlib import Path
import sys
import unittest

sys.path.append(str(Path(__file__).resolve().parents[1] / "academic-lab-summarizer/scripts"))
from investigation import summarize

TODAY = "2030-03-01"


def notice(eid, text, status, *, scope="full_notice", review=None, **fields):
    return {
        "lab_id": "sample", "evidence_id": eid, "claim_type": "position_signal",
        "source_url": "https://example.org/jobs", "snippet": text,
        "position_id": "JOB-7", "position_category": "postdoc", "posted_date": "2030-01-01",
        "evidence_quality": "profile_snippet", "extraction_status": "extracted",
        "notice_review": {"status": status, "scope": scope, "basis": text, **(review or {})},
        **fields,
    }


def accepting(**changes):
    return {**notice(1, "Applications are open. Apply via portal by 2030-04-01.", "accepting",
                     application_method="via portal", application_deadline="2030-04-01",
                     last_verified_date=TODAY), **changes}


def signals(*rows, as_of=TODAY):
    return summarize({"as_of": as_of}, rows, None, [])["positions"]


class Recruitment(unittest.TestCase):
    def test_one_notice_across_excerpts_and_mirrors(self):
        rows = [
            notice(1, "Two research posts available.", "detail", review={"original_count": 2}),
            notice(2, "Rolling review until filled.", "rolling"),
            notice(3, "Initial contract of one year.", "detail", review={"contract_term": "one year"}),
        ]
        rows.append(dict(rows[0], evidence_id=4, source_url="https://example.org/mirror"))
        job, = signals(*rows)
        self.assertEqual([job], signals(*reversed(rows)))
        self.assertEqual((job["status"], job["original_count"]), ("rolling", 2))
        self.assertEqual(len(job["refs"]), 4)
        self.assertNotIn("remaining_count", job)
        self.assertNotIn("application_deadline", job)

    def test_remaining_and_open_status_need_distinct_current_evidence(self):
        count = notice(2, "One place remains.", "detail", review={"remaining_count": 1},
                       last_verified_date=TODAY)
        job, = signals(accepting(), count)
        self.assertEqual((job["status"], job["remaining_count"]), ("accepting", 1))
        self.assertNotIn("remaining_count", signals(accepting())[0])
        for row in (accepting(extraction_status="partial"), accepting(last_verified_date="2030-02-28"),
                    accepting(notice_review=None), accepting(application_method=""), accepting(position_id="")):
            limited = signals(row, count)[0]
            self.assertEqual(limited["status"], "unknown")
            self.assertNotIn("remaining_count", limited)
        deadline = notice(1, "Apply by April 1, 2030.", "detail", application_deadline="2030-04-01")
        self.assertEqual(signals(deadline, as_of="2030-04-02")[0]["status"], "expired")

    def test_later_closure_only_supersedes_its_role(self):
        closed = notice(2, "Posts filled.", "filled", posted_date="2030-02-01")
        other = accepting(evidence_id=3, position_category="technician")
        jobs = signals(accepting(), closed, other)
        self.assertEqual(jobs, signals(other, closed, accepting()))
        self.assertEqual([(j["status"], j["refs"]) for j in jobs], [("filled", ["site:2"]), ("accepting", ["site:3"])])
        conflict, = signals(accepting(), dict(closed, posted_date="2030-01-01"))
        self.assertEqual(conflict["status"], "unknown")

    def test_dates_counts_and_quotes_need_support(self):
        for row in (
            notice(1, "Apply by March 2, 2030.", "detail", review={"original_count": 2}),
            notice(1, "Apply by 11 April 2030.", "detail", application_deadline="2030-04-01"),
            notice(1, "One year contract.", "detail", review={"original_count": 1}),
            notice(1, "Two posts.", "detail", review={"remaining_count": 2, "original_count": 2}),
            notice(1, "Two posts.", "detail", review={"basis": "Three posts."}),
            accepting(application_method="uncited route"), accepting(application_deadline="2030-05-01"),
            accepting(last_verified_date="2029-12-05"), accepting(posted_date="2030-02-31"),
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                signals(row)


def award(i=1, **fields):
    return {"lab_id": "sample", "record_id": i, "source_db": "example", "award_id": f"A-{i}",
            "source_url": f"https://example.org/awards/{i}", "status": "active", "pi_role": "PI",
            "funder": "Example Fund", "start_date": "2029", "end_date": "2031",
            "pi_match": True, "institution_match": True, "funding_type": "government_grant", **fields}


def search(outcome, source="example", **kwargs):
    return {"source": source, "outcome": outcome, "checked_date": TODAY, "window": [2028, 2030], **kwargs}


def funding(records=None, *log):
    return summarize({"as_of": TODAY}, [], records, log)


class Funding(unittest.TestCase):
    def test_merge_one_cycle_but_quarantine_conflicting_observations(self):
        a, b = award(), award(2, award_id="A-1", source_db="institution")
        item, = funding([a, b])["funding"]
        self.assertEqual((item["status"], item["refs"]), ("active", ["grant:1", "grant:2"]))
        item, = funding([a, dict(b, end_date="2032")])["funding"]
        self.assertEqual(item["status"], "unknown")
        self.assertNotIn("end_date", item)
        self.assertEqual(len(funding([a, dict(b, cycle_id="renewal")])["funding"]), 2)

    def test_dates_identity_and_role_limit_attribution(self):
        for changes in (dict(pi_role="Partner"), dict(pi_match=False), dict(institution_match=False),
                        dict(funding_type="publication_acknowledgment"), dict(start_date="2030"),
                        dict(end_date="2029"), dict(start_date=None), dict(end_date="2030"),
                        dict(end_date=None, status_verified=True, last_verified_date="2030-02-28")):
            with self.subTest(changes=changes):
                self.assertEqual(funding([award(**changes)])["funding"][0]["status"], "unknown")
        confirmed = award(end_date=None, status_verified=True, last_verified_date=TODAY)
        self.assertEqual(funding([confirmed])["funding"][0]["status"], "active")

    def test_search_coverage_is_independent_of_documented_awards(self):
        rows = [award()]
        found = search("records", record_ids=[1])
        failed = search("failed", source="registry")
        alternate = dict(found, channel="plugin", access_mode="authorized")
        self.assertEqual(funding(rows, found), funding(rows, found, alternate))
        self.assertEqual(funding(rows, found, failed)["funding_coverage"], "partial")
        self.assertEqual(funding()["funding_coverage"], "not_searched")
        self.assertEqual(funding([])["funding_coverage"], "unverified")
        self.assertEqual(funding([], search("no_results"))["funding_coverage"], "complete")
        old = search("no_results", checked_date="2030-02-28")
        self.assertEqual(funding([], old)["funding_coverage"], "partial")
        self.assertEqual(funding(rows, found, search("no_results"))["funding_coverage"], "partial")

    def test_reject_false_record_links_invalid_dates_and_private_diagnostics(self):
        for row in (search("records", record_ids=[2]), search("records", source="other", record_ids=[1]),
                    search("no_results", record_ids=[1]), search("failed", error="SENTINEL"),
                    search("failed", checked_date="2031-01-01"), search("failed", window=[2030, 2025])):
            with self.subTest(row=row), self.assertRaises(ValueError) as caught:
                funding([award()], row)
            self.assertNotIn("SENTINEL", str(caught.exception))
        with self.assertRaises(ValueError):
            funding([award(), award("1")])
