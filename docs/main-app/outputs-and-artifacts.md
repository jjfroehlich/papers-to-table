# Outputs And Artifacts

By default, every main-app run writes a self-contained bundle under `app/runs/{run_id}/` (or wherever `output_dir` points).

## Folder Layout

- `run.json`: live run status and high-level metadata.
- `config.snapshot.json`: exact config used for the run.
- `inputs/`: copied input table, schema, and PDFs.
- `parsed/` & `matching/`: parsed PDF documents, page images, figures, and PDF-to-row match records.
- `style_profiles/` & `retrieval/`: per-column style examples and prepared retrieval indexes (`retrieval/_indexes/`).
- `proposals/proposals.jsonl` & `evidence/`: generated cell proposals and linked source evidence.
- `review/decisions.jsonl`: append-only log of all review decisions and undo actions.
- `summaries/`: `run_summary.json` (status and warnings) and `reviewer_summary.json` (review counts and whether auto-accept was used).
- `diagnostics/`: detailed runtime stats, provider diagnostics, and traces.
- `exports/`: reviewed workbooks (`workbook_*.xlsx`), `audit_log_*.json`, and `diagnostics_*.json`.

## What's Inside Proposals & Run Stats

Each proposal in `proposals/proposals.jsonl` records `proposal_status`, `evidence_status`, `review_bucket`, `reason_codes`, and linked evidence IDs. When relevant, it also attaches optional diagnostics for `candidate_answers` (text, rescue, recovery, or figure candidates), `selection_diagnostics`, `figure_planner_diagnostics`, and `figure_review_diagnostics`.

Run stats roll up text/vision model calls, retrieval index reuse (`built` / `disk` / `memory`), figure planner and vision counts (including `figure_review_succeeded_without_hit_count`), candidate selection changes, and recall-rescue / whole-document usage.

## Review History & Reruns

- `review/decisions.jsonl` keeps the full append-only history: every action has an `action_id`, and undo appends a compensating record (`undo_of`, or `reopened` when returning a cell to pending).
- Decision sources are always labeled (`human_individual`, `human_bulk_accept`, or `automation_accept_all`).
- Only explicitly accepted proposals are exported; earlier exports are never modified by later review edits.
- Linked selective reruns record their parent digest, selected cells, frozen PDF mappings, and inherited accepted values in `lineage.json`.

## Spreadsheet files

Always keep an exported spreadsheet together with its `.raw.json` companion file. The spreadsheet is escaped for safe opening in Excel/LibreOffice, while the companion preserves the exact original typed values for lossless evaluation and downstream scripts.

- Formula-like CSV text is prefixed with an apostrophe, and XLSX strings are stored as plain text rather than executable formulas.
- Exports create numbered files (`name.csv`, `name_2.csv`, ...) instead of silently overwriting older exports.
- If a spreadsheet or its `.raw.json` companion is missing or modified, re-export from the run data (see [Troubleshooting](../getting-started/troubleshooting.md#incomplete-or-changed-spreadsheet-export)).

## Agent Kit exports and offline review

Agent Kit writes exports to `RUN/exports/` by default (or `--output-dir`), keeping unreviewed filled CSVs separate from reviewed CSVs. Replacing an existing reviewed CSV requires explicit confirmation in the browser or `--replace SHA256` on the CLI.

To build a standalone offline review HTML file (with PDFs embedded):

```bash
python skills/papers-to-table-agent-kit/scripts/build_review_package.py --run RUN --with-review
```

Review in your browser, click **Finish review** to download `decisions.json`, and apply it back to the run:

```bash
python skills/papers-to-table-agent-kit/scripts/apply_review_decisions.py --run RUN --decisions downloaded_decisions.json
```

Decisions are cryptographically bound to the run content they were reviewed against. Always generate review HTML with the installed kit rather than opening untrusted HTML files from unknown sources.
