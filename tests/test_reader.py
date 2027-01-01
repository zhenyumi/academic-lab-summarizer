"""Offline reader acceptance with fictional fixtures, never a live website."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import build_dossier
    import build_report_index as index
    import reader
finally:
    sys.path.pop(0)


class Reader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.base = Path(root.name)
        with redirect_stdout(StringIO()):
            build_dossier.build(cls.base / "lab_summaries/example-lab-001", example=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = shutil.copytree(self.base, Path(tmp.name) / "synthetic")
        self.folder = self.home / "lab_summaries/example-lab-001"
        self.reports = self.home / "reports/lab-summaries"
        self.package, = self.reports.iterdir()

    def test_fresh_reader_ignores_workspace_index_private_files_and_other_labs(self):
        marker = "UNRELATED-SYNTHETIC-RECORD"
        other = self.reports / "unrelated"
        other.mkdir()
        (other / "report_manifest.json").write_text(json.dumps({"lab_id": marker, "label": marker}))
        (self.home / "reports/index.html").write_text(marker)
        (self.folder / "my_notes.md").write_text(marker)
        before = reader.snapshot(self.folder)
        archive = reader.export_reader(self.folder)
        with ZipFile(archive) as z:
            self.assertEqual(set(z.namelist()), {"index.html", "report.html", "report.md"})
            for name in z.namelist():
                self.assertEqual(z.read(name), (archive.parent / name).read_bytes())
                content = z.read(name).decode()
                for word in (marker, "report_manifest.json", "lab_summaries/", "artifacts/",
                             "Raw Artifacts", "assets/", "<script", "mailto:", "lab_profile.json"):
                    self.assertNotIn(word, content)
                if name.endswith(".html"):
                    self.assertIn("<style>", content)
        self.assertEqual(reader.snapshot(self.folder), before)

    def test_current_and_history_include_only_selected_versions_and_public_links(self):
        report = self.folder / "report.md"
        note = "\n## Editorial notes\n\n[notice](https://example.org/doe-lab/join)\n"
        report.write_text(report.read_text() + note)
        with redirect_stdout(StringIO()):
            build_dossier.build(self.folder, finalize_only=True)
        archive = reader.export_reader(self.folder, True)
        with ZipFile(archive) as z:
            self.assertIn(note.encode(), z.read("report.md"))
            self.assertNotIn(note.encode(), z.read("history/01/report.md"))
            self.assertIn(b'href="history/01/report.html"', z.read("index.html"))
            self.assertIn(b'rel="noreferrer">notice</a>', z.read("report.html"))
        reader.export_reader(self.folder)
        self.assertFalse((archive.parent / "history").exists())
        self.assertNotIn("history/", (archive.parent / "index.html").read_text())

    def test_stale_inputs_and_incomplete_snapshot_preserve_last_reader(self):
        archive = reader.export_reader(self.folder)
        original = archive.read_bytes()
        log = self.folder / "funding_search_log.jsonl"
        log.write_text("{}\n")
        with self.assertRaisesRegex(ValueError, "full build"):
            reader.export_reader(self.folder)
        log.unlink()
        (self.package / "artifacts/lab_profile.json").write_text("{}")
        with self.assertRaises(ValueError):
            reader.export_reader(self.folder)
        self.assertEqual(archive.read_bytes(), original)

    def test_changed_zip_or_interrupted_install_restores_previous_export(self):
        archive = reader.export_reader(self.folder)
        previous = archive.read_bytes()
        before = reader.snapshot(self.folder)
        verify = reader._verify_zip

        def injected(path, *args):
            with ZipFile(path, "a") as z:
                z.writestr("../escaped.txt", b"fictional")
            verify(path, *args)

        with patch.object(reader, "_verify_zip", injected), self.assertRaises(ValueError):
            reader.export_reader(self.folder)
        self.assertEqual(archive.read_bytes(), previous)
        self.assertFalse(list(self.home.rglob("escaped.txt")))
        rename = Path.rename

        def interrupt(path, target):
            if path.name == "verified":
                raise OSError("simulated interruption")
            return rename(path, target)

        with patch.object(Path, "rename", interrupt), self.assertRaises(OSError):
            reader.export_reader(self.folder)
        self.assertEqual(archive.read_bytes(), previous)
        self.assertEqual(reader.snapshot(self.folder), before)

    def test_forged_summary_and_missing_zip_member_do_not_publish(self):
        original = index.render_index
        with patch.object(index, "render_index",
                          side_effect=lambda *a, **kw: original(*a, **kw).replace("report.md", "missing.md")):
            with self.assertRaises(ValueError):
                reader.export_reader(self.folder)
        with patch.object(ZipFile, "writestr", return_value=None), self.assertRaises(ValueError):
            reader.export_reader(self.folder)
        metadata = self.package / "report_manifest.json"
        obj = json.loads(metadata.read_text())
        obj["brief"][0]["text"] = "Unverified synthetic conclusion"
        metadata.write_text(json.dumps(obj))
        with self.assertRaises(ValueError):
            reader.export_reader(self.folder)
        self.assertFalse(list(self.home.rglob("reader.zip")))

    def test_pre_brief_history_warns_and_never_becomes_the_latest(self):
        legacy = self.reports / "legacy"
        legacy.mkdir()
        path = legacy / "report_manifest.json"
        item = {"lab_id": self.folder.name, "created_at": "2001-05-16T12:00:00+00:00",
                "status": "partial", "schema_version": 2}
        path.write_text(json.dumps(item))
        with redirect_stderr(StringIO()) as notices:
            archive = reader.export_reader(self.folder, history=True)
        self.assertIn("Skipped historical", notices.getvalue())
        with ZipFile(archive) as z:
            self.assertEqual(len(z.namelist()), 3)
        path.write_text(json.dumps(dict(item, created_at="2099-01-01T00:00:00+00:00")))
        with self.assertRaisesRegex(ValueError, "legacy format"):
            reader.export_reader(self.folder)

    def test_legacy_index_does_not_infer_hiring_or_grants(self):
        result = index.render_items([{"label": "Fictional lab", "href": "report.html",
                                     "postdoc_position_signal": "confirmed_opening",
                                     "active_funding_count": 0, "senior_author_count": 1}])
        self.assertIn("Open the report", result)
        for value in ("confirmed_opening", "Active grants", "Last or corresponding"):
            self.assertNotIn(value, result)

    def test_private_index_write_interruption_rolls_back_all_files(self):
        paths = [self.home / "reports/assets/styles.css", self.home / "reports/index.html",
                 self.home / "academic-lab-summarizer-reports.html"]
        for i, path in enumerate(paths):
            path.write_text(f"Old version {i}")
        replace = Path.replace

        def fail(path, target):
            if target == paths[-1] and path.name == target.name:
                raise OSError("simulated interruption")
            return replace(path, target)

        with patch.object(Path, "replace", fail), self.assertRaises(OSError):
            index.build(self.home)
        for i, path in enumerate(paths):
            self.assertEqual(path.read_text(), f"Old version {i}")

    def test_chinese_layout_and_summary_consistency(self):
        path = self.folder / "lab_summary_input.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text()), report_language="zh")))
        with redirect_stdout(StringIO()):
            published = build_dossier.build(self.folder)
        archive = reader.export_reader(self.folder)
        with ZipFile(archive) as z:
            report = z.read("report.html").decode()
            summary = z.read("index.html").decode()
            markdown = z.read("report.md").decode()
        self.assertLess(report.index('id="brief"'), report.index('id="publications"'))
        for phrase in ('lang="zh"', "核查日期", "招聘", "经费", "@media print", "max-width: 640px"):
            self.assertIn(phrase, report)
        self.assertIn("实验室报告", summary)
        manifest = json.loads((published / "report_manifest.json").read_text())
        for row in manifest["brief"]:
            self.assertIn(row["text"], markdown)
            self.assertIn(reader.BUILDER["e"](row["text"]), report)
        self.assertEqual(manifest["reading_layout"], 3)
        self.assertNotEqual(manifest["brief"], manifest["index_brief"])
        for row in manifest["index_brief"]:
            self.assertIn(reader.BUILDER["e"](row["text"]), summary)
        for phrase in ("检索覆盖不完整", "余缺未核实", "在研项目未核实"):
            self.assertIn(phrase, summary)

    def test_body_links_including_angle_destinations_lists_tables_and_notes(self):
        html = reader.BUILDER["md_to_html"](
            "[Title [A]](https://example.org/a_(b))\n"
            "- [list](<https://example.org/list>)\n"
            "| Table |\n|---|\n| [data](https://example.org/data?a=1&b=2) |\n"
            "## Notes\n[<test>](<https://example.org/notes>)\n"
            "[unsafe](javascript:alert(1)) [credentials](https://u:p@example.org/a) <script>x</script>"
        )
        self.assertEqual(4, html.count("<a href="))
        self.assertIn("a_(b)", html)
        self.assertIn("a=1&amp;b=2", html)
        self.assertIn("&lt;test&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("u:p@", html)
        self.assertNotIn("javascript:", html)

    def test_reject_unverified_sources_embedded_media_and_broken_anchors(self):
        url = "https://example.org/a"
        for md in (f"[site:4]({url})", "[other](https://example.org/unknown)", f"![image]({url})",
                   f'<img src="{url}">', f'[<img src="{url}">]({url})', "[source](javascript:alert(1))", "[x](../private.md)",
                   "Synthetic contact: marker@example.org", "See /workspace/private/input.md"):
            with self.subTest(md=md), self.assertRaises(ValueError):
                reader._check_markdown(md, {url}, {"site:4": "https://example.org/b"})
        for fragment in ('<a href="#missing">x</a>', '<script>alert(1)</script>', "[plain](https://example.org)"):
            with self.subTest(fragment=fragment), self.assertRaises(ValueError):
                reader._Page().verify("<style>body{}</style>" + fragment, "body{}", set(), set())


if __name__ == "__main__":
    unittest.main()
