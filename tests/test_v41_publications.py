"""Offline coverage and provenance checks for fictional search results."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "academic-lab-summarizer/modules/publications/scripts"
PUB = runpy.run_path(str(SCRIPTS / "run_publication_profile.py"))
VALIDATE = runpy.run_path(str(SCRIPTS / "validate_publication_profile_artifacts.py"))["validate_dir"]
LAB = dict(lab_id="example", institution="Example Institute", lab_name="Example Group",
           pi_name="Example Author", as_of="2030-02-12", publication_run_id="new")


def search(source="openalex", search_id="survey", **changes):
    return {**dict(source=source, run_id="new", search_id=search_id, accessed=LAB["as_of"],
                   channel="http", access_mode="anonymous", scope="author", outcome="success"), **changes}


def paper(attempt, number=1):
    return dict(candidate_id=number, title="Fictional field observations", year=2029,
                authors=[LAB["pi_name"]], doi="10.0000/synthetic.1", publication_type="peer_reviewed",
                source_id="test", source_db=attempt["source"], source_url="https://example.org/paper",
                source_validation_status="verified", run_id="new", search_id=attempt["search_id"],
                match_evidence=dict(pi_name_match=True, affiliation_match="confirmed", topic_overlap=True))


EMPTY = search("semantic_scholar", outcome="no_results", scope_complete=True)


def status(log, rows, plan=None):
    merged, _ = PUB["deduplicate_candidates"](rows)
    curated, _, _ = PUB["build_curated_and_themes"](merged, [], LAB, source_rows=rows)
    return PUB["_source_status"](plan or PUB["build_search_plan"](LAB), rows, curated["publications"], log)


class Coverage(unittest.TestCase):
    def test_interrupted_author_search_keeps_the_record_without_claiming_completion(self):
        lookup = search(search_id="single", scope="work", channel="plugin", access_mode="authorized")
        for flags in ({}, {"scope_complete": False}, {"rate_limit_state": {"failure_reason": "timeout"}}):
            survey = search(**flags)
            result = status([survey, lookup, EMPTY], [paper(survey), paper(lookup, 2)])
            row = result["sources"][0]
            self.assertEqual((result["coverage"], row["candidates"], row["work_lookups"]), ("partial", 1, 1))
            self.assertFalse(row["scope_complete"])
            self.assertEqual(row["channel"], "http")
        full = search(scope_complete=True)
        self.assertEqual(status([full, EMPTY], [paper(full)])["coverage"], "complete")

    def test_discovery_and_lookup_cannot_cover_author_search(self):
        for scope in ("discovery", "work"):
            lookup = search(scope=scope, scope_complete=True)
            result = status([lookup, EMPTY], [paper(lookup)])
            self.assertEqual(result["coverage"], "partial")
            self.assertEqual(result["sources"][0]["author_search_outcome"], "not_activated")

    def test_untagged_lookups_cannot_supply_records_for_an_author_claim(self):
        survey = search(scope_complete=True)
        row = paper(survey)
        lookup = search(scope="work")
        for item in (survey, row, lookup):
            del item["run_id"], item["search_id"]
        plan = PUB["build_search_plan"]({k: v for k, v in LAB.items() if k != "publication_run_id"})
        with self.assertRaisesRegex(ValueError, "Link repeated searches"):
            status([survey, lookup], [row], plan)

    def test_legacy_success_is_not_proof_on_rebuild(self):
        log = [search(), EMPTY]
        for item in log:
            for key in ("channel", "access_mode", "scope_complete"):
                item.pop(key, None)
        rows = [paper(log[0])]
        self.assertEqual(status(log, rows)["coverage"], "partial")
        archived = PUB["build_search_plan"](LAB)
        del archived["coverage_version"]
        self.assertEqual(status(log, rows, archived)["coverage"], "complete")

    def test_impossible_search_records_and_unsafe_labels_are_rejected(self):
        for changes in (dict(scope_complete="false"), dict(outcome="error", scope_complete=True),
                        dict(outcome="no_results", scope_complete=False), dict(outcome="no_results"),
                        dict(scope_complete=True, rate_limit_state={"failure_reason": "timeout"}),
                        dict(source="private/SENTINEL"), dict(source="doi"), dict(channel="SENTINEL@"),
                        dict(access_mode="unknown")):
            attempt = search(**changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError) as error:
                status([attempt], [paper(attempt)] if attempt["outcome"] == "success" else [])
            self.assertNotIn("SENTINEL", str(error.exception))

    def test_supplementary_source_requires_verified_provenance_and_replays(self):
        extra = search("new_archive", channel="mcp", access_mode="authorized", scope_complete=True)
        first = paper(extra)
        self.assertNotEqual(status([extra, EMPTY], [first])["coverage"], "complete")
        for changes in (dict(source_validation_status="unverified"), dict(source_url="file:///SENTINEL")):
            with self.assertRaises(ValueError):
                status([extra], [dict(first, **changes)])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            identity = out / "lab_summary_input.json"
            PUB["write_json"](identity, LAB)
            lookup = search(scope="discovery")
            PUB["write_jsonl"](out / "publication_candidates.jsonl", [first, paper(lookup, 2)])
            log = out / "publication_search_log.jsonl"
            PUB["write_jsonl"](log, [extra, EMPTY, lookup])
            PUB["run"](identity, out)
            self.assertEqual(VALIDATE(out), [])
            audit = json.loads((out / "publication_audit.json").read_text())
            self.assertEqual(audit["metrics"]["duplicates_merged"], 1)
            self.assertEqual(audit["metrics"]["confirmed"], 1)
            source = audit["source_status"]["sources"][-1]
            self.assertEqual((source["source"], source["tier"], source["role"]), ("new_archive", 2, "supplementary"))
            self.assertEqual((source["channel"], source["access_mode"]), ("mcp", "authorized"))
            path = out / "publication_search_plan.json"
            saved = path.read_text()
            plan = json.loads(saved)
            plan["search_sources"][0]["source"] = "new_archive"
            path.write_text(json.dumps(plan))
            self.assertTrue(any("source scope" in msg for msg in VALIDATE(out)))
            path.write_text(saved)
            PUB["write_jsonl"](log, [dict(extra, channel="plugin"), EMPTY, lookup])
            self.assertTrue(VALIDATE(out))
