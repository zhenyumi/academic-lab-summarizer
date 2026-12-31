# Unpaywall — Open-Access Enrichment Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: resolve open-access status and legal PDF links for already-retrieved candidates.

**Role:** Optional open-access enrichment for existing candidates. Skip by default. Unpaywall is outside the tiered search policy and never creates candidates or appears as a `source_db`.

## Base URL

```
https://api.unpaywall.org/v2
```

## Authentication

Follow [Privacy before every request](../../../../SKILL.md#privacy-before-every-request). This API requires an email address in the request URL. Without the user's explicit current approval for the exact address, Unpaywall, this task and the DOI lookup purpose, skip the API. Never infer, retrieve, borrow or invent an address. Record the privacy reason in the enrichment notes and leave OA status unknown unless verified elsewhere. Try a public publisher or repository page.

Even with approval, skip if you cannot keep the address out of command history, logs, errors and saved URLs. Never forward it to a publisher or repository.

## Rate Limits

- 100,000 calls/day — effectively unlimited for one lab profile.
- Repo policy still applies: 1s delay between calls, backoff on 429/503.

## Lab Enrichment Recipe

For an authorized lookup, check only the public DOI of a curated `confirmed` or `likely` candidate. Prioritize important publications.

1. Check `is_oa`. If true, take `best_oa_location.url_for_pdf` (fall back to `best_oa_location.url`) as the legal full-text source.
2. Record `oa_status` (`gold` / `hybrid` / `bronze` / `green` / `closed`) alongside the candidate's enrichment notes for the downstream evidence-level indicator (`Full Text` / `Abstract` / `Metadata Only`).
3. If `closed` (`oa_locations` empty), do not attempt to bypass paywalls — mark the publication as abstract/metadata-only.
4. Prefer `host_type: "repository"` copies (`green`) when the publisher PDF is unavailable.

Do **not** use `/v2/search` — it has been unreliable (HTTP 500); discovery belongs to the tiered sources.

## Response Essentials

```json
{
  "doi": "10.0000/example.paper",
  "title": "Synthetic example",
  "year": 2013,
  "is_oa": true,
  "oa_status": "green",
  "best_oa_location": {
    "url": "https://example.org/bitstream/1/...",
    "url_for_pdf": "https://example.org/bitstream/1/...pdf",
    "url_for_landing_page": "https://example.org/handle/...",
    "host_type": "repository",
    "version": "acceptedVersion",
    "license": "cc-by"
  },
  "oa_locations": ["..."]
}
```

| `oa_status` | Meaning |
|---|---|
| `gold` | Fully OA journal |
| `hybrid` | OA in a subscription journal |
| `bronze` | Free to read, no OA license |
| `green` | Repository copy |
| `closed` | No free legal copy found |

| `best_oa_location` field | Use |
|---|---|
| `url_for_pdf` | Direct PDF (null if none) — input for full-text enrichment |
| `url_for_landing_page` | Landing page fallback |
| `host_type` | `publisher` or `repository` |
| `version` | `submittedVersion` / `acceptedVersion` / `publishedVersion` |

## Errors and Hazards

- HTTP 404: DOI not in Unpaywall — treat OA status as unknown, do not fabricate a link.
- HTTP 422 — stop. Never substitute a different address.
- Store only a clean public link and `oa_status`. Omit signed links, contact details and tracking parameters. Record full-text support only after reading the relevant passage.

## Upstream

Endpoint details verified against the `paper-lookup` Unpaywall reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/unpaywall.md
