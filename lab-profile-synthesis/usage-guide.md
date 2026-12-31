# Lab Profile Synthesis Usage Guide

Run with Python 3.9 or newer and all four skills installed together. Set `SKILLS` to the directory containing the skills, `RUN` to a private workspace and `LAB_ID` to the group identifier. Keep credentials and unrelated notes outside the evidence directory. The report includes the collected evidence.

## Build from collected observations

Prepare [the inputs](references/lab-profile-synthesis-contract.md) under `$RUN/lab_summaries/$LAB_ID`. Use the same ID in the folder name and `lab_summary_input.json`. Check the observation date, study window and discipline choices. Read the general guide and any field guides printed by the selector.

```bash
set -eu
synthesis="$SKILLS/lab-profile-synthesis"
workflow="$SKILLS/academic-lab-summarizer"
out="$RUN/lab_summaries/$LAB_ID"
python3 "$workflow/scripts/select_disciplines.py" "$out"
```

Complete the website and publication observations, including source outcomes and any reviewed funding records. Run the offline workflow to execute the workers in order, check the audits, run all three validators, validate the manifest and package, then update the report index.

```bash
python3 "$workflow/scripts/build_dossier.py" "$out"
```

Review the printed HTML and Markdown. Check that prior-stage papers stay separate, missing details are explicit and each confirmed opening matches a specific dated posting. Reports with incomplete coverage should identify the missing sources. Fix source records and rerun the full workflow after changes to evidence, dates or attribution.

## Run synthesis separately

Use this route to inspect the baseline after both upstream workers have run. It writes derived artifacts directly in `$out`. Preserve any editorial changes before rerunning. Use the installed validators in place.

```bash
tools="$RUN/tools"
mkdir -p "$tools"
cp "$synthesis/templates/scripts/run_lab_profile_synthesis.py" \
   "$synthesis/templates/scripts/dossier_sections.py" \
   "$synthesis/templates/scripts/audit_lab_summary.py" "$tools/"
python3 "$SKILLS/lab-site-evidence-extraction/scripts/validate_lab_site_artifacts.py" "$out"
python3 "$SKILLS/lab-publication-profile/scripts/validate_publication_profile_artifacts.py" "$out"
python3 "$tools/run_lab_profile_synthesis.py" --input "$out/lab_summary_input.json" --out "$out"
python3 "$tools/audit_lab_summary.py" "$out"
python3 "$synthesis/scripts/validate_lab_summary_artifacts.py" "$out"
```

For reviewed editorial revisions, keep the JSON and Markdown consistent and rerun the audit and worker validation above. Finalize only when all required artifacts and audits are current. This mode validates and packages existing material without regenerating the worker outputs or audits.

```bash
python3 "$workflow/scripts/build_dossier.py" "$out" --finalize-only
```

A failed or fixture-only manifest cannot publish. The HTML builder checks validated file hashes. If the files changed, inspect the changes and repeat validation through the workflow. Existing report packages describe earlier observations.

## Check the installation offline

```bash
python3 "$SKILLS/lab-profile-synthesis/scripts/validate_lab_summary_artifacts.py" --examples
scratch="$(mktemp -d)"
python3 "$SKILLS/academic-lab-summarizer/scripts/build_dossier.py" \
  "$scratch/lab_summaries/example-lab-001" --example
```

The first command checks bundled worker examples. The second exercises the full workflow on synthetic observations in a fresh workspace. The synthesis runner's separate `--fixtures` mode is only for isolated worker tests.
