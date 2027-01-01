"""Fictional notices and funding records. No live queries or external credentials."""
from pathlib import Path
import runpy
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules/synthesis/scripts"
RUN = runpy.run_path(str(SCRIPTS / "run_lab_profile_synthesis.py"))
SECTIONS = RUN["_FORMAT"]["sections"]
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
    return RUN["build_position_signals"](list(rows), "sample", as_of)


class Recruitment(unittest.TestCase):
    def test_split_notice_is_stable_and_contract_duration_is_not_a_deadline(self):
        rows = [
            notice(1, "Two research posts available.", "detail", review={"original_count": 2}),
            notice(2, "Rolling review until filled.", "rolling"),
            notice(3, "Initial contract of one year.", "detail", review={"contract_term": "one year"}),
        ]
        data = signals(*rows)
        self.assertEqual(data, signals(*reversed(rows)))
        self.assertEqual(len(data["signals"]), 1)
        signal = data["signals"][0]
        self.assertEqual(signal["application_status"], "rolling")
        self.assertEqual(signal["notice_status"], "documented")
        self.assertEqual(signal["original_count"], 2)
        self.assertIsNone(signal["remaining_count"])
        self.assertEqual(signal["application_deadline"], "")
        self.assertEqual(signal["evidence_refs"], ["site:1", "site:2", "site:3"])
        self.assertIn("Originally advertised 2", data["summary"])
        self.assertIn("Remaining places unverified", data["summary"])
        self.assertIn("原招 2 人", data["summary_zh"])
        self.assertIn("余缺未核实", data["summary_zh"])
        rendered = str(SECTIONS({}, data["signals"])["positions"])
        self.assertIn("Contract term — one year", rendered)
        self.assertIn("site:3", rendered)

    def test_public_route_live_verification_and_direct_remaining_evidence(self):
        first = notice(1, "Applications are open.", "accepting", last_verified_date=TODAY)
        route = notice(2, "Apply via portal by 2030-04-01.", "detail",
                       application_method="via portal", application_deadline="2030-04-01")
        count = notice(3, "One place remains.", "detail", review={"remaining_count": 1},
                       last_verified_date=TODAY)
        current = signals(first, route, count)["signals"][0]
        self.assertEqual(current["application_status"], "accepting")
        self.assertEqual(current["remaining_count"], 1)
        self.assertIn("via portal", current["details"])
        self.assertIsNone(signals(first, route)["signals"][0]["remaining_count"])
        for missing in ([first, count], [first, route, count]):
            stale = signals(*missing, as_of="2030-03-02")["signals"][0]
            self.assertIsNone(stale["remaining_count"])
            self.assertNotEqual(stale["application_status"], "accepting")
        self.assertEqual(signals(first, count)["signals"][0]["application_status"], "unknown")
        self.assertEqual(signals(accepting(), as_of="2030-04-02")["signals"][0]["application_status"], "expired")

    def test_review_scope_legacy_keywords_and_conditions_do_not_confirm_vacancies(self):
        bare = accepting()
        bare.pop("notice_review")
        snippet = accepting()
        snippet["notice_review"]["scope"] = "snippet"
        for row in (bare, snippet, accepting(extraction_status="partial"), accepting(evidence_quality="link_text_only")):
            signal = signals(row)["signals"][0]
            self.assertEqual(signal["application_status"], "unknown")
            self.assertIsNone(signal["remaining_count"])
        condition = notice(2, "Requires own funding.", "conditional", funding_requirement="own funding")
        data = signals(accepting(), condition)
        self.assertIn("own funding", data["summary"])
        self.assertEqual(data["signals"][0]["application_status"], "conditional")
        invite = notice(3, "欢迎长期咨询。", "invitation", position_category="other")
        self.assertEqual(signals(invite)["overall_position_signal"], "generic_recruitment")

    def test_versions_role_specific_closures_and_unresolved_identity(self):
        closed = notice(2, "Both posts filled.", "filled", posted_date="2030-02-01",
                        source_url="https://example.org/update")
        other = accepting(evidence_id=3, position_category="technician")
        for rows in ((accepting(), closed, other), (other, closed, accepting())):
            data = signals(*rows)
            self.assertEqual(data["postdoc_position_signal"], "closed_or_past")
            self.assertEqual(data["overall_position_signal"], "confirmed_opening")
            postdoc = next(s for s in data["signals"] if s["position_category"] == "postdoc")
            self.assertEqual(postdoc["application_status"], "filled")
            self.assertEqual(postdoc["prior_observations"][0]["evidence_refs"], ["site:1"])
            self.assertNotIn("via portal", postdoc["details"])
        second = notice(2, "No longer accepting applications.", "closed", position_id="")
        ambiguous = signals(accepting(position_id=""), second)
        self.assertEqual(len(ambiguous["signals"]), 2)
        self.assertEqual(ambiguous["postdoc_position_signal"], "unknown")
        conflict = signals(accepting(), dict(closed, posted_date="2030-01-01"))
        self.assertEqual(conflict["postdoc_position_signal"], "unknown")

    def test_reposts_are_evidence_not_extra_jobs_or_reopenings(self):
        anonymous = accepting(position_id="")
        mirror = dict(anonymous, evidence_id=2, source_url="https://example.org/mirror")
        data = signals(mirror, anonymous)
        self.assertEqual(len(data["signals"]), 1)
        self.assertEqual(signals(anonymous)["summary"], data["summary"])
        self.assertEqual(data["signals"][0]["evidence_refs"], ["site:1", "site:2"])
        closed = notice(3, "Recruitment ended.", "closed", posted_date="2030-02-01")
        repost = dict(accepting(), evidence_id=4, source_url="https://example.org/mirror")
        self.assertEqual(signals(repost, closed, accepting())["signals"][0]["application_status"], "closed")
        disputed = notice(2, "Apply by 2030-04-02.", "detail", application_deadline="2030-04-02")
        result = signals(disputed, accepting())
        self.assertEqual(result["signals"][0]["application_status"], "unknown")
        self.assertEqual(result["signals"][0]["application_deadline"], "")

    def test_numbers_terms_and_identity_must_be_supported(self):
        for row in (
            notice(1, "One year contract.", "detail", review={"original_count": 1}),
            notice(1, "Two posts.", "detail", review={"original_count": True}),
            notice(1, "Two posts.", "detail", review={"remaining_count": 3}),
            notice(1, "Two posts.", "detail", review={"remaining_count": 2, "original_count": 2}),
            notice(1, "Apply by March 2, 2030.", "detail", review={"original_count": 2}),
            accepting(last_verified_date="2029-12-05"),
            notice(1, "Two posts.", "detail", review={"basis": "Three posts."}),
            notice(1, "Two posts.", "detail", review={"contract_term": "five years"}),
            accepting(lab_id="foreign"), accepting(application_method="uncited route"),
            accepting(application_deadline="2030-05-01"),
        ):
            with self.assertRaises(ValueError):
                signals(row)
        with self.assertRaises(ValueError):
            signals(accepting(), accepting())


def award(i=1, **fields):
    return {"lab_id": "sample", "record_id": i, "source_db": "example", "award_id": f"A-{i}",
            "source_url": f"https://example.org/awards/{i}", "status": "active", "pi_role": "PI",
            "funder": "Example Fund", "start_date": "2029", "end_date": "2031",
            "funding_type": "government_grant", **fields}


def search(outcome, source="example", **kwargs):
    return {"source": source, "outcome": outcome, "checked_date": TODAY, "window": [2028, 2030], **kwargs}


def funding(records=None, rows=None):
    return RUN["build_funding_summary"]([], {}, records, 2030, TODAY, rows, lab_id="sample")


class Funding(unittest.TestCase):
    def test_zero_paper_profile_brief_and_report_preserve_review_qualifications(self):
        inp = dict(lab_id="sample", lab_name="Sample group", institution="Example Institute",
                   pi_name="Example PI", lab_url="https://example.org", report_language="zh")
        site = [accepting()]
        rows = [search("records"), search("privacy_skipped", "other")]
        positions, assessment, profile = RUN["derive_profile"](
            inp, site, {}, [], {}, as_of=TODAY, discipline=None, funding_records=[award()],
            publication_audit={}, plan={}, funding_search_log=rows)
        brief = {item["label"]: item["text"] for item in profile["brief"]}
        self.assertEqual(profile["position_summary"], brief["招聘"])
        self.assertIn("余缺未核实", brief["招聘"])
        self.assertIn("检索覆盖不完整", brief["经费"])
        report = RUN["build_report"]("Sample", "PI", "Example Institute", {}, {},
                                     positions, assessment, profile, site)
        self.assertIn(brief["招聘"], report)
        self.assertIn(brief["经费"], report)
        self.assertIn("https://example.org/awards/1", report)

    def test_counts_and_scope_have_independent_support(self):
        records = [award(i) for i in range(1, 4)]
        log = [search("records", record_ids=[1, 2, 3]), search("rate_limited", "additional")]
        data = funding(records, log)
        self.assertEqual(3, data["active_count"])
        self.assertEqual("partial", data["search_coverage"])
        self.assertIn("3 active", data["summary"])
        self.assertIn("核实在研项目 3 项", data["summary_zh"])
        self.assertIn("incomplete", data["summary"])
        self.assertIn("rate limited", str(SECTIONS({"funding_summary": data}, [])["funding"]))
        self.assertEqual("complete", funding(records, log[:1])["search_coverage"])
        self.assertEqual("unverified", funding(records)["search_coverage"])
        self.assertEqual("partial", funding(records, [search("records", record_ids=[1])])["search_coverage"])

    def test_only_a_scoped_success_can_support_a_no_matches_statement(self):
        for rows in ([search("privacy_skipped")], [search("not_searched")], [search("failed")],
                     [{"source": "example", "outcome": "no_results"}]):
            data = funding([], rows)
            self.assertIsNone(data["active_count"])
            self.assertNotIn("No matches", data["summary"])
        scoped = funding([], [search("no_results")])
        self.assertEqual("complete", scoped["search_coverage"])
        self.assertEqual(0, scoped["active_count"])
        self.assertIn("No matches in the listed sources and time windows", scoped["summary"])
        self.assertNotIn("No matches", funding([])["summary"])

    def test_legacy_rows_receive_no_invented_source_id_and_conflicts_limit_coverage(self):
        record = award()
        record.pop("record_id")
        rows = [search("records"), search("no_results")]
        data = funding([record], rows)
        self.assertEqual([], data["timeline"][0]["record_ids"])
        self.assertEqual("partial", data["search_coverage"])
        self.assertEqual(data, funding([record], reversed(rows)))

    def test_history_and_partner_credits_are_not_current_pi_awards(self):
        rows = [award(pi_role="Partner"), award(2, pi_match="unknown"), award(3, pi_role="Unknown"),
                award(4, status="historical", end_date="2029"), award(5, funding_type="publication_acknowledgment"),
                award(6, status_verified=True, last_verified_date="2029-08-01", end_date="")]
        data = funding(rows)
        self.assertEqual(0, data["active_count"])
        self.assertEqual(1, data["historical_count"])
        self.assertEqual(5, len(data["unknown_grants"]))
        self.assertIn("Current awards remain unverified", data["summary"])

    def test_log_cannot_invent_links_or_retain_diagnostics(self):
        for row in (search("records", record_ids=[2]), search("no_results", record_ids=[1]),
                    search("failed", error="SYNTHETIC_SENTINEL"), search("failed", lab_id="foreign"),
                    search("failed", checked_date="2030-02-31"), search("records", checked_date="2031-01-01"),
                    search("failed", window=[2030, 2025]), search("failed", source="https://example.org/?q=1")):
            with self.assertRaises(ValueError) as caught:
                funding([award()], [row])
            self.assertNotIn("SYNTHETIC_SENTINEL", str(caught.exception))
        for records in ([award(), award()], [award(lab_id="foreign")]):
            with self.assertRaises(ValueError):
                funding(records)
