# OpenAlex — Lab Publication Retrieval Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: find works by a known PI at a known institution within a year range, then normalize results into `publication_candidates.jsonl`.

**Tiered policy role:** Tier 1, `primary`. Start with OpenAlex when public access permits.

## Base URL

```
https://api.openalex.org
```

## Authentication

Follow [Privacy before every request](../../../../SKILL.md#privacy-before-every-request). Use the examples only where anonymous queries are allowed. Send minimum public PI, institution and work details. Never look up contact details or load credentials from the environment.

If identification or a key is required, skip by default. Only use an exact value the user explicitly approves for OpenAlex, this task and purpose in the current request. For a privacy skip, log `skipped`, explain the privacy reason and report unknown coverage. Continue with public alternatives such as Crossref.

## Rate Limits

- 100 requests/second max; list/search queries share a free daily allowance (see upstream docs).
- Repo policy still applies: minimum 1s between consecutive requests to this host, exponential backoff on 429/503, skip after 3 consecutive failures, 60s per-source window.

## Lab Retrieval Recipe (author → works)

1. **Resolve the institution** (once per run):

```bash
curl -q -s --get "https://api.openalex.org/institutions" \
  --data-urlencode "search=Example University" --data-urlencode "per_page=5"
```

Pick the best-matching institution and note its short id (e.g., `I_EXAMPLE`).

2. **Find the PI author record**:

```bash
curl -q -s --get "https://api.openalex.org/authors" \
  --data-urlencode "search=Jane Doe" \
  --data-urlencode "filter=last_known_institutions.id:I_EXAMPLE" \
  --data-urlencode "per_page=10"
```

Check full names and aliases. Repeat the search without the latest-institution filter for moves and training periods. Match against dated affiliations. Record the author id (e.g., `A_EXAMPLE`) and `orcid` if present — an ORCID match is the strongest disambiguation signal for `match_evidence.orcid_match`. If several same-name authors share the institution, keep all candidate author ids and prefer the one whose `works_count`/topics fit the lab; unresolved same-name ambiguity caps the match tier at `ambiguous`.

3. **Fetch the author's works in the year range** (use a dynamic 5–6 year window based on the current year, e.g., `[current_year - 5, current_year]`; optionally widen the query when inspecting historical funding acknowledgments or long-term PI trajectory):

```bash
curl -q -s --get "https://api.openalex.org/works" \
  --data-urlencode "filter=authorships.author.id:A_EXAMPLE,from_publication_date:2021-01-01,to_publication_date:2026-12-31" \
  --data-urlencode "sort=publication_date:desc" \
  --data-urlencode "per_page=100" \
  --data-urlencode "select=id,doi,title,publication_year,publication_date,type,authorships,primary_location,abstract_inverted_index,ids,cited_by_count,funders,awards"
```

Check `meta.count` first; one page of 100 covers essentially any single PI. Use `cursor=*` pagination only if `meta.count` exceeds the page size.

4. **DOI lookup / cross-check** for candidates found elsewhere:

```
GET /works/doi:10.0000/example.paper
```

Also accepts `/works/W_EXAMPLE` and `/works/pmid:PMID_EXAMPLE_2`.

## Key Endpoints

| Endpoint | Use |
|---|---|
| `GET /authors?search={name}` | Find author records by name |
| `GET /authors/{id}` | Author detail (affiliations, counts, ORCID) |
| `GET /institutions?search={name}` | Resolve institution ids |
| `GET /works?filter=...` | Works by author/date/type filters |
| `GET /works?search={query}` | Full-text search fallback (boolean `AND`/`OR`/`NOT`) |
| `GET /works/{id}` | Single work by OpenAlex id, `doi:`, or `pmid:` |

Useful filter fields: `from_publication_date`, `to_publication_date`, `publication_year`, `type`, `authorships.author.id`, `authorships.institutions.id`, `is_oa`, `has_abstract`, `doi`. Operators: `>`, `<`, `!` (negation), `|` (OR).

## Response Essentials

Work object fields used for candidates:

```json
{
  "id": "https://openalex.org/W_EXAMPLE",
  "doi": "https://doi.org/10.0000/example.paper",
  "title": "Synthetic example",
  "publication_year": 2018,
  "publication_date": "2018-02-13",
  "type": "article",
  "authorships": [{
    "author": {"id": "https://openalex.org/A_EXAMPLE", "display_name": "Jane Doe"},
    "author_position": "first",
    "institutions": [{"display_name": "Example University"}]
  }],
  "primary_location": {"source": {"display_name": "Example Journal"}},
  "abstract_inverted_index": {"Despite": [0], "growing": [1]},
  "ids": {"openalex": "...", "doi": "...", "pmid": "..."}
}
```

**Abstract reconstruction:** `abstract_inverted_index` maps each word to its positions. Rebuild the full text by placing every word at its position and joining in ascending order. Redact contact details before saving. Never substitute the title.

## Candidate Field Mapping

| `publication_candidates.jsonl` field | OpenAlex source |
|---|---|
| `source_db` | `"openalex"` |
| `source_id` | Short work id, e.g. `W_EXAMPLE` (strip the `https://openalex.org/` prefix) |
| `source_url` | `https://openalex.org/W_EXAMPLE` |
| `doi` | `doi` with `https://doi.org/` prefix stripped (lowercase) |
| `title` | `title` |
| `authors` | `authorships[].author.display_name` in author order |
| `year` | `publication_year` |
| `venue` | `primary_location.source.display_name` |
| `publication_type` | `type: "preprint"` (or preprint-server source) → `"preprint"`; `article`/other → `"peer_reviewed"` |
| `abstract` | Reconstructed from `abstract_inverted_index`; `""` if null/empty (then try Semantic Scholar as fallback) |
| `match_evidence.affiliation_match` | PI's `authorships[].institutions[].display_name` vs lab institution: `"confirmed"` / `"likely"` / `"unknown"` |
| `match_evidence.author_position` | PI's `author_position` (`first` / `last` / `middle`) |
| `funding_acknowledgments` | Record `funders[].display_name` and `awards[].funder_award_id` when present. Link by explicit funder IDs only. Never pair arrays by position. |

Use `funders` and `awards` in work projections. If either is unavailable, log the limitation and retain the work without inventing an award. A paper acknowledgment alone cannot establish the PI role, current support or an opening.

## Errors and Hazards

- HTTP 401/403 — stop and record the access failure. HTTP 429 — back off per repo policy. Never add credentials on retry.
- `search` uses stemming; for exact author matching rely on the author-id route, not free-text works search.
- An author id that silently disappears between runs usually means an OpenAlex author-record merge — re-resolve via `/authors?search=`.

## Upstream

Endpoint details verified against the `paper-lookup` OpenAlex reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/openalex.md
