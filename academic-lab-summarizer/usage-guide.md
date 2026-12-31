# Academic Lab Summarizer Usage Guide

Give the agent access to the repository and a known group homepage or official PI profile. Start with [SKILL.md](SKILL.md).

```text
Read academic-lab-summarizer/SKILL.md and investigate <lab-homepage-or-profile-url>.
```

The agent verifies the group, collects public evidence and reviews the results. The Python commands below run offline. Replace `<skills-root>` with the repository root containing the four skill directories and `<workspace>` with a private working directory.

## Try a fictional example

Use a new or empty `example-lab-001` directory. Keep it separate from live work.

```bash
scripts="<skills-root>/academic-lab-summarizer/scripts"
python3 "$scripts/build_dossier.py" "<workspace>/lab_summaries/example-lab-001" --example
```

## Build from collected evidence

1. Create `<workspace>/lab_summaries/<lab_id>/` and supply [lab_summary_input.json](references/academic-lab-summarizer-contract.md). Run the selector and read the guides it prints.
2. Gather the [collection files](references/academic-lab-summarizer-contract.md#collection-files) using the worker instructions. Record actual search coverage and missing evidence.
3. Run the builder. Review the dates, attributions, evidence links and limitations before sharing.

```bash
scripts="<skills-root>/academic-lab-summarizer/scripts"
out="<workspace>/lab_summaries/<lab_id>"
python3 "$scripts/select_disciplines.py" "$out"
# Collect or refresh the observations here.
python3 "$scripts/build_dossier.py" "$out"
```

## Revise a report

Rebuild in full after changing observations, dates or attribution. Mark deliberate curation decisions with `"reviewed": true` in `publications.curated.json`. Check the new counts and themes. The builder saves replaced working files under `review-backups/<task_id>/` inside the lab directory.

For editorial changes to derived artifacts, keep the profile, Markdown and audits consistent. After any necessary worker audits, use the following command to rerun validation and packaging without regenerating the worker outputs or audits.

```bash
python3 "$scripts/build_dossier.py" "$out" --finalize-only
```

Use the printed HTML, Markdown and index paths for the latest successful build. If validation fails, fix the reported issue and rerun. Earlier packages describe earlier observations.
