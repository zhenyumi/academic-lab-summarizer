"""Check selective loading, provenance and portable guide discovery offline."""
from __future__ import annotations

import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "academic-lab-summarizer"
SCRIPT = SKILL / "scripts/select_disciplines.py"
GUIDES = SKILL / "references/disciplines"
SELECT = runpy.run_path(str(SCRIPT))["select"]


class DisciplineGuides(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inputs = self.root / "lab_summary_input.json"
        self.output = self.root / "discipline_context.json"

    def call(self, script=SCRIPT, **fields):
        self.inputs.write_text(json.dumps(dict(lab_id="fixture-1", **fields)), encoding="utf-8")
        raw = self.inputs.read_bytes()
        result = subprocess.run(
            [sys.executable, script, self.root], cwd=self.root, text=True, capture_output=True, check=True,
        )
        self.assertEqual(raw, self.inputs.read_bytes())
        context = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(context["lab_id"], "fixture-1")
        paths = [Path(line) for line in result.stdout.splitlines()]
        self.assertEqual([p.stem for p in paths], [g["id"] for g in context["guides"]])
        self.assertTrue(all(p.is_absolute() and p.is_file() for p in paths))
        return context, paths

    def test_no_name_inference_and_conditional_default(self):
        _, paths = self.call(lab_name="Physics Example", pi_name="Example Biology")
        self.assertEqual([GUIDES / "general.md"], paths)
        _, paths = self.call(biomedical_relevant=True)
        self.assertEqual(["general", "biomedical-sciences"], [p.stem for p in paths])
        _, paths = self.call(biomedical_relevant=True, disciplines=["general"])
        self.assertEqual([GUIDES / "general.md"], paths)

    def test_interdisciplinary_override_is_ordered_and_repeatable(self):
        data = dict(
            disciplines=["Engineering", "computer-science", "engineering"],
            biomedical_relevant=True,
            discipline_reason={"engineering": "Bench tests", "computer-science": "Release notes"},
        )
        context, paths = self.call(**data)
        self.assertEqual(["general", "engineering", "computer-science"], [p.stem for p in paths])
        self.assertEqual(context["warnings"], [])
        self.assertEqual(["Bench tests", "Release notes"], [g["reason"] for g in context["guides"][1:]])
        self.assertEqual((context, paths), self.call(**data))

    def test_unknown_guide_missing_file_and_catalog_are_safe(self):
        subset = self.root / "portable copy"
        selector_copy = subset / "scripts/select_disciplines.py"
        selector_copy.parent.mkdir(parents=True)
        shutil.copy2(SCRIPT, selector_copy)
        files = subset / "references/disciplines"
        files.mkdir(parents=True)
        shutil.copy2(GUIDES / "general.md", files)
        shutil.copy2(GUIDES / "physics.md", files)
        (files / "chemistry.md").write_text("Guide without version", encoding="utf-8")
        context, paths = self.call(
            selector_copy, disciplines=["index", "../secret", "unknown", "mathematics", "chemistry", "physics"],
            discipline_reason="Explicit selection",
        )
        self.assertEqual([files / "general.md", files / "physics.md"], paths)
        self.assertEqual("Explicit selection", context["guides"][1]["reason"])
        self.assertEqual(5, len(context["warnings"]))

    def test_bad_input_preserves_existing_context(self):
        self.call(disciplines=["mathematics"])
        original = self.output.read_bytes()
        self.inputs.write_text('{"lab_id":"fixture-1","disciplines":"engineering"}', encoding="utf-8")
        result = subprocess.run([sys.executable, SCRIPT, self.root], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(original, self.output.read_bytes())
        with self.assertRaisesRegex(ValueError, "lab_id"):
            SELECT({"disciplines": []})

    def test_catalog_is_complete_and_guides_are_versioned(self):
        catalog = (GUIDES / "index.md").read_text(encoding="utf-8")
        required = {"general", "neuroscience", "biomedical-sciences", "computer-science", "physics",
                    "chemistry", "engineering", "mathematics", "social-sciences"}
        fields = [p.stem for p in GUIDES.glob("*.md") if p.stem != "index"]
        self.assertTrue(required.issubset(fields))
        context, paths = SELECT({"lab_id": "fixture-1", "disciplines": fields})
        self.assertFalse(context["warnings"])
        for path, guide in zip(paths, context["guides"]):
            self.assertIn(f"({path.name})", catalog)
            text = path.read_text(encoding="utf-8")
            self.assertIn("Version " + guide["version"], text)
            for topic in ("Scope and sources", "Contribution and ambiguity", "Counterexample", "Follow-up"):
                self.assertIn("## " + topic, text)
