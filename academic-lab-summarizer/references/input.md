# One group per workspace

## Safe inputs

Follow [Privacy before every request](../SKILL.md#privacy-before-every-request) before visiting the first URL. Use public target facts only. Never supply a login, email or key. Check [host-managed lookups](access.md) separately. When resuming, use a separate clean working copy if older material contains private data. Keep unrelated notes outside it.

For a focused request, set `investigation_scope` to the relevant [review branches](review.md#decide-whether-to-deliver), e.g. `["notice", "funding"]`. Omit it for the full brief. Preserve the requested scope when access is poor. Keep user motivations and authorizations out of the file.

The offline checks reject common user or applicant fields, contact parameters, credentials and email addresses in queries. They cannot decide who a free-text name refers to or control an external tool. Inspect each request before sending it. If a source asks for personal data, skip it. Continue with public sources and explain the gap.

## Fresh, resume or refresh

- **Fresh or independent.** Start in a new private workspace. Use only the specified public materials and allowed public sources. Do the attribution and reading before comparing with another evaluation. Do not inherit its labels, queries, decisions or work counts. Never seed a real investigation from examples.
- **Resume.** Verify the group, observation date and scope before reopening its working folder. Preserve valid public rows, IDs and search attempts. Read the first failure or an optional [open lead](review.md#choose-the-next-check) and continue from there.
- **Refresh.** Keep the group's earlier validated snapshots. Check the current affiliation again. Set the new observation date and scope, then use a distinct `publication_run_id` to separate the new author searches from historical imports. Preserve earlier search IDs and dates. Recheck notices, membership, awards, versions and affected conclusions. Keep conflicting observations dated and report what changed, what was rechecked and what remains historical.

With only supplied material, give the bounded result that the material supports. An unchecked directory, registry or publication database remains a gap. If local tools are unavailable, cite the relevant passages directly and label the report unvalidated.

## Identity

Create `<private workspace>/lab_summaries/<lab_id>/lab_summary_input.json`. Keep `lab_id` stable and identical to its directory name. Use the same folder throughout an investigation. The example below matches the two collection guides. It is fictional. Use actual verified facts in live work.

```json
{
  "lab_id": "example-group",
  "pi_name": "Example Investigator",
  "institution": "Example Institute",
  "lab_name": "Example Research Group",
  "lab_url": "https://example.org/group",
  "identity_status": "verified",
  "as_of": "2030-01-15",
  "disciplines": ["engineering", "computer-science"],
  "discipline_reason": "The group describes prototypes and simulation software.",
  "biomedical_relevant": false
}
```

- Use `identity_status: "verified"` only after checking the official PI and group. If unresolved, pause. Omitted status is accepted for existing workspaces.
- Use an actual calendar date for `as_of`. Include optional `current_lab_start` only with appointment evidence. Use the precision the source provides. Do not infer a start date from the first paper.
- Optional `year_range` contains two inclusive years in order. Default is the observation year and five earlier years. `extra_urls` lists scoped public pages. `pi_id` or `orcid` can record verified author identifiers.
- Optional `publication_run_id` is a short neutral label such as `survey-2030-01`. Use [linked searches](../modules/publications/guide.md#link-searches-to-results) for new investigations and refreshes. Legacy workspaces still work without this field.
- Choose one or more [discipline IDs](disciplines/index.md). The general guide always applies. The separate boolean `biomedical_relevant` controls which databases must be checked.

Optional `report_language` is `zh` or `en` (default). Choose the language of the current request.
Optional `representative_count` defaults to six displayed works. Use a nonnegative integer or null for all eligible works. This is a presentation preference. Keep the remaining works in the record.

For a short-context handoff save only clean source references and [open questions](review.md). Never save chat transcripts. If the inputs are incomplete, preserve the collected public observations first. New evidence, new source checks and changes to review files require a full rebuild.

## Recovery

Use `python3 "$cli" "$out" --check` from [the workflow](../SKILL.md) at any point. It reports incomplete inputs first. A complete dry run builds a temporary report, validates it and discards it. It makes no web requests. A `READY` result describes file consistency. Review the underlying evidence even when every automated check passes.

| Observation | Next action |
|---|---|
| Privacy check | Stop. Inspect the named file locally. Use a clean public URL or excerpt and remove private fields from the working copy. Never paste blocked content into chat, logs or a new query. Recheck before continuing. |
| Wrong PI or directory ID | Stop. Find the correct workspace. Never change foreign records to force a match. |
| Missing input or invalid JSON | Use the named file and line. JSONL is one object per line without enclosing brackets or Markdown fences. |
| No research prose | Follow the explicit gap example in the [site guide](../modules/site/guide.md). |
| No current publications | Keep raw history and log all searches. An empty candidate file is valid. A failed search cannot establish zero papers. |
| Unsearched or failed funding lookup | Leave the funding file absent and disclose the gap. An empty file means a successful empty search. |
| Unsupported theme citation | Check stable work IDs and site evidence against the current sources. Fix the review. Never restore an excluded paper just to pass validation. |
| Interrupted run | Keep raw records. Check the previous report date. Fix the first error and rerun. A failed build leaves the last successful package in place. |

## Which files to edit

1. Correct facts in the inputs. Preserve raw source observations. Mark deliberate curation decisions in `publications.curated.json` with `reviewed: true` and justify them. Rebuild.
2. Put reviewed themes in `theme_review.json` and other supported findings, readings, questions or optional progress in [dossier_review.json](review.md). The [publication guide](../modules/publications/guide.md) gives the fields. Keep stable work IDs across renumbering. Do not repurpose a site evidence ID for another claim.
3. Use `--finalize-only` for limited editorial changes to the existing Markdown, such as appending a note. This rechecks the existing snapshot and does not regenerate the analysis. Changes to source data, reviews or attributions require a full build.
4. Keep `review-backups/`, reports and raw records private. The output package includes evidence. Verify that its observation date, sources and warnings describe this run before sharing.

## Adapt the report

Set optional `section_order` to bring selected sections immediately after the brief, for example `["funding", "positions"]`. Use each key at most once from `findings`, `positions`, `funding`, `career`, `trajectory`, `team`, `methods`. Keep the remaining evidence and limits available. Choose new topics through findings. The default order requires no setting.
