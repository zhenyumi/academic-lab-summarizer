# medRxiv — Lab Publication Retrieval Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: confirm and enrich health-sciences preprints from a lab, and link them to published versions.

**Tiered policy role:** Tier 2, `supplementary` preprint discovery. Activated for clinical/health-science labs with recent preprints when Tier 0 + Tier 1 is insufficient. All medRxiv candidates must be labeled `publication_type: "preprint"`.

**Critical constraint:** like bioRxiv, there is **no keyword search** — only date-range browsing and DOI lookup. To find a lab's medRxiv preprints *by author/topic*, search Semantic Scholar, OpenAlex, or PubMed first, then use this API for preprint-specific metadata.

## Base URL

```
https://api.biorxiv.org
```

(Same host as bioRxiv — the server is selected by the path segment `medrxiv`.)

## Authentication

Follow [Privacy before every request](../../../../SKILL.md#privacy-before-every-request). Use anonymous public access. Prefer a public DOI. Discard contact details when checking authors and affiliations. No documented rate limits — still respect the repo policy (1s delay, backoff on failure).

## Lab Retrieval Recipe

1. **Confirm a known preprint by DOI**:

```bash
curl -q -s "https://api.biorxiv.org/details/medrxiv/10.0000/example.preprint/na/json"
```

Use `author_corresponding` and `author_corresponding_institution` as affiliation evidence; `published` links to the journal version (or `"NA"`).

2. **Recent-preprint sweep** (last resort, noisy):

```bash
curl -q -s "https://api.biorxiv.org/details/medrxiv/30d/0"
```

Narrow window (`Nd` days or a 1–3 day `YYYY-MM-DD/YYYY-MM-DD` span), filter returned records locally by author name, and keep uncorroborated hits at `ambiguous`.

3. **Published-version link**:

```
GET /pubs/medrxiv/10.0000/example.preprint/na
```

## Key Endpoints

| Endpoint | Use |
|---|---|
| `GET /details/medrxiv/{doi}/na/json` | Preprint metadata by DOI (primary) |
| `GET /details/medrxiv/{interval}/{cursor}` | Date-range browse (`YYYY-MM-DD/YYYY-MM-DD`, `N`, or `Nd`) |
| `GET /pubs/medrxiv/{doi}/na` | Preprint → published article link |

## Response Essentials

Identical schema to bioRxiv (`server: "medRxiv"`):

```json
{
  "messages": [{"status": "ok", "count": 100, "total": "502", "cursor": 0}],
  "collection": [{
    "title": "Paper title...",
    "authors": "Surname, A.; Surname, B.",
    "author_corresponding": "Full Name",
    "author_corresponding_institution": "Institution",
    "doi": "10.0000/example.preprint",
    "date": "2021-05-03",
    "category": "epidemiology",
    "abstract": "Full abstract text...",
    "published": "10.0000/example.paper",
    "server": "medRxiv"
  }]
}
```

## Candidate Field Mapping

| `publication_candidates.jsonl` field | medRxiv source |
|---|---|
| `source_db` | `"medrxiv"` |
| `source_id` | Preprint DOI, e.g. `10.0000/example.preprint` |
| `source_url` | `https://www.medrxiv.org/content/{doi}` |
| `doi` | `doi` |
| `title` | `title` |
| `authors` | `authors` split on `"; "` |
| `year` | Year of `date` (store full date as `preprint_date`) |
| `venue` | `"medRxiv"` |
| `publication_type` | `"preprint"` (always) |
| `abstract` | `abstract` |
| `match_evidence.affiliation_match` | `author_corresponding_institution` vs lab institution |
| supplementary | `published` (journal DOI or `"NA"`) → cross-check against peer-reviewed candidates for dedup |

## Errors and Hazards

- Wide date ranges time out — keep spans to 1–3 days (or use `Nd`).
- 100 results per page; paginate with `cursor`; `total` is a string.
- A preprint with `published != "NA"` likely duplicates a journal article candidate — apply the Dedup Key Precedence (DOI first) when merging.

## Upstream

Endpoint details verified against the `paper-lookup` medRxiv reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/medrxiv.md
