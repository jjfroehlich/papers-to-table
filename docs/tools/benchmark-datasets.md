# Benchmark datasets

Papers-to-table ships with 9 scientific benchmark datasets under `benchmark_datasets/` (57 open-access PDFs, 64 rows, and 666 target cells). Use them to measure extraction accuracy, abstention on missing values, and quote grounding.

## Corpus structure

Each folder under `benchmark_datasets/<dataset>/` contains:

- `table_template.csv` and `schema.csv`: blank input table and extraction schema
- `table_gold.csv` and `eval_schema.json`: PDF-audited reference answers (`NOT_FOUND` for unreported values, `not_addressed` for untested claims) and per-column grading rules
- `SOURCES.md`, `audit_report.json`, `controls/` (negative-control tables), and `pdfs/`

### DEV and HOLDOUT partitions

Five `DEV` datasets (31 PDFs, 393 cells) are used for development checks and tuning, while four `HOLDOUT` datasets (26 PDFs, 273 cells) remain locked for release milestones. Predefined suites live in `tools/optimizer/configs/benchmark_suites.json` (see [Optimizer suites](optimizer.md#suites-and-tuning-workflow)).

| Dataset | Partition | PDFs | Rows | Cells | Focus |
| --- | --- | ---: | ---: | ---: | --- |
| `covid19_ct_cohorts` | DEV | 8 | 8 | 88 | Clinical cohort counts, percentages, CT schemes, 16 `NOT_FOUND`, 8 syntheses |
| `multi_experiment_claims` | DEV | 5 | 10 | 80 | Multi-row experiments (`is_row_scope=true`), claim verdicts, 20 syntheses |
| `materials_mechanical_alloys` | DEV | 8 | 10 | 110 | Multi-row alloy properties, 10 figure cells, 15 `NOT_FOUND`, 10 syntheses |
| `genome_editing_tools` | DEV | 5 | 5 | 55 | Assay parameters, 10 figure cells, off-target checks, 5 syntheses |
| `massively_parallel_reporter_assays` | DEV | 5 | 5 | 60 | Multi-value sets, explicit `Uses UMI` (`no` vs. `unclear`) checks, 5 syntheses |
| `road_ecology_crossings` | HOLDOUT | 8 | 8 | 80 | Ecological field metrics, 20 `NOT_FOUND`, 16 syntheses |
| `electrochemical_energy_storage` | HOLDOUT | 8 | 8 | 88 | Battery metrics, 8 figure cells, 13 `NOT_FOUND`, 8 syntheses |
| `spatial_transcriptomics` | HOLDOUT | 5 | 5 | 55 | Multi-value platforms, 5 figure cells, 10 syntheses |
| `single_cell_transcriptomics` | HOLDOUT | 5 | 5 | 50 | Scoped claim verdicts, 5 figure cells, 5 syntheses |

### Field difficulty tiers

| Tier | Cells | Extraction task | Grading method |
| --- | ---: | --- | --- |
| (a) Direct lookup | 127 | Verbatim number, study design, or category stated directly | Deterministic exact or aliased match |
| (b) Normalized value | 355 | Unit-converted value, percentage, `yes`/`no` protocol check, or multi-value set | Deterministic unit, tolerance, set, and absence rules |
| (c) Derived or scoped | 74 | Calculated ratio, cross-condition selection, figure count, or multi-experiment row | Deterministic normalizers and tolerances |
| (d) Study-wide verdict | 23 | Categorical verdict (`supported`, `partial`, `contradicted`, `not_addressed`) | Deterministic category match |
| (e) Claim synthesis | 87 | 1–3 sentence summary of findings, mechanisms, or limitations | Paper-specific checklist + faithfulness check (2 LLM judges) |

## Interpreting benchmark scores

Structured fields (`a`–`d`, 579 of 666 cells) are graded automatically with deterministic rules and no LLM judge. The 87 claim synthesis cells (`e`) are scored by two independent LLM judges against short checklists written for each paper. Because grading is largely deterministic and every gold cell was audited against its PDF, the effective ceiling across the corpus is roughly 95–98%.

![Per-dataset 9-domain breakdown across DEV and HOLDOUT](../plots/20261130_9dataset_release/9dataset_per_dataset_breakdown.png)

*Accuracy across all 9 benchmark domains for 5 local Q4_K_M models (24 GB VRAM).*

See [LM Studio and models](../getting-started/model-choice.md) for local model summaries and [Approaches compared](../approaches-compared.md) for cloud and local agent comparisons.

## Calibration controls

Each dataset also includes control tables to test [Eval](eval.md): the gold table itself (expected 100%), a distractor table with wrong values from the same paper, and a table with shifted numbers. Regenerate audit reports and controls with:

```bash
python scripts/papers_to_table.py exec python scripts/audit_benchmarks.py --all --generate-controls --write-report
```
