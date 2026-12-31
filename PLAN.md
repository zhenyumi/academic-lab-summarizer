# Academic Lab Summarizer Plan

## Summary

This repository is the standalone successor to the lab deep-dive portion of the older tool collection. It does not preserve Finder workflows or legacy report scanning. The new package focuses on one known academic lab at a time.

## Architecture

- `academic-lab-summarizer` is the thin workflow entry point.
- `lab-site-evidence-extraction` gathers source-backed website evidence.
- `lab-publication-profile` performs publication discovery, attribution review, curation, audit, and theme synthesis.
- `lab-profile-synthesis` creates the final profile, required position signals, report, and audit.

## Required Capabilities

- Publication source priority ships in v1 and must stay in the publication profile contract (including proactive bioRxiv preprints for biomedical/neuroscience labs and cross-source deduplication).
- Global funding & resource retrieval (`references/sources/funding/`) covers active grants, historical grants, and non-grant support (intramural, startup, foundation, industry, fellowship tracks) worldwide.
- Position analysis is mandatory and must cover PhD, masters, undergraduate, postdoc, research assistant, technician, lab manager, staff scientist, other explicit roles, and no-signal cases.
- Publication-first degraded mode allows minimal or JS-rendered lab sites with explicit `unavailable` `research_direction` gaps to proceed to publication and funding profiling instead of blocking.
- Reports are generated from artifacts, not handwritten in the agent context.
- No Finder or legacy output compatibility is included.

## Validation Commands

```bash
python lab-site-evidence-extraction/scripts/validate_lab_site_artifacts.py --examples
python lab-publication-profile/scripts/validate_publication_profile_artifacts.py --examples
python lab-profile-synthesis/scripts/validate_lab_summary_artifacts.py --examples
python academic-lab-summarizer/scripts/validate_lab_summary_manifest.py --examples
python academic-lab-summarizer/scripts/smoke_report_outputs.py
python academic-lab-summarizer/scripts/check_migration_policy.py
```

## Development plan · 2027-01 · evidence and career-aware profiles

Baseline: `f48a10f`. Keep the four installable skills, a Python standard-library
baseline and agent-directed retrieval. The objective is to help someone decide
what a group has actually done, what its PI did in training, what resources and
openings are documented, and what still needs to be asked. The same dossier
should serve different research fields and different applicants.

### Scope and decisions

- Work on one known group. Keep lab discovery, personalized fit, applicant
  ranking and cross-lab comparison outside this release. Preserve the report
  directory and expose identifiers, observation date, data coverage, study
  window, discipline context and schema version for a future comparison skill.
- The agent gathers public sources, resolves ambiguity and reviews field-specific
  claims. Scripts preserve evidence, compute reproducible summaries and enforce
  consistency. A keyword alone cannot confirm a method, a mentor or an opening.
- Preserve raw evidence, explicit exclusions and version links across reruns.
  Mark absences precisely. An inaccessible service, an unsearched source and a
  successful search with no matches are different outcomes. Do not fill missing
  results from titles or infer grants, supervision or training from coauthorship.
- Handle a newly independent PI even when the current group has no verifiable
  papers. Separate personal authorship, project origin and current lab contribution.
  Keep uncertain and prior-stage work out of current lab counts and techniques.
- Maintain legacy example reading, four installer targets, local portability
  and English/Chinese user instructions. Keep research records and personal
  workspaces out of version control.

### Implementation and acceptance checklist

Each checkpoint below is a reviewable unit. Dependencies may be developed in
parallel. Before publishing a checkpoint, run its focused tests and update this
file. Resume from the first unchecked item after checking the actual diff and
the latest commits on main. Never overwrite an intervening remote edit.

- [x] **A. Safe handoff and validation.** Read the real artifact directory by
  default, keep explicit samples separate, and stop on missing or mismatched
  inputs before writing. Enforce validation at the workflow boundary. Support
  metadata-only work with explicit gaps. Test invalid, partial and complete runs.
- [x] **B. Publication evidence.** Verify PI identity before attribution, separate
  author order and correspondence, preserve stage, role and reviewed exclusions.
  Track versions, per-source observations before deduplication, retrieval limits
  and unknowns. Correct OpenAlex funding fields. Test short surnames, namesakes,
  changed affiliations, cross-year versions, reordered input and empty results.
- [x] **C. Website and positions.** Keep section, date and role context from
  extraction to report. Resolve negatives, deadlines, mixed roles, fellowship
  conditions, open-until-filled notices and later closures per posting. Reject
  unsupported positives. Verify role summaries against the same evidence.
- [x] **D. Career, methods and resources.** Collect sourced training and faculty
  events with partial dates, mentors, concurrent positions and research history.
  Show research evolution, project roles, team and alumni destinations, method
  ownership, grant timelines, PI roles, missing coverage and conflicts. Test
  duplicate people/awards, historical work, expired funding and weak evidence.
- [x] **E. Discipline guides.** Load a general reference plus relevant field
  files only. Support explicit and mixed disciplines, unknown-field fallback,
  recorded reasons and versions. Start with biomedical sciences, neuroscience,
  chemistry, computer science, mathematics, physics, engineering and social
  sciences. Test outside neuroscience and at field boundaries.
- [x] **F. Reports and release.** Align HTML, Markdown, index, validators,
  contracts, installation and both READMEs. Show source-linked evidence, coverage,
  uncertainty, dates and follow-up questions. Exercise a complete offline run
  from raw examples, a new-group case and a public-source case without committing
  its research data. Run all regression, example, packaging and installer checks.
  Record the actual verification scope and outstanding limitations.

### Release checks

In addition to the commands above, run
`python3 -m unittest discover -s tests -v` and the four installers with
`--validate` and a temporary `--project` target. Check report links and the
installed workflow, including a second execution with preserved inputs. Verify
the published tree against the tested files. Use ordinary fast-forward commits
on main. Roll back by reverting the relevant commits in reverse dependency order.

### Checkpoint log

- A · Canonical handoff, explicit evidence gaps and validation gates tested from raw fixtures through packaging and a failed rerun.
- C · Dated role-specific signals, negative notices and later closures verified through report validation.
- B · Verified identity conflicts, history and deduplication, search coverage, raw input preservation and synthetic sample links. Ignored runtime data outside standard directories as well.
- D · Tested PI history, current-group contributions, recruitment, team and funding against sources. A new group with empty publication input passes as partial with distinct coverage states.
- E · Wired the shared guide and eight optional field guides into input selection, profiles and manifests. Tested combined choices, unknown fields, portability and stale selections.
- F · Verified the shared report sections, evidence links, index, reviewed rebuilds, installer copies and bilingual instructions.

### Release verification and limits

- Passed 73 automated tests on Python 3.12, the four synthetic example
  validators, the report smoke test and the migration policy check.
- Validated and installed each of the four distributions in a separate
  temporary project. Built two offline packages per installation. Also
  exercised the copied synthesis templates and finalization instructions.
- Checked career attribution with a limited public-source example outside
  the checkout. No investigation records are included. The test covers
  supplied evidence through reporting, with incomplete source coverage.
- Public-source retrieval, name resolution and interpretation remain agent
  tasks. The release does not certify live availability of each database.
  Check role-specific text manually for multilingual or ambiguous postings.
  Rebuild after changing source observations. Finalization reuses existing
  audits and Markdown, so update those alongside any editorial changes.
- All tracked examples are synthetic. Keep investigation workspaces separate
  from the source checkout, including private report packages and backups.
