# Academic Lab Summarizer

[中文说明](README.zh-CN.md)

Investigate one academic group from its public homepage or a PI profile. The report separates training history from the work of the current group, traces openings and resources to dated sources, and suggests questions that the available evidence leaves open.

## Try a synthetic report

Run these commands at the repository root with Bash and Python 3.9+ using only the standard library. The demo is offline and requires an empty destination. It prints the HTML, Markdown and index paths.

```bash
workspace=$(mktemp -d)
out="$workspace/lab_summaries/example-lab-001"
python3 academic-lab-summarizer/scripts/build_dossier.py "$out" --example
```

## Install for an agent

Run the installer for your client from the repository root. To install locally, append `--project /path/to/project`. Run `--validate` separately to check the four skill definitions. Use `--update` to refresh an installation. On Windows use Git Bash or WSL.

```bash
bash install-codex.sh
# Other clients
# bash install-claude.sh
# bash install-opencode.sh
# bash install-openclaw.sh
```

Give your agent a known group URL. For example, replace the placeholder below with an official page.

```text
/academic-lab-summarizer <lab-homepage-or-PI-profile-url>
```

The agent needs access to public webpages and relevant research databases for live work. It collects source excerpts, reviews matches and annotates the evidence. The Python scripts process local files offline. They cannot establish a mentor, an open job or available funding without suitable records.

## How to read a dossier

| Question | Check |
|---|---|
| What did the PI do before starting the group? | Training, previous labs, documented mentors, overlapping appointments and prior projects. A coauthor relationship alone cannot establish supervision. |
| What has the group contributed? | PI identity, earliest version, stage and project role are separate. Reviewed team work without PI authorship appears separately. Yearly themes use eligible current-group records. |
| What could a trainee learn? | In-house methods, facilities, collaborators and unverified mentions have separate labels. Alumni destinations cover observed cases only. |
| Is a position available? | Check the role, observation date, deadline, later closure, application route and funding conditions. Mixed-language and undated notices need human review. |
| Is the funding current? | Check the PI role, dates and status of each award. Acknowledgments and institutional support do not establish a hiring budget. |

The [discipline catalog](academic-lab-summarizer/references/disciplines/index.md) provides general guidance and eight specialist files. Select multiple guides when justified, and record the reasons. Subject guidance supports interpretation. Set `biomedical_relevant` separately for the PubMed and bioRxiv search policy.

## Workflow and verification

| Skill | Responsibility |
|---|---|
| [academic-lab-summarizer](academic-lab-summarizer/usage-guide.md) | Select the guides, validate the handoff and package each report. |
| [lab-site-evidence-extraction](lab-site-evidence-extraction/references/lab-site-evidence-contract.md) | Capture page context, source links, dates, people and notices. |
| [lab-publication-profile](lab-publication-profile/references/publication-profile-contract.md) | Preserve source observations, resolve versions, review attribution and log search coverage. See also [funding sources](lab-publication-profile/references/sources/funding/README.md). |
| [lab-profile-synthesis](lab-profile-synthesis/references/lab-profile-synthesis-contract.md) | Combine verified records, explain uncertainty and render the dossier. |

For collected data, prepare the [input files](academic-lab-summarizer/references/academic-lab-summarizer-contract.md) in a private `<workspace>/lab_summaries/<lab_id>/` directory. Set `out` to this path. Set `as_of` explicitly for reproducible date checks.

```bash
python3 academic-lab-summarizer/scripts/build_dossier.py "$out"
# After reviewing derived files and refreshing affected audits
python3 academic-lab-summarizer/scripts/build_dossier.py "$out" --finalize-only
```

A full build validates a temporary copy and archives replaced outputs in `review-backups/`. Mark deliberate publication decisions with `reviewed: true`. Finalization validates and packages existing files without regenerating the Markdown or rerunning worker audits. Update both report text and profile when editing manually.

Open `reports/index.html` to browse saved versions. A partial dossier can be useful for a new group. Read the source coverage and limitations before interpreting empty results. Assessment labels describe evidence coverage. Discovery, personalized rankings and comparison across labs are outside this workflow.

**Privacy.** Use only fictional examples in Git. Keep all investigation data, raw evidence, reports, backups and credentials outside the checkout. The local report package includes source records and may contain public contact details. Review the package before sharing.

## Validation

```bash
python3 -m unittest discover -s tests -v
python3 lab-site-evidence-extraction/scripts/validate_lab_site_artifacts.py --examples
python3 lab-publication-profile/scripts/validate_publication_profile_artifacts.py --examples
python3 lab-profile-synthesis/scripts/validate_lab_summary_artifacts.py --examples
python3 academic-lab-summarizer/scripts/validate_lab_summary_manifest.py --examples
python3 academic-lab-summarizer/scripts/smoke_report_outputs.py
python3 academic-lab-summarizer/scripts/check_migration_policy.py
```

## License

[MIT](LICENSE)
