# Global Funders & Non-Grant Support Reference

Use this reference for **non-US/UK/EU national funders**, **private foundations**, **intramural/institutional funding**, **industry partnerships**, and **universal global fallbacks** when a dedicated national grant API is unavailable or non-English.

Follow [Privacy before every request](../../../../../SKILL.md#privacy-before-every-request) and the [funding privacy rules](README.md#privacy). Use only the minimum public PI, institution or award details.

## 1. Publication acknowledgments

Use available records from permitted publication searches. Follow each source's access rules before additional queries.

1. **OpenAlex** records funders and awards on works. See [field mapping](../openalex.md) for how to retain publication acknowledgments without claiming grants.
   - Tip: Querying OpenAlex works with `select=publication_year,funders,awards` across a wider window (e.g., 10 years) reveals a PI's long-term funding consistency and whether major funders recur.
2. [PubMed](../pubmed.md) XML can include `<Agency>`, `<GrantID>` and `<Country>` in `<GrantList>`.
3. [Crossref](../crossref.md) DOI metadata can include the publisher-deposited `DOI`, `name` and `award[]` within `funder[]`.

Record publication-derived funding acknowledgments in `publication_candidates.jsonl` (`funding_acknowledgments`) and optionally summarize major recurring awards in `funding_records.jsonl` with `funding_type: "publication_acknowledgment"` and `status: "unknown"` (unless start/end dates are independently verified).

## 2. Country / Regional Public & Philanthropic Portals

When the PI is in one of these regions, check the corresponding public database or API:

| Region / Country | Funder / Portal | Public Endpoint / Search Strategy |
|---|---|---|
| **Global / UK** | **Wellcome Trust** | 360Giving / Wellcome Grants data (`https://wellcome.org/grant-funding/funded-people-and-projects` or OpenAIRE `funder=WT`) |
| **Switzerland** | **SNSF (Swiss National Science Foundation)** | SNSF Data Portal (`https://data.snf.ch/api/...` and `https://data.snf.ch/grants`) — searchable by PI name and institution; includes active & completed grants, Postdoc.Mobility / Ambizione / Eccellenza |
| **Germany** | **DFG (GEPRIS)** | `https://gepris.dfg.de/gepris/OCTOPUS?task=doSearchSimple&context=projekt&hitsPerPage=25&index=0&keywords_criterion={PI+name}` (verify PI + institution; covers Emmy Noether, Heisenberg, SFB, DFG individual grants) |
| **Canada** | **CIHR / NSERC** | CIHR Funded Decisions (`https://webapps.cihr-irsc.gc.ca/decisions/p/main.html`) and NSERC Awards (`https://www.nserc-crsng.gc.ca/ase-oro/`) |
| **Australia** | **NHMRC & ARC** | NHMRC Outcomes (`https://www.nhmrc.gov.au/funding/data-research/outcomes`) and ARC Data Portal (`https://dataportal.arc.gov.au/NCGP/API/grants` JSON API!) |
| **Japan** | **JSPS / KAKENHI (KAKEN)** | NII KAKEN (`https://kaken.nii.ac.jp/en/search/?kw={PI+name}`) — covers active and historical KAKENHI grants with English/Japanese titles & periods |
| **China** | **NSFC / MOST** | OpenAlex `funders[]` and `awards[]` + PubMed `<GrantList>` + lab website (`funding_signal`) + NSFC LetPub/BigData public lookup pages when publicly accessible |
| **France** | **ANR** | ANR funded projects open dataset (`data.gouv.fr` / OpenAIRE `funder=ANR`) |

*Example — Australian ARC Grants JSON API (public, no key):*

```bash
curl -q -s --get "https://dataportal.arc.gov.au/NCGP/API/grants" \
  --data-urlencode "filter=Jane Doe" \
  --data-urlencode "page[size]=20"
```

## 3. Non-Grant Funding & Institutional Resource Signals

Not all well-funded labs rely on traditional project grants. Always inspect `lab_site_evidence.jsonl` (`funding_signal`, `pi_info`, `facility`, `position_signal`) and institutional profiles for these non-grant indicators:

| Category | `funding_type` | Examples & Why It Matters |
|---|---|---|
| **Intramural / Core-Funded Institutes** | `institutional_intramural` | Require an explicit core funding statement. |
| **University Startup & Endowed Chairs** | `institutional_intramural` | Check for a documented startup package. A job title alone is insufficient. |
| **Private Foundations & Disease Consortia** | `foundation` | Look for a public award record or acknowledgment. |
| **Industry / Pharma Collaborations & Spinouts** | `industry_partnership` | Look for a documented sponsored research agreement. |
| **Fellowship-Hosting Signals** | `fellowship_support` | Look for explicit hosting terms. A fellowship invitation does not guarantee a salary. |

## Verification Standard

- Always attach `source_url` and a factual `snippet`.
- Never infer dollar amounts or end dates when not stated — set `amount: null` and `status: "unknown"`.
- Distinguish clearly between **confirmed active funding**, **historical grant track record**, **institutional/core funding**, and **publication-only funding acknowledgments**.
