# PubMed — Lab Publication Retrieval Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: find a biomedical lab's papers by PI name + affiliation + date range via NCBI E-utilities.

**Tiered policy role:** Tier 1, `conditional_primary`. **Required** when `biomedical_relevant: true` (biomedical, clinical, life-science, neuroscience labs) — must be attempted even when other Tier 1 sources already produced sufficient results; a `no_results` outcome must be recorded and surfaced in audit warnings.

## Base URL

```
https://eutils.ncbi.nlm.nih.gov/entrez/eutils/
```

## Authentication

- **API key optional** but recommended. Without: 3 req/sec. With (`&api_key=$NCBI_API_KEY`): 10 req/sec.
- Register at https://www.ncbi.nlm.nih.gov/account/settings/
- Include `&tool=academic_lab_summarizer&email=you@example.com` on all requests.

## Rate Limits

- 3 req/sec without key, 10 with.
- Repo policy applies: minimum 1s delay, exponential backoff on 429/503, skip after 3 consecutive failures, 60s per-source window.

## Lab Retrieval Recipe (esearch → esummary → efetch)

1. **Search for PMIDs** — PI surname + initials as author, institution as affiliation, publication-date range:

```bash
curl -s --get "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi" \
  --data-urlencode "db=pubmed" \
  --data-urlencode "term=Doe J[au] AND Example University[ad] AND 2020:2026[pdat]" \
  --data-urlencode "retmode=json" --data-urlencode "retmax=200" --data-urlencode "sort=pub_date"
```

Response: `esearchresult.count` (total — record it for count reconciliation) and `esearchresult.idlist` (PMIDs).

2. **Batch summaries** for the id list (comma-separated, up to 10,000 ids in one call):

```bash
curl -s --get "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi" \
  --data-urlencode "db=pubmed" --data-urlencode "id=PMID_EXAMPLE_0,PMID_EXAMPLE_1" \
  --data-urlencode "retmode=json"
```

Fields used: `uid`, `title`, `authors`, `pubdate`, `source`, `fulljournalname`, `elocationid` (DOI), `articleids`, `pubtype`.

3. **Abstracts** via eFetch (plain text; labeled sections flattened):

```bash
curl -s --get "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi" \
  --data-urlencode "db=pubmed" --data-urlencode "id=PMID_EXAMPLE_0" \
  --data-urlencode "rettype=abstract" --data-urlencode "retmode=text"
```

Batch multiple PMIDs in one `id` list. `retmode=xml` returns full PubMed XML (citation + abstract + `<GrantList>` funding acknowledgments + MeSH) — use `curl` and parse raw bytes; do not use a summarizing fetch tool for XML. Extract `<GrantList><Grant>` elements (`<Agency>`, `<GrantID>`, `<Country>`) into `funding_acknowledgments` whenever present.

## Search Syntax Tips

- Field tags: `Doe J[au]` (author), `Example University[ad]` (affiliation), `Example Journal[ta]` (journal), `neoplasms[mh]` (MeSH)
- Date range: `2020:2026[pdat]` or `2020/01/01:2026/12/31[pdat]`
- Boolean: `AND`, `OR`, `NOT` with parentheses
- Affiliation `[ad]` matching is fuzzy (free-text over affiliation strings) — treat it as supporting evidence, never as sole proof of lab attribution. Same-name PIs at other institutions are the main false-positive source.

## Key Endpoints

| Endpoint | Use |
|---|---|
| `GET /esearch.fcgi?db=pubmed&term={query}` | Search; returns count + PMID list |
| `GET /esummary.fcgi?db=pubmed&id={pmids}` | Batch metadata summaries |
| `GET /efetch.fcgi?db=pubmed&id={pmids}` | Abstracts / full records (text or XML) |
| `GET /elink.fcgi?dbfrom=pubmed&id={pmid}` | Related articles (rarely needed) |

## Candidate Field Mapping

| `publication_candidates.jsonl` field | PubMed source |
|---|---|
| `source_db` | `"pubmed"` |
| `source_id` | PMID (integer string), e.g. `PMID_EXAMPLE_0` |
| `source_url` | `https://pubmed.ncbi.nlm.nih.gov/{pmid}/` |
| `doi` | `elocationid` (strip leading `doi:`) or `articleids` entry of type `doi` |
| `title` | `title` from esummary |
| `authors` | `authors[].name` in author order |
| `year` | First 4 digits of `pubdate` |
| `venue` | `fulljournalname` (fallback: `source`) |
| `publication_type` | `"peer_reviewed"` (PubMed indexes journal literature) |
| `abstract` | eFetch abstract, labeled sections flattened to plain text; `""` if absent |
| `match_evidence.affiliation_match` | Strength of the `[ad]` affiliation hit: `"likely"` normally, `"confirmed"` only when the affiliation string clearly names the lab institution for the PI's authorship |
| `funding_acknowledgments` | `<GrantList><Grant>` mapped as `{"funder": Agency, "award_id": GrantID, "country": Country}` from `retmode=xml` |

## Errors and Hazards

- `{"error": "API rate limit exceeded"}` / HTTP 429 — back off per policy.
- HTTP 400: malformed `term` — check field tags and quoting; always pass the query via `--data-urlencode`.
- `count` is a string, not an integer.
- eSummary `elocationid` may be empty for older records; check `articleids` for a DOI before concluding none exists.

## Upstream

Endpoint details verified against the `paper-lookup` PubMed reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/pubmed.md
