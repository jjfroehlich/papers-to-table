# Extraction Workflow

Read [SKILL.md](../SKILL.md) first: it owns preflight authority, paper matching, schema/evidence authoring, minimal-output exceptions, and completion/review states. This reference covers scaffold commands, the authoring JSON format, and validation/build mechanics for ordinary evidence-backed extraction. Apply the skill's preflight and paper-mapping rules before running them.

## Scaffold Commands And Outputs

```bash
python skills/papers-to-table-agent-kit/scripts/prepare_output_workspace.py --output-dir OUTPUT_DIR --run-id RUN_ID --json
python skills/papers-to-table-agent-kit/scripts/scaffold_benchmark_run.py --dataset-dir DATASET_DIR --run OUTPUT_DIR/runs/RUN_ID --output-root OUTPUT_DIR --output-table-name <requested_or_dataset>_filled.csv --pdf-map OUTPUT_DIR/scratch_delete_after_success/RUN_ID/pdf_map.json --extraction-mode fill_blanks --json
```

If a companion table contains values missing from the template, the scaffold fails before creating the run. Select the approved source explicitly:

```bash
python skills/papers-to-table-agent-kit/scripts/scaffold_benchmark_run.py --dataset-dir DATASET_DIR --output-root OUTPUT_DIR --authoritative-table PATH_TO_APPROVED.csv --json
```

For XLSX, add `--authoritative-sheet SHEET_NAME` when needed. `--allow-template-only` is a deliberate override for cases where the user has confirmed that companion values must be disregarded. The scaffold writes `extraction/baseline_manifest.json`; retain it with the run and verify its hashes during validation.

If—and only if—the one-to-one positional conditions above are satisfied, add `--allow-positional-pdf-fallback`. The default scaffold fails closed if any supplied PDF lacks an explicit row mapping or if a row references an unknown PDF before creating run artifacts. Explicit many-to-one mappings (multiple rows sharing the same `pdf_id` for distinct experiments, conditions, or entities in one paper) are supported; `--allow-positional-pdf-fallback` remains strictly one-to-one. Protected benchmark gold tables (`table_gold.csv`, `controls/table_gold_*.csv`) and benchmark metadata (`eval_schema.json`, `audit_report.json`, `SOURCES.md`) are automatically ignored during companion-table discovery.

The scaffold writes `extraction/review_input.json` with:

- `output_table_name`, usually `<dataset>_filled.csv`
- contained relative PDF paths in `pdfs` and a hashed `resources` manifest
- `source_table_path` when a table template exists
- `schema_path` when a schema exists
- rows and columns inferred from the template/schema
- empty `proposals`

Its command result also reports the mapping mode, `mapped_rows`, `unique_mapped_pdfs`, `unmapped_rows` (table-only rows), and total, blank, populated, and eligible target-cell counts for PDF-mapped rows. Separate source-table and table-only target-cell totals make a larger preserved table explicit without treating its unmatched rows as extraction work. CSV schemas accept `allowed_values` as either JSON arrays (for example `["yes", "no"]`) or pipe-delimited text (`yes|no`); both become arrays in `review_input.json`.

After scaffold, append evidence-backed proposals. Keep every non-empty effective-baseline target value in `rows[].values` so the review table shows it. The scaffold copies approved input PDFs, tables and schemas into `inputs/`; an explicit authoritative source is merged into the run-local `extraction/authoritative_baseline.csv` with its original path and hash recorded in the manifest.

The optional top-level `extraction_mode` defaults to `fill_blanks`. In this mode, populated cells are preserved exactly and are ineligible for proposals. Existing table values are neither source evidence nor semantic examples to copy into blank cells. Set the mode to `fill_and_verify` only after an explicit request to audit already-populated cells, and verify each existing value independently from the matched paper and schema. Verify-mode proposals are review candidates, not edits to the unreviewed filled CSV; an accepted review decision is required before the reviewed CSV changes. Metadata and manually curated columns remain context unless the schema explicitly includes them as extraction targets.

## Authoring JSON

`extraction/review_input.json` must use:

```json
{
  "schema_version": "papers_to_table.review_input.v1",
  "extraction_mode": "fill_blanks",
  "run_id": "agent_review_001",
  "output_table_name": "agent_review_001_filled.csv",
  "source_table_path": "inputs/source_table.csv",
  "baseline_manifest_path": "inputs/baseline_manifest.json",
  "schema_path": "inputs/schema.csv",
  "pdfs": [
    {"pdf_id": "paper_a", "path": "inputs/paper_a.pdf", "label": "Paper A"}
  ],
  "columns": [
    {"column_name": "Finding", "description": "Main reported finding", "field_type": "text"}
  ],
  "rows": [
    {"row_id": "row_1", "pdf_id": "paper_a", "values": {"Title": "Paper A"}}
  ],
  "proposals": [
    {
      "row_id": "row_1",
      "column_name": "Finding",
      "proposed_value": "Example value",
      "rationale": "The Results sentence names Example value as the finding for this row, so it directly supports the Finding cell.",
      "evidence": [
        {
          "pdf_id": "paper_a",
          "source_type": "direct_quote",
          "page_number": 3,
          "quote_text": "The main finding was Example value."
        }
      ]
    }
  ]
}
```

Optional identity fields:

- `proposal_id`
- `evidence_id`
- `cell_id`
- `calculation`
- `created_at`

If IDs are absent, `build_review_package.py` generates stable deterministic IDs.

## After Scaffolding

Author proposals using the cell-by-cell loop and auditable shared-evidence contract in [SKILL.md](../SKILL.md#evidence-and-rationale-authoring-loop):

- **Multi-row PDF scoping:** When multiple rows share a `pdf_id`, scope every cell extraction to the row's distinguishing experiment, condition, material, or entity columns so evidence from one sub-study does not leak into sibling rows.
- **Schema-driven granularity:** Produce concise values by default; when a column asks for claims, mechanisms, protocols, findings, or limitations, write 1–3 clear attributed sentences that separate present-study results from cited prior work and attach 2–3 targeted verbatim quotes.
- **Closed-world `no` vs. open-world `no_data`:** On closed-world categorical columns (such as `yes|no`), emit the exact allowed value (`no`, never `"no (inferred)"`) with `reason_codes: ["absence_inference"]` after a documented audit; reserve blank/`proposal_status: "no_data"` for open-world or genuinely unstated/not-applicable fields.

### Batching Proposal Slices Across Subagents

When subagent delegation is authorized under [SKILL.md](../SKILL.md#context-window-hygiene-and-subagent-batching) for larger paper sets or multi-dataset runs:

1. Run preflight, `pdf_id` row matching, and `scaffold_benchmark_run.py` once per dataset in the lightweight coordinator before launching extraction workers.
2. Assign each worker subagent a disjoint subset of `row_id`s / `pdf_id`s (`3–6` PDFs on cloud models, or `2–4` PDFs sequentially `1` subagent at a time on `32k` single-GPU local models) and have it write its validated proposal list to `OUTPUT_DIR/scratch_delete_after_success/RUN_ID/proposals_batch_<k>.json` (or complete one self-contained dataset folder in multi-dataset jobs).
3. Merge all batch proposal arrays in template row/column order into `RUN_DIR/extraction/review_input.json`, confirm every eligible target cell has an explicit proposal (`proposed_value` or `proposal_status: "no_data"`), and then run validation, package build, and scratch cleanup below.

For flagged or deliberate reuse, read [Shared evidence](shared_evidence.md). Use the commands below for validation/build and the root Completion Gate for handoff. Do not treat this reference as a separate completion contract.

For generated artifact fields, review interaction, and decision exports, see [Review/Export Normalization](review_export_normalization.md).

## Validation And Build

Before building, validate authored proposals:

```bash
python skills/papers-to-table-agent-kit/scripts/validate_review_package.py --run RUN_DIR --mode authoring --json
```

Build the lean extraction outputs:

```bash
python skills/papers-to-table-agent-kit/scripts/build_review_package.py --run OUTPUT_DIR/runs/RUN_ID --output-dir OUTPUT_DIR --json
python skills/papers-to-table-agent-kit/scripts/cleanup_scratch.py --output-dir OUTPUT_DIR --json
python skills/papers-to-table-agent-kit/scripts/finalize_extraction_handoff.py --output-dir OUTPUT_DIR --run OUTPUT_DIR/runs/RUN_ID --review-state undecided --json
```

After build, inspect `RUN_DIR/extraction/validation_report.json`. If it still reports generic-rationale or reused-evidence warnings, fix the authored proposals and rebuild before handing results to the user. Run scratch cleanup only after successful build/validation and only for `OUTPUT_DIR/scratch_delete_after_success`.

Set `--review-state` to the existing decision as described by the [Completion Gate](../SKILL.md#completion-gate); pass one `--run` per dataset. Only the designated scratch folder is eligible for cleanup after successful build/validation.
