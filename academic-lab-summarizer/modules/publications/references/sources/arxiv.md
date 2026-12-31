# arXiv — Lab Publication Retrieval Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: discover preprints from CS/physics/math labs by PI name within a year range.

**Tiered policy role:** Tier 2, `supplementary` preprint discovery. Activated when the lab is CS/physics/math (or recent preprints are expected) and Tier 0 + Tier 1 is insufficient. All arXiv candidates must be labeled `publication_type: "preprint"` and kept separate from peer-reviewed records.

## Base URL

```
https://export.arxiv.org/api/query
```

**Important:** the API returns **Atom XML** only — there is no JSON option. Use `curl` (raw bytes), never a summarizing fetch tool.

## Authentication

Follow [Privacy before every request](../../../../SKILL.md#privacy-before-every-request). Use anonymous public access. Search only by public PI name, field and dates.

## Rate Limits

- **1 request every 3 seconds (hard limit)** — stricter than the repo's default 1s delay; the 3s rule wins for this host.
- Single connection at a time; results are cached daily.
- On 429/503: exponential backoff per repo policy (2s → 4s → 8s, max 30s), skip after 3 consecutive failures.

## Lab Retrieval Recipe (author + date range)

```bash
curl -q -s --get "https://export.arxiv.org/api/query" \
  --data-urlencode 'search_query=au:"Jane Doe" AND submittedDate:[202001010000 TO 202612312359]' \
  --data-urlencode "sortBy=submittedDate" --data-urlencode "sortOrder=descending" \
  --data-urlencode "max_results=100"
```

- Author prefix: `au:"surname"` or `au:"given surname"` (quote phrases; `--data-urlencode` handles the quoting).
- Narrow by field when known: `AND cat:cs.LG` (see category table below).
- Read `opensearch:totalResults` first for count reconciliation; paginate with `start` + `max_results` (≤ 2000 per call, but keep it ≤ 100).
- **arXiv carries no affiliation data.** A name hit is `pi_name_match` only — per the Conservative Attribution Rules, arXiv-only matches cannot exceed `ambiguous` without corroboration (coauthors, topic, lab publications page, or a cross-source DOI/title match).

## Key Parameters

| Parameter | Default | Description |
|---|---|---|
| `search_query` | -- | Field prefixes + booleans (see below) |
| `id_list` | -- | Comma-separated arXiv ids, e.g. `ARXIV_EXAMPLE_1,ARXIV_EXAMPLE_2` |
| `start` | 0 | Pagination offset |
| `max_results` | 10 | Results per request (max 2000) |
| `sortBy` | `relevance` | `relevance`, `submittedDate`, `lastUpdatedDate` |
| `sortOrder` | `descending` | `ascending` / `descending` |

Field prefixes: `ti:` title, `au:` author, `abs:` abstract, `cat:` category, `all:` all fields. Booleans: `AND`, `OR`, `ANDNOT`, parentheses, quoted phrases.

Useful categories: `cs.AI`, `cs.CL`, `cs.CV`, `cs.LG`, `stat.ML`, `q-bio.*`, `physics.*`, `math.*`, `econ.*`, `eess.*`. Full list: https://arxiv.org/category_taxonomy

## Response Essentials (Atom XML)

Per `<entry>`:

| Element | Candidate use |
|---|---|
| `<id>` | `http://arxiv.org/abs/ARXIV_EXAMPLE_1v2` → strip to arXiv id |
| `<title>` | Title |
| `<summary>` | Abstract |
| `<published>` | Submission date → `year` / `preprint_date` |
| `<author><name>` | One per author, in order |
| `<category term>` | Subject categories |
| `<arxiv:doi>` | Published-version DOI when present |
| `<arxiv:journal_ref>` | Venue hint when published |

Namespace: `http://www.w3.org/2005/Atom` with arXiv extensions in `http://arxiv.org/schemas/atom`.

## Candidate Field Mapping

| `publication_candidates.jsonl` field | arXiv source |
|---|---|
| `source_db` | `"arxiv"` |
| `source_id` | arXiv id without version, e.g. `ARXIV_EXAMPLE_1` |
| `source_url` | `https://arxiv.org/abs/{id}` |
| `doi` | `<arxiv:doi>` when present; else `""` |
| `title` | `<title>` (collapse internal whitespace/newlines) |
| `authors` | `<author><name>` in order |
| `year` | Year of `<published>` |
| `venue` | `"arXiv"` (or `<arxiv:journal_ref>` when present) |
| `publication_type` | `"preprint"` (always) |
| `abstract` | `<summary>` |
| `match_evidence.pi_name_match` | `true` on exact name hit, `"partial"` on surname/initials-only hit |

## Errors and Hazards

- HTTP 403/429: you hit the 3-second rule — slow down and back off.
- Empty `<feed>` with `totalResults: 0`: name variant issue — try `au:"surname"` alone, or initials.
- Daily cache: brand-new submissions may not appear for ~24h.

## Upstream

Endpoint details verified against the `paper-lookup` arXiv reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/arxiv.md
