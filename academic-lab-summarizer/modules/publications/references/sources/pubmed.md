# PubMed — Lab Publication Retrieval Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: find a biomedical lab's papers by PI name + affiliation + date range via NCBI E-utilities.

**Tiered policy role:** Tier 1, `conditional_primary`. When `biomedical_relevant: true`, check available public PubMed records even if other sources succeeded. A privacy skip leaves coverage unknown. Use `no_results` only for a completed empty search.

## Access and privacy

Follow [Privacy before every request](../../../../SKILL.md#privacy-before-every-request). Prefer anonymous public PubMed pages. Search with only the public PI name, affiliation, dates or publication identifiers. Never sign in or load stored keys or account data.

Use E-utilities only when its access conditions can be met. If a contact address or credential is required, skip that route unless the user explicitly approves the exact value for NCBI, this task and this purpose in the current request. Never invent a contact. Keep identifying values out of request logs, errors and saved links. If no permitted PubMed route is available, log `skipped` with a privacy reason and try public publisher pages.

## Rate Limits

Use a minimum 1s delay and exponential backoff on 429/503. Stop after 3 consecutive failures or 60s per source.

## E-utilities retrieval when permitted

Use `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/` with `db=pubmed`.

1. **Search** by PI surname and initials, affiliation and publication dates. For JSON, read `esearchresult.count` for count reconciliation and `esearchresult.idlist` for PMIDs.
2. **Batch summaries** by comma-separated PMID list. Use `uid`, `title`, `authors`, `pubdate`, `source`, `fulljournalname`, `elocationid`, `articleids` and `pubtype`.
3. **Fetch abstracts** by PMID. Use `rettype=abstract` and `retmode=text` for plain text. For funding acknowledgments, parse the raw `retmode=xml` response and map `<GrantList><Grant>` elements as below. Remove contact details from affiliation text before saving.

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
- HTTP 400 — check field tags, quoting and URL encoding of `term`.
- `count` is a string, not an integer.
- eSummary `elocationid` may be empty for older records; check `articleids` for a DOI before concluding none exists.

## Upstream

Endpoint details verified against the `paper-lookup` PubMed reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/pubmed.md
