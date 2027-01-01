# Academic Lab Summarizer V5.1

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

Work privately outside Git. Use `--check` for eligible keys and the evidence stamp. Write `draft.md`, then run the CLI with just the lab directory. In the snapshot's private `bindings.json`, review each passage against its own excerpts, including distinct citations on the same line. Check text without sources for new facts. Revisit the original works for missed findings even if every excerpt is cited.

Read the full report and rebuild after edits. Deliver only the requested files from the reading directory. Compare copies with the SHA-256 values printed by `--export-reader`. Add `--history` for earlier snapshots of the same lab. For V4.1 and earlier, preserve the old reports and recheck observations in a new workspace.

[MIT license](LICENSE)
