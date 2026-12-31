"""One public skill, executable examples and a reader for older snapshots."""
from __future__ import annotations

import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "academic-lab-summarizer"
MODULES = SKILL / "modules"


def blocks(file, kind):
    return re.findall(r"^" + chr(96)*3 + kind + r"\n(.*?)^" + chr(96)*3, file.read_text(), re.M | re.S)


class PortableWorkflow(unittest.TestCase):
    def test_one_entry_and_local_links(self):
        self.assertEqual(list(REPO.glob("*/SKILL.md")), [SKILL / "SKILL.md"])
        self.assertEqual(list(SKILL.rglob("SKILL.md")), [SKILL / "SKILL.md"])
        self.assertEqual(list(SKILL.rglob("agents/openai.yaml")), [SKILL / "agents/openai.yaml"])
        header = (SKILL / "SKILL.md").read_text().split("---", 2)[1]
        self.assertIn("name: academic-lab-summarizer", header)
        self.assertRegex(header, r"description: \S")
        for doc in [REPO / "README.md", REPO / "README.zh-CN.md", *SKILL.rglob("*.md")]:
            for link in re.findall(r"\]\(([^)\s]+)\)", doc.read_text()):
                if ":" in link or link.startswith("#"):
                    continue
                target = (doc.parent / link.split("#")[0]).resolve()
                self.assertTrue(target.exists(), (doc.name, link))
                if SKILL in doc.parents:
                    self.assertIn(SKILL, target.parents, (doc.name, link))

    def test_documented_examples_in_an_isolated_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            package = home / "portable skill"
            shutil.copytree(SKILL, package, ignore=shutil.ignore_patterns("__pycache__"))
            directory = home / "lab_summaries/example-group"
            directory.mkdir(parents=True)
            site = blocks(package / "modules/site/guide.md", "jsonl")
            pubs = blocks(package / "modules/publications/guide.md", "jsonl")
            inputs = {
                "lab_summary_input.json": blocks(package / "references/input.md", "json")[0],
                "lab_pages.jsonl": site[0], "lab_site_evidence.jsonl": site[1],
                "publication_search_log.jsonl": pubs[0], "publication_candidates.jsonl": pubs[1],
                "theme_review.json": blocks(package / "modules/publications/guide.md", "json")[0],
            }
            for name, content in inputs.items():
                (directory / name).write_text(content)
            cmd = [sys.executable, package / "scripts/build_dossier.py", directory]
            def invoke(*args):
                result = subprocess.run([*cmd, *args], text=True, capture_output=True, cwd=home)
                self.assertEqual(0, result.returncode, result.stderr)
                return result.stdout

            check = invoke("--check")
            self.assertIn("READY", check)
            self.assertIn("Primary source coverage is incomplete", check)
            self.assertIn("Next:", check)
            self.assertFalse((home / "reports").exists())
            self.assertEqual(inputs, {p.name: p.read_text() for p in directory.iterdir()})
            self.assertIn("Report:", invoke())
            read = lambda name: json.loads((directory / name).read_text())
            profile = read("lab_profile.json")
            self.assertEqual(profile["pi_career"][0]["mentor"], "Example Mentor")
            self.assertEqual(profile["research_themes"][0]["evidence_refs"], ["pub:1", "site:1"])
            self.assertEqual(read("research_theme_profile.json")["theme_source"], "reviewed")
            self.assertIn("partial", invoke("--finalize-only"))
            self.assertEqual(len(list((home / "reports/lab-summaries").glob("*/report.html"))), 2)

    def test_legacy_flat_and_tiered_snapshots(self):
        build = runpy.run_path(str(MODULES / "synthesis/scripts/build_lab_summary_html.py"))["build"]
        index = runpy.run_path(str(SKILL / "scripts/build_report_index.py"))["build"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            examples = MODULES / "synthesis/examples"
            for variant in ("flat", "tiered"):
                folder = root / "lab_summaries" / variant
                folder.mkdir(parents=True)
                for source in examples.glob("*.sample.*"):
                    shutil.copy2(source, folder / source.name.replace(".sample.", "."))
                for source in (MODULES / "site/examples/lab_site_audit.sample.json",
                               MODULES / "publications/examples/publication_audit.sample.json",
                               SKILL / "examples/lab_summary_manifest.sample.json"):
                    shutil.copy2(source, folder / source.name.replace(".sample.", "."))
                if variant == "tiered":
                    shutil.copy2(examples / "publications.curated.tiered.sample.json", folder / "publications.curated.json")
                report = build(folder)
                for relative in ("report.md", "artifacts/lab_profile.json", "report_manifest.json"):
                    self.assertTrue((report / relative).is_file())
                html = (report / "report.html").read_text()
                for tag in ('class="pi-author"', 'class="pub-authors"', "all-publications"):
                    self.assertIn(tag, html)
            self.assertIn("Doe Example Lab", (index(root) / "index.html").read_text())
