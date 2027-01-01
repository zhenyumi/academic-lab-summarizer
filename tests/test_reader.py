"""Author text and citation ownership across exports, interruption and history."""
import json
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from test_build_dossier import DossierCase
from build_dossier import export_reader, save
from inputs import snapshot


class Reader(DossierCase):
    def setUp(self):
        super().setUp()
        self.package = save(self.folder, self.files)

    def test_shared_page_preserves_passages_and_resolves_each_destination(self):
        draft = "One result. {{paper:1 paper:2}} Another. {{paper:3}}\nTerms. {{site:4 site:5}}"
        _, reports, record = self.compile(self.compose(self.files, draft))
        first, second, job = record["citations"]
        self.assertEqual(first["keys"], ["paper:1", "paper:2"])
        self.assertEqual(job["keys"], ["site:4", "site:5"])
        self.assertEqual([first["numbers"], second["numbers"], job["numbers"]], [[1], [2], [3]])
        for name, data in reports.items():
            self.assertLess(data.index(b"papers/1"), data.index(b"papers/2"))
            if name.endswith(".md"):
                self.assertEqual(data.count(b"example.org/doe-lab/join"), 1)

    def test_same_line_swap_changes_private_support_even_with_identical_reader_links(self):
        def review(a, b):
            draft = "Origins.{{paper:%d}} Result.{{paper:%d}}\nWhat follows?{{note}}" % (a, b)
            _, docs, record = self.compile(self.compose(self.files, draft))
            spans, evidence = record["review"]["spans"], record["review"]["evidence"]
            self.assertEqual(spans[-1]["keys"], [])
            self.assertIn(b"What follows?", docs["report.md"])
            return docs, {s["text"]: evidence[s["keys"][0]] for s in spans if s["keys"]}

        docs, paired = review(1, 2)
        same, swapped = review(2, 1)
        self.assertEqual(docs, same)
        self.assertEqual(paired["Result."], swapped["Origins."])
        self.assertNotEqual(paired["Result."]["locator"], swapped["Result."]["locator"])
        for data in docs.values():
            self.assertNotIn(paired["Result."]["snippet"].encode(), data)
            self.assertNotIn(b"{{note}}", data)

    def test_only_chosen_lab_and_explicit_history_reach_zip(self):
        marker = b"UNRELATED-PRIVATE"
        (self.folder / "other.md").write_bytes(marker)
        other = self.folder.parent / "other-group"
        other.mkdir()
        (other / "report.md").write_bytes(marker)
        (self.folder / "draft.md").write_bytes(self.compose(self.files, "New reading. {{site:1}}")["draft.md"])
        files = snapshot(self.folder)
        save(self.folder, files)
        for history in (True, False):
            with ZipFile(export_reader(self.folder, files, history)) as archive:
                self.assertEqual(len(archive.namelist()), 5 if history else 3)
                self.assertIn(b"New reading.", archive.read("report.md"))
                if history:
                    self.assertEqual(archive.read("history/01/report.md"), (self.package / "report.md").read_bytes())
                for path in archive.namelist():
                    data = archive.read(path)
                    self.assertEqual(data, (self.reader / path).read_bytes())
                    for private in (marker, b"evidence_id", b"{{", b"draft.md", b"notice_review", b".jsonl",
                                    b"draft_lines", b"uncited", b"paper:1"):
                        self.assertNotIn(private, data)

    def test_swapped_links_or_changed_inputs_cannot_replace_reader(self):
        archive = export_reader(self.folder, self.files, False)
        before = archive.read_bytes()
        for name in ("report.md", "report.html", "evidence/draft.md", "bindings.json"):
            path = self.package / name
            original = path.read_bytes()
            changed = original.replace(b"papers/1", b"papers/2") if name.startswith("report") else b"{}"
            self.assertNotEqual(changed, original)
            path.write_bytes(changed)
            with self.assertRaises(ValueError):
                export_reader(self.folder, self.files, False)
            path.write_bytes(original)
        (self.folder / "draft.md").write_bytes(self.files["draft.md"] + b"\n")
        with self.assertRaises(ValueError):
            export_reader(self.folder, snapshot(self.folder), False)
        self.assertEqual(archive.read_bytes(), before)

    def test_reject_history_from_different_institution(self):
        name = "lab_summary_input.json"
        lab = dict(json.loads(self.files[name]), institution="Different University")
        files = self.compose(self.files | {name: json.dumps(lab).encode()}, "Sample. {{site:1}}")
        for path in (name, "draft.md"):
            (self.folder / path).write_bytes(files[path])
        save(self.folder, files)
        with self.assertRaises(ValueError):
            export_reader(self.folder, files, True)

    def test_interrupted_install_rolls_back(self):
        archive = export_reader(self.folder, self.files, False)
        original, rename = archive.read_bytes(), Path.rename

        def interrupt(path, target):
            if path.name == "reader":
                raise OSError("simulated interruption")
            return rename(path, target)

        with patch.object(Path, "rename", interrupt), self.assertRaises(OSError):
            export_reader(self.folder, self.files, False)
        self.assertEqual(original, archive.read_bytes())
