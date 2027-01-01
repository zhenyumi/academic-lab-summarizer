# Academic Lab Summarizer

[中文说明](README.zh-CN.md)

Investigate one academic group using an official lab or PI page. The report separates the PI's training and previous work from the current group's research. It also covers people, methods, funding and dated openings, with source links and unresolved questions.

## Ask an agent

Give the agent the [complete skill directory](academic-lab-summarizer/) and replace the URL below.

```text
Read academic-lab-summarizer/SKILL.md and investigate <official URL>.
Check what the PI did before starting the group and what the group leads now.
Verify openings and funding, cite the evidence and explain any gaps.
```

The agent visits public sources. Local scripts check the records and produce Markdown, HTML and a version index. Keep each lab's working files outside the repository. The workflow does not rank labs or collect applicant profiles.

## Privacy

Send only public target details. Never use the user's identity, email, affiliation, CV, preferences or chat history. Never contact people, submit applications or publish reports. Browsing and direct requests stay signed out. If explicitly authorized for this task, an isolated [host-managed operation](academic-lab-summarizer/references/access.md) may read public records through an account. Searches may be retained or count against quota. Installation alone grants no permission. Private libraries, writes and extra charges stay out of scope.

The agent checks requests before sending them. Offline checks catch common private fields, email queries and credential-bearing links. They cannot identify every person in free text or control external tools. See the [privacy rules](academic-lab-summarizer/SKILL.md#privacy-before-every-request).

## Try a fictional example offline

Run from the repository root. The command prints the report and index paths.

```bash
workspace=$(mktemp -d)
out="$workspace/lab_summaries/example-lab-001"
cli="academic-lab-summarizer/scripts/build_dossier.py"
python3 "$cli" "$out" --example
```

## Follow a real investigation

Choose from available native tools, plugins, MCP operations or public documents for each question. No server, provider or personal key is required. Record the original source separately from the access path. A ranked search can reveal an overlooked paper without establishing the author's complete bibliography.

The [scope review](academic-lab-summarizer/references/review.md#decide-whether-to-deliver) distinguishes completed, limited, interim and failed investigations from file validation. Full investigations cover career, research, papers, methods, team, funding and openings. For a narrower question, set `investigation_scope` in the input, for example `["notice"]`. Keep a dated answer or the reason for stopping in each lead's `public_note`. Unfinished questions call for another useful check or an explicit handoff.

Start with the [workflow](academic-lab-summarizer/SKILL.md), [input format and recovery](academic-lab-summarizer/references/input.md) and [discipline guides](academic-lab-summarizer/references/disciplines/index.md). Keep the three modules together. They share one entry point.

| Stage | What to verify |
|---|---|
| [Website](academic-lab-summarizer/modules/site/guide.md) | PI identity, documented mentors, appointments and dated recruitment notices |
| [Publications and funding](academic-lab-summarizer/modules/publications/guide.md) | Authorship, earliest versions, project roles, search coverage and award status |
| [Synthesis](academic-lab-summarizer/modules/synthesis/guide.md) | Theme citations, uncertain claims, coverage gaps and the saved report |

Use `--check` for a disposable build and one suggested next check. Pursue a different lead if it matters more. Keep author searches separate from single-paper lookups. A successful build cannot establish coverage or scientific accuracy. Use `--prepare-review` for themes and `--prepare-dossier-review` for [findings, reading depth and handoff](academic-lab-summarizer/references/review.md). Set `report_language` to `zh` for Chinese presentation.

Read the short index to choose a dated report. Its opening brief links to topic sections. Follow citations to their sources and back. The publication directory links works, versions and verified resources separately. Check each decisive passage against the report, then read the shortest claim against that passage. Recheck changed review keys before accepting new stamps.

Rebuild after changes to evidence or review. Reserve `--finalize-only` for trailing editorial notes. Run `python3 "$cli" "$out" --export-reader` to produce standalone reading files and a checked ZIP. Add `--history` for compatible versions of this group. Resume from the private workspace. Never distribute the raw workspace or cross-group index.

Upgrading from the four-skill layout? Use the single folder above. Existing report packages remain readable. Regenerate old audits from the original observations before finalizing again.

Run the offline tests with `python3 -m unittest discover -s tests -v`.

[MIT license](LICENSE)
