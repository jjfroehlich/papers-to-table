# Eval

**Eval** scores completed extraction runs or external CSV tables against human-verified gold tables (`benchmark_datasets/`). It reads saved files from disk and never runs extraction itself.

## Quick start

Score a main-app run bundle:

```bash
python scripts/papers_to_table.py eval \
  --run /absolute/path/to/run_bundle \
  --gold /absolute/path/to/table_gold.csv \
  --schema /absolute/path/to/eval_schema.json \
  --out /absolute/path/to/eval_out
```

Score a filled CSV from an external tool or agent:

```bash
python scripts/papers_to_table.py eval \
  --external-result /absolute/path/to/filled_table.csv \
  --gold /absolute/path/to/table_gold.csv \
  --schema /absolute/path/to/eval_schema.json \
  --out /absolute/path/to/eval_out
```

When scoring an exported spreadsheet, keep its paired `.raw.json` file alongside it so unescaped values are evaluated (see [Spreadsheet files](../main-app/outputs-and-artifacts.md#spreadsheet-files)).

## Scoring modes

Each column in `eval_schema.json` uses one of three grading modes (always compare runs under identical scoring settings):

| Mode | How it grades |
| --- | --- |
| `deterministic` | Grades numbers (with unit and tolerance rules), booleans, categories, sets, figure labels, and `NOT_FOUND` without any LLM judge |
| `atomic_checklist` | Grades 1–3 sentence summaries (`e`) using short checklists and a hallucination check, averaged across 2 LLM judges |
| `judge` | Asks 2 judge models (`google/gemma-4-26b-a4b` and `openai/gpt-oss-20b` by default) to score open text fields; disagreements stay `unresolved` |

## CLI options

Eval validates four canonical column types (`boolean`, `categorical`, `numeric`, and `text`).

| Argument | Required | Purpose |
| --- | --- | --- |
| `--run`, `--runs-root`, or `--external-result` | Yes (one) | Run bundle, folder of runs, or external CSV/XLSX (with `row_id`) |
| `--gold` | Yes | Gold reference table (CSV or XLSX) |
| `--out` | Yes | Output folder for summaries and cell scores |
| `--schema` | No | `eval_schema.json` with types, aliases, tolerances, and checklists |
| `--judge-model` / `--judge-model-b` | No | Primary and secondary judge model IDs |
| `--judge-api-base` / `--judge-api-base-b` | No | OpenAI-compatible API base URLs for the two judges |
| `--exclude-column` | No | Repeatable flag to skip specific columns |
| `--text-scoring-policy` | No | `{judge, deterministic}` override for text fields |

## Outputs and headline metrics

```text
eval_out/
├── per-run/{run_id}/
│   ├── scored_cells.{jsonl,csv}    # Per-cell scores, verdicts, and diagnostics
│   ├── run_summary.{json,csv}      # Aggregate metrics and warning flags
│   └── judge_records.jsonl         # Raw per-judge prompts and verdicts
└── compare/                        # Multi-run comparison tables
    └── runs_comparison.{csv,xlsx,parquet}
```

| Metric | Meaning |
| --- | --- |
| `content_correctness` | Overall accuracy across all target cells |
| `selective_precision` | Accuracy on cells where the model gave an answer |
| `not_found_f1` | How well the model catches missing values without over-abstaining |
| `evidence_grounding_precision` | Share of answers backed by a verified PDF quote or figure |
