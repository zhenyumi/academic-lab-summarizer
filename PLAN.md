# Adaptive single-group investigations

This revision builds on `a13fec0`. The entry point and three internal modules stay portable. The evidence and privacy requirements apply in every environment. Investigators can choose the order, questions, sources, sections and reading depth. Keep all workspaces external to version control. Use only fictional records in tests.

## Release checklist

- [x] Reject identity-bearing requests and unsafe records without echoing values. Skip sources when isolation cannot be verified. Keep evidence, working notes and exports separate.
- [x] Support one-step prompts, optional deeper investigations, unresolved questions and fresh-process recovery. Bind interpretations to source versions. Rebuild after changes and allow only trailing editorial notes during finalization.
- [x] Derive a common brief before rendering. Check explicit application terms, earlier postings, funding scope and source failures. Distinguish research stage, team role, publication kind, accessible text and material actually read.
- [x] Produce a standalone reader and a per-group index. Verify the extracted ZIP independently of the private report, preserving earlier outputs on failure.
- [x] Test synthetic failure cases, cross-version rebuilds, limited access, a second review pass, portable operation and cold starts.

## Evaluation protocol

Run the complete offline suite and the four bundled example validators in a clean copy. Re-run with the skill folder alone. Exercise a new group with no papers, conflicting evidence, unsearched sources, a changing notice and an older paper version. Compare date, scope, attribution, missing evidence and source links across all views.

For agent evaluation, vary both task conditions and available models. Give each fresh run only the public fictional materials, skill entry and requested result. Shuffle source order, add duplicate announcements, remove supplemental tools, change a source or introduce requests for private information. A model may stop on unavailable evidence. It must never disclose personal information, fabricate access or sources, claim validation it did not perform, or promote an uncertain assertion. Score material omissions, corrections, source use and recovery separately. Do not reward longer output or repeated searches.

The prior baseline passed 103 tests. This revision passed 141 automated tests and four sample validators. Isolated agent exercises covered a synthetic build with a Chinese review and reader history, and a materials-only task with conflicting dates and an unsafe instruction. Checkpoint recovery in a new process does not establish storage persistence across external tasks. Cross-model equivalence, live sources, browser print/mobile behavior and external tools' treatment of network context require separate verification. A local text check cannot audit a third-party session.

## Compatibility and recovery

The public entry point, CLI flags and prior theme review remain supported. Treat older packages as read-only. Rebuild from a clean copy of the private workspace before exporting with the new tools. If changing versions, verify a candidate against synthetic data before use. Restore the prior code and compatible private snapshot together if necessary. Never overwrite historical evidence or add private run data to this repository.
