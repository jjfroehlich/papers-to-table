# Sources — `multi_experiment_claims`

Multi-row scoped behavioral & cognitive psychology corpus (**5 PDFs × 2 scoped experiment rows = 10 rows × 6 target columns = 60 target cells**, 100% deterministic `L2`–`L4a`; `smoke_suite`, `dev_check_suite`, & `full_suite`).

Tests two critical extraction capabilities simultaneously:
1. **Sibling-row scoping (`is_row_scope=true`)**: each PDF maps to two rows (`Experiment 1` and `Experiment 2`), where confusing the sibling experiment produces an immediate within-paper distractor error.
2. **`L4a` structured claim verification**: `Target claim verdict` spans all four canonical verdicts (`supported`, `partially_supported`, `contradicted`, `not_found`).

## Included Open-Access Publications

| Rows | File | PMCID | DOI | Venue / Template | License | Audit Notes |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- |
| 0–1 | `PMC4320053.pdf` | PMC4320053 | `10.1371/journal.pone.0117178` | *PLOS ONE* | CC BY 4.0 | Samad et al. (2015): Exp 1 N=84 (4 groups, contradicted); Exp 2 N=51 (3 groups, supported). |
| 2–3 | `PMC3812139.pdf` | PMC3812139 | `10.1371/journal.pone.0078168` | *PLOS ONE* | CC BY | Mathôt et al. (2013): Exp 1 visual cue vs Exp 2 auditory cue (mean age genuinely omitted → `NOT_FOUND`). |
| 4–5 | `PMC3813674.pdf` | PMC3813674 | `10.1371/journal.pone.0077661` | *PLOS ONE* | CC BY | Fine et al. (2013): Exp 1 N=72 (supported) vs Exp 2 N=80 (2 groups; fMRI Broca's claim `not_found`). |
| 6–7 | `PMC4786435.pdf` | PMC4786435 | `10.7554/eLife.11305` | *eLife* (typeset) | CC BY 4.0 | Gillan et al. (2016): Exp 1 N=548 (357 female, M=35, OCD supported) vs Exp 2 N=1413 (823 female, M=33, depression/anxiety claim contradicted). |
| 8–9 | `PMC7286693.pdf` | PMC7286693 | `10.7554/eLife.50989` | *eLife* (author manuscript) | CC BY 4.0 | Fritsche et al. (2020): Exp 1 N=23 (15 female, age range only → `NOT_FOUND`, supported) vs Exp 2 N=24 analyzed of 25 recruited (19 female, `partially_supported`: short-term attraction transferred across locations while long-term repulsion was spatially specific). |
