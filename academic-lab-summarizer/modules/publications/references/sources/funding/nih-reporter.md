# NIH RePORTER — US Biomedical & Neuroscience Funding Reference

Covers active and historical NIH grants (including **NINDS**, **NIMH**, **NIA**, **NIDA**, **NEI**, **NIDCD**, and the **BRAIN Initiative** — R01, R21, R35, U01, U19, P01, RF1, K99/R00, F32, T32).

Follow [Privacy before every request](../../../../../SKILL.md#privacy-before-every-request) and the [funding privacy rules](README.md#privacy). Use only the minimum public PI, institution or award details.

## Base URL

```text
https://api.reporter.nih.gov/v2/projects/search
```

## Authentication & Rate Limits

- No API key required. Public JSON `POST` API.
- Keep at least 1s between requests; max 500 records per query (`limit <= 500`).

## Retrieval Recipes (Active + Historical)

### 1. Active Grants for a PI + Institution

```bash
curl -q -s -X POST "https://api.reporter.nih.gov/v2/projects/search" \
  -H "Content-Type: application/json" \
  -d '{
    "criteria": {
      "pi_names": [{"any_name": "Jane Doe"}],
      "org_names": ["Example University"],
      "include_active_projects": true
    },
    "include_fields": [
      "ProjectNum", "ProjectTitle", "Organization", "PrincipalInvestigators",
      "ProjectStartDate", "ProjectEndDate", "AwardAmount", "AgencyIcAdmin",
      "ActivityCode", "IsActive", "AbstractText"
    ],
    "offset": 0,
    "limit": 50,
    "sort_field": "ProjectStartDate",
    "sort_order": "desc"
  }'
```

### 2. Historical + Multi-Year Trajectory (e.g., last 10 fiscal years)

Set `"include_active_projects": false` and omit or widen `"fiscal_years"` (or pass explicit years like `[2017,2018,2019,2020,2021,2022,2023,2024,2025,2026]`) to inspect completed R01s, prior renewals, and long-term funding continuity.

### 3. Check Multi-PI / Subproject Role

Inspect `PrincipalInvestigators[]` (`is_contact_pi`, `full_name`) to confirm whether the target PI is Contact PI, MPI, or a sub-project leader, and record `pi_role` accordingly.

## Mapping to `funding_records.jsonl`

| `funding_records.jsonl` field | NIH RePORTER field |
|---|---|
| `source_db` | `"nih_reporter"` |
| `award_id` | `project_num` (e.g., `EXAMPLE_GRANT_03`) |
| `title` | `project_title` |
| `funder` | `agency_ic_admin.abbreviation` + `" / NIH"` (e.g., `"Example Funder"`) |
| `funding_type` | `"government_grant"` (or `"fellowship_support"` for T32/F32/K99) |
| `status` | `"active"` if `is_active == true` or `project_end_date` is future, else `"historical"` |
| `start_date` / `end_date` | `project_start_date` / `project_end_date` (ISO date prefix `YYYY-MM-DD`) |
| `amount` / `currency` | `award_amount` / `"USD"` |
| `source_url` | `https://reporter.nih.gov/project-details/{appl_id}` |
| `snippet` | First 1–2 sentences of `abstract_text` + activity code (`R01`, `U01`, etc.) |

## Hazards

- NIH RePORTER returns annual budget segments per `appl_id`; deduplicate by core project number (e.g., `EXAMPLE_GRANT`) when counting distinct active grants while keeping the latest end date.
- `org_names` matching is substring-based — verify `organization.org_name` and city/state against the lab's institution.
