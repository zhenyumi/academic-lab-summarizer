"""Check version-specific PI credits using fictional bylines and reserved links."""
from itertools import permutations
import json
from pathlib import Path
import runpy
import tempfile
import unittest


MODULES = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules"
PUB = runpy.run_path(str(MODULES / "publications/scripts/run_publication_profile.py"))
VALIDATE = runpy.run_path(str(MODULES / "publications/scripts/validate_publication_profile_artifacts.py"))
SYN = runpy.run_path(str(MODULES / "synthesis/scripts/run_lab_profile_synthesis.py"))
LAB = dict(lab_id="sample", lab_name="Example Group", institution="Example Institute",
           lab_url="https://example.org/group", as_of="2030-01-01", pi_name="Example Author")


def paper(i=1, **evidence):
    return dict(candidate_id=i, source_id=f"EXAMPLE_{i}", source_db="openalex",
                source_url=f"https://example.org/works/{i}", doi=f"10.0000/sample.{i}",
                year=2029, title=f"Simulated patterns {i}", publication_type="peer_reviewed",
                authors=["First Example", LAB["pi_name"], "Last Example"],
                match_evidence=dict(pi_name_match=True, affiliation_match="confirmed",
                                    topic_overlap=True, **evidence))


def curate(*rows):
    merged, _ = PUB["deduplicate_candidates"](rows)
    return PUB["build_curated_and_themes"](merged, [], LAB, source_rows=rows)[0]["publications"]


class Authorship(unittest.TestCase):
    def test_shared_first_preserves_second_byline_place_and_separate_credits(self):
        pub, = curate(paper(author_position="co_first", equal_contribution=True, co_corresponding_author=True))
        self.assertEqual(pub["author_position"], "co_first")
        self.assertEqual(pub["author_rank"], 2)
        self.assertEqual(pub["author_roles"], ["co_first", "equal_contribution", "co_corresponding"])
        self.assertTrue(pub["corresponding_author"])
        self.assertEqual(pub["lab_contribution"], "unknown")

    def test_equal_credit_does_not_imply_shared_first_or_leadership(self):
        pub, = curate(paper(author_roles=["equal_contribution"]))
        self.assertEqual(pub["author_position"], "middle")
        self.assertEqual(pub["author_roles"], ["equal_contribution"])
        self.assertIsNone(pub["corresponding_author"])
        self.assertFalse(pub["pi_is_senior_author"])
        self.assertEqual(pub["lab_contribution"], "unknown")

    def test_union_of_supported_same_version_roles_survives_mixed_sources(self):
        main = paper(author_position="middle")
        note = dict(paper(2, author_position="co_first"), source_db="pubmed",
                    doi=main["doi"], corresponding_author=True)
        unchecked = dict(paper(3, author_roles=["equal_contribution"]), doi=main["doi"],
                         source_validation_status="unverified")
        early = dict(paper(4, author_roles=["co_corresponding"]), publication_type="preprint",
                     published_doi=main["doi"], authors=[LAB["pi_name"], "First Example"])
        for rows in permutations([main, note, unchecked, early]):
            pub, = curate(*rows)
            self.assertEqual(pub["author_roles"], ["co_first", "corresponding"])
            self.assertEqual(pub["author_position"], "co_first")
            self.assertEqual(pub["author_rank"], 2)
            self.assertTrue(pub["corresponding_author"])
            self.assertIsNone(pub["co_corresponding_author"])
        self.assertNotIn("author_roles", main["match_evidence"])

    def test_no_rank_from_truncated_list_or_credits_for_unverified_identity(self):
        pub, = curate(paper(authors_truncated=True, author_position="co_first"))
        self.assertNotIn("author_rank", pub)
        self.assertEqual(pub["author_roles"], ["co_first"])
        for row in (dict(paper(author_position="co_first"), authors=["Example A."]),
                    dict(paper(author_roles=["corresponding"]), source_validation_status="unverified")):
            pub, = curate(row)
            self.assertNotIn("author_roles", pub)
            self.assertNotIn("author_rank", pub)
            self.assertIsNone(pub["corresponding_author"])

    def test_reject_bad_rank_and_unknown_roles(self):
        for value in (True, -1, 3, "2"):
            with self.subTest(rank=value), self.assertRaisesRegex(ValueError, "author_rank"):
                curate(paper(author_rank=value))
        for roles in ("co_first", ["led"], [{}]):
            with self.subTest(roles=roles), self.assertRaisesRegex(ValueError, "author_roles"):
                curate(paper(author_roles=roles))

    def test_conflicting_explicit_credits_and_rank_need_review(self):
        main = paper(author_rank=2, co_corresponding_author=True)
        for evidence in (dict(author_rank=1), dict(corresponding_author=False)):
            other = dict(paper(2, **evidence), doi=main["doi"])
            with self.subTest(evidence=evidence), self.assertRaisesRegex(ValueError, "Conflicting"):
                curate(main, other)

    def test_replay_rejects_changed_roles_and_accepts_legacy_without_new_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            source = out / "lab_summary_input.json"
            source.write_text(json.dumps(LAB))
            (out / "publication_candidates.jsonl").write_text(json.dumps(paper(corresponding_author=True)))
            PUB["run"](source, out)
            validate = VALIDATE["validate_dir"]
            self.assertEqual(validate(out), [])
            curated = out / "publications.curated.json"
            data = json.loads(curated.read_text())
            pub = data["publications"][0]
            pub["author_roles"] = ["co_first"]
            curated.write_text(json.dumps(data))
            self.assertIn("unsupported author_roles", str(validate(out)))
            del pub["author_roles"], pub["author_rank"]
            curated.write_text(json.dumps(data))
            errors = str(validate(out))
            self.assertIn("unsupported author_roles", errors)
            self.assertIn("unsupported author_rank", errors)
            del data["authorship_version"]
            curated.write_text(json.dumps(data))
            self.assertEqual(validate(out), [])

    def test_current_and_earlier_works_show_same_localized_credits(self):
        credits = dict(author_rank=2, author_roles=["co_first", "equal_contribution", "co_corresponding"])
        works = curate(paper(**credits), dict(paper(2, **credits), research_stage="postdoc"))
        for lang, labels in (("en", ("Co-first author", "Equal contribution", "Co-corresponding author",
                                     "Byline position 2")),
                             ("zh", ("共同第一作者", "同等贡献", "共同通讯作者", "署名第 2 位"))):
            _, _, profile = SYN["derive_profile"](
                dict(LAB, report_language=lang), [], {"publications": works}, [], {}, as_of=LAB["as_of"],
                discipline=None, funding_records=None, publication_audit={}, plan={}, reading_layout=3)
            current, = profile["important_publications"]
            details = dict(SYN["_READING"]["publication_rows"](current, lang))
            prior = SYN["_FORMAT"]["sections"](profile, [])["career"][1][0][1]
            for label in labels:
                self.assertIn(label, details["PI 署名" if lang == "zh" else "PI authorship"])
                self.assertIn(label, prior)
            self.assertEqual(profile["publication_trajectory"]["total_confirmed_likely"], 1)


if __name__ == "__main__":
    unittest.main()
