# Synthesis and report review

Use this module after collecting evidence for **one group**. It reads local files. Gather missing facts with the [site](../site/guide.md) and [publication](../publications/guide.md) modules. Store records outside the repository. Keep credentials, private notes and unrelated personal details out of all evidence and report files.

Apply [Privacy before every request](../../SKILL.md#privacy-before-every-request) to follow-up checks. Describe what a reader could ask or how a public posting says to apply. Never send a question, test a contact route, submit a form or share the report externally. Before delivery inspect the report and its evidence files for private fields, credentials and tracking links.

## Build and inspect

Use the paths and build command from the [main workflow](../../SKILL.md). Start this review after a successful build. A `partial` result permits a report with explicit gaps. Check each warning before delivery.

| Check | What to inspect |
|---|---|
| Inputs | Confirm the group, [observation date](../../references/input.md) and workspace. Check that the visit records and search log reflect actual attempts. |
| Generated evidence | Inspect `publications.curated.json`, `publication_evidence.jsonl`, `research_theme_profile.json` and both upstream audits. Use `discipline_context.json` to check selected guides and warnings. Guides inform interpretation and carry no evidentiary weight. |
| Synthesis outputs | Check `position_signals.json`, `lab_summary_assessment.json`, `lab_profile.json`, `lab_summary_audit.json` and `report.md`. Follow `site:<evidence_id>` and `pub:<candidate_id>` back to this run's evidence. Use direct URLs and record IDs for awards and prior work. |

## Check the evidence before interpreting it

### PI career and earlier projects

Follow the [career example](../site/guide.md) for the source row. Match each entry in `pi_career` to a public CV, institutional profile, appointment notice or alumni record. Check the person's identity at each institution.

- `career_event.stage` is required for a timeline entry. Use stages such as `phd`, `postdoc`, `previous_lab`, `first_independent`, `visiting` or `current_lab`. Omit unknown details. Keep concurrent appointments and the original date precision (`YYYY`, `YYYY-MM` or `YYYY-MM-DD`). A missing end does not establish an ongoing appointment.
- Only name a mentor when the snippet states a training relationship. Coauthorship or the same institution cannot establish supervision. The parser recognizes limited phrasing. Check `pi_career[].issues` for unsupported mentors and conflicting dates.
- Use separate current `pi_info` and `research_direction` rows for present-day roles and projects. Mark historical sections with `research_stage` and preserve headings. If the research page is inaccessible, record an explicit `research_direction` gap with `extraction_status: "unavailable"` and `evidence_quality: "none"`. Continue with the available publication evidence.

### Authorship, themes and search coverage

1. Check `author_identity` independently of group attribution. Inspect affiliations, version links, earliest preprint date and author contributions. Keep author order separate from correspondence. Check field conventions, especially alphabetical bylines.
2. Current totals use eligible `confirmed` and `likely` works. `publication_trajectory.prior_work` retains verified PI history. A qualifying cross-stage project can appear there and contribute once to the current count. `team_only` preserves explicitly supported team work without PI authorship separately. Never add either list to PI totals.
3. Inspect `publication_window`, `publication_sources` and `publication_coverage`. With `complete` coverage and zero eligible works, report no attributable works found in the checked sources and window. With `partial` or `unverified` coverage, current output remains unknown. An unsearched, skipped, inaccessible or rate-limited source cannot establish zero results. A new PI may have documented earlier work and current plans with no verified current papers.
4. Compare the documented training focus with current plans and the dated evidence in `publication_trajectory.evolution`. Missing years are inconclusive. Check automated theme labels against the cited papers. Describe a website-only theme as a stated direction.

For changes, follow the [publication review steps](../publications/guide.md#4-build-inspect-and-review). After rebuilding, verify that the generated theme profile, profile themes and Markdown agree.

### Important papers

Select representative works for the research questions. Six is a display default. Record [reading levels and article-specific fields](../../references/review.md). The window includes the observation year and preceding five calendar years. Prefer original, well-supported work across themes. Check for reviews, corrections, withdrawals, protocols and supplements. Explain a short selection with `selection_gap` when applicable. Other papers stay bibliographic.

Use verified open text for selected works when already available, otherwise a complete abstract. The scripts do not retrieve full text. Record actual reading depth separately from the legacy summary evidence tier. Use thesis, author contribution and open questions for viewpoints and reviews. Check `evidence_level` (`full_text`, `abstract` or `metadata_only`) and `summary_source` (`type`, `source_url`, `retrieval_status`). Read each extracted sentence. In `publication_overview`, keep `one_line`, `research_question`, `key_finding`, `methods` and `significance`. Leave unsupported fields empty, list their keys in `evidence_gaps` and give a specific `repair_hint`. With metadata alone, use the title as `one_line`, keep the question, finding and methods empty, and limit significance to a sourced theme connection.

### Team, alumni and methods

Use one `lab_member` or `alumni` observation per person and source. Include `person.name`, `role`, a stable `person_id` or `profile_url` and documented `start`, `end` and `destination` inside `person`. Distinguish degrees from roles. Review namesakes and `team_summary.unresolved_people`. Report the observed roster and `alumni_destinations_known` out of `alumni_count`. Avoid inferring placement rates.

Attach `methods` to current `research_direction`, `facility`, `pi_info` rows or eligible publications. Each reviewed item needs a `name`, `kind` (`technique` or `model`), `ownership`, boolean `verified` and a verbatim `quote` from the snippet or curated title and abstract. Include negatives and who performed the work. Set `verified` only after review. Only verified `in_house` items establish group capabilities. `collaborator`, `facility`, `mentioned`, `unknown` and automatic keyword hints stay separate in `methods_and_models.items`. Ask about access and training when unclear.

### Positions

Read `position_signal` rows by role and requisition. Use the same `position_id` across updates and distinct IDs for jobs sharing a page. Preserve `posted_date`, `application_deadline`, `last_verified_date`, `application_method` and `funding_requirement`. Use full calendar dates only. Check closures, explicit negatives and expired deadlines before asserting availability. Review `classification_reason` and `prior_observations`.

Treat legacy signals as triage only. Read the complete announcement. Use [notice review](../../references/review.md) for dated status. Never turn an original count into current availability. Require an identified role, substantive recruitment evidence and either an unexpired deadline or an application route verified on `as_of`. “Open until filled” requires verification. Conditional funding and incomplete notices may be `likely_opening`. A generic invitation cannot confirm a role. `closed_or_past`, `unknown` and `none` mean different things. Keep the overall and postdoctoral signals separate.

### Funding

- An absent `funding_records.jsonl` produces `not_searched` with a null active count. Use an empty file only for a successful search with no matches (`no_results`). Disclose failed or unsearched sources separately. With `records`, counts cover only the supplied records.
- For each direct observation include `record_id`, `source_db`, `source_url`, `funder`, `title`, `funding_type`, `status`, and documented `award_id`, `pi_role`, `start_date`, `end_date`, `snippet` and `last_verified_date`. Verify PI and institution. Preserve amount and currency only when reported. Normalize `funder_id` and `project_id` across sources. Use `cycle_id` to separate renewals.
- Inspect `funding_summary.timeline` with `record_ids`, `source_urls`, resolved status and `issues`. An `active` claim needs compatible dates or explicit confirmation (`status_verified: true`). Expired support is normally `historical`. Conflicting active claims, uncertain boundaries, future starts and identity conflicts need review. Keep unknowns separate from expired awards.
- Distinguish direct grants, institutional or other support, website mentions and publication acknowledgments. Neither a paper acknowledgment nor an award amount establishes funding for a hire.

## Release checks

Use the index to identify the group, date and major uncertainties. The opening brief can add roles, counts, conditions and evidence. Check both against the original record. A shorter view must keep the same status and scope. Put the full explanation in one relevant topic and check the return path from its source. Keep provenance, detailed coverage and working records separate from the opening.

Review the assessment dimensions and explain limitations that change interpretation. For quantitative results verify the version, figure or page, population, comparator, units, absolute or relative change and relevant uncertainty. Preserve caveats beside the finding. Avoid generic follow-ups when a reviewed question already states what remains unresolved. Assess coverage without ranking groups or applicants.

The full workflow generates and checks the synthesis audit automatically. For editorial notes on an already validated report, preserve the generated theme block and run `python3 "$cli" "$out" --finalize-only`. This mode rechecks existing artifacts. Changed evidence, scope, themes or attribution require a full build. After review use `--export-reader`. Inspect the isolated reader ZIP and privately return the requested reading files with limitations. Do not distribute the workspace index or raw package.
