# Outputs and artifacts

Every main-app run writes a self-contained **run bundle** under `app/runs/{run_id}/` (or your configured `output_dir`), leaving source PDFs and spreadsheets untouched.

## Key files at a glance

| File or folder | Purpose |
| --- | --- |
| `exports/workbook_*.xlsx` | Reviewed workbook (keep paired with `.raw.json`) |
| `summaries/run_summary.json` | Run status, counts, and warnings |
| `exports/audit_log_*.json` | Cell-by-cell export audit log |
| `proposals/proposals.jsonl` | Extracted proposals (`evidence/` holds linked quotes) |
| `diagnostics/run_stats.json` | Model call counts, timings, and parse stats |

## Run bundle layout

```text
{output_dir}/{run_id}/
├── run.json                  # Status, models, and metadata
├── config.snapshot.json      # Resolved run config
├── inputs/                   # Copied table, schema, and PDFs
├── parsed/                   # PDF blocks, figures, and parse diagnostics
├── matching/                 # PDF-to-row matches and staged rows
├── style_profiles/           # Per-column format hints
├── retrieval/                # Retrieved chunks and _indexes/
├── proposals/
│   └── proposals.jsonl       # Canonical proposal per eligible cell
├── evidence/                 # Quote, calculation, and figure records
├── review/
│   └── decisions.jsonl       # Append-only review and undo log
├── summaries/                # run_summary.json & reviewer_summary.json
├── diagnostics/              # Runtime stats and provider traces
└── exports/                  # Numbered workbooks, .raw.json, and audit logs
```

## Review history and selective reruns

`review/decisions.jsonl` keeps a complete history of review actions: each decision records a unique `action_id` and its source, and undoing adds a new entry instead of deleting past decisions. Selective child reruns record the parent run, selected cells, frozen PDF matches, and inherited accepted values in `lineage.json`.

| Decision source | Meaning |
| --- | --- |
| `human_individual` | Reviewed one cell at a time in the browser UI |
| `human_bulk_accept` | Accepted via the browser bulk-accept action |
| `human_bulk_selection` | Applied to a multi-cell selection in the browser UI |
| `automation_accept_all` | Auto-accepted via headless or agent `--accept-all` |

## Spreadsheet files

Keep every exported CSV or XLSX file together with its paired `.raw.json` companion file. Spreadsheet exports escape formula-like strings for safe opening in Excel and LibreOffice, while `.raw.json` stores exact unescaped values for lossless evaluation and scripts. Each export writes a new numbered file (`name.xlsx`, `name_2.xlsx`) instead of overwriting prior exports. If either file is missing or edited externally, re-export from the run bundle (see [Troubleshooting](../getting-started/troubleshooting.md#incomplete-or-changed-spreadsheet-export)).

Standalone [Agent Kit](../tools/papers-to-table-agent-kit.md#offline-html-review-and-exports) runs write their filled CSVs, accepted-only reviewed CSVs, and offline HTML review packages under `RUN/exports/`.
