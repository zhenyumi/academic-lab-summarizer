# Global Funders & Non-Grant Support Reference

Use this reference for **non-US/UK/EU national funders**, **private foundations**, **intramural/institutional funding**, **industry partnerships**, and **universal global fallbacks** when a dedicated national grant API is unavailable or non-English.

## 1. Universal Global Baseline (Works Everywhere, Active + Historical)

Even when a country's grant portal has no open JSON API, **three sources already in the workflow** capture historical and recent grants globally:

1. **OpenAlex `grants[]`** (`references/sources/openalex.md`): Indexed directly on works with `funder_display_name` and `award_id` (covers NIH, ERC, DFG, NSFC, JSPS, CIHR, NHMRC, Wellcome, SNSF, ANR, Simons, HHMI, etc.).
   - Tip: Querying OpenAlex works with `select=publication_year,grants` across a wider window (e.g., 10 years) reveals a PI's long-term funding consistency and whether major funders recur.
2. **PubMed `<GrantList>`** (`references/sources/pubmed.md`): XML `efetch` includes `<Agency>`, `<GrantID>`, and `<Country>`.
3. **Crossref `funder[]`** (`references/sources/crossref.md`): Returns publisher-deposited `DOI`, `name`, and `award[]` array on DOI lookups.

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
| **China** | **NSFC / MOST** | OpenAlex `grants[]` + PubMed `<GrantList>` + lab website (`funding_signal`) + NSFC LetPub/BigData public lookup pages when publicly accessible |
| **France** | **ANR** | ANR funded projects open dataset (`data.gouv.fr` / OpenAIRE `funder=ANR`) |

*Example — Australian ARC Grants JSON API (public, no key):*

```bash
curl -s --get "https://dataportal.arc.gov.au/NCGP/API/grants" \
  --data-urlencode "filter=Jane Doe" \
  --data-urlencode "page[size]=20"
```

## 3. Non-Grant Funding & Institutional Resource Signals

Not all well-funded labs rely on traditional project grants. Always inspect `lab_site_evidence.jsonl` (`funding_signal`, `pi_info`, `facility`, `position_signal`) and institutional profiles for these non-grant indicators:

| Category | `funding_type` | Examples & Why It Matters |
|---|---|---|
| **Intramural / Core-Funded Institutes** | `institutional_intramural` | **HHMI Investigator**, **Max Planck Director / Research Group Leader**, **Allen Institute**, **HHMI Janelia**, **Francis Crick Institute**, **RIKEN**, **NIH Intramural (DIR)**, **NIBS / CIBR / Shenzhen Bay Lab**. These labs have multi-year core institutional budgets and typically hire postdocs continuously without needing external R01s. |
| **University Startup & Endowed Chairs** | `institutional_intramural` | Newly appointed **Assistant Professors** (e.g., started within 1–3 years) often have substantial startup packages to recruit their first 1–2 postdocs before their first R01/ERC appears in grant databases. Endowed chairs / named professorships signal stable discretionary funds. |
| **Private Foundations & Disease Consortia** | `foundation` | **Simons Foundation (SFARI / SCGB)**, **Chan Zuckerberg Initiative (CZI)**, **Kavli**, **Brain & Behavior Research Foundation (NARSAD)**, **Michael J. Fox Foundation**, **Alzheimer's Association**, **McKnight**, **Alfred P. Sloan**, **Whitehall**, **Human Frontier Science Program (HFSP)**, **Boehringer Ingelheim Fonds**. |
| **Industry / Pharma Collaborations & Spinouts** | `industry_partnership` | Sponsored research agreements (SRAs), biotech/pharma partnerships (e.g., Roche, Novartis, Eli Lilly, Biogen, Genentech), translational centers, or PI-founded startups supporting translational postdocs. |
| **Fellowship-Hosting Signals** | `fellowship_support` | Explicit mentorship/hosting for competitive postdoc fellowships (**NIH F32 / K99**, **MSCA**, **EMBO**, **HFSP**, **SNSF**, **JSPS**, **BBRF**, **Life Sciences Research Foundation**) or institutional T32 training grants. |

## Verification Standard

- Always attach `source_url` and a factual `snippet`.
- Never infer dollar amounts or end dates when not stated — set `amount: null` and `status: "unknown"`.
- Distinguish clearly between **confirmed active funding**, **historical grant track record**, **institutional/core funding**, and **publication-only funding acknowledgments**.
