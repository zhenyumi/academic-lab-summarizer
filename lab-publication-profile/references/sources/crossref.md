# Crossref — Lab Publication Retrieval Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: verify DOI/date/venue metadata for candidates and, as fallback, discover works by author + affiliation.

**Tiered policy role:** Tier 2, `verification`. Activated only when Tier 0 + Tier 1 metadata is incomplete or produced no confirmed publications. Crossref is for verification, not primary discovery.

## Base URL

```
https://api.crossref.org
```

## Authentication

None required. Add `mailto=you@example.com` to every request for the **polite pool** (2× rate limits).

## Rate Limits

| Pool | Rate | Concurrency |
|---|---|---|
| Public (no mailto) | 5 req/sec | 1 |
| Polite (with mailto) | 10 req/sec | 3 |

Repo policy applies on top: minimum 1s delay, exponential backoff on 429/503, skip after 3 consecutive failures, 60s per-source window.

## Lab Retrieval Recipe

1. **DOI verification (primary use)** — for each candidate from Tier 0/1 with a DOI but missing/inconsistent venue or date:

```bash
curl -s "https://api.crossref.org/works/10.1038%2Fnature12373?mailto=you@example.com"
```

URL-encode the DOI (`/` → `%2F`). Verify `container-title`, `published.date-parts`, `publisher`, and `type`; store publication year as primary and online/print dates as supplementary per the contract's Date Rules.

2. **Author + affiliation fallback search** (only when Tier 1 found nothing):

```bash
curl -s --get "https://api.crossref.org/works" \
  --data-urlencode "query.author=Jane Doe" \
  --data-urlencode "query.affiliation=Example University" \
  --data-urlencode "filter=from-pub-date:2020-01-01,until-pub-date:2026-12-31,type:journal-article" \
  --data-urlencode "rows=50" --data-urlencode "sort=published" --data-urlencode "order=desc" \
  --data-urlencode "mailto=you@example.com"
```

Crossref affiliation search is free-text over deposited metadata and coverage is spotty — precision is low. Treat these hits as leads: verify each against OpenAlex/Semantic Scholar before admitting it as a candidate, and never let a bare `query.affiliation` hit raise a match above `ambiguous` on its own.

## Key Endpoints

| Endpoint | Use |
|---|---|
| `GET /works/{doi}` | Single-work metadata verification (URL-encode the DOI) |
| `GET /works?query.author=...&query.affiliation=...` | Fallback author/affiliation search |
| `GET /works?filter=from-pub-date:...` | Date/type-filtered lists |
| `GET /journals/{issn}` | Journal metadata (rarely needed) |

Useful filters: `from-pub-date` / `until-pub-date`, `from-online-pub-date`, `type` (`journal-article`, `posted-content`, `proceedings-article`), `has-abstract`, `doi`. Combine as `filter=name:value,name:value`.

## Response Essentials

```json
{
  "status": "ok",
  "message": {
    "DOI": "10.1038/nature12373",
    "title": ["Nanometre-scale thermometry in a living cell"],
    "author": [{"given": "G.", "family": "Kucsko", "sequence": "first"}],
    "publisher": "Springer Science and Business Media LLC",
    "type": "journal-article",
    "published": {"date-parts": [[2013, 7, 31]]},
    "container-title": ["Nature"],
    "abstract": "<p>Abstract with HTML tags...</p>"
  }
}
```

`title` and `container-title` are **arrays** (take element 0). Dates are `date-parts: [[year, month, day]]`. Abstracts are rare and may contain HTML tags — strip tags before storing.

## Candidate Field Mapping

| `publication_candidates.jsonl` field | Crossref source |
|---|---|
| `source_db` | `"crossref"` |
| `source_id` | DOI (lowercase) |
| `source_url` | `https://doi.org/{doi}` |
| `doi` | `DOI` (lowercase) |
| `title` | `title[0]` |
| `authors` | `author[]` as `"given family"` in author order |
| `year` | `published.date-parts[0][0]` |
| `venue` | `container-title[0]` |
| `publication_type` | `type: "journal-article"`/`"proceedings-article"` → `"peer_reviewed"`; `"posted-content"` → `"preprint"` |
| `abstract` | `abstract` with HTML tags stripped; usually `""` |
| `match_evidence.affiliation_match` | From `author[].affiliation` when deposited; otherwise `"unknown"` |

## Errors and Hazards

- HTTP 404 on `/works/{doi}`: wrong or unregistered DOI — try title search or another source.
- HTTP 429: temporarily blocked — back off; add `mailto` if absent.
- Deposited metadata quality varies by publisher; missing affiliation/abstract fields are normal, not an error.

## Upstream

Endpoint details verified against the `paper-lookup` Crossref reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/crossref.md
