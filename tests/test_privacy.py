"""Fictional, offline checks for privacy at collection and delivery boundaries."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / "academic-lab-summarizer"
CLI = SKILL / "scripts/build_dossier.py"


class PublicQueries(unittest.TestCase):
    def test_guides_omit_automatic_identity_and_key_defaults(self):
        self.assertIn("## Privacy before every request", (SKILL / "SKILL.md").read_text())
        sources = SKILL / "modules/publications/references/sources"
        guides = [*sources.rglob("*.md"), *SKILL.glob("modules/*/guide.md")]
        self.assertTrue(guides)
        for doc in guides:
            with self.subTest(guide=doc.name):
                text = doc.read_text()
                self.assertIn("SKILL.md#privacy-before-every-request", text)
                self.assertNotRegex(text, r"(?i)(?:mailto|email|api[_-]?key)\s*=|\$\{?\w*API_KEY")
                for code in re.findall(chr(96)*3 + r"(?:bash|sh)\n(.*?)" + chr(96)*3, text, re.S):
                    self.assertNotRegex(code, r"(?m)^\s*curl\s+(?!-q\b)")
                    self.assertNotRegex(code, r"(?i)authorization:|x-api-key:|--cookie|--netrc|--user\b")
                    if doc.name in ("unpaywall.md", "pubmed.md"):
                        self.assertNotIn("curl ", code)


class PrivateInputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.folder = self.work / "lab_summaries/example-lab-001"
        self.reports = self.work / "reports/lab-summaries"
        self.folder.mkdir(parents=True)

    def run_cli(self, *flags, blocked=False):
        run = subprocess.run([sys.executable, CLI, self.folder, *flags], capture_output=True,
                             text=True, cwd=self.work)
        result = run.stdout + run.stderr
        if blocked:
            self.assertEqual(run.returncode, 2, result)
            self.assertIn("Privacy check:", result)
            self.assertNotIn("PRIVATE_EXAMPLE", result)
        else:
            self.assertEqual(run.returncode, 0, result)
        return result

    def test_nested_personal_fields_and_sensitive_urls_do_not_reach_the_pipeline(self):
        target = self.folder / "lab_summary_input.json"
        for item in [
            {"applicantCV": "PRIVATE_EXAMPLE"},
            {"extra": [{"user_affiliation": "PRIVATE_EXAMPLE"}]},
            {"个人偏好": "PRIVATE_EXAMPLE"},
            {"contact": {"email": "PRIVATE_EXAMPLE@example.org"}},
            {"extra_urls": ["https://example.org/redirect?next=%253Fapi_key%253DPRIVATE_EXAMPLE"]},
            {"lab_url": "https://example.org/?MaIlTo=PRIVATE_EXAMPLE%40example.org"},
            {"lab_url": "https://example.org/?user_id=PRIVATE_EXAMPLE"},
            {"lab_url": "https://PRIVATE_EXAMPLE@example.org/"},
        ]:
            with self.subTest(field=next(iter(item))):
                target.write_text(json.dumps(item))
                output = self.run_cli("--check", blocked=True)
                self.assertIn(target.name, output)
                self.assertEqual(json.loads(target.read_text()), item)
                self.assertFalse(self.reports.exists())

    def test_log_and_review_cannot_leak_to_existing_reports(self):
        self.run_cli("--example")
        package, = list(self.reports.iterdir())
        original = (package / "report.html").read_bytes()
        log = self.folder / "publication_search_log.jsonl"
        safe = json.dumps({"source": "pubmed", "outcome": "skipped", "activation_reason": "privacy"})
        for data in [
            {"query": "PRIVATE_EXAMPLE%40example.org"},
            {"headers": {"Authorization": "Bearer PRIVATE_EXAMPLE"}},
            {"details": ["https://example.org/?access_token=PRIVATE_EXAMPLE"]},
        ]:
            log.write_text(safe + "\n" + json.dumps(data) + "\n")
            for args in [(), ("--check",), ("--prepare-review",), ("--finalize-only",)]:
                result = self.run_cli(*args, blocked=True)
                self.assertIn("publication_search_log.jsonl line 2", result)
        log.unlink()
        self.assertFalse((self.folder / "theme_review.json").exists())
        report = self.folder / "report.md"
        report.write_text(report.read_text() + "\nhttps://example.org/?token=PRIVATE_EXAMPLE\n")
        self.run_cli("--finalize-only", blocked=True)
        self.assertEqual(list(self.reports.iterdir()), [package])
        self.assertEqual((package / "report.html").read_bytes(), original)

    def test_privacy_skip_preserves_unknown_coverage(self):
        self.run_cli("--example")
        (self.folder / "publication_candidates.jsonl").write_bytes(b"")
        (self.folder / "publication_search_log.jsonl").write_text(json.dumps({
            "source": "openalex", "outcome": "skipped", "activation_reason": "privacy",
        }) + "\n")
        self.run_cli()
        audit = json.loads((self.folder / "publication_audit.json").read_text())
        source = next(r for r in audit["source_status"]["sources"] if r["source"] == "openalex")
        self.assertEqual((source["outcome"], source["activation_reason"]), ("skipped", "privacy"))
        self.assertEqual(audit["source_status"]["coverage"], "unverified")
        self.assertEqual(audit["metrics"]["sources_returning_no_results"], [])
