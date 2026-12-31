# UKRI Gateway to Research — UK Funding Reference

Covers active and historical UK Research and Innovation (**UKRI**) grants across **MRC** (Medical Research Council), **BBSRC** (Biotechnology and Biological Sciences), **EPSRC**, **ESRC**, and **UKRI Future Leaders Fellowships**.

Follow [Privacy before every request](../../../../../SKILL.md#privacy-before-every-request) and the [funding privacy rules](README.md#privacy). Use only the minimum public PI, institution or award details.

## Base URL

```text
https://gtr.ukri.org/gtr/api/
```

## Authentication & Rate Limits

- No API key required. Always send `Accept: application/vnd.rcuk.gtr.json-v7` to receive JSON instead of XML.
- Minimum 1s delay between consecutive requests.

## Retrieval Recipes (Person -> Projects)

### 1. Search Persons by PI Name

```bash
curl -q -s --get "https://gtr.ukri.org/gtr/api/persons" \
  -H "Accept: application/vnd.rcuk.gtr.json-v7" \
  --data-urlencode "q=Jane Doe" \
  --data-urlencode "s=20"
```

Match `firstName` + `surname` and inspect linked organisation to disambiguate same-name researchers. Record `id` (person UUID).

### 2. Fetch Projects for the Person

```bash
curl -q -s "https://gtr.ukri.org/gtr/api/persons/{person_id}/projects" \
  -H "Accept: application/vnd.rcuk.gtr.json-v7"
```

Or search projects directly:

```bash
curl -q -s --get "https://gtr.ukri.org/gtr/api/projects" \
  -H "Accept: application/vnd.rcuk.gtr.json-v7" \
  --data-urlencode "q=Jane Doe Example University" \
  --data-urlencode "s=25"
```

Fields: `title`, `identifiers.identifier` (grant reference e.g. `EXAMPLE_REFERENCE`), `status` (`Active` / `Closed`), `start`, `end`, `grantCategory`, `leadFunder` (`MRC`, `BBSRC`, etc.), `abstractText`, `fund.valuePounds.amount`.

## Mapping to `funding_records.jsonl`

| `funding_records.jsonl` field | UKRI GtR field |
|---|---|
| `source_db` | `"ukri"` |
| `award_id` | Grant reference (`MR/...`, `BB/...`, `EP/...`) |
| `title` | `title` |
| `funder` | `leadFunder` + `" / UKRI"` (e.g., `"MRC / UKRI"`) |
| `funding_type` | `"fellowship_support"` for Fellowships, else `"government_grant"` |
| `status` | `"active"` if `status == "Active"`, `"historical"` if `"Closed"`, else `"unknown"` |
| `start_date` / `end_date` | Epoch/ISO `start` and `end` converted to `YYYY-MM-DD` |
| `amount` / `currency` | `valuePounds.amount` / `"GBP"` |
| `source_url` | `https://gtr.ukri.org/projects?ref={grant_ref}` |
| `snippet` | First 1–2 sentences of `abstractText` |
