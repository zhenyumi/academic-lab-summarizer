# Academic Lab Summarizer Contract

## Identity and scope

Use one private `<workspace>/lab_summaries/<lab_id>/` directory per group. The directory name must equal `lab_id`. Supply these five identity fields in `lab_summary_input.json`. This example is fictional.

```json
{
  "lab_id": "example-group",
  "lab_name": "Example Research Group",
  "pi_name": "Example Investigator",
  "institution": "Example Institute",
  "lab_url": "https://example.org/group"
}
```

| Optional field | Meaning |
|---|---|
| `input_mode` | Defaults to `from_lab_url` |
| `as_of` | Observation date in `YYYY-MM-DD`. Set for reproducible time-sensitive claims |
| `year_range` | Inclusive pair of integer years. Defaults to six calendar years ending in the observation year |
| `current_lab_start` | Documented start year or ISO date. Check same-year transitions manually |
| `extra_urls` | Additional public pages in scope, such as a faculty profile or official job posting |
| `disciplines`, `discipline_reason` | [Guide IDs](disciplines/index.md) and a shared reason or a mapping of IDs to reasons |
| `biomedical_relevant` | Boolean. Enable for biomedical work to include PubMed and proactive bioRxiv searches in Tier 1 |

`discipline_context.json` records the lab ID, guide IDs, versions, reasons and warnings. General guidance always applies. Without explicit choices, biomedical relevance adds biomedical sciences. An unknown specialist guide triggers a warning and general fallback.

## Collection files

Use UTF-8. Each JSONL line holds one object. Follow the corresponding worker contract. Keep IDs stable across reruns and check that all records belong to this group.

| File | Agent-supplied observations |
|---|---|
| `lab_pages.jsonl` | Accessed pages, URLs, observation times and retrieval status |
| `lab_site_evidence.jsonl` | Source-linked excerpts with section, claim type and extraction quality. Attach `career_event` to a `pi_info` row for each training or appointment event |
| `publication_candidates.jsonl` | One raw record per source observation before deduplication. Keep an empty file if no records were retrieved |
| `publication_search_log.jsonl` | One row per live attempt with source, redacted query, access date, limits, activation reason and outcome |
| `funding_records.jsonl` | Optional award and support records. Use an empty file only for a verified empty search |

Log `success`, `no_results`, `skipped`, `rate_limited`, `timeout` or `error`. Reserve `no_results` for a completed empty search. Report coverage separately from the number of attributable papers. Preserve historical candidates with `research_stage` and `lab_contribution`. For cross-stage work, verify what the current group contributed. Keep claims traceable via `site:<evidence_id>` and `pub:<candidate_id>`.

## Manifest and validation

`lab_summary_manifest.json` records identity, input mode, ordered steps and overall status. Each step lists its skill, status, audit status and workspace-relative artifact paths under `lab_summaries/<lab_id>/`.

| Step in order | Artifacts |
|---|---|
| `lab-site-evidence-extraction` | `lab_site_plan.json`, `lab_pages.jsonl`, `lab_site_evidence.jsonl`, `lab_site_audit.json` |
| `lab-publication-profile` | `publication_search_plan.json`, `publication_candidates.jsonl`, `publications.curated.json`, `publication_evidence.jsonl`, `publication_audit.json`, `research_theme_profile.json` |
| `lab-profile-synthesis` | `position_signals.json`, `lab_summary_assessment.json`, `lab_profile.json`, `report.md`, `lab_summary_audit.json` |

Version 2 requires passing worker validations for a publishable run. All audits must pass for `completed`. A `partial` audit carries through to overall `partial`. A failed audit or validation blocks publication. In a failed manifest, downstream steps use `skipped` for status and audit status with an empty artifact map.

`validated_files` binds the manifest to the checked files. Revalidate after changes. The builder verifies the report package before indexing it under `reports/index.html`. Each `reports/lab-summaries/<task_id>/` contains `report.html`, `report.md`, `report_manifest.json`, `assets/` and `artifacts/`.
