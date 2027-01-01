# Private evidence and authored draft

Use UTF-8 in a new private `lab_summaries/<lab_id>` folder outside the repository. Choose a stable simple ID such as `example-group`. JSONL means one object per line. Omit unrelated files. Use only clean public URLs, short excerpts and non-personal identifiers. When present, `lab_id` must match the directory. Keep positive integer IDs unique within each file. Preserve observations and add new IDs for later checks.

## Identity and pages

Start with [lab_summary_input.json](../examples/lab_summary_input.sample.json). Set `identity_status` to `verified` after confirming the group and PI. Use YYYY-MM-DD for `as_of`, `zh` or `en` for the report language and an optional documented `current_lab_start` at the observed precision. The report supplies the lab name, PI, institution and date.

- Record visited [pages](../examples/lab_pages.sample.jsonl) in `lab_pages.jsonl`. Use page_id, url and a concise public title. Include fetched_at and status_code when known.
- Put [excerpts](../examples/lab_site_evidence.sample.jsonl) in `lab_site_evidence.jsonl`. Each `site:N` uses evidence_id N, a matching source_url, a claim_type, a literal snippet, extraction_status (extracted or partial) and evidence_quality (profile_snippet or research_description). Preserve location in selector_or_offset as needed. Unavailable, skipped, link-only and failed visits cannot support claims. Use this route for public biographies, stated plans, staff, facilities and notices. Use paper passages for scientific findings.

For a `position_signal` group complementary observations by position_id, position_category and posted_date. Use separate IDs for different jobs. Add last_verified_date only after checking the original. In `notice_review`, quote the supporting basis from the snippet, choose full_notice or snippet for scope, and record status (accepting, rolling, conditional, invitation, closed, filled, unknown or detail). Optional original_count, remaining_count and contract_term need literal support. Record application_method, funding_requirement and application_deadline on the row when supported. Use ISO day dates. If the exact deadline cannot be represented, retain its wording in the excerpt and check manually. Check newer notices and conflicts before relying on old terms.

## Papers

Use [publication_candidates.jsonl](../examples/publication_candidates.sample.jsonl) for individual observations, including duplicates. Use a short source_db slug, string source_id, original source_url, source_validation_status (verified, unverified, unavailable or mismatch), publication_type (preprint, peer_reviewed or unknown) and the matching byline and year. Use the actual source of the passage, with a separate record for another version or source.

- Record author-specific corroboration in match_evidence. Use orcid_match or author_id_match only after checking. False denotes a contradiction. Record authors_complete, authors_truncated, author_rank and explicit author_roles (co_first, equal_contribution, corresponding, co_corresponding) when relevant.
- Keep research_stage (phd, postdoc, previous_lab, current_lab, cross_stage or unknown) separate from lab_contribution (led, co_led, collaboration, none or unknown). For team work without PI authorship, require one reviewed row with a complete byline, current role and stage, and team_contribution_quote and team_contribution_url under match_evidence. Keep the PI out of the credit.
- Link versions only after checking published_doi on a preprint or preprint_doi on a paper. Retain preprint_date with preprint_date_source_url and distinguish online_date. Use YYYY, YYYY-MM or YYYY-MM-DD. For a publication_notice record kind (correction_pending, withdrawn, retracted or corrected), date and source_url. Verify revised passages before using corrected. Keep excluded or uncertain matches as leads.
- In [publication_evidence.jsonl](../examples/publication_evidence.sample.jsonl) record each reading under its own `paper:N` evidence_id. Include candidate_id, identical source_url and source_version (normalized `doi:...`, otherwise `pmid:...`, `openalex_id:...` or `source_db:source_id`). Include a short snippet, a locator and the actual access_level and reading_level (abstract, partial_text or full_text). Do not store full papers. Use a distinct original URL for each version. Confirmed works support current attribution. Historical works can support prior contributions only. A team-only observation gives no PI authorship credit. Keep metadata-only leads in candidates.

Record searches separately in `publication_search_log.jsonl`. A lookup cannot establish complete author coverage. Use scope author, discovery or work. Match source to source_db. For repeated searches use matching distinct search_id values on log and candidates. An optional run_id on both separates refreshes. Keep scope_complete false for interrupted pagination. Use no_results only after a complete empty search. Other outcomes include success, skipped, rate_limited, timeout and error.

~~~json
{"source":"example_archive","scope":"work","outcome":"success","accessed":"2026-05-15","result_count":1,"channel":"mcp","access_mode":"anonymous"}
~~~

## Funding

Use [funding_records.jsonl](../examples/funding_records.sample.jsonl) for `grant:<record_id>`. Keep source_db, source_url, record_id, title and a short snippet. Match funder and award_id across copies. Use cycle_id to separate renewals. Preserve funding_type, status, pi_role, pi_match, institution_match and start_date/end_date. For explicit current confirmation include status_verified and last_verified_date. Separate publication_acknowledgment from government_grant, foundation or institutional_intramural support.

Use `funding_search_log.jsonl` for attempts. Match record_ids to the same source. Record partial, failed, rate_limited, privacy_skipped or not_searched when appropriate. A completed empty search uses no_results. Recheck the scope on the observation date when refreshing. Omit the records file if no source succeeded. For any log, supply channel and access_mode together when known. Never store requests or error bodies.

~~~json
{"source":"example_fund","outcome":"records","record_ids":[1],"checked_date":"2026-05-15","window":[2021,2026]}
~~~

## Draft

Run `--check` to inspect the usable keys and reconciled records. Write `draft.md` starting with the exact evidence line printed by that check. It binds all observations, including contrary and negative evidence. The line stays private. Edits to the prose need no new binding.

Use plain text, one paragraph per line. Headings (`## ` or `### `) name topics or questions. Use `- ` for list items. Leave URLs to the exporter. See [a fictional draft](../examples/draft.sample.md).

Put a marker after the passage it supports. A passage may span several sentences. Group compatible keys as `{{paper:1 paper:2}}`. Where support changes, write `First claim.{{site:1}} Second claim.{{grant:1}}`. For a separate question, transition or inference from nearby evidence with no new facts, end the paragraph with `{{note}}`. The marker disappears, the text stays public. Keep private notes outside the draft. At least one real citation is required.

With a draft, `--check` and the build list unused eligible keys, excerpts by work and ordered spans as [line, keys]. In the snapshot's `bindings.json`, compare `review.spans` with `review.evidence` by key. Check dates and authorship against the linked candidate or original notice. Each span runs from the previous marker or line start. Empty keys flag author text or a trailing passage to inspect. The same reader link may stand for distinct excerpts. A match establishes placement only. Keep irrelevant details out even if uncited.

## Resume and refresh

Resume only the intended group. Preserve independent investigations in separate folders. Recheck identity, dates, versions, team and announcements on refresh. When any input changes, compare with the last snapshot, revisit affected statements and omissions, then update the evidence line from `--check`. Never silently relink a stale draft. For pre-refactor workspaces keep old files read-only and bring verified original observations into a fresh folder.

Each build adds a private dated snapshot with the input evidence, draft, citation bindings and reports. Fix problems in inputs or draft and rebuild. Export regenerates reading copies from checked snapshots and refuses changes since the build. Only files from `reader/<lab_id>/` are for delivery. The ZIP cannot restore the research workspace.
