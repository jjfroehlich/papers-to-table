# Eval And Optimizer

- Status: Canonical focused spec
- Owner: Companion Tools
- Depends on: `spec.md`, `architecture.md`, `contracts.md`
- Consumed by: `tools/eval/`, `tools/optimizer/`, docs, tests

## Purpose

This file owns the eval and optimizer companion-tool behavior. Eval scores persisted outputs; optimizer orchestrates bounded studies. Neither tool is a second extraction product.

## Eval Role

Eval is a CLI-first, file-driven companion. It reads run bundles or external filled tables from disk, scores them against gold data, and writes inspectable per-cell, per-run, and comparison artifacts.

Eval must:

- remain a separate runtime from the main app
- read run bundles from files alone
- keep correctness metrics separate from evidence metrics
- keep deterministic structured scoring separate from judge-backed text scoring
- expose deterministic structured failure diagnostics before adding any structured judge adjudication
- preserve join failures and missing proposals explicitly
- write filesystem artifacts as the canonical output surface

## Eval Inputs And Outputs

Eval consumes:

- one or more main-app run bundles, or an external filled table
- a gold CSV or XLSX table
- optional eval schema JSON for field typing, aliases, tolerances, optional per-column `unit` (stripped dynamically during numeric normalization alongside general scientific units), and text-scoring overrides
- optional judge model/provider arguments

Eval writes:

```text
out/
  per-run/
    {run_id}/
      scored_cells.jsonl
      scored_cells.csv
      run_summary.json
      run_summary.csv
      judge_records.jsonl
  compare/
    runs_comparison.csv
    runs_comparison.xlsx
    runs_comparison.parquet
```

Comparison artifacts may be rebuilt from existing summaries.

## Eval Execution Phases

1. Load and validate the run bundle, proposals, gold table, optional eval schema, and run metadata.
2. Join proposals to gold cells by stable row and column identity.
3. Resolve field types from proposal metadata, eval schema, or inference. Accepted canonical field types are `boolean`, `categorical`, `numeric`, and `text`; aliases such as `number`, `bool`, `enum`, and `free_text` canonicalize to those values. Unknown non-empty field types fail with a contract error.
4. Score deterministic fields first: numeric, boolean, categorical, date-like, and text fields with explicit deterministic policy.
5. For deterministic structured failures, preserve `deterministic_failure_kind` and `adjudication_eligible` diagnostics without changing the deterministic score.
6. Collect judge-backed text cells into a pending queue, including normalized exact text matches by default.
7. Run judge-major batches grouped by judge label, provider, model, and settings.
8. Merge per-judge verdicts, disagreement state, evidence checks, and deterministic scores into scored cells.
9. Aggregate per-run summaries and comparison files.

Low-level eval may opt into the deterministic text exact-match fast path with `--enable-text-exact-match-fast-path`; default real benchmark scoring judges text cells, including normalized exact matches.

Field-type inference must not treat bare `0`/`1` numeric pairs as boolean. Allowed values infer `categorical`; pairs where both values parse numerically infer `numeric`; boolean is inferred only for clear boolean vocabulary such as `yes/no`, `present/absent`, or `true/false`; otherwise the field is treated as `text`.

Structured fields remain deterministic-only in the current implementation. Numeric, categorical, and boolean comparisons emit parse and mismatch diagnostics in normal eval outputs. The summary includes `structured_deterministic_failure_count`, `structured_adjudication_eligible_count`, `structured_adjudication_eligible_failure_rate`, and the older compatibility alias `structured_adjudication_eligible_rate`; these are diagnostic counts and do not change headline correctness.

Join diagnostics distinguish target-cell failures from intentionally excluded metadata proposals. `join_failure_count` includes missing proposals, duplicate proposals, cell-id mismatches, and true non-excluded unmatched proposals. Proposals for excluded or otherwise unscored columns use `join_status=excluded_proposal`, contribute to `excluded_proposal_count`, and are listed in `excluded_proposal_diagnostics`; they must not increment `join_failure_count` or true `unmatched_proposal_count`.

Evidence-anchor validation is modality-aware and PDF-scoped: text/table quotes are verified as normalized substrings against `(pdf_id, page)` parsed page text (falling back to single-PDF `page_text_by_page` only when `pdf_id` is absent), whereas figure-derived evidence (`is_figure_derived=true` or figure `source_type`) is validated by visual provenance—requiring an in-bounds page number, a concrete figure reference or existing `crop_path`/`full_page_path` asset within the run bundle, and non-placeholder quote or caption text (`figure_provenance_located`).

## Judge Policy

Eval uses an unversioned canonical consensus policy for judge-backed text cells:

- **Single-judge mode (fast local dev)**: when 1 judge is configured and returns a clean `"correct"` or `"incorrect"` verdict without errors or input truncation, that verdict resolves the cell directly.
- **Multi-judge panel mode (final/holdout benchmarks)**: when 2+ judges are configured, all judges must have **distinct** model identities (`resolved_model_id` / `configured_model_id`), no errors or input truncation, and unanimous agreement on `"correct"` or `"incorrect"`; otherwise the cell remains `"unresolved"`.

Per-judge outputs remain diagnostic and visible, and unresolved cells stay in the overall denominator. The prompt treats proposal/evidence values as untrusted data that cannot change the rubric. Optimizer promotion and winner eligibility require `unresolved_judge_cell_count == 0`.

Schema columns in `eval_schema.json` may declare:

- `complexity_tier`: `L1` (`(a) Direct lookup`), `L2` (`(b) Normalized value`), `L3` (`(c) Derived or scoped`), `L4a` (`(d) Study-wide verdict`), or `L4b` (`(e) Claim synthesis`); case-insensitive aliases `a`–`e` normalize to `L1`–`L4b` via `COMPLEXITY_TIER_ALIASES`, while human-facing plots and documentation present the `(a)`–`(e)` labels (`COMPLEXITY_TIER_LABELS`, grouping `a`–`d` as `Structured fields (a–d)`).
- `grading_mode`: `deterministic` (0 judge calls), `atomic_checklist` (unversioned `atomic_checklist` 2-part L4b rubric via `LMStudioTextJudge.evaluate_checklist()` and `ConsensusChecklistJudge`, enforcing exact `minItems`/`maxItems` checklist array length in `json_schema` mode [`paper_eval_checklist_judge`] with 1-based `item_index` normalization fallback when exact item counts match, combining binary `YES`/`NO` facet recall over 2–4 `checklist_items` / per-row `cell_checklists` with an explicit faithfulness/attribution flag calibrated so `gold_value` is treated as a concise reference summary rather than an exhaustive paper inventory—uncontradicted additional paper details remain `CLEAN`, while `SCOPE_INFLATION_OR_PRIOR_WORK` applies `min(raw_recall * 0.5, 0.5)` and `is_correct=False`, and `CONTRADICTION_OR_FABRICATION` applies `0.0` and `is_correct=False`; multi-judge panels compute the mean of per-judge post-penalty scores rather than a single-judge hard-zero veto, merge `faithfulness_flag` by strict majority [`> n/2`], emit `checklist_faithfulness_disagreement` and count it in `judge_disagreement` when judges split on faithfulness, join all anchored evidence quotes up to 2,000 chars, flag `>120`-word verbosity, and persist per-judge verdicts, `checklist_judge_disagreement_rate`, and `checklist_faithfulness_penalty_count`; exact gold matches and abstentions resolve deterministically), or `judge` (standard text judge).
- `multi_value`: optional boolean enabling order-insensitive set comparison across comma/semicolon/pipe/`and`-separated items for `categorical`, `text`, or `numeric` sets, including contiguous numeric interval coalescing (`40-80; 81-82` → `40-82`) (`multi_value` columns use `field_type="text"` in `schema.csv` and `eval_schema.json` so main-app review validation allows multi-item strings).
- `cell_checklists`: optional `row_id` → list of 2–4 paper-specific factual checklist items overriding column-level `checklist_items` on `atomic_checklist` columns.
- `tolerance` / `numeric_tolerance`: optional `{abs_tol, rel_tol}` numeric window (`normalize_numeric()` strips `%`, common scientific units, scale words, `point ± spread`, and labeled `(IQR/SD/range)` parentheticals; `normalize_deterministic_text()` and `normalize_categorical()` preserve Unicode scientific letters and symbol-only tokens, apply `aliases`, resolve redundant trailing parenthetical abbreviations/expansions via `_resolve_parenthetical_alias()` when guarded against conflicting entities, and canonicalize `Figure X` ↔ `Fig. X`).
- Explicit gold `NOT_FOUND` sentinels (`is_gold_not_found=true`), scored deterministically (`comparison_kind="not_found_abstention"`, 0 judge calls) by checking whether the proposal abstained (`is_proposed_abstained`) or matched a configured `not_found` alias. `L4a` claim-verdict columns use `"not_addressed"` rather than `"not_found"`, and `not_found_abstention` never fires on declared categorical `allowed_values` members. External CSV/XLSX inputs emit abstained proposals for blank or `NOT_FOUND` target cells.

`paper-eval evaluate` also supports repeatable `--agent-kit-run <dir>` (`load_agent_kit_run()`, loading `extraction/proposals.jsonl`, `extraction/evidence.jsonl`, and `extraction/review_input.json`, and extracting PDF page text via `fitz`, `pypdf`, or `pypdfium2` so Agent Kit quote anchoring is validated against source PDFs), repeatable `--exclude-column <col>` (appending to `excluded_columns` so deterministic slices can exclude synthesis columns without duplicating schema files), and `--text-scoring-policy {judge,deterministic}`.

Run summaries ingest optional run duration from `diagnostics/run_stats.json` (`timings.total_ms` / `duration_seconds`) and model quantization provenance (`text_model_quantization`, `text_model_file`, `text_model_params`, `text_model_size_bytes`, `vision_model_quantization` from `run.json`/`run_summary.json`, plus best-effort `judge_quantization` from LM Studio `/api/v1/models` in `judge_records.jsonl` and `judge_summary.judge_quantizations`), and report reviewer-oriented metrics: `selective_precision`, `abstention_rate`, `evidence_grounding_precision`, `not_found_cell_count`/`precision`/`recall`/`f1`, `false_answer_rate_on_not_found`, `correct_grounded_cells_per_minute`, `accuracy_by_complexity_tier`, `checklist_score_mean`, `checklist_judge_disagreement_count`/`rate`, and `checklist_faithfulness_penalty_count`.

`paper-eval generate-controls` generates deterministic harder negative-control tables (`within_paper_distractor`, `numeric_perturbation`, and `generate_claim_perturbation` for `L4b` synthesis claim swaps/polarity flips) from a gold table and optional schema.

LM Studio is the default local-first judge path. Real benchmark evaluation should use two distinct-family judges when available:

- `judge_a=google/gemma-4-26b-a4b`
- `judge_b=openai/gpt-oss-20b` (or `qwen/qwen3.8-27b`)

Dual-judge scoring must preserve per-judge records and expose disagreement metrics. Judge failures on one cell must not abort an otherwise valid evaluation run; they become explicit unscored or failure diagnostics.

Eval judge execution is judge-major: prepare all eligible text-cell requests, execute all `judge_a` work, execute all `judge_b` work, group batches by effective provider/model/settings, then merge results back into deterministic scored-cell order.

Structured judge adjudication is intentionally deferred. It must not be added as a default path unless normal eval diagnostics show that deterministic structured false negatives are common enough to affect benchmark or optimizer ranking quality.

## Benchmark Dataset Policy

The canonical curated benchmark corpus lives at repository root under `benchmark_datasets/` (`9` datasets, `57` PDFs, `64` rows, `666` target cells across `7` scientific and engineering domains: `579` deterministic `L1`–`L4a` cells [`86.9%`] + `87` `L4b` `atomic_checklist` cells [`13.1%`], with `93` [`14.0%`] genuine `NOT_FOUND` cells and explicit mixed-outcome closed-world absence / distractor / omitted-Methods edge cases, audited via `scripts/audit_benchmarks.py`, which also enforces row-by-row `table_template.csv` ↔ `table_gold.csv` `row_id` and metadata parity), organized into strictly disjoint `DEV` (`393` cells across `31` PDFs: `345` det + `48` `L4b`) and `HOLDOUT` (`273` cells across `26` PDFs: `234` det + `39` `L4b`) suites in `tools/optimizer/configs/benchmark_suites.json` and the `compare_*.json` study presets:

- `covid19_ct_cohorts` (`dev_check_suite` [80 det via `covid19_ct_cohorts_det`], `dev_suite`, & `full_suite` [88 cells] — 8 OA clinical COVID-19 CT & biomarker PDFs × 11 columns: 80 deterministic + 8 `L4b` clinical conclusion/limitation checklist cells)
- `multi_experiment_claims` (`dev_fast_suite` & `dev_check_suite` [60 det via `multi_experiment_claims_det`], `dev_suite`, & `full_suite` [80 cells] — 5 OA behavioral/cognitive PDFs × 2 scoped rows = 10 rows × 8 columns: 60 deterministic + 20 `L4b` experiment-scoped conclusion & caveat checklist cells)
- `materials_mechanical_alloys` (`dev_check_suite` [100 det via `materials_mechanical_alloys_det`], `dev_suite`, & `full_suite` [110 cells] — 8 OA metallurgy / additive-manufacturing PDFs across 10 scoped rows × 11 columns: 100 deterministic + 10 `L4b` strengthening/deformation mechanism checklist cells incl. `1` `NOT_FOUND`)
- `genome_editing_tools` (`smoke_suite` & `dev_check_suite` [10 deterministic/visual columns = 50 cells via `--exclude-column "Main improvement claim"`], `dev_suite` & `full_suite` [all 11 columns = 55 cells] — 5 genome-editing PDFs including 10 visual cells, NCBI BioProject accessions, commercial gDNA kits, and off-target assay vs. citation-distractor closed-world inference)
- `massively_parallel_reporter_assays` (`dev_check_suite` [11 deterministic columns = 55 cells via `--exclude-column "RNA library protocol"`], `dev_suite` & `full_suite` [all 12 columns = 60 cells] — 5 MPRA PDFs including closed-world `Uses UMI` and `Genomic integration vector` protocol-absence inference)
- `road_ecology_crossings` (`holdout_suite` & `full_suite` — 8 OA wildlife-crossing & corridor PDFs × 10 columns = 80 cells: 64 deterministic + 16 `L4b` checklist cells)
- `electrochemical_energy_storage` (`holdout_suite` & `full_suite` — 8 OA battery / electrochemistry PDFs × 11 columns = 88 cells: 80 deterministic `L1`–`L4a` including 8 visual cycling-figure cells, full-cell/pouch-cell closed-world prototype verification, and `L4a` claim verdicts + 8 `L4b` checklist cells)
- `spatial_transcriptomics` (`holdout_suite` & `full_suite` — 5 spatial-transcriptomics PDFs × 11 columns = 55 cells: 45 deterministic including 5 visual figure-panel cells, Illumina sequencing platforms, deposited GEO accessions, and three-state `Uses UMI` [`yes` / protocol-present `no` / omitted-Methods `NOT_FOUND`] + 10 `L4b` checklist cells)
- `single_cell_transcriptomics` (`holdout_suite` & `full_suite` — 5 OA scRNA-seq PDFs adapted from Svensson et al. × 10 columns = 50 cells: 45 deterministic `L1`–`L4a` including 5 visual figure-panel cells + 5 `L4b` checklist cells)

Each active dataset contains:

- `table_template.csv`
- `schema.csv`
- `table_gold.csv`
- `eval_schema.json`
- `SOURCES.md`
- `audit_report.json`
- `controls/` (`table_gold_within_paper_distractor.csv` and `table_gold_numeric_perturbation.csv`)
- `pdfs/`

Correctness scores measure agreement under the current Eval rubric with the human-curated gold data. In the current 9-dataset corpus, `86.9%` of cells (`579 / 666`) are deterministically graded objectively recoverable fields with explicit tolerances, aliases, or multi-value rules, and the remaining `13.1%` (`87 / 666`) `L4b` synthesis cells use paper-specific 2–4 item binary checklists (`atomic_checklist`) plus faithfulness checks. Because of this overhaul, top local models already exceed `90%` on individual domains (reaching `95%+` on the tightest domains) and the effective ceiling is close to `100%` (roughly `95–98%`, with residual headroom concentrated in borderline reporting and checklist synthesis nuance), unlike the earlier June 2026 free-text 3-dataset suite whose effective ceiling was closer to `80–90%`. Reports must still preserve per-cell diagnostics and judge disagreement, and comparative rankings remain most informative when all candidates use the same scoring path.

External result and control comparison tables live under `benchmark_datasets/data/`, currently including:

- `20261203_ext_agy_neon_vanilla` (9-dataset blind Antigravity 2.37.0 + `gemini-4-neon` Vanilla CSV run + 2-judge Eval summaries)
- `20261204_ext_agy_neon_agentkit` (9-dataset blind Antigravity 2.37.0 + `gemini-4-neon` + `papers-to-table-agent-kit` run + `pypdfium2` quote-validated 2-judge Eval summaries)
- `20261203_ext_codex_sol_vanilla` (9-dataset blind Codex Desktop 26.1123 + `gpt-6.2-sol` Vanilla CSV run + 2-judge Eval summaries)
- `20261203_ext_codex_sol_agentkit` (9-dataset blind Codex Desktop 26.1123 + `gpt-6.2-sol` + `papers-to-table-agent-kit` run + `pypdfium2` quote-validated 2-judge Eval summaries)
- `20261205_ext_hermes_qwen38_vanilla` (9-dataset blind Hermes Desktop 2026.7946 + local `qwen/qwen3.8-27b` `Q4_K_M` Vanilla CSV run + 2-judge Eval summaries)
- `20261203_ext_hermes_gemma26b_vanilla` (9-dataset blind Hermes Desktop 2026.7946 + local `google/gemma-4-26b-a4b` `Q4_K_M` Vanilla CSV run + 2-judge Eval summaries)
- `20260517_ext_codex`
- `20260517_ext_kitchin`
- `20260517_ext_agentkit`
- `20260517_gold`
- `20260710_gold_word_shuffle`
- `20260710_gold_cross_field`

`20260517_gold` is the positive control. `20260710_gold_word_shuffle` is a weak negative control that deterministically shuffles whitespace-delimited words within each non-empty target cell; single-token and otherwise unshufflable values remain unchanged and must be counted in its manifest. `20260710_gold_cross_field` is a strong negative control that deterministically deranges whole non-empty values across target rows and columns within each dataset; generation must fail if any non-empty target retains the same rendered value.

The negative-control generator infers target columns as columns that are entirely blank in `table_template.csv`, preserves headers, row order, stable identity, metadata, and the target blank/non-empty mask, and produces three independently seeded replicates. Its generation manifests record the algorithm version, source paths and hashes, target columns, seeds, output hashes, and changed/unchanged-cell counts. A check mode must detect missing, unexpected, or stale generated files.

Completed external tables and all controls use the same Eval path and remain visible in comparison artifacts. They are excluded from optimizer winner selection and recommendations. External workflow attempts that fail to produce a complete filled table may be documented as failures, but must not be assigned a correctness score or registered as an `external_result`. External blind agent benchmarks use `scripts/stage_blind_agent_benchmark.py` (whitelist-only air-gapped external staging of `table_template.csv`, `schema.csv`, `pdfs/*.pdf`, SHA-256 `staging_manifest.json`, and standardized root/per-dataset `PROMPT.md` with `--execution-profile {cloud,local_single_gpu}` subagent concurrency rules and mandatory explicit `NOT_FOUND` / `100%` `proposal_count` completion rules, refusing in-repo destinations by default) and `scripts/audit_blind_agent_run.py` (post-hoc SHA-256 input verification, table structural integrity + zero-blank / `validation_report.json` `ok: true` checks, Codex/Antigravity log leak & network scan, `L4b` verbatim string-identity canary, objective `runtimes.json`, and harvest into `benchmark_datasets/data/<run_id>/`). Offline retrieval screening on cached DEV parses uses `scripts/eval_stage0_hybrid_rag.py` (`recall@12` comparison of regex-free BM25+coverage, current typed-nudge BM25, and Hybrid BM25 + Local Embedding RRF plus `/api/v1/models` LLM residency verification).

Optimizer benchmark ids in `compare_*.json` map the 5 `DEV` datasets (`bench_covid19_ct_cohorts`, `bench_multi_experiment_claims`, `bench_materials_mechanical_alloys`, `bench_genome_editing`, `bench_massively_parallel_reporter_assays`) to `dev_suite` and the 4 `HOLDOUT` datasets (`bench_road_ecology_crossings`, `bench_electrochemical_energy_storage`, `bench_spatial_transcriptomics`, `bench_single_cell_transcriptomics`) to `holdout_suite`. `bench_smoke` is a fixture/contract-check manifest, not benchmark evidence.

## Optimizer Role

Optimizer is orchestration-only. It does not extract values and does not judge values itself. It launches main-app extraction, launches eval on completed outputs, validates contracts, aggregates results, and reports recommendations.

Optimizer must:

- load explicit JSON presets
- materialize candidate bundles and config overlays
- keep compare and optimize workflows distinct
- treat real benchmark presets differently from fixture and smoke presets
- preserve interrupted-study truth on disk
- distinguish raw winners from recommended defaults
- surface trust caveats rather than hiding them behind one scalar score

## Optimizer Workflows

Primary wrapper workflows:

- `python scripts/papers_to_table.py optimizer compare-models`
- `python scripts/papers_to_table.py optimizer dev-check`
- `python scripts/papers_to_table.py optimizer diff --baseline BASELINE_DIR --candidate CANDIDATE_DIR`
- `python scripts/papers_to_table.py optimizer full-benchmark`

`compare-models` ranks a fixed model list across the 5-dataset `DEV` suite (`393` cells: `345` det + `48` `L4b`) while keeping `holdout_suite` (`273` cells) strictly isolated, and includes external baselines and gold/negative calibration controls when configured.

`dev-check` is the fast development signal. It materializes a run-local config from `tools/optimizer/configs/benchmark_suites.json`, removes external-result scoring, runs one model in a deterministic single pass (`replicates.count = 1`, `temperature = 0.0`), defaults to `qwen/qwen3.8-27b` on `dev_fast_suite` (`115` deterministic high-headroom cells across `multi_experiment_claims` + `massively_parallel_reporter_assays_det`, `0` judge calls), accepts `--suite` (`smoke_suite`, `dev_fast_suite`, `dev_check_suite`, `dev_suite`) or single-dataset `--benchmark-id` overrides, and blocks holdout suites/benchmarks unless `--allow-holdout` is explicitly set.

`diff` (`paper-optimizer diff`, backed by `tools/optimizer/paper_optimizer/diff.py`) compares a baseline and candidate experiment (or eval output directory) cell-by-cell on the exact overlapping `(canonical_benchmark, row_id, column_name)` target cells—normalizing `_det` / `bench_` benchmark ID variants—computing `wins`, `losses`, `ties`, `net_wins`, exact two-sided binomial sign-test `p`-value, per-benchmark score deltas, runtime delta, and guardrail violations (`evidence_grounding_precision`, `not_found_f1`, `false_answer_rate_on_not_found`, `join_failure_count`, `missing_proposal_count`) to emit a machine-readable `keep` / `tie` / `reject` decision plus Markdown/JSON summaries.

`full-benchmark` runs phased model, prompt, retrieval-parameter, and extraction-feature studies. Runtime scales by candidate count x benchmark count x replicate count x model speed.

## Suite And Replicate Semantics

Optimizer execution is:

```text
candidate x suite x benchmark x replicate
```

A one-benchmark run is represented as a one-benchmark suite with `replicates.count = 1`.

`smoke`, `dev`, and `holdout` may remain convenience aliases in configs, but runtime execution resolves them into explicit suites such as `smoke_suite`, `dev_fast_suite`, `dev_check_suite`, `dev_suite`, and `holdout_suite`.

Local `temperature: 0.0` evaluations are empirically deterministic (`Δ = 0.0000` across repeated `DEV` checks on `qwen/qwen3.8-27b`), so iterative local development and ablations run a single pass across multi-domain suites (`replicates.count = 1`) rather than repeating identical deterministic runs; multi-replicate execution is reserved for stochastic external/commercial agents or explicit non-zero-temperature stability checks. Replicate rows must preserve candidate id, benchmark id, suite id, replicate index, score status, candidate status, metrics, runtime, trust diagnostics, and nested artifact references.

Failed, unscored, and degraded replicates remain visible and must not be averaged away silently. A single replicate is valid but reports `n=1` or equivalent low-replicate caveats.

## Optimizer Execution Phases

1. Resolve study preset, selected suite, benchmarks, replicates, candidates, and search space.
2. Materialize a candidate bundle and resolved app config overlay.
3. Launch the main app in headless/eval mode for one candidate x benchmark x replicate.
4. Wait for proposal generation, final summaries, and readable run-bundle contract artifacts.
5. Validate the main-app launch contract.
6. Launch eval against the completed run bundle.
7. Validate eval summary and comparison artifacts.
8. Write candidate result rows with nested main-app and eval references.
9. Aggregate replicate, benchmark, suite, and study summaries.
10. Rank raw winners, apply trust caveats, and write reports, plots, and recommended-default metadata.

Optimizer is sequential by default. Future parallel mode must be explicit and must preserve LM Studio locking and model-residency safety.

## Reports, Plots, And Trust Caveats

Optimizer reports must make these questions answerable:

- which candidate led at suite level
- which benchmark drove the suite result
- whether results were stable across replicates
- whether error bars or low replicate count weaken the ranking
- whether degraded mode, judge disagreement, missing evidence, failed replicates, or contract invalidity weaken the recommendation

Reports and plots must distinguish raw winner from recommended default when trust caveats differ. Candidate-level, benchmark-level, suite-level, replicate-level, and run-level artifacts are all relevant when present.

The suite replicate score-distribution boxplot shows individual replicate observations alongside a single crisp mean line per box (no duplicate median line). Each box has a direct numeric mean label above its highest plotted replicate; native optimizer plots use two decimal places, and the plot expands its upper limit when needed so the labels are not clipped. When the primary metric is bounded `content_correctness` or its `correctness` alias, the y-axis lower bound is zero and the upper bound remains automatic. Other primary metrics retain normal autoscaling. Published percentage-scale derivatives may use one decimal percentage-point precision while preserving the same persisted replicate values. Both report charts (`plotting.py`) and the dedicated documentation plot pack (`paper-optimizer docs-plots`, backed by `publication_plots.py`) align with the repository's `docs/diagrams/refined_svg/` semantic visual language: signature teal (`#0d8a82` / `#64b5ae`, circle `●`) for `local` (`papers-to-table` models), cobalt blue (`#2563eb`, diamond `◆`) for `agent_kit` (cloud agents + portable Agent Kit), cool periwinkle-slate (`#94a3b8` / `#dce4ee` with `#475569` rim `◉`) for `commercial` (vanilla cloud agents), desaturated ash-pewter (`#9e968f`, triangle `▲`) for `local_agent` (general local coding agents), and pale neutral grey (`#e5e7eb`) for `control`; `docs-plots` exports dual raster (`PNG`/`JPG`) and editable vector (`SVG`) assets including mean-only grouped score boxplots (with top-right compact legends, optional solid hero bar underlay, and failed-agent slots), collision-avoiding direct-labeled score-vs-runtime/cost scatters (with centered top paradigm legends, stepped Pareto frontiers, Y-axis break marks, and paired variant arrows), and multi-domain benchmark breakdowns (automatically widening the canvas, raising y-axis headroom, placing legends cleanly above the axes, and rotating bar-top value labels to `90°` when `n_series >= 5` so adjacent values never collide), accepts an optional JSON `--spec` for combining local experiments with external commercial/local-agent baselines (including optional `include_quantization_in_labels`), and persists `candidate_provenance` (`text_model_id`, `quantization`, `model_file`, `model_params`) in `docs_plots_manifest.json` alongside `results.csv` quantization columns. For multi-run 9-dataset release packs, `scripts/render_9dataset_release_plots.py` reproducibly combines on-disk optimizer runs, evaluated external cloud/local agent runs (`benchmark_datasets/data/2026120*_ext_*`), and calibration `Controls` (`Gold control`, `Within-paper distractor`, and `Claim perturb. (L4b)`), rendering grouped score boxplots (`9dataset_main_plot_readme`, `9dataset_scores_all_candidates`, `9dataset_agent_kit_comparison`), score-vs-runtime scatters (`9dataset_score_vs_runtime`), log-scale USD marginal cost-per-paper scatters (`9dataset_score_vs_cost` via `render_score_vs_cost_scatter`, combining logged session uncached/cached/output token API-equivalent cost for cloud agents with `0.38 kW @ $0.25/kWh` workstation electricity for zero-API-fee local runs), dual-panel and paired comparison bars (`9dataset_agent_kit_payoff` across both Antigravity and Codex via `render_dual_panel_metric_bars`, and `9dataset_local_harness_gap` via `render_paired_metric_bars`), per-dataset local breakdowns (`9dataset_per_dataset_breakdown`), 9-domain × system heatmaps (`9dataset_domain_heatmap` via `render_domain_heatmap`), and `L1`–`L4b` difficulty-tier charts (`9dataset_complexity_tiers` via `render_complexity_tier_plot`), and writing portable POSIX relative paths plus `cost_estimate` provenance in `docs_plots_manifest.json`.

Capability-use reporting should include text and vision calls, canonical typed retrieval scoring metadata, evidence-aware rerank profile/time/changed-top-k counts, prepared retrieval index source counts, figure planner attempts/success/skips/fallbacks, planner skip reasons/confidence, figure-review attempts/success/failure/suppression, successful vision calls without usable hits, dropped/no-hit reasons, accepted figure hits, figure-derived evidence count, candidate-selection attempts/value changes, recall-rescue eligibility/use/skips, and whole-document eligibility/use/skips when run stats expose them.

## Canonical Presets

Current canonical optimizer presets (all using `app/config.example.json` as `base_config_path`, `qwen/qwen3.8-27b` baseline, and `replicates.count = 1` deterministic single-pass execution):

- `tools/optimizer/configs/benchmark_suites.json` (canonical 9-dataset, 6-suite partition: `smoke_suite` [`50` det cells], `dev_fast_suite` [`115` high-headroom det cells, `0` judge calls], `dev_check_suite` [`345` det cells, `0` judge calls], `dev_suite` [`393` cells: `345` det + `48` `L4b`], `holdout_suite` [`273` cells: `234` det + `39` `L4b`], and `full_suite` [`666` cells]; `acceptance.min_improvement = 0.01`)
- `tools/optimizer/configs/compare_models.json` (3 active Pareto-frontier local models: `qwen/qwen3.8-27b`, `google/gemma-4-26b-a4b`, `google/gemma-4-e4b`, plus positive/negative calibration controls)
- `tools/optimizer/configs/compare_prompts.json`
- `tools/optimizer/configs/compare_retrieval_parameters.json`
- `tools/optimizer/configs/compare_extraction_features.json`

No `optimize_parameter_sweeps.json` preset is currently checked in. If a sweep preset is restored or renamed, update this spec and the docs in the same pass.

Smoke and fixture-manual configs are explicitly non-canonical benchmark evidence.
