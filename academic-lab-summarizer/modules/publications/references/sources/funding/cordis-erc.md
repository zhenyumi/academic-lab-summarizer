# EU Horizon / ERC / MSCA — European Funding Reference

Covers active and historical European Research Council (**ERC Starting / Consolidator / Advanced / Synergy**), **Horizon Europe**, **Horizon 2020**, and **Marie Skłodowska-Curie Actions (MSCA)** grants via the public OpenAIRE Graph API and CORDIS project pages.

Follow [Privacy before every request](../../../../../SKILL.md#privacy-before-every-request) and the [funding privacy rules](README.md#privacy). Use only the minimum public PI, institution or award details.

## Base URLs

- OpenAIRE Graph Projects API: `https://api.openaire.eu/search/projects`
- CORDIS Project Page: `https://cordis.europa.eu/project/id/{grant_id}`

## Authentication & Rate Limits

- OpenAIRE search API is public (no key required for standard search). Respect 1s delay between calls.

## Retrieval Recipes

### 1. Search Projects via OpenAIRE (JSON)

Query by PI surname/full name or institution keywords, filtered to EU Horizon (`EC` / `HE` / `H2020`):

```bash
curl -q -s --get "https://api.openaire.eu/search/projects" \
  --data-urlencode "keywords=Jane Doe" \
  --data-urlencode "funder=EC" \
  --data-urlencode "format=json" \
  --data-urlencode "size=25"
```

Note: OpenAIRE also indexes **UKRI**, **SNSF**, **DFG**, **Wellcome**, **ANR**, and **NIH** when publications link to project codes (`funder` parameter optional — omit `funder=EC` to search across multiple European/international funders).

### 2. Inspect Specific CORDIS Grant ID

When a grant number is known (e.g., from OpenAlex `funders[]` and `awards[]`, lab website, or OpenAIRE `code`, such as `EXAMPLE_AWARD_A` or `EXAMPLE_AWARD_B`):

```text
https://cordis.europa.eu/project/id/{grant_id}
```

Fetch the CORDIS page or JSON metadata to verify host institution, PI/coordinator role, start date, end date, and EU contribution.

## Mapping to `funding_records.jsonl`

| `funding_records.jsonl` field | Source field |
|---|---|
| `source_db` | `"cordis"` (or `"openaire"` when discovered via OpenAIRE for other funders) |
| `award_id` | Grant `code` / CORDIS project ID |
| `title` | Project `title` / `acronym` |
| `funder` | Funding programme (e.g., `"ERC / Horizon Europe"`, `"MSCA / Horizon Europe"`) |
| `funding_type` | `"fellowship_support"` for MSCA postdoctoral fellowships, else `"government_grant"` |
| `status` | `"active"` if `enddate` is future, `"historical"` if past, else `"unknown"` |
| `start_date` / `end_date` | `startdate` / `enddate` (`YYYY-MM-DD`) |
| `amount` / `currency` | Total EU contribution if explicitly stated / `"EUR"` |
| `source_url` | `https://cordis.europa.eu/project/id/{grant_id}` |
| `snippet` | Project objective / acronym + host institution verification |
