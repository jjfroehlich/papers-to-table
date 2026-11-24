# Optimizer

Optimizer compares models, prompts, and configuration settings. It runs the main app, scores each run bundle with Eval, and writes experiment reports.

![Optimizer orchestration and Eval workflow](../diagrams/refined_svg/03_orchestrator_eval_benchmark_refined.svg)

## What It Is For

Use Optimizer to answer questions such as:

- Which model should be the default?
- Which prompt bundle performs best?
- Which retrieval settings are safe to recommend?
- Does the current app still meet its development baseline?

## Install

The main installation command includes Optimizer:

```bash
python scripts/papers_to_table.py install
```

After initial setup, low-level reinstall from the repository root:

```bash
python scripts/papers_to_table.py exec python -m pip install -e ./tools/optimizer[dev]
```

Run its tests from the repository root:

```bash
bash scripts/test-optimizer-tool.sh
```

## Recommended Commands

### Compare Models

Use this command to rank a fixed model list while holding prompts, retrieval, and extraction features constant across the 5-dataset `DEV` suite (`355` cells, keeping `holdout_suite` isolated).

The preset is `tools/optimizer/configs/compare_models.json` (or `tools/optimizer/configs/benchmark_suites.json` for direct suite studies with `paper-optimizer compare`). Model request settings come from `app/backend/src/backend/app/model_profiles/default_profiles.json`; explicit Optimizer settings can override them for comparisons. The wrapper delegates to `tools/optimizer/scripts/compare_models.sh`.

```bash
python scripts/papers_to_table.py optimizer compare-models
```

Options:

- `--label LABEL`: replace the timestamped run label.
- `--initial-model MODEL_ID`: restrict the preset to one text model.
- `--help`: show command help.

The full comparison includes external results and positive and negative controls. These baselines appear in Eval outputs and reports but do not compete for the winner.

![Scores for all local-model candidates, Codex baselines, failed local-agent attempts, and positive and negative controls](../plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_scores_of_all_candidates.jpg)

*Historical 2026-06-15 comparison snapshot (`20260615_004637_compare_models`, 3 datasets × 3 replicates). Gray points are replicate scores, blue lines are medians, black lines are means, and the numbers above the boxes give those means to one decimal percentage point. “Failed” marks configurations without a complete scorable result. The positive control is gold data; the within-field word-shuffle and cross-field controls were added on 2026-07-10 to calibrate score sensitivity and are excluded from winner selection.*


### Development Check

Use this during implementation for a fast, deterministic (`temperature: 0.0`, `0` judge calls, `replicates: 1`) correctness and runtime signal. It materializes a run-local config from `tools/optimizer/configs/benchmark_suites.json`, removes external-result scoring, and protects the locked `holdout_suite` by default.

The defaults are `qwen/qwen3.8-27b` and `dev_fast_suite` (`115` high-headroom deterministic cells across `multi_experiment_claims` + `massively_parallel_reporter_assays_det`, ~20–25 min on RTX 3090 or ~13 min with `google/gemma-4-26b-a4b`). Materialized settings stay inside the run directory; checked-in presets are unchanged.

```bash
python scripts/papers_to_table.py optimizer dev-check
python scripts/papers_to_table.py optimizer dev-check --suite smoke_suite --model google/gemma-4-26b-a4b
python scripts/papers_to_table.py optimizer dev-check --suite dev_check_suite --label dev_check_after_retrieval_fix
```

Options:

- `--label LABEL`: set the run-directory label under `tools/optimizer/runs`.
- `--model MODEL_ID`: choose the model. Default: `qwen/qwen3.8-27b` (use `google/gemma-4-26b-a4b` for faster 24 GB checks or `google/gemma-4-e4b` on `<16 GB` VRAM).
- `--suite SUITE_ID`: choose a suite from `benchmark_suites.json`. Default: `dev_fast_suite` (`smoke_suite` `50` cells, `dev_fast_suite` `115` cells, `dev_check_suite` `345` cells, or `dev_suite` `355` cells).
- `--benchmark-id BENCHMARK_ID`: optional single-dataset override (e.g. `genome_editing_tools_det` or `multi_experiment_claims`).
- `--allow-holdout`: explicitly opt in to running a holdout benchmark or suite (blocked by default during dev checks).
- `--help`: show command help.


### Paired Cell-by-Cell Diff (`diff`)

Because local extraction at `temperature: 0.0` is empirically deterministic (`Δ = 0.0000` on repeated `DEV` runs), compare a candidate experiment against a matched baseline cell-by-cell rather than guessing from coarse aggregates alone:

```bash
python scripts/papers_to_table.py optimizer diff \
  --baseline tools/optimizer/runs/<baseline_dir> \
  --candidate tools/optimizer/runs/<candidate_dir>
```

This aligns overlapping `(benchmark, row_id, column_name)` target cells (normalizing `_det` suffixes automatically), reports `wins`, `losses`, `ties`, exact two-sided binomial sign-test `p`-value, per-benchmark score deltas, runtime delta, and guardrail checks (`evidence_grounding_precision`, `not_found_f1`, `false_answer_rate_on_not_found`, `join_failure_count`, `missing_proposal_count`), and emits an explicit `keep` / `tie` / `reject` decision. Pass `--format json` and `--out diff.json` / `--markdown diff.md` for scripted or automated optimization loops.


### Full Benchmark

Use this for a bounded end-to-end tuning pass. It compares models, then prompts, retrieval settings, and extraction features across the 5-dataset `DEV` suite and passes its winner to the next phase.

The phases use the four [canonical presets](#canonical-presets). Model request settings inherit from `app/backend/src/backend/app/model_profiles/default_profiles.json` unless a candidate overrides them. The wrapper delegates to `tools/optimizer/scripts/full_benchmark.sh`.

```bash
python scripts/papers_to_table.py optimizer full-benchmark
python scripts/papers_to_table.py optimizer full-benchmark --initial-model qwen/qwen3.8-27b
python scripts/papers_to_table.py optimizer full-benchmark --resume tools/optimizer/runs/<run_id>/overnight_manifest.json
```

Options:

- `--label LABEL`: replace the timestamped run label.
- `--initial-model MODEL_ID`: restrict only the first phase to one model; later phases still use its winner.
- `--resume PATH`: resume from `overnight_manifest.json`, skipping completed stages and candidate rows.
- `--help`: show command help.

Runtime scales with candidate count × datasets × replicates × model speed. On an RTX 3090, one deterministic single pass of `dev_check_suite` (`345` cells) takes ~65–70 min with `qwen/qwen3.8-27b` or ~42 min with `google/gemma-4-26b-a4b`.

## Runtimes

Optimizer exposes the accuracy-runtime trade-off: among the tested local models, longer runtime did not consistently produce a higher average score.

![Average benchmark score plotted against runtime for local papers-to-table models and Codex baselines](../plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_score_vs_runtime.jpg)

*Average content-correctness [Eval score](eval.md) versus wall-clock runtime for 15 papers, 31 target columns, and three replicates in optimizer run `20260615_004637_compare_models`. Local-model timings were measured on the benchmark workstation documented below; the pale Codex points are external GPT-5.5 xhigh baselines and should not be interpreted as locally measured model runtimes.*

The runtimes below were measured on the development workstation:

| Component | Specification |
|---|---|
| Operating system | Windows 11 Pro 64-bit, build 26200 |
| CPU | AMD Ryzen 9 5950X, 16 cores / 32 threads |
| Memory | 32 GB RAM |
| GPU | NVIDIA GeForce RTX 3090, 24 GB VRAM |
| NVIDIA driver | 591.86 |
| Repository and benchmark-data storage | `D:` on a TOSHIBA HDWD220 2 TB SATA HDD, NTFS |

### Model Quantization

The 11 local candidates in `20260615_004637_compare_models` used the GGUF files below. Quantization is part of the benchmark condition: changing it can change quality, memory use, and runtime.

| Configured model | Main GGUF weights | Quantization |
| --- | --- | --- |
| `google/gemma-4-e4b` | `gemma-4-E4B-it-Q4_K_M.gguf` | `Q4_K_M` |
| `google/gemma-4-12b` | `gemma-4-12B-it-Q4_K_M.gguf` | `Q4_K_M` |
| `google/gemma-4-26b-a4b` | `gemma-4-26B-A4B-it-Q4_K_M.gguf` | `Q4_K_M` |
| `openai/gpt-oss-20b` | `gpt-oss-20b-MXFP4.gguf` | `MXFP4` |
| `nvidia/nemotron-3-nano-omni` | `Nemotron-3-Nano-Omni-30B-A3B-Reasoning-Q4_K_M.gguf` | `Q4_K_M` |
| `nuextract3` | `NuExtract3-Q4_K_M.gguf` | `Q4_K_M` |
| `mistralai/ministral-3-14b-reasoning` | `Ministral-3-14B-Reasoning-2512-Q4_K_M.gguf` | `Q4_K_M` |
| `zai-org/glm-4.6v-flash` | `GLM-4.6V-Flash-Q4_K_M.gguf` | `Q4_K_M` |
| `qwen/qwen3.6-27b` | `Qwen3.6-27B-Q4_K_M.gguf` | `Q4_K_M` |
| `google/gemma-4-12b-qat` | `gemma-4-12B-it-QAT-Q4_0.gguf` | `Q4_0` |
| `qwen3.6-27b-mtp` | `Qwen3.6-27B-Q4_K_S.gguf` | `Q4_K_S` |

`QAT` in the Gemma model name describes quantization-aware training; the loaded benchmark file was the `Q4_0` GGUF shown above. Multimodal projector files are separate from the main-weight quantization. All candidates used the same configured model for text and vision except `openai/gpt-oss-20b`, which used `google/gemma-4-e4b` (`Q4_K_M`) for vision.

The checked-in routine full-benchmark (`replicates: 1` deterministic single pass, `base_config_path: app/config.example.json`):

| Stage | Routine Candidates | Notes |
|---|---:|---|
| model compare | 3 | Active RTX 3090 Pareto-frontier local models (`qwen/qwen3.8-27b`, `google/gemma-4-26b-a4b`, `google/gemma-4-e4b`). |
| prompt compare | 2 | `default` versus `checklist_guided`; `context_balanced` is excluded from the routine preset. |
| retrieval compare | 2 | `hybrid_experimental` top-k 8 and `lexical` top-k 12 only. |
| extraction feature compare | 3 | Top retrieval seed only; compares recall rescue alone, recall rescue + whole-document context, and recall rescue + figure review. |

### Historical Runtime Reference

Run `20260515_142227_full_benchmark_full_benchmark_20260515-142227` used a broader search:

| Stage | Completed Candidates | Completed Runtime | Mean Runtime Per Candidate |
|---|---:|---:|---:|
| model compare | 9 | 12.45 h | 83 min |
| prompt compare | 3 | 6.25 h | 125 min |
| retrieval sweep | 10 | 22.54 h | 135 min |
| extraction feature sweep | 4 | 8.64 h | 130 min |

Selected model runtimes from run `20260524_020807_compare_models`:

| Model | Runtime Per Candidate |
|---|---:|
| `openai/gpt-oss-20b` | 48 min |
| `google/gemma-4-e4b` | 76 min |
| `qwen/qwen3.6-27b` | 204 min |

## Canonical Presets

Each preset answers one comparison or suite question:

- `tools/optimizer/configs/benchmark_suites.json` (canonical 9-dataset, 6-suite partition used by `dev-check`, ablations, and blind holdout checks)
- `tools/optimizer/configs/compare_models.json`
- `tools/optimizer/configs/compare_prompts.json`
- `tools/optimizer/configs/compare_retrieval_parameters.json`
- `tools/optimizer/configs/compare_extraction_features.json`

## Config Structure

Optimizer uses explicit JSON presets under `tools/optimizer/configs/`.

Common config areas:

- `baseline_candidate`
- `compare_candidates`
- `search_space`
- `benchmarks`
- `main_app`
- `eval_app`
- `acceptance`
- `compare`
- `benchmark_suites` (optional)
- `replicates` (optional)

## Benchmark Datasets, Suites, And Replicate Policy

The checked-in suite config (`tools/optimizer/configs/benchmark_suites.json`) partitions all 9 canonical benchmark datasets into strictly disjoint `DEV` (`355` cells across `31` PDFs) and `HOLDOUT` (`273` cells across `26` PDFs) suites:

- `smoke_suite` (`50` det + visual cells, `0` judge calls, ~11.5 min on `qwen/qwen3.8-27b`): fast crash/vision/regression sanity check (`genome_editing_tools_det`).
- `dev_fast_suite` (`115` high-headroom det cells, `0` judge calls, ~20–25 min on `qwen/qwen3.8-27b` or ~13 min on `google/gemma-4-26b-a4b`): default `dev-check` Stage-1 inner-loop screen (`multi_experiment_claims` + `massively_parallel_reporter_assays_det`).
- `dev_check_suite` (`345` det cells across all 5 `DEV` domains, `0` judge calls, ~65–70 min on `qwen/qwen3.8-27b`): Stage-2 promotion suite for ablations and default changes.
- `dev_suite` (`355` cells across all 5 `DEV` domains): `dev_check_suite` plus `10` `L4b` atomic-checklist synthesis cells (2-judge consensus).
- `holdout_suite` (`273` cells across 4 unseen domains: `road_ecology_crossings`, `electrochemical_energy_storage`, `spatial_transcriptomics`, `single_cell_transcriptomics`): locked cross-domain generalization suite.
- `full_suite` (`628` cells across all 9 canonical datasets): release reporting suite.

**Replicate policy:** Local extraction at `temperature: 0.0` is empirically deterministic (`Δ = 0.0000` across repeated `DEV` runs on `qwen/qwen3.8-27b`), so iterative local ablations and multi-domain model comparisons run a **single pass (`replicates: 1`)** across the multi-domain suite instead of repeating identical deterministic passes. Reserve multi-replicate runs (`replicates: 3`) for stochastic external/commercial agents or explicit non-zero-temperature checks.

## Iterative & Auto-Optimization Guidelines

When running manual ablation loops or automated agentic optimization (see `specs/improvement-loop-agent-prompt.md`):

1. **Follow the 3-stage funnel:**
   - **Stage 0 (CPU, `<10s`):** unit tests + offline gold-chunk recall@12 on `DEV` PDFs before spending GPU time.
   - **Stage 1 (`dev_fast_suite`, ~20 min):** `python scripts/papers_to_table.py optimizer dev-check` to screen single-variable changes quickly.
   - **Stage 2 (`dev_check_suite`, ~65–70 min):** promote Stage-1 winners across all 5 `DEV` domains before changing defaults, verifying with `python scripts/papers_to_table.py optimizer diff --baseline <base> --candidate <cand>`.
   - **Stage 3 (`holdout_suite`, locked):** never inspect or tune on `holdout_suite` inside an optimization loop; run it once per release milestone.
2. **Enforce paired-flip + guardrail acceptance:** require positive net cell wins (`wins > losses`), `evidence_grounding_precision >= 0.85` (without >2 pp drop), non-regressing `not_found_f1` / `false_answer_rate_on_not_found`, `0` join failures, and `0` provider trace errors.
3. **Prevent overfitting & preserve generality:** isolate one hypothesis per branch/worktree, never add benchmark-specific column names or publisher regexes, and review diffs manually before merging auto-optimized changes to `main`.

## External Result Baselines

Benchmarks can include precomputed filled tables from external software or reference controls. Optimizer scores them with Eval and includes them in reports while excluding them from winner selection.

The active `compare_models.json` config wires three deterministic score-calibration controls directly from each dataset's checked-in files:

- `table_gold.csv` (`ext_gold`): positive control (human-curated answer table; expected `1.00` content correctness).
- `controls/table_gold_within_paper_distractor.csv` (`ext_within_paper_distractor`): negative control substituting plausible within-paper distractors.
- `controls/table_gold_numeric_perturbation.csv` (`ext_numeric_perturbation`): negative control perturbing numeric magnitudes outside tolerance.

Historical May/July-2026 3-dataset comparison archives (`20260517_*`, `20260710_gold_word_shuffle`, `20260710_gold_cross_field`) also remain under `benchmark_datasets/data/` for historical plots.

```json
"external_results": [
  {
    "label": "external_tool_v1",
    "candidate_id": "ext_tool_v1",
    "system": "external-tool",
    "replicates": [
      {"replicate_index": 1, "path": "../../../benchmark_datasets/data/external_tool_v1/rep1/mpra_filled.csv"},
      {"replicate_index": 2, "path": "../../../benchmark_datasets/data/external_tool_v1/rep2/mpra_filled.csv"},
      {"replicate_index": 3, "path": "../../../benchmark_datasets/data/external_tool_v1/rep3/mpra_filled.csv"}
    ]
  }
]
```

External runtimes are optional. When available, add `runtime_seconds` to each replicate or place a `runtimes.json`/`runtime.json` file beside the external result directory. For runs that produced every benchmark table in one wall-clock session, use `runtime_scope: "suite_replicate"` so suite summaries count each replicate runtime once instead of once per benchmark.

```json
{
  "runtime_scope": "suite_replicate",
  "unit": "seconds",
  "replicates": [
    {"replicate_index": 1, "runtime_seconds": 1179},
    {"replicate_index": 2, "runtime_seconds": 912},
    {"replicate_index": 3, "runtime_seconds": 941}
  ]
}
```

## Execution Phases

Optimizer orchestrates the main app and Eval; it does not extract or judge values itself. For each candidate × dataset × replicate, it:

1. Resolves the preset, suite, datasets, replicates, candidates, and search space.
2. Writes the candidate manifest and resolved config overlays.
3. Launches a headless main-app extraction run.
4. Validates the completed run bundle and required artifacts.
5. Launches Eval. Structured fields are scored deterministically; text fields normally use one or two judges.
6. Validates Eval summaries and per-run artifacts.
7. Records runtime, metrics, diagnostics, warnings, and artifact paths.
8. Aggregates results by dataset, suite, candidate, and study.
9. Ranks candidates, applies trust caveats, and writes the report and winner artifacts.


## Outputs

### Overview

- study-level summary artifacts
- per-candidate run/eval outputs
- optional external-result baselines scored by Eval and shown beside internal candidates
- recommended winner/default diagnostics
- capability-use diagnostics from run bundles, including retrieval, figure review, recovery, and whole-document use

### How Outputs Are Organized

Each experiment writes an experiment directory with:

- `report.html` HTML report with charts, scores, and the summary
- `experiment.json` resolved experiment config and preset
- `summary.json` compact status summary and winner metadata
- `best_candidate.json` winner record, when one exists
- `results/results.csv` tabular candidate results
- `results/results.jsonl` candidate results with nested detail
- `results/replicate_results.csv` and `results/replicate_results.jsonl` in suite or replicate mode
- `results/benchmark_summary.csv` and `results/benchmark_summary.json` in suite or replicate mode
- `results/suite_summary.csv` and `results/suite_summary.json` in suite mode
- `runs/{candidate_id}/main/` main-app run bundle for that candidate
- `runs/{candidate_id}/eval/` eval run bundle for that candidate
- `plots/` generated comparison charts

### How To Interpret HTML Reports

| Report item | Meaning |
| --- | --- |
| Winner | Highest result under the scoring and acceptance rules. |
| Recommended default | Operational choice after trust, degradation, evidence, and runtime caveats. It may differ from the winner. |
| Degraded candidate | A run with capability or contract caveats; do not compare it as a healthy peer. |
| Replicate distribution | Individual replicate scores, their distribution, and the labeled mean. Content-correctness plots start at zero. |

### Generate Publication-Grade Docs Plots (`paper-optimizer docs-plots`)

To render publication-ready figures directly from any completed optimizer experiment without manual Illustrator post-processing, run `paper-optimizer docs-plots`:

```bash
python scripts/papers_to_table.py exec python -m paper_optimizer.cli docs-plots \
  --experiment tools/optimizer/runs/<experiment_dir> \
  --out docs/plots/<release_pack> \
  --formats png,svg
```

This generates dual high-DPI raster (`PNG`/`JPG`) and editable vector (`SVG`) figures using the unified minimalist steel-blue/neutral-gray theme:

- `*_main_plot_readme.{png,svg}` — grouped score chart with solid steel-blue hero bar underlay + box/whisker/replicate dots and bold 1-decimal mean labels
- `*_main_plot_docs.{png,svg}` — pure grouped box + replicate dots
- `*_scores_of_all_candidates.{png,svg}` — full multi-group comparison with right-side legend and failed-agent slots
- `*_score_vs_runtime.{png,svg}` — runtime vs. average score scatter with automatic bounding-box collision-avoiding direct italic labels and dynamic dataset/cell/replicate footer
- `*_per_dataset_breakdown.{png,svg}` — multi-domain benchmark comparison across datasets

Pass `--spec <path/to/spec.json>` to combine local experiment rows with external commercial agents, local-agent failure slots, custom display names, or extra grouped views.

### Regenerate The Published 2026-06-15 Boxplots

The documentation's historical percentage-scale boxplots remain reproducible via `render_compare_model_docs_plots.py` (now backed by `publication_plots.py`). From the repository root:

```bash
python tools/optimizer/scripts/render_compare_model_docs_plots.py \
  --input-csv tools/optimizer/runs/20260615_004637_compare_models/compare/experiment/plots/suite_replicate_score_distribution.csv \
  --output-dir docs/plots/20260615_004637_compare_models_plots_v2
```

These published views show means to one decimal percentage point. Normal optimizer report plots retain the metric's native 0–1 scale and show two decimals.
