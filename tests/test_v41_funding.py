"""Exercise the fictional funding examples with alternate lookup routes offline."""
import json
from pathlib import Path
import re
import runpy
import unittest


MODULES = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules"
SUMMARY = runpy.run_path(str(MODULES / "synthesis/scripts/run_lab_profile_synthesis.py"))["build_funding_summary"]


class FundingRoutes(unittest.TestCase):
    def setUp(self):
        guide = (MODULES / "publications/references/sources/funding/README.md").read_text()
        record, log = re.findall(r"```jsonl?\n(.*?)\n```", guide, re.S)
        self.notice = json.loads(record)
        self.failed, self.found = map(json.loads, log.splitlines())

    def summary(self, *rows):
        return SUMMARY([], {}, [self.notice], 2030, "2030-01-15", rows)

    def test_institutional_notice_supports_the_award_but_not_registry_coverage(self):
        result = self.summary(self.failed, self.found)
        self.assertEqual(result["search_coverage"], "partial")
        self.assertEqual(result["active_count"], 1)
        self.assertEqual(result["active_grants"][0]["source_urls"], [self.notice["source_url"]])
        self.assertCountEqual(result["sources"], [self.failed, self.found])
        del self.notice["pi_role"], self.notice["amount"]
        limited = self.summary(self.failed, self.found)
        self.assertFalse(limited["active_grants"])
        self.assertNotIn("amount", limited["unknown_grants"][0])
        self.assertIn("incomplete", limited["summary"])

    def test_new_foundation_and_duplicate_channels_preserve_one_record(self):
        self.notice["source_db"] = "example_foundation"
        web = dict(self.found, source="example_foundation", outcome="records")
        plugin = dict(web, channel="plugin", access_mode="authorized")
        result = self.summary(web, plugin)
        self.assertEqual(result["timeline"], self.summary(web)["timeline"])
        self.assertEqual(result["active_count"], 1)
        self.assertEqual(result["search_coverage"], "complete")
        self.assertEqual(self.summary(web, self.failed)["search_coverage"], "partial")

    def test_route_cannot_invent_coverage_or_relabel_records(self):
        for change in (dict(channel="https://example.org/SENTINEL"), dict(access_mode=None),
                       dict(outcome="records", record_ids=[]), dict(source=self.failed["source"])):
            with self.subTest(change=change), self.assertRaises(ValueError) as caught:
                self.summary(dict(self.found, **change))
            self.assertNotIn("SENTINEL", str(caught.exception))
