"""Fictional cold starts, incremental review, and isolated privacy boundaries."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / "academic-lab-summarizer"
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import build_dossier as cli
    import privacy
    import review
finally:
    sys.path.pop(0)


class PublicOnly(unittest.TestCase):
    def test_check_before_transmission_or_redirect(self):
        url = "https://example.org/group"
        allowed = [url]
        captured = []
        for value in [url, url + "?next=%253Ftoken%253DPRIVATE_MOCK",
                      "https://example.org/?email=PRIVATE_MOCK%40example.org",
                      "file:///home/PRIVATE_MOCK/paper", "https://PRIVATE_MOCK@example.org",
                      "https://localhost", "https://127.0.0.1", url + "?utm_source=PRIVATE_MOCK"]:
            if value != url:
                self.assertFalse(privacy.safe_public_url(value))
            for isolated, signed_out in [(False, True), (True, False), (True, True)]:
                try:
                    captured.append(privacy.public_request(value, allowed, isolated=isolated,
                                                           signed_out=signed_out))
                except ValueError as exc:
                    self.assertNotIn("PRIVATE_MOCK", str(exc))
        self.assertEqual(captured, [{"method": "GET", "url": url, "headers": {}, "allow_redirects": False}])
        with self.assertRaises(ValueError):
            privacy.public_request(url, [])

    def test_privacy_across_inputs_logs_and_notes(self):
        for path, item in [
            (review.FILE, {"questions": [{"reason": "PRIVATE_MOCK@example.org"}]}),
            (review.FILE, {"finding": "/home/PRIVATE_MOCK/project"}),
            ("lab_pages.jsonl", {"text": "PRIVATE_MOCK@example.org"}),
            ("lab_profile.json", {"nested": {"pi_email": "PRIVATE_MOCK@example.org"}}),
            ("funding_search_log.jsonl", {"source": "example", "headers": {"cookie": "PRIVATE_MOCK"}}),
            ("report.md", "PRIVATE_MOCK%2540example.org"),
        ]:
            with tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                (folder / path).write_text(json.dumps(item))
                with self.assertRaisesRegex(ValueError, "Privacy check") as result:
                    privacy.check_workspace(folder)
                self.assertNotIn("PRIVATE_MOCK", str(result.exception))


class AdaptiveReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        self.out = self.workspace / "lab_summaries/example-lab-001"
        self.packages = self.workspace / "reports/lab-summaries"
        self.run_cli("--example")

    def run_cli(self, *args, fail=False):
        proc = subprocess.run([sys.executable, ROOT / "scripts/build_dossier.py", self.out, *args],
                              capture_output=True, text=True, cwd=self.workspace)
        messages = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 2 if fail else 0, messages)
        return messages

    def read(self, name):
        return json.loads((self.out / name).read_text())

    def write(self, name, data):
        (self.out / name).write_text(json.dumps(data))

    def test_review_and_replay_new_processes(self):
        self.assertEqual(self.read("lab_profile.json")["publication_coverage"], "partial")
        identity = "lab_summary_input.json"
        self.write(identity, dict(self.read(identity), report_language="zh", representative_count=1,
                                  section_order=["funding", "positions"]))
        self.run_cli("--prepare-dossier-review")
        data = self.read(review.FILE)
        self.assertEqual(len(list(self.packages.iterdir())), 1)
        data["findings"] = [{"title": "范围待核", "finding": "公开页面列出一个研究方向。",
                             "kind": "inference", "interpretation": "有待核实的方向。",
                             "limitations": "公开描述未列出进度。", "refs": ["site:1"]}]
        data["questions"] = [{"question": "当前进度如何？", "reason": "进度未提供。"}]
        data["papers"] = [dict(work_id="doi:10.0000/example.1", article_kind="viewpoint",
                               access_level="full_text", reading_level="partial_text", locator="p. 4",
                               publication_overview={"thesis": "一个虚构研究设想。", "limitations": "仅为观点。"})]
        self.write(review.FILE, data)
        self.run_cli("--prepare-dossier-review")
        self.assertEqual(self.read(review.FILE), data)
        self.assertIn("full build", self.run_cli("--finalize-only", fail=True))
        self.run_cli("--check")
        self.run_cli()
        report = self.out / "report.md"
        text = report.read_text()
        self.assertIn("## 要点", text)
        self.assertLess(text.index("## 经费与支持"), text.index("## 招聘"))
        self.assertLess(text.index("## 招聘"), text.index("## 研究主题"))
        self.assertNotIn("Research Topics Pending Review", text)
        self.assertIn("一个虚构研究设想。", text)
        report.write_text(text.replace("范围待核", "非真实判断"))
        self.assertIn("generated", self.run_cli("--finalize-only", fail=True))
        report.write_text(text + "\n## Review notes\n\nEditorial note.\n")
        self.run_cli("--finalize-only")
        self.assertEqual(len(list(self.packages.iterdir())), 3)
        self.run_cli("--export-reader", "--history")
        with ZipFile(self.workspace / "reader/example-lab-001/reader.zip") as archive:
            index = archive.read("index.html").decode()
            self.assertIn("检索覆盖不完整", index)
            self.assertNotIn("一个虚构研究设想。", index)
            self.assertNotIn("当前进度如何", index)
            for page in ["report.html", "report.md", "history/01/report.html", "history/01/report.md"]:
                body = archive.read(page).decode()
                for phrase in ("范围待核", "当前进度如何", "一个虚构研究设想。"):
                    self.assertIn(phrase, body)
        raw = self.out / "lab_site_evidence.jsonl"
        rows = [json.loads(line) for line in raw.read_text().splitlines()]
        rows[0]["snippet"] += " Updated observation."
        raw.write_text("".join(json.dumps(row) + "\n" for row in rows))
        self.run_cli()
        self.assertNotIn("范围待核", report.read_text())
        self.assertIn("一个虚构研究设想。", report.read_text())
        self.assertEqual(self.read("lab_profile.json")["pending_review"], ["findings item 1"])
        self.assertEqual(self.read(review.FILE), data)

    def test_empty_candidates_funding_and_missing_citation(self):
        (self.out / "publication_candidates.jsonl").write_text("")
        self.write("funding_search_log.jsonl", {"source": "registry", "outcome": "privacy_skipped"})
        self.run_cli("--prepare-dossier-review")
        data = self.read(review.FILE)
        self.assertIn("site:1", data["sources"])
        self.run_cli()
        profile = self.read("lab_profile.json")
        self.assertNotEqual(profile["funding_summary"]["search_coverage"], "complete")
        data["findings"] = [dict(title="Claim", finding="Unknown", refs=["site:999"])]
        self.write(review.FILE, data)
        self.assertIn("unbound citation", self.run_cli("--check", fail=True))
        self.assertEqual(len(list(self.packages.iterdir())), 2)

    def test_failed_index_restores_previous_snapshot(self):
        before = privacy.snapshot(self.out)
        folders = list(self.packages.iterdir())
        original = cli.call

        def interrupted(module, script, *args):
            if script == "build_report_index":
                raise OSError("simulated failure")
            return original(module, script, *args)

        with patch.object(cli, "call", interrupted), self.assertRaises(OSError), redirect_stdout(io.StringIO()):
            cli.build(self.out)
        self.assertEqual(privacy.snapshot(self.out), before)
        self.assertEqual(list(self.packages.iterdir()), folders)


class Bindings(unittest.TestCase):
    def test_superseding_notice_invalidates_the_old_finding_even_on_the_same_day(self):
        base = dict(evidence_id=1, position_id="A", claim_type="position_signal",
                    source_url="https://example.org/jobs", snippet="Open")
        sources = review.catalog([base], {}, [])
        data = review.template({"as_of": "2030-01-01", "lab_id": "sample"}, sources)
        data["findings"].append(dict(title="Old", finding="A", refs=["site:1"]))
        for position, valid in [("A", False), ("B", True)]:
            closed = dict(base, evidence_id=2, snippet="Filled", position_id=position)
            fresh = review.catalog([base, closed], {}, [])
            result = review.resolve(data, "sample", "2030-01-01", fresh, {})
            self.assertEqual(bool(result["findings"]), valid)
            self.assertFalse(review.resolve(data, "sample", "2030-01-02", fresh, {})["findings"])


    def test_reordered_row_reuses_work_but_not_new_version(self):
        work = dict(work_id="fixed", candidate_id=2, title="Synthetic study", match_tier="confirmed",
                    source_url="https://example.org/study", publication_type="preprint")
        stamp = lambda w: review.catalog([], {"publications": [w]}, [])
        data = review.template({"as_of": "2030-01-01", "lab_id": "sample"}, stamp(work))
        data["findings"].append(dict(title="A", finding="B", refs=["work:fixed"]))
        resolve = lambda w: review.resolve(data, "sample", "2030-01-01", stamp(w), {})
        self.assertEqual(resolve(dict(work, candidate_id=9))["findings"][0]["evidence_refs"], ["pub:9"])
        self.assertFalse(resolve(dict(work, publication_type="peer_reviewed"))["findings"])
        data["findings"][0]["kind"] = "conflict"
        with self.assertRaises(ValueError):
            resolve(work)
