# Single-lab workflow

Baseline `df17565`. This plan supersedes the four-entry design. The goal is a portable
skill that a model can follow from a public lab URL to a checked report, one step at
a time. Keep public-source gathering with the agent and deterministic processing in
standard-library Python. Keep the working directory private and external to Git.
Use only fictional records, URLs and identifiers in tests and examples.

## Boundaries

- One discoverable `academic-lab-summarizer/SKILL.md` and one agent descriptor.
  Three internal modules handle website evidence, publications and funding,
  and synthesis. Retain the discipline guides and per-source references.
- One known lab per run. No discovery, comparison, rankings or applicant profiles.
  Keep links to source evidence, the existing artifact names and old report reading.
- A search failure, a verified empty search and missing coverage remain distinct.
  Do not infer supervision, ownership, funding for a hire or live openings.
  Retain PI training and verified team work separately from current PI counts.

## Work and acceptance

- [x] **Layout and instructions.** Move code, tests and references together.
  Eliminate extra agent entry points, template copying, duplicated usage guides,
  obsolete migration rules and fixture switches at the orchestration layer.
  Keep targeted tests for legacy reading, required metadata and source policies.
  Align both READMEs with the same commands. A copy of the skill alone must work.
- [x] **Guided execution.** Provide one command with a read-only readiness check.
  Report the first missing step, exact file or offending JSONL line and a concrete
  recovery action. Use small, valid examples and ordered instructions. Explicitly
  handle ambiguous identity, unavailable pages, partial searches, rate limits,
  weak role evidence, language uncertainty and interrupted work. Never fabricate
  visits, fill absent sources with examples or discard a prior run on failure.
- [x] **Reviews and validation.** Separate collection, reviewed interpretation and
  rendering. Persist reviewed themes using stable evidence identities. Rebuild
  downstream text and data from the review. Reject stale or conflicting reviews
  with a repair path. Verify that finalizing existing files cannot silently publish
  a changed theme, a stale report or fabricated audit metrics. Keep one audit
  implementation per stage, fail early, and avoid launching identical validators
  twice on the same inputs. Retain package links, hashes, status and privacy checks.
- [x] **Release.** Run the full test suite plus a clean standalone demo, rerun,
  selective review, failure recovery and package validation. Check bilingual
  examples, internal links and the number of invoked steps. Record results and
  limitations below. Compare the tested Git tree with the published main branch.

## Verification

A clean export passed 95 offline tests, four example validators and both
README demonstrations. The isolated copy test builds directly from the
guide examples, with the skill folder alone. The same fictional full build
started 11 Python scripts including the CLI, down from 18 at baseline.

Tests cover ambiguous targets, interrupted collection, mismatched lab IDs,
search failures, empty searches, prior appointments, unsupported attribution,
reviewed themes, stale audits, package integrity and older report layouts.
They use synthetic records. Live source availability, model adherence and the
meaning of quoted evidence still require review in each investigation.

## Release and rollback

Compare the Git tree on main with the tested index after publishing. Revert
the implementation commit to restore the previous layout if needed. Private
workspaces and previously generated reports stay outside the repository.
