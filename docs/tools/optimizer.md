# Optimizer

**Optimizer** runs repeatable benchmark sweeps across models, prompts, and retrieval settings. It grades every run with [Eval](eval.md) and writes comparison tables, plots, and an HTML report.

![Optimizer orchestration and Eval workflow](../diagrams/refined_svg/03_orchestrator_eval_benchmark_refined.svg)

## Core commands

### Development check

Run a fast deterministic check (`temperature: 0.0`, 0 judge calls, 1 replicate) during development. By default, `dev-check` evaluates `qwen/qwen3.8-27b` on `dev_fast_suite` (115 deterministic cells) and keeps `holdout_suite` locked:

```bash
python scripts/papers_to_table.py optimizer dev-check
python scripts/papers_to_table.py optimizer dev-check --suite smoke_suite --model google/gemma-4-26b-a4b
python scripts/papers_to_table.py optimizer dev-check --suite dev_check_suite --label after_retrieval_fix
```

| Flag | Purpose |
| --- | --- |
| `--label LABEL` | Custom run folder under `tools/optimizer/runs/` |
| `--model MODEL_ID` | Override text model (default `qwen/qwen3.8-27b`) |
| `--suite SUITE_ID` | Suite from [Suites and tuning workflow](#suites-and-tuning-workflow) |
| `--benchmark-id ID` | Run a single dataset (e.g. `genome_editing_tools_det`) |
| `--allow-holdout` | Opt in to locked holdout datasets |

### Paired cell-by-cell diff (`diff`)

Compare a candidate run against a baseline cell by cell. The diff reports wins, losses, ties, statistical significance (`p`-value), and a `keep`, `tie`, or `reject` verdict:

```bash
python scripts/papers_to_table.py optimizer diff \
  --baseline tools/optimizer/runs/<baseline_dir> \
  --candidate tools/optimizer/runs/<candidate_dir>
```

### Model and multi-stage sweeps

Rank local models on the `DEV` datasets (`tools/optimizer/configs/compare_models.json`), or run a full sweep across models, prompts, and extraction settings:

```bash
python scripts/papers_to_table.py optimizer compare-models
python scripts/papers_to_table.py optimizer full-benchmark
python scripts/papers_to_table.py optimizer full-benchmark --resume tools/optimizer/runs/<run_id>/overnight_manifest.json
```

Export PNG and SVG figures from a completed experiment (you can also register precomputed external CSVs under `"external_results"` in experiment JSON):

```bash
python scripts/papers_to_table.py exec python -m paper_optimizer.cli docs-plots \
  --experiment tools/optimizer/runs/<experiment_dir> \
  --out docs/plots/<release_pack> \
  --formats png,svg
```

## Suites and tuning workflow

Suites live in `tools/optimizer/configs/benchmark_suites.json` (timings measured on an RTX 3090 24 GB with `qwen/qwen3.8-27b` at `temperature: 0.0`):

| Suite | Scope | Runtime (min) | Role |
| --- | --- | ---: | --- |
| `smoke_suite` | 50 det + visual cells (1 DEV dataset) | ~12 | Crash and vision sanity check |
| `dev_fast_suite` | 115 det cells (2 DEV datasets) | ~22 | Fast screening (`dev-check` default) |
| `dev_check_suite` | 345 det cells (5 DEV datasets) | ~68 | Full DEV promotion check |
| `dev_suite` | 393 cells (5 DEV datasets + 48 syntheses) | ~80 | Full DEV check with 2-judge synthesis |
| `holdout_suite` | 273 cells (4 unseen domains, locked) | ~60 | Release-only generalization check |
| `full_suite` | 666 cells (all 9 datasets) | ~199 | Full 9-domain release benchmark |

Test single changes on `dev_fast_suite` first, then confirm winners on `dev_check_suite` with `optimizer diff`. Keep `holdout_suite` locked until a release milestone. Each experiment writes `report.html`, `summary.json`, tables in `results/`, and run bundles in `runs/`.
