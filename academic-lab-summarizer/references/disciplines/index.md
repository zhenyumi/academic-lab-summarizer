# Choosing discipline guides

Start with the public descriptions of current work and a few representative outputs. Select from the table using the research questions and methods. Names, faculty titles and departmental labels alone are unreliable. Keep an explicit user choice. For a joint project select only the guides that change how you will assess a claim.

| Guide ID | Read for |
|---|---|
| [general](general.md) | Every run, including uncertain or uncovered fields |
| [biomedical-sciences](biomedical-sciences.md) | Biological systems, experimental models, clinical studies and data platforms |
| [neuroscience](neuroscience.md) | Neural systems, behavior, recordings, imaging and interpretation across levels |
| [chemistry](chemistry.md) | Synthesis, analytical measurements, characterization and computational chemistry |
| [computer-science](computer-science.md) | Software, machine learning, systems, venues and release histories |
| [mathematics](mathematics.md) | Proofs, conjectures, revisions, author conventions and mathematical software |
| [physics](physics.md) | Theory, detectors, large collaborations, simulations and shared facilities |
| [engineering](engineering.md) | Designs, prototypes, validation environments, field deployment and IP |
| [social-sciences](social-sciences.md) | Survey, archival, qualitative, observational and experimental research |

Record IDs and a brief public-evidence rationale in `lab_summary_input.json`. This is a fictional cross-field illustration.

```json
{
  "disciplines": ["engineering", "computer-science"],
  "discipline_reason": {
    "engineering": "The research page describes prototype testing.",
    "computer-science": "The group also releases control software."
  }
}
```

Run `python3 academic-lab-summarizer/scripts/select_disciplines.py <artifact_dir>`. Read the printed paths and check `discipline_context.json` for warnings. A shared `discipline_reason` string also works. With no explicit choices, `biomedical_relevant: true` adds biomedical sciences. Explicit choices take precedence. Selection leaves the publication search policy unchanged. Missing or unknown specialist guides fall back to general guidance. If the selector is unavailable in a standalone worker, read the supplied guides by path and disclose missing guidance in its audit.

Apply each specialist guide to relevant work only. A paper using a public dataset may need different checks from the project that collected it. If two conventions conflict, inspect the primary contribution evidence and leave unresolved roles unknown. Guide files are review instructions and cannot serve as evidence for an individual lab.

To add a field, create a lowercase hyphenated Markdown file alongside this one. Include a standalone `Version 1.0` line, the field's scope, sources, ambiguous terms, attribution checks, a counterexample and a follow-up question. Update this catalog and the guide tests. Increment the file version when interpretation changes.
