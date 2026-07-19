# Semantic Scholar — Lab Publication Retrieval Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: find papers by a known PI, enrich candidates with abstracts/citation data, and cross-check other sources.

**Tiered policy role:** Tier 1, `supplementary`. Always activated. Used for enrichment, ranking, abstracts, and cross-checking OpenAlex results.

## Base URL

```
https://api.semanticscholar.org/graph/v1
```

## Authentication

- **Without key:** shared rate pool; 429 responses are common. Proceed, but expect retries.
- **With key:** 1 request/second. Header: `x-api-key: $S2_API_KEY` — register at https://www.semanticscholar.org/product/api#api-key-form
- Keys require a custom header, so use `curl`, not a summarizing fetch tool.

## Rate Limits

- 1 request/second with a key; shared pool without.
- Repo policy applies on top: minimum 1s delay, exponential backoff on 429/503, skip after 3 consecutive failures and record `rate_limit_state`. On 429, retry once, then tell the user an `S2_API_KEY` would help.

## The `fields` Parameter

Almost every endpoint accepts `fields` — a comma-separated list (no spaces). Without it you only get `paperId` + `title`. For candidates use:

```
fields=title,year,abstract,venue,publicationTypes,publicationDate,externalIds,authors,isOpenAccess,openAccessPdf,citationCount
```

## Lab Retrieval Recipe (author → papers)

1. **Find the PI author record**:

```bash
curl -s -H "x-api-key: $S2_API_KEY" --get \
  "https://api.semanticscholar.org/graph/v1/author/search" \
  --data-urlencode "query=Jane Doe" \
  --data-urlencode "fields=name,affiliations,paperCount,citationCount,externalIds" \
  --data-urlencode "limit=10"
```

Match on `name` + `affiliations` against the lab institution. Record `authorId`. Same-name ambiguity without affiliation or ORCID (`externalIds.ORCID`) caps the match tier at `ambiguous`.

2. **Fetch the author's papers**:

```bash
curl -s -H "x-api-key: $S2_API_KEY" --get \
  "https://api.semanticscholar.org/graph/v1/author/AUTHOR_ID/papers" \
  --data-urlencode "fields=title,year,abstract,venue,publicationTypes,publicationDate,externalIds,authors,isOpenAccess,openAccessPdf" \
  --data-urlencode "limit=100"
```

Filter locally to the plan's `year_range` (`year` or `publicationDate`). Paginate with `offset` when `next` is present (max 1,000 per page).

3. **DOI-based cross-check / abstract fallback** for candidates from other sources:

```
GET /graph/v1/paper/DOI:10.1038/s41586-021-03819-2?fields=title,year,abstract,venue,authors,externalIds
```

Also accepts `ARXIV:{id}`, `PMID:{id}`, `PMCID:{id}`, `CorpusId:{id}`, or the 40-char S2 `paperId`. Use this when OpenAlex returned no abstract.

4. **Batch enrichment** (up to 500 ids, POST — must use `curl`):

```bash
curl -s -X POST -H "x-api-key: $S2_API_KEY" -H "Content-Type: application/json" \
  "https://api.semanticscholar.org/graph/v1/paper/batch?fields=title,year,abstract,externalIds" \
  -d '{"ids": ["DOI:10.1038/nature12373", "PMID:34567890"]}'
```

## Key Endpoints

| Endpoint | Use |
|---|---|
| `GET /author/search?query={name}` | Find author records |
| `GET /author/{id}/papers` | Author's papers (primary lab recipe) |
| `GET /paper/{id}` | Single paper by `DOI:`, `PMID:`, `ARXIV:`, or S2 id |
| `GET /paper/search?query={text}` | Relevance search fallback (`year=2020-2026` filter supported) |
| `POST /paper/batch` | Bulk enrichment by identifier list |

## Response Essentials

```json
{
  "paperId": "dc32a984b651256a8ec282be52310e6bd33d9815",
  "title": "Highly accurate protein structure prediction with AlphaFold",
  "year": 2021,
  "abstract": "Full plain-text abstract...",
  "venue": "Nature",
  "publicationTypes": ["JournalArticle"],
  "externalIds": {"DOI": "10.1038/s41586-021-03819-2", "PubMed": "34265844"},
  "isOpenAccess": true,
  "openAccessPdf": {"url": "https://...pdf", "status": "HYBRID"},
  "authors": [{"authorId": "47921134", "name": "J. Jumper"}]
}
```

## Candidate Field Mapping

| `publication_candidates.jsonl` field | Semantic Scholar source |
|---|---|
| `source_db` | `"semantic_scholar"` |
| `source_id` | `paperId` (40-char hex) |
| `source_url` | `url` field, or `https://www.semanticscholar.org/paper/{paperId}` |
| `doi` | `externalIds.DOI` (lowercase) |
| `title` | `title` |
| `authors` | `authors[].name` in author order |
| `year` | `year` |
| `venue` | `venue` |
| `publication_type` | `publicationTypes` → `JournalArticle`/`Conference`/`Review` → `"peer_reviewed"`; venue/ids indicating arXiv/bioRxiv/medRxiv → `"preprint"` |
| `abstract` | `abstract` verbatim; `""` if null (never substitute the title) |
| `match_evidence.affiliation_match` | Author record `affiliations` vs lab institution |

## Errors and Hazards

- `{"message": "Too Many Requests", "code": "429"}` — back off; without a key this is routine.
- HTTP 404 on `/paper/{id}`: wrong identifier format — check the `DOI:`/`PMID:`/`ARXIV:` prefix.
- Author search returns best-effort matches; never assume the first hit is the PI without an affiliation or ORCID check.

## Upstream

Endpoint details verified against the `paper-lookup` Semantic Scholar reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/semantic-scholar.md
