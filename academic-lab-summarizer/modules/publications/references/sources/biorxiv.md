# bioRxiv — Lab Publication Retrieval Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: confirm and enrich biology preprints from a lab, and link them to published versions.

**Tiered policy role:** Tier 1 (`supplementary`) when `biomedical_relevant: true` (biomedical and neuroscience labs), otherwise Tier 2 (`supplementary`). Proactive preprint checking surfaces active lab work 12–24 months ahead of peer-reviewed publication. All bioRxiv candidates must be labeled `publication_type: "preprint"`.

**Critical constraint:** the bioRxiv API has **no keyword search** — only date-range browsing and DOI lookup. To find a lab's bioRxiv preprints *by author/topic*, search Semantic Scholar or OpenAlex (both index bioRxiv), then use this API for preprint-specific metadata (version, category, published-version link).

## Base URL

```
https://api.biorxiv.org
```

## Authentication

Follow [Privacy before every request](../../../../SKILL.md#privacy-before-every-request). Use anonymous public access. Prefer a public DOI. Discard contact details when checking authors and affiliations. No documented rate limits — still respect the repo policy (1s delay, backoff on failure).

## Lab Retrieval Recipe

1. **Confirm a known preprint by DOI** (candidates discovered via Semantic Scholar/OpenAlex or the lab website):

```bash
curl -q -s "https://api.biorxiv.org/details/biorxiv/10.0000/example.preprint/na/json"
```

Use `author_corresponding` and `author_corresponding_institution` as affiliation evidence; `published` links to the journal version (or `"NA"`).

2. **Recent-preprint sweep** (only when the lab is expected to have very recent preprints and other sources lag):

```bash
curl -q -s "https://api.biorxiv.org/details/biorxiv/30d/0?category=neuroscience"
```

Browse a narrow window (last N days via `Nd`, or `YYYY-MM-DD/YYYY-MM-DD` with 1–3 day spans) and filter the returned `collection` locally by author name. This is noisy — date browsing returns ~100 records per page across the whole server (or category); use it as a last resort, and keep the match tier at `ambiguous` unless corroborated.

3. **Published-version link** for a preprint DOI:

```
GET /pubs/biorxiv/10.0000/example.preprint/na
```

## Key Endpoints

| Endpoint | Use |
|---|---|
| `GET /details/biorxiv/{doi}/na/json` | Preprint metadata by DOI (primary) |
| `GET /details/biorxiv/{interval}/{cursor}` | Date-range browse (`YYYY-MM-DD/YYYY-MM-DD`, `N`, or `Nd`) |
| `GET /pubs/biorxiv/{doi}/na` | Preprint → published article link |

## Response Essentials

```json
{
  "messages": [{"status": "ok", "count": 100, "total": "1029", "cursor": 0}],
  "collection": [{
    "title": "Paper title...",
    "authors": "Surname, A.; Surname, B.",
    "author_corresponding": "Full Name",
    "author_corresponding_institution": "Institution",
    "doi": "10.0000/example.preprint",
    "date": "2024-01-20",
    "version": "1",
    "category": "neuroscience",
    "abstract": "Full abstract text...",
    "published": "10.0000/example.paper",
    "server": "bioRxiv"
  }]
}
```

## Candidate Field Mapping

| `publication_candidates.jsonl` field | bioRxiv source |
|---|---|
| `source_db` | `"biorxiv"` |
| `source_id` | Preprint DOI, e.g. `10.0000/example.preprint` |
| `source_url` | `https://www.biorxiv.org/content/{doi}` |
| `doi` | `doi` |
| `title` | `title` |
| `authors` | `authors` split on `"; "` |
| `year` | Year of `date` (store full date as `preprint_date`) |
| `venue` | `"bioRxiv"` |
| `publication_type` | `"preprint"` (always) |
| `abstract` | `abstract` |
| `match_evidence.affiliation_match` | `author_corresponding_institution` vs lab institution |
| supplementary | `published` (journal DOI or `"NA"`) → cross-check against peer-reviewed candidates for dedup |

## Errors and Hazards

- Wide date ranges time out — keep spans to 1–3 days (or use `Nd`).
- `total` in `messages` is a string; 100 results per page, paginate with `cursor`.
- A preprint with `published != "NA"` likely duplicates a journal article candidate — apply the Dedup Key Precedence (DOI first) when merging.

## Upstream

Endpoint details verified against the `paper-lookup` bioRxiv reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/biorxiv.md
