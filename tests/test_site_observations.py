"""Run the fictional site guide and verify preservation and audit replay."""

import codecs
from copy import deepcopy
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import unittest


SITE = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules/site"
SCRIPTS = SITE / "scripts"
IMPORT = runpy.run_path(str(SCRIPTS / "run_lab_site_extraction.py"))["run"]
AUDIT = runpy.run_path(str(SCRIPTS / "audit_lab_site_evidence.py"))["audit"]
VALIDATE = runpy.run_path(str(SCRIPTS / "validate_lab_site_artifacts.py"))["validate_dir"]


class SiteObservations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "example-group"
        self.out.mkdir()
        self.identity = self.out / "lab_summary_input.json"
        self.pages = self.out / "lab_pages.jsonl"
        self.evidence = self.out / "lab_site_evidence.jsonl"
        self.audit = self.out / "lab_site_audit.json"
        text = (SITE / "guide.md").read_text(encoding="utf-8")
        shared = (SITE.parents[1] / "references/input.md").read_text(encoding="utf-8")
        identity = re.search(r"```json\n(.*?)```", shared, re.S).group(1)
        self.assertEqual(json.loads(identity)["lab_id"], self.out.name)
        pages, evidence, self.gap = re.findall(r"```jsonl\n(.*?)```", text, re.S)
        self.identity.write_text(identity, encoding="utf-8")
        self.pages.write_text(pages, encoding="utf-8")
        self.evidence.write_text(evidence, encoding="utf-8")

    def cli(self, script, *args):
        cmd = [sys.executable, SCRIPTS / script, *args]
        result = subprocess.run(cmd, cwd=self.out, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_guide_and_research_gap_are_runnable(self):
        self.cli("validate_lab_site_artifacts.py", "--examples")
        for expected in ("pass", "partial"):
            if expected == "partial":
                self.evidence.write_text(self.gap, encoding="utf-8")
            observed = [p.read_bytes() for p in (self.pages, self.evidence)]
            args = ("--input", self.identity, "--out", self.out)
            self.cli("run_lab_site_extraction.py", *args, "--plan-only")
            self.cli("run_lab_site_extraction.py", *args)
            self.cli("audit_lab_site_evidence.py", self.out)
            self.cli("validate_lab_site_artifacts.py", self.out)
            self.assertEqual(observed, [p.read_bytes() for p in (self.pages, self.evidence)])
            audit = json.loads(self.audit.read_text(encoding="utf-8"))
            self.assertEqual(audit["status"], expected)
            self.assertEqual(audit["metrics"]["extracted_research_direction_items"], int(expected == "pass"))

    def test_replay_rejects_forged_status_totals_and_stale_source(self):
        self.evidence.write_text(self.gap, encoding="utf-8")
        IMPORT(self.identity, self.out)
        report = AUDIT(self.out)
        for key, value in (("status", "pass"), ("warnings", []), ("blocking_failures", ["error"]),
                           ("pages_fetched", 999), ("evidence_items", True), ("pi_info_complete", 0),
                           ("quality_counts", {"none": True}), ("claim_type_counts", {})):
            with self.subTest(field=key):
                modified = deepcopy(report)
                target = modified if key in modified else modified["metrics"]
                target[key] = value
                self.audit.write_text(json.dumps(modified), encoding="utf-8")
                self.assertIn(key, " ".join(VALIDATE(self.out)))
        self.audit.write_text(json.dumps(report), encoding="utf-8")
        self.assertEqual(VALIDATE(self.out), [])
        self.pages.write_text(self.pages.read_text().replace("10:00", "12:00"))
        self.assertIn("observations_sha256", " ".join(VALIDATE(self.out)))

    def test_stable_rows_keep_exact_bytes_when_new_rows_need_ids(self):
        stable = self.evidence.read_bytes().splitlines()[0]
        stable = codecs.BOM_UTF8 + b" " + stable + b"  \r\n\r\n"
        raw = stable + self.evidence.read_bytes().splitlines()[1]
        self.evidence.write_bytes(raw)
        destination = self.out / "separate"
        IMPORT(self.identity, destination, self.out)
        self.assertEqual((destination / self.evidence.name).read_bytes(), raw)
        self.assertEqual(self.evidence.read_bytes(), raw)

        extra = json.loads(raw.splitlines()[-1])
        del extra["lab_id"], extra["evidence_id"]
        self.evidence.write_bytes(stable + json.dumps(extra).encode())
        self.pages.write_text('{"url":"https://example.org/group"}', encoding="utf-8")
        IMPORT(self.identity, self.out)
        saved = self.evidence.read_bytes()
        self.assertTrue(saved.startswith(stable))
        self.assertEqual(json.loads(saved.splitlines()[-1]), dict(extra, lab_id="example-group", evidence_id=2))
        self.assertEqual(json.loads(self.pages.read_bytes()), {"page_id": 1, "url": "https://example.org/group", "depth": 0})
        IMPORT(self.identity, self.out)
        self.assertEqual(self.evidence.read_bytes(), saved)
