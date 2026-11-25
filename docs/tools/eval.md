# Eval

Eval can score main-app output (that was run without human review) against human-verified benchmarking data to create an evaluation score. 

## What It Is For

Use this if you want to:

- score extracted values against benchmark data (table with "gold" values)
- compare several runs side by side, for instance to compare different LLM models, prompts, or parameters.
- score a filled table from external software with `--external-result` and compare it to regular main-app runs.

Eval tool will:

- compare proposed values against human-verified gold tables using deterministic normalizers across `L1`–`L4a` (`86.9%` of canonical benchmark cells) and 2-part recall + faithfulness `atomic_checklist_v2` / LLM-judge scoring on `L4b` synthesis & author-claim cells (`13.1%`)
- score explicit `NOT_FOUND` abstentions deterministically (`0` judge calls) separately from `L4a` `"not_addressed"` claim verdicts
- evaluate per-cell correctness and modality-aware, PDF-scoped evidence grounding (`quote_located` / `figure_provenance_located`)
- quantify judge disagreement, abstention calibration, throughput (`correct_grounded_cells_per_minute`), and degraded behavior
- inspect deterministic structured false-negative risk through normal eval diagnostics
- generate harder deterministic negative-control tables (`paper-eval generate-controls`)

## Interpreting scores

Canonical benchmark schemas declare a `complexity_tier` (`L1`–`L4b`) and `grading_mode` (`deterministic`, `atomic_checklist`, or `judge`) per column:

- **`deterministic` (`L1`–`L4a`, `0` judge calls):** covers numeric values (with unit/percent/scale-word/dispersion stripping, optional per-column `unit` stripping, and `{abs_tol, rel_tol}` windows), booleans, categoricals + aliases, deterministic text + `Figure X` ↔ `Fig. X` normalization, order-insensitive `multi_value` sets (with contiguous numeric interval coalescing), and explicit `NOT_FOUND` abstentions.
- **`atomic_checklist` (`L4b` synthesis & author-claim cells, `atomic_checklist_v2`):** decomposes free-text claim fields into 2–4 paper-specific binary `YES`/`NO` `cell_checklists` items (evaluating recall of required gold facets) paired with an explicit faithfulness/attribution check (`CLEAN`, `SCOPE_INFLATION_OR_PRIOR_WORK` [`0.5×` cap and `is_correct=False`], or `CONTRADICTION_OR_FABRICATION` [`0.0`]). Multi-judge panels average per-item credit (`1.0` / `0.5` / `0.0`) rather than silently zeroing split items and persist per-judge verdicts plus `checklist_judge_disagreement_rate` and `checklist_faithfulness_penalty_count`. Exact gold matches and abstentions resolve deterministically without judge calls.
- **`judge` (free-text LLM judge):** for fields scored by LLM judges, configure both `--judge-model` and `--judge-model-b` with distinct model families (current defaults: `google/gemma-4-26b-a4b` and `openai/gpt-oss-20b`). A judged cell resolves as correct or incorrect only when both judges unanimously agree without errors or truncation; otherwise it remains `unresolved` and stays in the denominator.

Judge agreement does not prove correctness. Compare runs using compatible scoring policies. Keep exported spreadsheets with their [`.raw.json` companions](../main-app/outputs-and-artifacts.md#spreadsheet-files), which retain the original values used for scoring.

## Quick Start
Eval a run bundle:

```bash
python scripts/papers_to_table.py eval --run /abs/run --gold /abs/gold.csv --schema /abs/schema.json --out /abs/eval_out
```

## Configuration

Eval is CLI-first. 

Required arguments:

- one `--run`, `--runs-root`, or `--external-result`
- `--gold`
- `--out`

Common optional arguments:

- `--schema`
- `--judge-model`
- `--judge-model-b`
- `--judge-api-base`
- `--judge-api-base-b`

Real benchmark studies should use two judges. Current defaults are:

- `judge_a=google/gemma-4-26b-a4b`
- `judge_b=openai/gpt-oss-20b`

## Install
The main installation command will have this installed already. 
From the repository root:

```bash
python scripts/papers_to_table.py install
```

After initial setup, low-level reinstall from the repository root:

```bash
python scripts/papers_to_table.py exec python -m pip install -e ./tools/eval[dev]
```

## Recommended Command

```bash
python scripts/papers_to_table.py eval \
  --run /absolute/path/to/run_bundle \
  --gold /absolute/path/to/gold.csv \
  --schema /absolute/path/to/schema.json \
  --out /absolute/path/to/eval_out
```

Low-level command:

```bash
cd tools/eval
python -m paper_eval evaluate --run /abs/run --gold /abs/gold.csv --schema /abs/schema.json --out /abs/eval_out
```

External filled table:

```bash
cd tools/eval
python -m paper_eval evaluate \
  --external-result /abs/external_filled_table.csv \
  --gold /abs/table_gold.csv \
  --schema /abs/eval_schema.json \
  --out /abs/eval_out
```

Generate deterministic negative controls (`within_paper_distractor` and `numeric_perturbation`):

```bash
python scripts/papers_to_table.py exec python -m paper_eval generate-controls \
  --gold /abs/table_gold.csv \
  --schema /abs/eval_schema.json \
  --out-dir /abs/controls
```

Repeatable `--exclude-column <col>` and `--text-scoring-policy {judge,deterministic}` allow scoring deterministic slices (such as `dev_check_suite`) without duplicating schema files.

## Test command
```bash
bash scripts/test-eval-tool.sh
```

## Inputs

You need:

- run bundle directory (`run.json`, `proposals/proposals.jsonl` minimum)
- or an external filled result table with stable `row_id` values
- gold table (csv/xlsx)
- optional eval schema JSON for field typing, aliases, tolerances, and text-scoring overrides

## Field Type
Non-text fields use deterministic scoring by default; text fields use LLM judges by default.

Eval accepts canonical field types `boolean`, `categorical`, `numeric`, and `text`.

It also accepts aliases: `bool` for `boolean`; `category` and `enum` for `categorical`; `number`, `int`, `integer`, and `float` for `numeric`; and `string`, `free_text`, and `free-text` for `text`. Unknown field types in schema or proposal metadata fail early with an explicit contract error.

When no eval schema JSON declares a column `field_type`, eval resolves the scoring type per cell from proposal metadata first, then schema metadata, then inference from the values.

Columns with allowed values infer `categorical`; pairs where both values parse as numbers infer `numeric`, so bare `0`/`1` count-like fields do not become boolean; clear boolean vocabulary such as `yes/no`, `present/absent`, and `true/false` infers `boolean`; everything else becomes `text`.


## Outputs
- summary metrics
- per-cell outputs
- compare artifacts when batch mode is used

`evaluate` writes:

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

## Execution Phases

Eval separates deterministic scoring from LLM judging.

1. Load and validate the run bundle or external table, gold table, optional schema, and metadata.
2. Join proposals to gold cells by stable row and column identity. Record missing, duplicate, or mismatched cells.
3. Resolve each field as `boolean`, `categorical`, `numeric`, or `text`.
4. Score structured fields and fields with an explicit deterministic policy.
5. Queue judge-backed text cells, including normalized exact matches by default. Use `--enable-text-exact-match-fast-path` to bypass judging for those matches.
6. Run all work for one judge before the next, grouping requests by provider, model, and settings.
7. Merge judge verdicts, disagreements, evidence checks, and deterministic results into the per-cell records.
8. Write run summaries, followed by comparison files when applicable.


## How To Read The Metrics

Start with `content_correctness`. It is the main score for target content cells and counts missing or unscored gold-present cells as incorrect. Use `content_correctness_scored_only` to inspect only cells that received a score.

| Metric | Meaning |
| --- | --- |
| `content_correctness` | Primary correctness across target content cells (binary `0`/`1` on deterministic `L1`–`L4a` cells; continuous `[0.0, 1.0]` fractional credit on `L4b` `atomic_checklist` cells). |
| `selective_precision` | Accuracy over non-abstained proposals (how trustworthy filled values are when the app chooses to answer). |
| `not_found_f1` & `false_answer_rate_on_not_found` | Precision/recall balance on gold `NOT_FOUND` cells and hallucination rate when the paper omits a value. |
| `abstention_rate` | Share of target cells where the model abstained (`unclear` / `unresolved`). |
| `evidence_grounding_precision` & `anchor_valid_rate` | Share of answered/evidenced cells whose quotes locate verbatim in `(pdf_id, page)` parsed text or pass figure-provenance validation. |
| `correct_grounded_cells_per_minute` | Reviewer-oriented throughput combining accuracy, evidence grounding, and wall-clock run duration. |
| `checklist_score_mean` | Mean fractional score across `L4b` `atomic_checklist_v2` synthesis/author-claim cells (combining facet recall and faithfulness penalties). |
| `checklist_judge_disagreement_rate` & `checklist_faithfulness_penalty_count` | Rate of item/cell disagreement across dual-judge `atomic_checklist_v2` panels and count of cells penalized for contradiction, fabrication, prior-work misattribution, or scope inflation. |
| `overall_correctness` | Broader correctness that may include metadata fields. |
| `judge_disagreement_rate` | Share of dual-judged cells where the judges disagree. High values weaken confidence. |
| `missing_proposal_count` | Gold target cells without a proposal. |
| `join_failure_count` | Missing, duplicate, mismatched, or unmatched target-cell records. Excluded columns are counted separately in `excluded_proposal_count`. |
| `structured_deterministic_failure_count` | Incorrect structured cells scored without an LLM. |
| `structured_adjudication_eligible_count` and `structured_adjudication_eligible_failure_rate` | Structured failures that look like soft mismatches worth inspecting. They do not change the score. |

Per-cell records explain the aggregates. Check `proposal_status`, `evidence_status`, `review_bucket`, `reason_codes`, `deterministic_failure_kind`, and `adjudication_eligible` when a summary looks surprising. Structured fields remain deterministic; Eval does not currently use LLM adjudication to override their scores.

Eval writes the underlying records before aggregating them into `run_summary.json`, `run_summary.csv`, and cross-run comparison files.

## Warnings

- `"high disagreement"`: judges disagree often, so ranking confidence is weaker
- `"judge request failures"`: one judge could not complete some text-cell requests
- `"missing evidence or invalid anchors"`: the run produced values but evidence grounding is weak or missing
- `"unscored text cells"`: the evaluator could not get a deterministic or judged answer for every text cell
