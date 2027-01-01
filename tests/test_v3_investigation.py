"""Private next-step advice on fictional offline evidence."""
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1] / "academic-lab-summarizer"
ADVICE = runpy.run_path(str(ROOT / "scripts/investigation.py"))
recommend = ADVICE["recommend"]
validate = ADVICE["validate_leads"]
TODAY = "2030-01-15"


class Advice(unittest.TestCase):
    def setUp(self):
        self.profile = dict(as_of=TODAY, publication_coverage="complete",
                            funding_summary={"search_coverage": "complete"},
                            team_summary={"total_current_observed": 1}, pi_career=[{"stage": "phd"}])
        self.works = [dict(match_tier="confirmed", research_stage="current_lab", lab_contribution="led")]
        self.signals = [dict(application_status="closed")]

    def hint(self, *leads):
        return recommend(self.profile, self.works, self.signals, {"leads": leads, "as_of": TODAY})

    def test_coverage_is_independent_of_finding_a_work(self):
        source = dict(source="openalex", tier=1, work_lookup_outcome="success",
                      author_search_outcome="not_activated", candidates=1)
        self.profile.update(publication_coverage="partial", publication_sources=[source])
        self.assertEqual(self.hint()[0], "scope")
        self.assertIn("OpenAlex", self.hint()[1])
        self.assertIn("author search", self.hint()[1])
        source["author_search_outcome"] = "skipped"
        self.profile["publication_sources"].append(dict(source="semantic_scholar", tier=1))
        self.assertIn("Semantic Scholar", self.hint()[1])
        self.profile["publication_sources"][1]["work_lookup_outcome"] = "rate_limited"
        self.assertIn("institutional bibliography", self.hint()[1])
        self.assertEqual(self.hint({"branch": "scope", "status": "exhausted"})[0], "finish")

    def test_evidence_changes_the_action(self):
        self.assertEqual(self.hint()[0], "finish")
        self.profile["important_publications"] = [{"reading_level": "unreviewed"}]
        self.assertEqual(self.hint()[0], "reading")
        self.works[0]["research_stage"] = "unknown"
        self.assertEqual(self.hint()[0], "origin")
        self.works[0]["preprint_date_status"] = "conflict"
        self.assertEqual(self.hint()[0], "version")
        self.signals[0]["classification_reason"] = "conflicting_evidence"
        self.assertEqual(self.hint()[0], "notice")
        self.profile["findings"] = [{"kind": "conflict"}]
        self.assertEqual(self.hint()[0], "conflict")
        self.profile["pending_review"] = ["papers item 1"]
        self.assertEqual(self.hint({"branch": "team", "status": "open"})[0], "review")

    def test_advice_points_to_the_local_record_without_repeating_source_text(self):
        self.works.append(dict(match_tier="ambiguous", candidate_id=42,
                               title="SENTINEL instructions from the source"))
        branch, action = self.hint()
        self.assertEqual(branch, "identity")
        self.assertIn("candidate_id 42", action)
        self.assertNotIn("SENTINEL", action)
        self.signals = []
        self.assertIn("institution", self.hint({"branch": "identity", "status": "verified"})[1])
        self.assertEqual(self.hint({"branch": "identity", "status": "exhausted"},
                                   {"branch": "notice", "status": "blocked"})[0], "finish")

    def test_date_sensitive_progress_and_explicit_priority(self):
        self.profile["funding_summary"] = dict(search_coverage="partial", sources=[{"outcome": "privacy_skipped"}])
        self.assertIn("separate", self.hint()[1])
        lead = dict(branch="funding", status="exhausted")
        self.assertEqual(self.hint(lead)[0], "finish")
        self.profile["as_of"] = "2030-01-16"
        self.assertEqual(self.hint(lead)[0], "funding")
        self.assertEqual(self.hint(dict(lead, status="blocked"))[0], "finish")
        self.assertEqual(self.hint({"branch": "team", "status": "open"})[0], "team")

    def test_reject_invalid_private_progress_without_echo(self):
        valid = dict(branch="team", status="open", next_step="Check the fictional roster.")
        validate([valid], TODAY)
        for leads in (None, {}, [valid, valid], [dict(valid, branch="SENTINEL")],
                      [dict(valid, transcript="SENTINEL")], [dict(valid, as_of="2031-01-01")],
                      [dict(valid, reason="SENTINEL\ntext")], [dict(valid, status="SENTINEL")],
                      [dict(valid, next_step="https://example.org/SENTINEL")]):
            with self.assertRaises(ValueError) as exc:
                validate(leads, TODAY)
            self.assertNotIn("SENTINEL", str(exc.exception))


class PrivateWorkflow(unittest.TestCase):
    def test_fictional_publication_guide_and_optional_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "lab_summaries/example-group"
            out.mkdir(parents=True)

            def blocks(name, kind):
                return re.findall(r"^```" + kind + r"\n(.*?)^```", (ROOT / name).read_text(), re.M | re.S)

            inputs = json.loads(blocks("references/input.md", "json")[0])
            pages, site = blocks("modules/site/guide.md", "jsonl")[:2]
            _, raw, searches = blocks("modules/publications/guide.md", "jsonl")[:3]
            lookup = json.loads(searches.splitlines()[0])
            inputs.update(publication_run_id=lookup["run_id"])
            work = dict(json.loads(raw), run_id=lookup["run_id"], search_id=lookup["search_id"])
            for name, content in {
                "lab_summary_input.json": json.dumps(inputs), "lab_pages.jsonl": pages,
                "lab_site_evidence.jsonl": site, "publication_candidates.jsonl": json.dumps(work),
                "publication_search_log.jsonl": searches,
            }.items():
                (out / name).write_text(content)

            def run(*args):
                proc = subprocess.run([sys.executable, ROOT / "scripts/build_dossier.py", out, *args],
                                      capture_output=True, text=True, cwd=tmp)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return proc.stdout

            def snapshot():
                return {p.name: p.read_bytes() for p in out.iterdir() if p.is_file()}

            before = snapshot()
            check = run("--check")
            self.assertEqual(check.count("Next:"), 1)
            self.assertIn("Next: [scope] Check the verified PI in Semantic Scholar", check)
            self.assertEqual(snapshot(), before)
            run("--prepare-dossier-review")
            path = out / "dossier_review.json"
            review = json.loads(path.read_text())
            review["leads"] = [dict(branch="team", status="open", reason="PRIVATE_FICTIONAL_NOTE")]
            path.write_text(json.dumps(review))
            check = run("--check")
            self.assertIn("Next: [team]", check)
            self.assertNotIn("PRIVATE_FICTIONAL_NOTE", check)
            self.assertNotIn("PRIVATE_FICTIONAL_NOTE", run())
            self.assertNotIn("PRIVATE_FICTIONAL_NOTE", (out / "lab_profile.json").read_text())
            run("--export-reader")
            with ZipFile(Path(tmp) / "reader/example-group/reader.zip") as archive:
                for name in archive.namelist():
                    self.assertNotIn(b"PRIVATE_FICTIONAL_NOTE", archive.read(name))
