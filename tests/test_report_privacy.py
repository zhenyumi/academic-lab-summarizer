"""Exercise standalone HTML packaging with fictional local artifacts only."""
import hashlib
import json
from pathlib import Path
import runpy
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "academic-lab-summarizer/modules/synthesis/scripts/build_lab_summary_html.py"


class ReportPrivacy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name)
        self.folder = self.workspace / "lab_summaries/example"
        self.folder.mkdir(parents=True)
        self.build = runpy.run_path(str(BUILDER))["build"]

    def test_only_dossier_artifacts_are_hashed_copied_and_linked(self):
        files = {
            "lab_profile.json": json.dumps({"schema_version": 2, "lab_name": "Example Lab",
                                             "pi_email": "pi@example.org"}),
            "lab_pages.jsonl": '{"url":"https://example.org"}\n',
            "report.md": "# Example Lab\n",
        }
        files["lab_summary_manifest.json"] = json.dumps({
            "schema_version": 2, "overall_status": "partial",
            "steps": [{"validation_status": "pass"}] * 3,
            "validated_files": {name: hashlib.sha256(text.encode()).hexdigest()
                                for name, text in files.items()},
        })
        for name, text in files.items():
            (self.folder / name).write_bytes(text.encode())
        (self.folder / "tools").mkdir()
        extras = ["notes.md", "draft.json", "notes.jsonl", "tools/example.py"]
        for name in extras:
            (self.folder / name).write_text("Private fictional notes")

        report = self.build(self.folder)
        self.assertEqual(set(files), {p.name for p in (report / "artifacts").iterdir()})
        html = (report / "report.html").read_text(encoding="utf-8")
        for name in extras:
            self.assertNotIn(name, html)
        for name in ("lab_profile.json", "lab_pages.jsonl", "lab_summary_manifest.json"):
            self.assertIn(f'href="artifacts/{name}"', html)
        self.assertIn("pi@example.org", html)
        self.assertNotIn("mailto:", html)

    def test_legacy_snapshot_rebuild_leaves_unrelated_files_in_original(self):
        original = self.workspace / "reports/lab-summaries/example/artifacts"
        original.mkdir(parents=True)
        (original / "lab_profile.json").write_text('{"lab_name":"Example Lab"}')
        private = original / "private.json"
        private.write_text("Fictional notes")
        rebuilt = self.build(original)
        self.assertEqual("Fictional notes", private.read_text())
        self.assertFalse((rebuilt / "artifacts/private.json").exists())
        self.assertNotIn("private.json", (rebuilt / "report.html").read_text(encoding="utf-8"))

    def test_private_field_stops_before_any_output(self):
        (self.folder / "lab_profile.json").write_text('{"extra":{"applicant_email":"private@example.org"}}')
        with self.assertRaises(ValueError) as caught:
            self.build(self.folder)
        self.assertNotIn("private@example.org", str(caught.exception))
        self.assertFalse((self.workspace / "reports").exists())

    def test_linked_artifact_stops_before_any_output(self):
        notes = self.workspace / "notes.md"
        notes.write_text("Fictional notes")
        try:
            (self.folder / "report.md").symlink_to(notes)
        except (NotImplementedError, OSError):
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(ValueError):
            self.build(self.folder)
        self.assertFalse((self.workspace / "reports").exists())
