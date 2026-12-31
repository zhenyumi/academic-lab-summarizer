# Publication Profile Contract

## Purpose

`publication_search_plan.json`, `publication_candidates.jsonl`, `publications.curated.json`, `publication_evidence.jsonl`, `publication_audit.json`, and `research_theme_profile.json` define the inputs, candidates, curation, evidence, audit, and research themes for lab publication profiling.

## Input

Lab identity fields and optional `lab_site_evidence.jsonl` from `lab-site-evidence-extraction`.

### `lab_summary_input.json`

```json
{
  "lab_id": "example-lab-001",
  "lab_name": "Doe Example Lab",
  "pi_name": "Jane Doe",
  "institution": "Example University",
  "lab_url": "https://example.org/doe-lab",
  "input_mode": "from_lab_url",
  "biomedical_relevant": true,
  "previous_run_artifacts": {
    "lab_site_evidence_jsonl": "lab_summaries/example-lab-001/lab_site_evidence.jsonl"
  }
}
```

Required:
- `lab_id`, `lab_name`, `pi_name`, `institution`, `lab_url`

Optional:
- `biomedical_relevant`: Boolean; defaults to false. If true, PubMed is required.
- `input_mode`: `from_lab_url`.
- `previous_run_artifacts`: Paths to artifacts from previous lab-summary steps.

## Output: `publication_search_plan.json`

```json
{
  "lab_name": "Doe Example Lab",
  "pi_name": "Jane Doe",
  "institution": "Example University",
  "lab_type": "biomedical",
  "biomedical_relevant": true,
  "year_range": [2020, 2026],
  "search_sources": [
    {
      "source": "lab_website",
      "tier": 0,
      "role": "primary_context",
      "rationale": "Lab site evidence contains publication references; PI-curated publication list provides authoritative attribution."
    },
    {
      "source": "openalex",
      "tier": 1,
      "role": "primary",
      "rationale": "Default structured starting point for author/works lookup."
    },
    {
      "source": "semantic_scholar",
      "tier": 1,
      "role": "supplementary",
      "rationale": "Enrichment, ranking, and cross-checking."
    },
    {
      "source": "pubmed",
      "tier": 1,
      "role": "conditional_primary",
      "rationale": "Lab is neuroscience; PubMed is required for biomedical labs."
    },
    {
      "source": "crossref",
      "tier": 2,
      "role": "verification",
      "rationale": "Activated if Tier 1 metadata incomplete or no confirmed publications."
    },
    {
      "source": "biorxiv",
      "tier": 2,
      "role": "supplementary",
      "rationale": "Activated if lab is life-science and recent preprints expected."
    }
  ],
  "excluded_sources": [
    {
      "source": "google_scholar",
      "reason": "Not recommended as automated primary source."
    }
  ]
}
```

### Required Fields

- `lab_name`, `pi_name`, `institution`: Lab identity.
- `search_sources`: Array with `source`, `tier`, `role`, and `rationale` for each selected source.
- `biomedical_relevant`: Boolean; if true, PubMed is required.
- `year_range`: Search year range.
- `excluded_sources`: Array with `source` and `reason` for excluded sources.

## Output: `publication_candidates.jsonl`

One JSON object per line:

```json
{
  "candidate_id": 1,
  "title": "Synthetic patterns in model A",
  "authors": ["Jane Doe", "A. Example"],
  "year": 2024,
  "doi": "10.0000/example.paper",
  "source_db": "openalex",
  "source_id": "W_EXAMPLE",
  "source_url": "https://example.org/works/W_EXAMPLE",
  "venue": "Example Journal",
  "publication_type": "peer_reviewed",
  "match_evidence": {
    "pi_name_match": true,
    "affiliation_match": "confirmed",
    "topic_overlap": true,
    "coauthor_overlap": false,
    "lab_page_overlap": false
  }
}
```

### Required Fields

- `candidate_id`: Unique integer ID.
- `title`: Publication title.
- `authors`: Array of author names.
- `year`: Publication year.
- `source_db`: Source database (`openalex`, `semantic_scholar`, `pubmed`, `crossref`, `arxiv`, `biorxiv`, `medrxiv`, `lab_website`).
- `source_id`: ID in the source database.
- `publication_type`: `peer_reviewed`, `preprint`, or `unknown`.
- `match_evidence`: Object describing match indicators.

### Optional Fields

- `doi`: DOI if available.
- `source_url`: URL in the source database.
- `venue`: Journal or conference name.
- `abstract`: Abstract or summary text from the source database when available.
- `match_tier`: Derived match tier (`confirmed`, `likely`, `ambiguous`, `rejected`) set during curation.
- `online_date`, `preprint_date`, `metadata_date`: Supplementary dates when available.
- `funding_acknowledgments`: Array of funder objects/strings (e.g., `{"funder": "Example Funder", "award_id": "EXAMPLE_AWARD"}`) extracted from OpenAlex `funders[]` and `awards[]`, PubMed `<GrantList>`, or Crossref `funder[]`.
- `published_doi`: Journal DOI when a preprint candidate already has a published version, used during cross-source deduplication.

## Output: `publications.curated.json`

```json
{
  "lab_id": "example-lab-001",
  "publications": [
    {
      "candidate_id": 1,
      "title": "Synthetic patterns in model A",
      "authors": ["Jane Doe", "A. Example"],
      "year": 2024,
      "doi": "10.0000/example.paper",
      "venue": "Example Journal",
      "match_tier": "confirmed",
      "match_rationale": "PI is author, affiliation confirmed, topic matches lab site research direction.",
      "source_db": "openalex"
    },
    {
      "candidate_id": 5,
      "title": "Screening in synthetic models",
      "authors": ["J. Doe", "B. Example"],
      "year": 2023,
      "match_tier": "ambiguous",
      "match_rationale": "Author initials match PI but full name not confirmed; no affiliation data.",
      "source_db": "semantic_scholar"
    }
  ],
  "tier_counts": {
    "confirmed": 3,
    "likely": 2,
    "ambiguous": 1,
    "rejected": 0
  }
}
```

### Required Fields

- `lab_id`: Lab identifier.
- `publications`: Array with `candidate_id`, `title`, `authors`, `year`, `match_tier`, `match_rationale`, `source_db`.
- `tier_counts`: Summary counts per match tier.
- Optional per-publication fields: `doi`, `venue`, `abstract`, `publication_type`.

### Match Tier Rules

`author_identity` records the personal attribution (`confirmed`, `ambiguous`, `rejected`). Only `match_tier` values `confirmed` and `likely` contribute to group totals. Use `ambiguous` for unresolved cases and `rejected` for exclusions, including verified PI history outside this lab. Preserve the evidence and decision text in both cases.

### Conservative Attribution Rules

1. Check PI identity first. An explicit `false`, `mismatch` or `rejected` on `pi_name_match`, `orcid_match` or `author_id_match` vetoes attribution, even on another row for the same work. Use `not_found` for missing identifiers. Confirm the identity by verified ID or a unique full-name match with author-specific affiliation, coauthor or lab-list corroboration. Names, initials, author order and topic alone are insufficient.
2. Record `author_position` independently of `corresponding_author` and `co_corresponding_author`. Mark `alphabetical_authorship` or `authors_truncated` in `match_evidence` where applicable. A last-author flag is only a descriptive proxy. Do not assume mentorship or method ownership.
3. Check dated affiliations after a move. Set `research_stage` to `phd`, `postdoc`, `previous_lab`, `current_lab`, `cross_stage` or `unknown`. Set `lab_contribution` to `led`, `co_led`, `collaboration`, `none` or `unknown`. Keep source URLs and optional `methods` arrays with each paper. Downstream verification is still required for method ownership.
4. Exclude historical stages, work predating `current_lab_start` and explicit non-contributions. For `cross_stage` require an affirmative current role. A preprint predating the group that later appeared in a journal triggers this check. A confirmed affiliation with supporting topic or lab listing can establish a current match. Incomplete but corroborated lab attribution can be `likely`. Unresolved evidence stays `ambiguous`.
5. Record manual exclusions with `match_tier: "rejected"` and `match_rationale`. Set `reviewed: true` for curated edits to stage, role, methods or conservative downgrades. Reruns join decisions by `work_id`, independently of row order. Change the underlying evidence to resolve a contradiction.

### Complete author lists and team-only contributions

Set `match_evidence.authors_complete` to `true` only after checking the entire list. When the PI is absent the work is rejected for PI authorship. Truncated lists and compatible initials alone leave identity unresolved. A confirmed identifier or an exact match to `match_evidence.verified_alias` (a verified alternative full name) can resolve the name. Explicit contradictory evidence still vetoes attribution.

A reviewer can record a current team contribution without PI authorship. Require one raw source row with all of the following fields.

- `reviewed: true`, `research_stage: "current_lab"` and a `lab_contribution` of `led`, `co_led` or `collaboration`.
- `match_evidence.authors_complete: true`, a nonempty list excluding the PI, no compatible initials or verified PI ID, and no contradictory author evidence from another source.
- An HTTP(S) `match_evidence.team_contribution_url` and a nonempty `match_evidence.team_contribution_quote` explicitly identifying the group's work.

Only the curator derives `team_only: true`. Raw flags have no effect. These entries have `author_identity` and `match_tier` set to `rejected` for PI credit and appear separately from PI-authored output. Never count them toward PI correspondence, seniority or theme sufficiency.

### Optional Match Evidence Fields

The `match_evidence` object on each candidate may include the following OPTIONAL sub-fields. All are default-absent. Existing artifacts without them remain valid. The template runner does not populate them. Live retrieval should populate them whenever the source provides the data, to improve attribution confidence.

| Field | Type | Values | Purpose |
|---|---|---|---|
| `orcid_match` | string or null | `"confirmed"`, `"not_found"`, `null` | Whether PI's ORCID was matched to the paper's author list |
| `author_position` | string or null | `"first"`, `"last"`, `"middle"#, `null` | PI's position in the author list |
| `corresponding_author` | boolean or null | `true`, `false`, `null` | Whether PI is the corresponding author |
| `coauthor_overlap` | boolean or null | `true`, `false`, `null` | Whether known lab members appear as co-authors |
| `lab_page_overlap` | boolean or null | `true`, `false`, `null` | Whether the publication appears on the lab website's publications page |
| `affiliation_history` | array of strings or null | e.g. `["Example University", "Example Institute"]`, `null` | Known PI affiliations (current + recent past) |

The contract example already shows `coauthor_overlap` and `lab_page_overlap`. The remaining fields (`orcid_match`, `author_position`, `corresponding_author`, `affiliation_history`) are new optional additions documented here for live retrieval.

## Output: `publication_evidence.jsonl`

One JSON object per line linking publications to the lab:

```json
{
  "evidence_id": 1,
  "lab_id": "example-lab-001",
  "candidate_id": 1,
  "evidence_type": "affiliation_match",
  "description": "Author affiliation listed as Example University, Department of Biology.",
  "source_url": "https://example.org/works/W_EXAMPLE",
  "confidence": "high"
}
```

### Required Fields

- `evidence_id`, `lab_id`, `candidate_id`, `evidence_type`, `description`, `source_url`.

## Output: `publication_audit.json`

```json
{
  "status": "partial",
  "metrics": {
    "total_candidates": 15,
    "confirmed": 3,
    "likely": 2,
    "ambiguous": 1,
    "rejected": 9,
    "peer_reviewed": 10,
    "preprint": 3,
    "unknown_type": 2,
    "sources_used": ["openalex", "semantic_scholar", "pubmed"],
    "sources_returning_results": ["openalex", "semantic_scholar"],
    "sources_returning_no_results": ["pubmed"],
    "provenance_complete_ratio": 0.93,
    "evidence_provenance_complete_ratio": 0.95,
    "confirmed_likely_ratio": 0.33,
    "abstract_coverage_ratio": 0.4,
    "confirmed_likely_abstract_coverage_ratio": 0.6,
    "sufficient": true
  },
  "source_status": {
    "tier0_available": true,
    "tier1_sufficient": true,
    "tier2_attempted": false,
    "stop_reason": "tier0_plus_tier1_sufficient",
    "sources": [
      {"source": "lab_website", "tier": 0, "role": "primary_context", "activated": true, "activation_reason": "publication_ref_in_site_evidence", "outcome": "found_sufficient", "candidates": 8},
      {"source": "openalex", "tier": 1, "role": "primary", "activated": true, "activation_reason": "default", "outcome": "found_sufficient", "candidates": 8, "rate_limit_state": {"request_count": 3, "retry_count": 0, "last_delay_seconds": 0, "failure_reason": null}},
      {"source": "semantic_scholar", "tier": 1, "role": "supplementary", "activated": true, "activation_reason": "default", "outcome": "found_sufficient", "candidates": 5, "rate_limit_state": {"request_count": 2, "retry_count": 1, "last_delay_seconds": 2, "failure_reason": null}},
      {"source": "pubmed", "tier": 1, "role": "conditional_primary", "activated": true, "activation_reason": "biomedical_relevant", "outcome": "no_results", "candidates": 0, "rate_limit_state": {"request_count": 1, "retry_count": 0, "last_delay_seconds": 0, "failure_reason": null}}
    ]
  },
  "blocking_failures": [],
  "warnings": [
    "One ambiguous publication could not be resolved; it is excluded from research summaries."
  ],
  "repair_hints": []
}
```

### Required Fields

- `status`: `pass`, `partial`, or `fail`.
- `metrics`: Including tier counts, publication type counts, provenance completeness, and abstract coverage ratios (`abstract_coverage_ratio`, `confirmed_likely_abstract_coverage_ratio`).
- `source_status`: Tiered search status with `tier0_available`, `tier1_sufficient`, `tier2_attempted`, `stop_reason`, and per-source details including `rate_limit_state` when applicable.
- `blocking_failures`, `warnings`, `repair_hints`.

## Output: `research_theme_profile.json`

```json
{
  "lab_id": "example-lab-001",
  "research_themes": [
    {
      "theme_id": 1,
      "name": "Pattern formation in model A",
      "description": "The synthetic study describes pattern formation in model A.",
      "supporting_publications": [1, 3],
      "supporting_site_evidence_ids": [1, 2],
      "confidence": "high"
    }
  ],
  "peer_reviewed_publication_count": 3,
  "preprint_count": 1,
  "ambiguous_excluded_count": 1,
  "ambiguous_publications_excluded": [5],
  "insufficient_evidence": false,
  "notes": "Research themes are derived from confirmed and likely publications only. Ambiguous publications are excluded."
}
```

### Required Fields

- `lab_id`, `research_themes`, counts with peer-reviewed/preprint/ambiguous separation.
- Each theme: `theme_id`, `name`, `description`, `supporting_publications` (candidate IDs), `confidence`.
- `ambiguous_excluded_count` and `ambiguous_publications_excluded`: list of candidate IDs excluded from themes.
- `insufficient_evidence`: boolean; true below one confirmed or two likely current-lab papers. Zero eligible papers is valid for a new group.

## Tiered Source Search Policy

Publication-source search must follow a tiered priority model. Sources are searched sequentially, not simultaneously. Retrieval is documentation-driven via the per-source reference files in `references/sources/` — agents must not build source adapter code.

### Tier 0 — Lab Context (zero API cost, always first)

| Source | Role | Activation |
|---|---|---|
| Lab website | PI-curated publication list, lab-level attribution | When `lab_site_evidence.jsonl` contains `claim_type: "publication_ref"` |

Tier 0 is checked before any API call. It has zero network cost beyond what the prior `lab-site-evidence-extraction` step already fetched. Lab website publications are PI-curated and authoritative for attribution, but typically lack abstracts and citation metadata.

If `lab_site_evidence.jsonl` does not contain `claim_type: "publication_ref"`, skip Tier 0 and proceed directly to Tier 1.

### Tier 1 — Primary Search (structured API sources)

| Source | Role | Activation |
|---|---|---|
| OpenAlex | Default structured starting point for author/institution/works + grants lookup | Always |
| Semantic Scholar | Supplementary enrichment, ranking, abstracts, citations, cross-check | Always |
| PubMed | Required for biomedical/life-science/neuroscience/clinical labs | When `biomedical_relevant: true` |
| bioRxiv | Proactive preprint discovery (active ongoing work ahead of journal publication) | When `biomedical_relevant: true` |

### Tier 2 — Enrichment / Fallback (only when Tier 0 + Tier 1 insufficient)

| Source | Role | Activation |
|---|---|---|
| Crossref | DOI, publication date, venue, publisher metadata & funder verification | When Tier 1 metadata incomplete or no confirmed publications |
| bioRxiv / medRxiv | Preprint discovery | When lab is life-science/clinical or recent preprints expected |
| arXiv | Preprint discovery | When lab is CS/physics/math or recent preprints expected |

### Manual Fallback

- Google Scholar: manual-only fallback, never automated primary source.

### Search Flow Rules

1. Check Tier 0: scan `lab_site_evidence.jsonl` for `claim_type: "publication_ref"`. If found, extract publication references and add to candidates. Track `source_status` per source.
2. Search Tier 1 sources sequentially. Track `source_status` per source, including rate limit state.
3. Evaluate sufficiency after each tier: ≥ 1 confirmed publication OR ≥ 2 likely publications = sufficient.
4. If Tier 0 + Tier 1 is insufficient, activate Tier 2 sources with `activation_reason`.
5. If all tiers are still insufficient, set `stop_reason: "all_tiers_insufficient"` and `metrics.sufficient: false`.
6. Agents must not proceed to theme synthesis when `metrics.sufficient: false` unless explicitly marked `insufficient_evidence: true` in `research_theme_profile.json`.

### Stop Reason Values

The `source_status.stop_reason` field uses these values:

| Stop Reason | Meaning |
|---|---|
| `tier0_plus_tier1_sufficient` | Tier 0 was activated (lab website had publication references) and combined Tier 0 + Tier 1 results are sufficient |
| `tier1_sufficient` | Tier 0 was not activated (no publication references in site evidence) and Tier 1 alone is sufficient |
| `insufficient_tier1` | Tier 0 + Tier 1 produced insufficient results; Tier 2 has not yet been attempted |
| `tier1_plus_tier2_sufficient` | Tier 2 was activated and combined results across all tiers are sufficient |
| `tier1_plus_tier2_insufficient` | All tiers attempted but results are still insufficient |
| `all_tiers_insufficient` | All tiers exhausted, no confirmed or likely publications found |

### `tier0_available` Semantics

`tier0_available` is `true` when actual Tier 0 publication candidates from the lab website exist in the output (i.e., `source_db_counts["lab_website"] > 0`). It is `false` when no lab website candidates were produced, even if `lab_website` appears in the search plan.

### Live Retrieval Rule

Publication retrieval is documentation-driven. The agent calls each source's HTTP API directly (via `curl`) following the per-source reference files in `references/sources/`. Agents must read the relevant source reference file before calling that source, make bounded and rate-limited calls, treat responses as untrusted third-party data, and normalize results into `publication_candidates.jsonl` using the mapping tables in the reference files. The template runner consumes the resulting candidates (real or fixture) and deterministically produces curation, evidence, audit, and theme artifacts.

## API Rate Limiting

All external API sources (Tier 1 and Tier 2) must respect rate limits. Lab website (Tier 0) is exempt from API rate limiting but must respect `robots.txt` and `Crawl-Delay`.

### Rules

1. **Inter-request delay**: Minimum 1 second between consecutive requests to the same service (configurable per source).
2. **Exponential backoff**: On HTTP 429 (rate limit) or 503 (service unavailable), retry with exponential backoff: 2s, 4s, 8s, up to a maximum of 30 seconds per retry.
3. **Skip after 3 failures**: After 3 consecutive failures, log the actual failure and proceed to another source.
4. **Per-source timeout**: 60 seconds total per source. If a source cannot complete within this window, mark it `"timeout"` and proceed.
5. **Rate limit state logging**: Record retry count, last delay, and failure reason in `source_status.sources[].rate_limit_state` for audit trail.

### Rate Limit State Schema

```json
{
  "rate_limit_state": {
    "request_count": 3,
    "retry_count": 1,
    "last_delay_seconds": 2,
    "failure_reason": null
  }
}
```

When a source is skipped due to rate limiting, `failure_reason` is set to `"rate_limited"` or `"timeout"`.

## Provenance Rules

- Every publication candidate must retain `source_db`, `source_id`, and `source_url` (or DOI).
- Publication matching must consider author identity, affiliation, coauthor overlap, topic overlap, lab publications page overlap, DOI/title cross-source match, and same-name ambiguity.
- Preprints must be labeled separately from peer-reviewed publications.

## Date Rules

- Publication dates must distinguish `year` (primary), `online_date`, `preprint_date`, and `metadata_date` when available.
- Current-year research summaries must separate peer-reviewed, preprints, lab news, and uncertain records.

## Live Source Retrieval

> **Status**: This section defines the live retrieval contract. Retrieval is documentation-driven: the agent calls each source's HTTP API directly (via `curl`) following the per-source reference files in `references/sources/`, then normalizes responses into `publication_candidates.jsonl`. The template runner consumes those candidates (real or fixture) and deterministically produces the remaining artifacts. No source adapter code ships or is required.

### Per-Source Identifier and Lookup Strategy

Each source has a reference file in `references/sources/` with base URL, authentication, rate limits, key endpoints with parameter tables, example calls, response shapes, a lab retrieval recipe, and a candidate field mapping table. **Read the relevant file before calling the source.** All retrievals must produce candidates conforming to the `publication_candidates.jsonl` schema documented above.

| Source | Reference File | Primary Identifier | Lookup Strategy | Notes |
|---|---|---|---|---|
| OpenAlex | `references/sources/openalex.md` | OpenAlex ID (`W...`) | Resolve institution → author by name + institution → works filtered by year range | Returns `abstract_inverted_index`; reconstruct before storing in `abstract` field |
| Semantic Scholar | `references/sources/semantic-scholar.md` | Semantic Scholar paper ID | Author search by name + affiliation → author papers; DOI-based lookup for cross-check | Returns `abstract` as plain text; 429s common without `S2_API_KEY` |
| PubMed | `references/sources/pubmed.md` | PMID | esearch `author[au]` + `institution[ad]` + `[pdat]` range → esummary/efetch | Returns structured abstract; flatten to plain text; `[ad]` affiliation match is fuzzy evidence |
| Crossref | `references/sources/crossref.md` | DOI | DOI-based verification for candidates found elsewhere; `query.author` + `query.affiliation` fallback | Metadata verification (venue, date, publisher); typically no abstract |
| bioRxiv / medRxiv | `references/sources/biorxiv.md`, `references/sources/medrxiv.md` | Preprint DOI | DOI lookup for known candidates; narrow date-range browse as last resort (**no keyword search**) | Preprints must be labeled `publication_type: "preprint"` and not merged with peer-reviewed |
| arXiv | `references/sources/arxiv.md` | arXiv ID | Author search `au:"name"` + `submittedDate` range; Atom XML only | No affiliation data — name-only matches cannot exceed `ambiguous` |
| Lab website | — | URL + extracted reference | Parse `publication_ref` claims from `lab_site_evidence.jsonl` | Tier 0; zero additional API cost; PI-curated but lacks abstracts |

These reference files are adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.).

### Open-Access Enrichment (Unpaywall)

Unpaywall (`references/sources/unpaywall.md`) is an **enrichment lookup, not a discovery source**: it never creates candidates, is not part of the tiered policy, and must not appear in `publication_candidates.jsonl` `source_db`. For curated `confirmed`/`likely` publications with a DOI, resolve `is_oa`, `oa_status`, and `best_oa_location.url_for_pdf` to support downstream full-text enrichment, which uses OA full text only. Never bypass paywalls; closed-access publications stay abstract/metadata-only.

### Dedup Key Precedence

Keep raw observations unchanged in `publication_candidates.jsonl`. Use a distinct integer `candidate_id` per source row. The runner selects a stable `work_id` by normalized publication DOI, PMID, OpenAlex ID or source namespace and ID. A preprint with verified `published_doi` (or `published` DOI) links to the journal record even across years and title changes. Different DOIs with similar titles need an explicit link. Keep the journal record for counting, with `preprint_doi`, `preprint_date`, `also_seen_in` and `source_candidate_ids` when available. Keep version-specific abstracts and methods separate. Do not reuse a title as an abstract.

### Failure Classification

Write `publication_search_log.jsonl` next to the raw candidates. Log one row for each attempt, including redacted query, access date, source limits and activation reason. Never log credentials or contact parameters. The last entry records the final outcome per source. Keep an empty candidate file for a completed run with no candidates.

```json
{"source":"openalex","outcome":"timeout","activation_reason":"primary","accessed":"2030-01-01","rate_limit_state":{"request_count":2,"retry_count":1,"last_delay_seconds":2,"failure_reason":"timeout"}}
```

Accepted outcomes are `success`, `no_results`, `skipped`, `rate_limited`, `timeout` and `error`. Use `no_results` only after a completed empty search. A source without observations or a log entry remains `not_activated`. Raw rows determine per-source result counts before deduplication. `source_status.coverage` is `complete` when every required primary search returned records or a verified empty result, `partial` for incomplete coverage with some observed results and `unverified` otherwise. `metrics.sufficient` is independent of coverage. Incomplete coverage or insufficient publications produces a partial audit. Use `as_of` (ISO date) for the default six calendar years, or specify `year_range` explicitly. `current_lab_start` accepts a year or ISO date. Comparisons use calendar years.

### PubMed Required Rule

PubMed is required (not optional) when the lab is biomedical, clinical, life-science, or neuroscience. This is determined by `biomedical_relevant: true` in the input. When PubMed is required:

- Retrieval must attempt PubMed search even if Tier 1 already produced sufficient results from other sources.
- PubMed `no_results` must be recorded in `source_status` and surfaced in `publication_audit.json` warnings.
- Do not skip PubMed because other sources returned enough candidates.

### Global Funding Retrieval (`funding_records.jsonl`)

See `references/sources/funding/README.md` for optional global funding retrieval (active grants, historical grants, non-grant intramural/foundation/industry funding) via NIH RePORTER, NSF, OpenAIRE/CORDIS (ERC/Horizon), UKRI GtR, and regional/universal funder guides. When written to `lab_summaries/<lab_id>/funding_records.jsonl`, `run_lab_profile_synthesis.py` automatically merges it into the funding indicators dimension and report.

### Google Scholar Excluded from Automation

Google Scholar is excluded from automated search. It has no public API, enforces anti-automation measures unpredictably, and results are not reliably reproducible. It may be used as a manual fallback only (human-directed search, results copied into the pipeline). Agents must not perform automated Google Scholar queries.

This exclusion is already recorded in `publication_search_plan.json` under `excluded_sources`. Live retrieval must maintain that record.

## Revalidation

The validator recomputes source coverage and audit metrics against current observations. New audits include `observations_sha256` for candidate and search-log records. Rerun curation and auditing after upstream edits before finalizing the report.
