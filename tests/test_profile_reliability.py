"""Offline regression cases for a fictional team and fabricated source records."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules/synthesis/scripts/run_lab_profile_synthesis.py"
SPEC = importlib.util.spec_from_file_location("profile_runner", SCRIPT)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


def site(eid, kind, snippet, **extra):
    return dict(evidence_id=eid, claim_type=kind, snippet=snippet, source_url=f"https://example.org/page/{eid}",
                extraction_status="extracted", evidence_quality="profile_snippet", **extra)


def award(**overrides):
    rec = dict(record_id=1, source_db="other", source_url="https://example.org/awards/x",
               funding_type="government_grant", award_id="TEST-X", funder="Example Funder",
               title="Synthetic test", pi_role="Co-I", start_date="2023", end_date="2027", status="active")
    return {**rec, **overrides}


def funding(records, site_rows=None, curated=None):
    return runner.build_funding_summary(site_rows or [], curated or {}, records, 2026, as_of="2026-02-11")


class TestCareerAndContribution(unittest.TestCase):
    def test_career_preserves_parallel_appointments_and_partial_precision(self):
        one = site(1, "pi_info", "Postdoctoral training in Example Mentor's group.",
                   career_event=dict(stage="postdoc", institution="Test University", mentor="Example Mentor",
                                     end="2021", focus="Synthetic materials"))
        rows = [
            site(3, "pi_info", "Visiting appointment.", career_event=dict(stage="visiting", start="2021-10")),
            one, {**one, "evidence_id": 2},
            site(4, "pi_info", "Assistant Professor.", career_event=dict(stage="current_lab", start="2021-11-15")),
        ]
        result = runner.extract_pi_career(rows)
        self.assertEqual(len(result), 3)
        self.assertEqual([x["start"] for x in result], ["", "2021-10", "2021-11-15"])
        self.assertEqual(result[0]["end"], "2021")
        self.assertEqual(result[0]["mentor"], "Example Mentor")
        self.assertEqual(result[0]["evidence_refs"], ["site:1", "site:2"])

    def test_unsupported_mentor_and_conflicting_dates(self):
        for statement in ("Coauthored with Example Mentor.", "Never supervised by Example Mentor.",
                          "Supervised by Example Mentorname."):
            ev = site(1, "pi_info", statement,
                      career_event=dict(stage="phd", mentor="Example Mentor", start="2023-02", end="2021"))
            event = runner.extract_pi_career([ev])[0]
            self.assertEqual(event["mentor"], "")
            self.assertEqual(len(event["issues"]), 2)

    def test_old_roles_and_sections_do_not_describe_present_group(self):
        past = site(1, "pi_info", "Professor Example Person uses confocal microscopy.",
                    career_event={"stage": "phd"})
        old_section = site(2, "research_direction", "Prior mouse work.", section_path=["Research", "Past Research"])
        current = site(3, "research_direction", "We develop software.")
        rows = [past, old_section, current]
        self.assertEqual(runner.extract_research_summary(rows), "We develop software.")
        self.assertEqual(runner.extract_pi_details(rows)["pi_title"], "")
        self.assertEqual(runner.extract_methods_and_models(rows, {})["items"], [])

    def test_former_and_cross_stage_work_do_not_inflate_current_group(self):
        base = dict(author_identity="confirmed", year=2024, title="Test paper",
                    source_url="https://example.org/test", match_tier="confirmed")
        rows = [
            dict(base, candidate_id=1, research_stage="postdoc", pi_is_senior_author=True),
            dict(base, candidate_id=2, research_stage="cross_stage", lab_contribution="unknown"),
            dict(base, candidate_id=3, research_stage="cross_stage", lab_contribution="co_led",
                 corresponding_author=True),
            dict(base, candidate_id=4, research_stage="current_lab", authors=["A Test", "Earlier Paper"]),
            dict(base, candidate_id=5, research_stage="current_lab", lab_contribution="collaboration",
                 year=2025, publication_type="preprint"),
        ]
        themes = {"research_themes": [{"name": "Test topic", "supporting_publications": [1, 3]}]}
        data = runner.extract_publication_trajectory({"publications": rows}, "Example Li", 2026, themes)
        self.assertEqual(data["senior_author_count"], 1)
        self.assertEqual(data["yearly_counts"], {"2024": 2, "2025": 1})
        self.assertEqual(data["recent_preprints_count"], 1)
        self.assertEqual(data["contribution_counts"]["co_led"], 1)
        self.assertEqual(data["evolution"][0]["themes"], ["Test topic"])
        self.assertEqual(data["evolution"][0]["evidence_refs"], ["pub:3", "pub:4"])
        self.assertEqual([p["candidate_id"] for p in data["prior_work"]], [1, 2, 3])

    def test_new_group_has_public_plans_without_published_results(self):
        rows = [site(1, "research_direction", "We plan to study engineering design."),
                site(2, "pi_info", "First appointment.", career_event=dict(stage="first_independent", start="2026"))]
        result = runner.build_lab_summary_assessment("test", {}, rows, {}, {}, as_of="2026-02-11")
        dims = {d["dimension"]: d for d in result["dimensions"]}
        self.assertEqual(dims["research_focus"]["status"], "partial")
        self.assertEqual(dims["lab_activity_and_trajectory"]["evidence_refs"], ["site:2"])
        self.assertEqual(dims["publication_profile"]["status"], "unavailable")


class TestTeamAndMethods(unittest.TestCase):
    def test_titles_are_not_degrees_and_people_are_not_snippets(self):
        staff = site(1, "lab_member", "Example Alpha – Staff Scientist, PhD")
        rows = [
            staff, {**staff, "evidence_id": 2, "source_url": "https://example.org/people"},
            site(3, "lab_member", "Example Beta, Undergraduate Student"),
            site(4, "lab_member", "Example Gamma, PhD"),
            site(5, "lab_member", "Example Delta, Ph.D. student"),
            site(6, "lab_member", "Example Epsilon, Postdoc"),
        ]
        team = runner.extract_team_summary(rows)
        self.assertEqual(team["total_current_observed"], 5)
        for key in ("research_staff", "undergrads_masters", "other_members", "phd_students", "postdocs"):
            self.assertEqual(team[key], 1)
        self.assertEqual(team["members"][0]["evidence_refs"], ["site:1", "site:2"])

    def test_alumni_and_current_status_conflicts(self):
        person = dict(name="Test One", role="Postdoc", profile_url="https://example.org/one")
        rows = [
            site(1, "lab_member", "Test One", person=person),
            site(2, "alumni", "Test One", person=person),
            site(3, "alumni", "Test Two, now at Example College", person=dict(name="Test Two", destination="Example College")),
            site(4, "alumni", "Test Two, postdoc"),
            site(5, "alumni", "Test Three, staff scientist"),
        ]
        team = runner.extract_team_summary(rows)
        self.assertEqual(team["total_current_observed"], 0)
        self.assertEqual(len(team["unresolved_people"]), 1)
        self.assertEqual(team["alumni_count"], 2)
        self.assertEqual(team["alumni_destinations_known"], 1)

    def test_duplicate_names_distinct_profiles_and_unresolved_role(self):
        rows = [
            site(1, "lab_member", "Example Name, Postdoc",
                 person=dict(name="Example Name", role="Postdoc", profile_url="https://example.org/001/")),
            site(2, "lab_member", "Example Name, PhD student",
                 person=dict(name="Example Name", role="PhD student", profile_url="https://example.org/002")),
            site(3, "lab_member", "Example Name, Postdoc"),
            site(4, "lab_member", "Staff Scientist, PhD"),
        ]
        team = runner.extract_team_summary(rows)
        self.assertEqual(team["total_current_observed"], 2)
        self.assertEqual(team["phd_students"], 1)
        self.assertEqual(team["postdocs"], 1)

    def test_technique_mentions_are_candidates_only(self):
        rows = [site(1, "research_direction", "We used bulk RNA-seq, microscopy and AAV for delivery.")]
        methods = runner.extract_methods_and_models(rows, {})
        self.assertEqual({i["name"] for i in methods["items"]}, {"Bulk RNA-seq", "Microscopy", "AAV"})
        self.assertEqual(methods["core_techniques"], [])
        self.assertFalse(any(i["verified"] for i in methods["items"]))

    def test_exact_quotes_and_ownership_required_for_internal_capability(self):
        review = dict(name="Model evaluation", quote="We evaluate models.", kind="technique",
                      ownership="in_house", verified=True)
        rows = [site(1, "research_direction", "We evaluate models. We never perform simulations.",
                     methods=[review, dict(review, name="Simulation", quote="We never perform simulations."),
                              dict(review, name="Invention", quote="An unsupported extract.")])]
        paper = dict(candidate_id=12, match_tier="confirmed", abstract="Core facility performed imaging.",
                     methods=[dict(review, name="Imaging", quote="Core facility performed imaging.", ownership="facility")])
        methods = runner.extract_methods_and_models(rows, {"publications": [paper]})
        self.assertEqual(methods["core_techniques"], ["Model evaluation"])
        self.assertEqual(methods["items"][-1]["ownership"], "facility")
        self.assertEqual(methods["items"][-1]["evidence_refs"], ["pub:12"])
        self.assertNotIn("Invention", {i["name"] for i in methods["items"]})


class TestFunding(unittest.TestCase):
    def test_same_award_has_one_timeline_entry_and_retains_both_sources(self):
        rows = [award(), award(record_id=2, source_url="https://example.org/other/x")]
        data = funding(rows)
        self.assertEqual(data["active_count"], 1)
        self.assertEqual(data["active_grants"][0]["record_ids"], [1, 2])
        self.assertEqual(data["timeline"][0]["pi_role"], "Co-I")
        summary = runner.build_lab_summary_assessment("test", {}, [], {}, {}, funding_records=rows, as_of="2026-02-11")
        self.assertEqual(len(summary["dimensions"][-1]["funding_sources"]), 2)

    def test_unverified_or_conflicting_status_is_quarantined(self):
        for changes in (
            dict(end_date="2020"), dict(start_date="2027"), dict(status="unknown"),
            dict(end_date="2026"), dict(end_date="2026-02-10"), dict(end_date=""),
            dict(end_date="invalid"), dict(source_url=""), dict(pi_match=False),
            dict(funding_type="publication_acknowledgment"),
        ):
            with self.subTest(changes=changes):
                data = funding([award(**changes)])
                self.assertEqual(data["active_count"], 0)
                self.assertEqual(data["historical_count"], 0)
                self.assertTrue(data["unknown_grants"][0]["issues"])
        self.assertEqual(funding([award(end_date="2026-02-11")])["active_count"], 1)
        self.assertEqual(funding([award(end_date="", status_verified=True)])["active_count"], 1)
        self.assertEqual(funding([award(end_date="2024", status="historical")])["historical_count"], 1)
        self.assertEqual(funding([award(), award(record_id=2, status="historical")])["active_count"], 0)

    def test_explicit_renewals_and_inconsistent_dates(self):
        rows = [award(cycle_id="A"), award(record_id=2, cycle_id="B", start_date="2017",
                                         end_date="2022", status="historical")]
        data = funding(rows)
        self.assertEqual([r["status"] for r in data["timeline"]], ["historical", "active"])
        rows = [award(), award(record_id=2, end_date="2029")]
        data = funding(rows)
        self.assertEqual(data["active_count"], 0)
        self.assertEqual(len(data["unknown_grants"][0]["observations"]), 2)

    def test_funding_gaps_and_acknowledgments_are_distinct(self):
        weak = site(1, "other", "Funding information")
        weak.update(evidence_quality="none", extraction_status="unavailable")
        self.assertFalse(funding(None, [weak])["has_any_funding"])
        self.assertIsNone(funding(None)["active_count"])
        self.assertEqual(funding([])["coverage"], "no_results")
        paper = dict(candidate_id=1, year=2026, match_tier="likely", funding_acknowledgments=["Test Agency"])
        data = funding([], curated={"publications": [paper]})
        self.assertEqual(data["active_count"], 0)
        self.assertEqual(data["publication_acknowledged_funders"][0]["pub_refs"], ["pub:1"])
        data = funding([award(funding_type="industry_partnership")])
        self.assertEqual(data["active_count"], 0)
        self.assertEqual(data["non_grant_count"], 1)


if __name__ == "__main__":
    unittest.main()
