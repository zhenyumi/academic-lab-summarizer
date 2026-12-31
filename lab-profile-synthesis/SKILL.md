---
name: lab-profile-synthesis
description: "Use after website extraction and publication review to synthesize an evidence-backed profile of one academic group. Covers PI training and appointments, current and prior research, team and alumni, methods, funding and dated hiring signals. Produces validated profile artifacts and a report for the single-lab workflow."
---

# Lab Profile Synthesis

Use the collected evidence for one group. Leave new searches, website retrieval, identity resolution and source review to the upstream workers. This skill runs offline. Keep research data in the private run directory, outside the skill installation and version control.

## Before running

1. Read [the evidence contract](references/lab-profile-synthesis-contract.md) and use [the execution guide](usage-guide.md) for portable commands.
2. Check that `lab_summary_input.json` identifies this lab and PI. Pin `as_of` to the observation date in `YYYY-MM-DD`. Preserve any selected discipline guidance and the actual study window.
3. Work in the same `lab_summaries/<lab_id>/` directory as both upstream workers. Require `lab_site_evidence.jsonl`, `publications.curated.json`, `publication_evidence.jsonl` and `research_theme_profile.json`. Keep the upstream plans, source logs, candidate records and audits for validation. Use `funding_records.jsonl` when the funding search has results or a verified empty result.
4. Stop on a failed upstream audit, broken references, missing required files or mixed lab identities. A documented unavailable research page or an empty reviewed publication list can proceed with limitations. Never substitute sample data.

## Review the evidence

- Use `site:<evidence_id>` and `pub:<candidate_id>` in `evidence_refs`. Current-paper references must resolve to confirmed or likely current-group works. Keep direct links and record IDs for awards and historical papers.
- Check the `career_event` object on individual `pi_info` website evidence rows. Preserve training, host lab, mentor, institution, research focus, partial dates and concurrent appointments. Require explicit evidence of a mentor relationship. Keep earlier work separate from current methods, funding and output.
- Review personal authorship, research stage and the current group's contribution independently. Include prior work for a new PI even with zero current-group works. Check search coverage before interpreting any zero. Describe only the themes supported in each observed year.
- Select up to six representative recent works. Inspect the actual abstract or already retrieved open text for every substantive summary. Use `metadata_only` with explicit missing fields and a repair hint for unsupported details. Leave other works at bibliographic detail.
- Count distinct people observed. Report alumni destinations with the observed denominator and flag unresolved roles. Review method quotes and who performed the work. Only verified `in_house` items establish group capabilities.
- Keep award periods, PI roles, other support and publication acknowledgments separate. An active project alone cannot establish funds for an opening.
- Review each role and requisition as of the observation date. Check explicit negatives, closures, deadlines, external funding requirements and competing statements. Only `confirmed_opening` supports a current opening claim. Keep postdoctoral and overall summaries separate.
- Explain gaps and source conflicts. Use at least two specific limitations and practical follow-up questions. Interpret the assessment as evidence coverage. Avoid lab rankings, applicant scoring or cross-lab comparisons.

## Generate and validate

The baseline artifacts must be produced by running `run_lab_profile_synthesis.py`. The parent workflow invokes this template automatically. For separate worker runs, copy the templates, including the shared formatter `dossier_sections.py`, into the run's `tools/` directory. The runner reads the canonical inputs in `--out` and writes all five worker artifacts there.

| Artifact | Check |
|---|---|
| `position_signals.json` | Role-specific observations, reasons, source dates and both summaries, even when the signal list is empty |
| `lab_summary_assessment.json` | Six dimensions with confidence, status, limitations and supporting records |
| `lab_profile.json` | Identity, date, source coverage, career, team, research, methods, funding, limitations and follow-up questions |
| `report.md` | Human-readable claims agree with the evidence, including weak or absent evidence |
| `lab_summary_audit.json` | Audit status, metrics, warnings, blocking findings and repair hints |

Correct unsupported conclusions at the source and regenerate affected artifacts. Run `audit_lab_summary.py` and `validate_lab_summary_artifacts.py` against the worker directory. A fixture check alone cannot validate a live run.

The parent workflow validates all three workers and records file hashes in `lab_summary_manifest.json`. Build with `build_lab_summary_html.py` only after validation succeeds. Validate the generated report package, then refresh `reports/index.html`. Deliver the indexed `report.html` with its matching Markdown and linked evidence. Any changed artifacts require fresh validation.
