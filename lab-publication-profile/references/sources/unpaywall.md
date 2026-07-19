# Unpaywall — Open-Access Enrichment Reference

> Adapted from the `paper-lookup` skill ([K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/main/skills/paper-lookup), MIT License, © K-Dense Inc.), specialized for lab publication profiling: resolve open-access status and legal PDF links for already-retrieved candidates.

**Role:** OA enrichment, **not a discovery source**. Unpaywall is not part of the tiered search policy, never creates candidates, and its name must not appear in `publication_candidates.jsonl` `source_db`. Use it to enrich existing candidates (and downstream important-publication full-text enrichment, which uses OA full text only).

## Base URL

```
https://api.unpaywall.org/v2
```

## Authentication

No API key. You must include a **real email address** as a query parameter: `?email=you@example.com`. Unpaywall rejects placeholder emails (e.g. `test@example.com`) with HTTP 422.

## Rate Limits

- 100,000 calls/day — effectively unlimited for one lab profile.
- Repo policy still applies: 1s delay between calls, backoff on 429/503.

## Lab Enrichment Recipe

For each curated `confirmed`/`likely` candidate that has a DOI (prioritize the ones selected as important publications):

```bash
curl -s "https://api.unpaywall.org/v2/10.1038/nature12373?email=you@example.com"
```

1. Check `is_oa`. If true, take `best_oa_location.url_for_pdf` (fall back to `best_oa_location.url`) as the legal full-text source.
2. Record `oa_status` (`gold` / `hybrid` / `bronze` / `green` / `closed`) alongside the candidate's enrichment notes for the downstream evidence-level indicator (`Full Text` / `Abstract` / `Metadata Only`).
3. If `closed` (`oa_locations` empty), do not attempt to bypass paywalls — mark the publication as abstract/metadata-only.
4. Prefer `host_type: "repository"` copies (`green`) when the publisher PDF is unavailable.

Do **not** use `/v2/search` — it has been unreliable (HTTP 500); discovery belongs to the tiered sources.

## Key Endpoint

| Endpoint | Use |
|---|---|
| `GET /v2/{doi}?email={email}` | OA status + best legal PDF/landing-page links for one DOI |

## Response Essentials

```json
{
  "doi": "10.1038/nature12373",
  "title": "Nanometre-scale thermometry in a living cell",
  "year": 2013,
  "is_oa": true,
  "oa_status": "green",
  "best_oa_location": {
    "url": "https://dash.harvard.edu/bitstream/1/...",
    "url_for_pdf": "https://dash.harvard.edu/bitstream/1/...pdf",
    "url_for_landing_page": "https://dash.harvard.edu/handle/...",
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
- HTTP 422: placeholder email rejected — use a real address.
- Enrichment output feeds downstream evidence levels; keep the resolved PDF URL and `oa_status` with the candidate's notes so `lab-profile-synthesis` can justify a `Full Text` evidence level.

## Upstream

Endpoint details verified against the `paper-lookup` Unpaywall reference: https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/paper-lookup/references/unpaywall.md
