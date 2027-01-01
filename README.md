# Academic Lab Summarizer V5.0

[中文说明](README.zh-CN.md)

Give an agent the [skill directory](academic-lab-summarizer/) and an official group URL. Ask about one lab, its research, PI, team, funding or openings. For example, ask which projects began before the PI moved and what the current team contributed.

The model reads the sources, writes the report and reviews the complete result. Python checks local observations, versions, dates and citations, then exports the same draft to Markdown and HTML. A check can establish where a passage came from. The author still has to decide whether it supports the conclusion.

## Try the fictional lab

Run from the repository root with Python 3.11 or newer. The skill uses only the standard library. The demo loads [a sample draft](academic-lab-summarizer/examples/draft.sample.md) and fictional evidence offline.

~~~sh
workspace=$(mktemp -d)
out="$workspace/lab_summaries/example-lab-001"
cli="academic-lab-summarizer/scripts/build_dossier.py"
python3 "$cli" "$out" --example
python3 "$cli" "$out" --check
python3 "$cli" "$out" --export-reader
python3 -m unittest discover -s tests
~~~

## Investigate a group

Follow [the workflow](academic-lab-summarizer/SKILL.md), [evidence format](academic-lab-summarizer/references/input.md) and [reading guidance](academic-lab-summarizer/references/review.md). Use only public target facts. Keep user identity and application materials out of requests and records. Check [access](academic-lab-summarizer/references/access.md) before every lookup. Never contact anyone.

Keep the workspace private and outside Git. Use `--check` for citation keys and the evidence stamp. Write `draft.md` yourself. Run the CLI with the lab directory alone to save a snapshot. The build lists uncited evidence and shows where each paper's excerpts appear in the draft. Revisit the original findings and limits even when all excerpts are cited. Read the result, revise and rebuild before exporting. Only the reading directory or selected files in it are for delivery. Add `--history` to export earlier snapshots of this group.

When upgrading from V4.1 or earlier, keep old reports read-only and recheck the original observations in a new workspace. V5.0 removes automated theme and report generation, the old preparation and finalization flags, and legacy snapshot replay.

[MIT license](LICENSE)
