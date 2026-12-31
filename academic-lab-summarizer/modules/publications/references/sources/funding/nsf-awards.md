# NSF Awards — US Fundamental Science & Neuroengineering Funding Reference

Covers active and historical US National Science Foundation awards (BIO/IOS, CISE, NeuroNex, CRCNS, CAREER, Brain & Cognitive Sciences).

Follow [Privacy before every request](../../../../../SKILL.md#privacy-before-every-request) and the [funding privacy rules](README.md#privacy). Use only the minimum public PI, institution or award details.

## Base URL

```text
https://api.nsf.gov/services/v1/awards.json
```

## Authentication & Rate Limits

- No API key required. Public `GET` JSON API.
- Minimum 1s delay between consecutive requests.

## Retrieval Recipe (Active + Historical)

```bash
curl -q -s --get "https://api.nsf.gov/services/v1/awards.json" \
  --data-urlencode "pdPIName=Jane Doe" \
  --data-urlencode "awardeeName=Example University" \
  --data-urlencode "printFields=id,title,agency,awardeeName,awardeeCity,awardeeStateCode,pdPIName,coPDPI,startDate,expDate,estimatedTotalAmt,fundsObligatedAmt,abstractText"
```

- Filter active vs historical locally using `expDate` (`MM/DD/YYYY`) relative to today's date.
- If `pdPIName` misses Co-PI grants, also search by `coPDPI=Jane Doe` or `keyword="Doe"` combined with `awardeeName`.

## Mapping to `funding_records.jsonl`

| `funding_records.jsonl` field | NSF API field |
|---|---|
| `source_db` | `"nsf"` |
| `award_id` | `id` |
| `title` | `title` |
| `funder` | `"NSF"` |
| `funding_type` | `"government_grant"` |
| `status` | `"active"` if `expDate` is in the future, else `"historical"` |
| `start_date` / `end_date` | `startDate` / `expDate` converted to `YYYY-MM-DD` |
| `amount` / `currency` | `estimatedTotalAmt` (integer) / `"USD"` |
| `source_url` | `https://www.nsf.gov/awardsearch/showAward?AWD_ID={id}` |
| `snippet` | First 1–2 sentences of `abstractText` |
