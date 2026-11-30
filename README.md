# Academic Lab Summarizer Agent Skills

An **evidence-first** AI agent skill pack for deep-diving a single Principal Investigator's academic lab — built for postdocs, PhD applicants, and researchers evaluating a lab's scientific direction, recent output, funding capacity, mentorship ecosystem, and open positions.

[中文版本 / Chinese version](README.zh-CN.md)

## Why This Exists

When evaluating a target PI's lab, the hardest questions cannot be guessed from a homepage snippet:

1. **What does the lab actually work on right now?** (Distinguishing PI-led senior-author output and active preprints from tangential collaborations or outdated website text.)
2. **What model systems and techniques does the lab use?** (e.g., mouse/zebrafish/human cohorts, electrophysiology, two-photon imaging, single-cell transcriptomics, computational modeling.)
3. **Does the lab have active or upcoming funding capacity?** (Tracking active grants, historical grant continuity, institutional/intramural backing, startup/endowment support, foundations, and industry partnerships worldwide.)
4. **Are there real recruitment signals or mentorship indicators?** (Separating confirmed role-specific openings from generic "Join us" banners, plus observed team structure and alumni outcomes.)

Every claim in the generated dossier points back to traceable evidence (`[site:N]`, `[pub:N]`), keeps ambiguous paper matches isolated, and surfaces explicit gaps instead of fabricating plausible answers.

## Architecture & Skills

| Skill | Responsibility |
|---|---|
| `academic-lab-summarizer` | Thin orchestrator connecting all three stages, enforcing validation gates, and building the unified `reports/index.html`. |
| `lab-site-evidence-extraction` | Extracts structured evidence from the lab website and optional `extra_urls` (research directions, PI info, current members, `alumni`, `funding_signal`, `publication_ref`, `position_signal`). Supports **publication-first degraded mode** when a site is minimal or JS-rendered. |
| `lab-publication-profile` | Runs documentation-driven live retrieval across **Tier 0** (lab website), **Tier 1** (OpenAlex, Semantic Scholar, plus PubMed & proactive bioRxiv preprints when `biomedical_relevant: true`), and **Tier 2** (Crossref, medRxiv, arXiv). Performs cross-source DOI/title deduplication, preprint-to-published linking, domain-agnostic theme clustering, PI senior-author trajectory tracking, and optional global funding retrieval (`funding_records.jsonl`). |
| `lab-profile-synthesis` | Synthesizes `position_signals.json` (including dedicated `postdoc_position_signal`), 6-dimension `lab_summary_assessment.json`, enriched `lab_profile.json` (methods/model systems, team & alumni, senior-author trajectory, active/historical/non-grant funding), `report.md`, and an interactive HTML dossier (`report.html`). |

## Global Funding & Resource Coverage

Funding retrieval (`lab-publication-profile/references/sources/funding/`) covers **active**, **historical**, and **non-grant** support worldwide:

- **Direct Public Grant APIs**: US **NIH RePORTER** (NINDS, NIMH, NIA, NIDA, BRAIN Initiative, R01/U01/R35/K99), US **NSF Awards**, EU **CORDIS / OpenAIRE** (ERC Starting/Consolidator/Advanced/Synergy, Horizon Europe, MSCA), and UK **UKRI Gateway to Research** (MRC, BBSRC, EPSRC).
- **Regional & Global Portals**: Guides for Wellcome Trust, SNSF (Switzerland), DFG GEPRIS (Germany), CIHR/NSERC (Canada), NHMRC/ARC (Australia), JSPS/KAKEN (Japan), NSFC (China), and ANR (France).
- **Universal Zero-Cost Baseline**: OpenAlex `grants[]`, PubMed `<GrantList>`, and Crossref `funder[]` automatically capture historical and recent grant acknowledgments globally.
- **Non-Grant & Institutional Support**: Intramural institutes (HHMI, Max Planck, Allen Institute, Janelia, Francis Crick, RIKEN, NIH DIR), university startup packages & endowed chairs, private foundations (Simons/SFARI, CZI, Kavli, BBRF, MJFF), pharma/biotech partnerships, and fellowship-hosting tracks.

## Requirements

- **Python 3.9+** (all shipped runners, auditors, validators, and HTML builders use the Python standard library only).
- One supported AI coding agent:
  - [Claude Code](https://claude.ai)
  - [Codex CLI](https://github.com/openai/codex)
  - [OpenCode](https://opencode.ai)
  - [OpenClaw](https://clawhub.ai)

## Installation

Clone the repository and run the installer for your agent:

```bash
git clone https://github.com/zhenyumi/academic-lab-summarizer.git
cd academic-lab-summarizer

./install-claude.sh      # Claude Code (~/.claude/skills)
./install-codex.sh       # Codex CLI
./install-opencode.sh    # OpenCode
./install-openclaw.sh    # OpenClaw
```

Useful installer flags (supported across all four scripts):

- `--project /path/to/project` — install into a project workspace instead of global skills
- `--categories "skill1,skill2"` — install a subset of skills
- `--update` — refresh only modified skills
- `--validate` / `--list` / `--dry-run` / `--verbose` / `--force` / `--uninstall`

> **Platform note:** Installers are Bash scripts (macOS, Linux, or Windows via Git Bash / WSL). Run with `bash` rather than `sh` or `zsh`.

## Usage

Invoke the full workflow in your agent with a lab URL (or PI + lab details):

```text
/academic-lab-summarizer https://example.edu/doe-lab
```

Or invoke individual worker skills:

```text
/lab-site-evidence-extraction https://example.edu/doe-lab
/lab-publication-profile "Jane Doe, Example University"
/lab-profile-synthesis lab_summaries/example-lab-001
```

Example prompts:

```text
"Summarize <PI Name>'s lab at <Institution> (<lab-url>) for a postdoc evaluation. Include biomedical/neuroscience PubMed + bioRxiv preprints, active and historical funding, team/alumni, and position signals."
"Run a publication-first lab profile for <PI Name> using OpenAlex, Semantic Scholar, PubMed, bioRxiv, and NIH/ERC/UKRI funding records."
"Check whether <lab-url> has confirmed postdoc or PhD openings versus generic join-us language."
```

## Outputs & Report Features

Each run writes structured artifacts under `lab_summaries/<lab_id>/` and a self-contained report package under `reports/lab-summaries/<task_id>/`:

```text
lab_summaries/<lab_id>/
  lab_summary_input.json
  lab_site_plan.json / lab_pages.jsonl / lab_site_evidence.jsonl / lab_site_audit.json
  publication_search_plan.json / publication_candidates.jsonl / publications.curated.json
  publication_evidence.jsonl / publication_audit.json / research_theme_profile.json
  funding_records.jsonl              # Optional global active/historical/non-grant funding
  position_signals.json / lab_summary_assessment.json / lab_profile.json
  report.md / lab_summary_audit.json / lab_summary_manifest.json

reports/lab-summaries/<task_id>/
  report.html                        # Primary interactive HTML dossier
  report.md                          # Matching Markdown report
  report_manifest.json               # Indexed by reports/index.html
  assets/
  artifacts/
```

The generated `report.html` includes:

- **Sticky navigation** with scroll-based section highlighting (`Themes`, `Publications`, `Positions`, `Methods`, `Funding`, `Team`, `Assessment`, `Report`, `Audits`, `Sources`)
- **Clickable evidence references** (`[site:N]`, `[pub:N]`) that expand the evidence drawer, highlight the source snippet, and provide a floating return button
- **Selected important publications** (theme-diverse, last 3–5 years, PI name highlighted, structured `Research Question / Key Finding / Methods / Significance` with explicit `Full Text`, `Abstract`, or `Metadata Only` indicators)
- **Methods & Model Systems pills**, **Active / Historical / Non-Grant Funding breakdown**, and **Senior-author Trajectory, Team & Alumni overview**
- **Unified multi-lab index** (`reports/index.html`) showing assessment status, postdoc signal, active grants, and senior-author publication counts across all researched labs

> **Note:** Bundled runners are deterministic standard-library baselines that operate on retrieved artifacts or `examples/` fixtures without making hidden network calls. During live runs, the agent performs website extraction and follows `references/sources/` to query publication and funding APIs via `curl`.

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

MIT License. See [LICENSE](LICENSE).
