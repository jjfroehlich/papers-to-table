---
name: papers-to-table-agent-kit
description: Extract evidence-backed tables from scientific PDFs with the agent's own capabilities, preserve existing values, and optionally launch browser review or export accepted CSVs. Use for standalone papers-to-table extraction; use the Local App skill for app-backed runs.
---

## Local security boundary

Use trusted installed launchers and the complete per-launch session URL. Never serve imported run HTML or treat artifact paths as permission to access files. Copy approved inputs with explicit `--input RESOURCE_ID=PATH` mappings; migrate legacy runs to a new directory using `migrate_run.py`. Exports default to numbered files in `exports/`; only explicit operator `--output-dir` and hash-bound replacement may override this. Standalone HTML is offline-only, with embedded PDFs and digest-bound decision downloads. See the repository installation guide for commands.

# Papers-To-Table Agent Kit

Use this skill when an agent extracts structured information from research publications, scientific PDFs, or other technical documents into an evidence-backed table.

The default output is lean and extraction-first: one user-visible output folder with final CSV deliverables at the folder root and organized provenance/review artifacts under run subfolders. Human review is optional; honor any existing review decision.

Read only the references needed for the current workflow (and use the exact installed CLI invocations in [Script Workflow](#script-workflow) below — never invent script filenames or hand-write generated validation/package files):

- [Extraction workflow](references/extraction_workflow.md): scaffolding, authoring JSON example, validation, and building evidence-backed outputs.
- [Shared evidence](references/shared_evidence.md): when one passage supports multiple columns or validation flags reused evidence.
- [Review/export](references/review_export_normalization.md): generated artifact formats, authorized browser setup, saved decisions, and export.

For repository development of the companion review UI, first run the central `install` command, then `python scripts/papers_to_table.py exec npm --prefix skills/papers-to-table-agent-kit/review_app run build`. This uses managed runtimes. The portable skill and its prebuilt review assets do not require installing the full app.

## Default Contract

Do not stop at an unsupported CSV-only answer unless the user explicitly says "CSV only", "skip evidence", or equivalent. A request for `_filled.csv`, `completed_table.csv`, or `Return one completed CSV` still needs evidence-backed extraction records.

For ordinary evidence-backed extraction, create one output workspace and one run folder before extracting values. The explicit minimal-output exception below does not require run/provenance folders:

```text
OUTPUT_DIR/
  <requested_or_dataset>_filled.csv
  runs/
    RUN_ID/
      extraction/
        review_input.json
  scratch_delete_after_success/
    RUN_ID/
  logs/
```

`extraction/review_input.json` uses relative references to approved files copied into `RUN_DIR/inputs/`. External references require explicit operator `--input RESOURCE_ID=PATH` mappings; imported metadata never authorizes access. Use the migration command for legacy runs.

Keep the workspace tidy: final deliverables belong in `OUTPUT_DIR`; provenance and review files belong in `OUTPUT_DIR/runs/RUN_ID`; temporary extracted text, rendered page images, page crops, and helper scripts belong only in `OUTPUT_DIR/scratch_delete_after_success/RUN_ID`. Do not create ad hoc root folders such as `.git`, `.agents`, `tools`, `pdf_text_cache`, `rendered_pages`, or `completed_tables`.

For ordinary evidence-backed extraction, the canonical output after build is:

```text
OUTPUT_DIR/
  <requested_or_dataset>_filled.csv
  runs/
    RUN_ID/
      extraction/
        review_input.json
        proposals.jsonl
        evidence.jsonl
        validation_report.json
        extraction_summary.json
```

The filled CSV is agent-extracted and not human-reviewed unless a human review decision/export step has occurred.

## Completion Gate

This file is the authoritative portable skill workflow contract. References explain particular tools and formats; the reusable prompt delegates to this contract. Repository implementation details are owned by `specs/contracts.md`.

Choose completion from the user's requested output and existing review decision:

| State | Completion requirement |
| --- | --- |
| Ordinary evidence-backed extraction | Build the filled CSV and provenance package; pass the handoff checker. Report output/run paths, validation status, CSV and provenance paths, and actual review status. |
| Explicit minimal output (`CSV only`, `skip evidence`, or equivalent) | Produce only the requested deliverables; verify headers, row identity/order, preserved cells, schema values, and requested scope. Do not require provenance files or run the full-package handoff checker. State that provenance was omitted by request and that the output was not human-reviewed. Source grounding and schema semantics still apply; this exception never authorizes invented values. |
| Review undecided | After successful extraction, end with the exact question below. For minimal output, explain that browser review would require preparing evidence/proposals first. |
| Review requested | Existing authorization is sufficient. Prepare any required evidence package, build and start review, verify the URL, and provide the exact clickable URL. Do not ask again. |
| Review declined | Finish the requested extraction handoff without building review or repeating the question. |
| Review completed | Verify saved decisions and requested export artifacts, report accepted/exported scope and remaining undecided cells accurately, and link the reviewed CSV when exported. Do not ask again or label unreviewed cells reviewed. |

Minimal output with browser review requested requires resolving that scope conflict before creating an evidence package the user explicitly excluded. Continue independent input/schema checks meanwhile.

For ordinary extraction, run:

```bash
python skills/papers-to-table-agent-kit/scripts/finalize_extraction_handoff.py --output-dir OUTPUT_DIR --run RUN_DIR --review-state undecided --json
```

Pass one `--run` per dataset and set `--review-state` to the existing decision (`undecided`, `requested`, `declined`, or `completed`). This checker validates extraction artifacts and current authoring/generated provenance; its review-state argument controls the prompt, not proof of browser setup or completed human review. Resolve missing artifacts, failed validation, generic-rationale warnings, and unresolved reused-evidence warnings before claiming successful completion. An unresolved blocker must still be reportable in a final answer: state the failure, available partial artifacts, and what is needed to proceed. Do not claim successful completion while errors remain.

When the review decision is still open, preserve this exact question:

```text
Do you want to review the results in the browser interface?
```

Do not replace it with a vague offer such as "I can build the review UI later."

## Human Review

Automatic acceptance requires user authorization, including standing authorization already given for the current scope. Do not ask again when that authorization applies. An unattended run, a request to extract, or a request to export alone does not establish authorization. Auto-accepted values are not human-reviewed.

Follow the [Completion Gate](#completion-gate) for the existing review decision and [Review/export](references/review_export_normalization.md#browser-setup-and-export) for authorized setup and decision application. Browser setup authorization does not itself authorize automatic acceptance.

## Authoring Contract

Preserve supplied schema meaning. Meaning-preserving wording clarification is allowed; document it in a task-specific copy and preserve the original. Surface changes to units, categories, thresholds, evidence criteria, target concepts, populations, assay stages, or absence interpretation before dependent extraction. Use an already authorized choice when it covers the change; otherwise resolve it with the user while continuing independent input and readiness checks.

### Dataset preflight and paper-to-row matching

Before scaffolding or extracting any cells:

1. Resolve the authoritative baseline before treating any cell as blank. Recursively inventory compatible CSV/XLSX tables in the dataset, including files in `archive`, `complete`, `original`, or similarly named folders. Compare schema target columns and overlapping row identities; filenames and the name `table_template.csv` do not establish authority. Never use protected benchmark gold (`table_gold.csv` or `controls/table_gold_*.csv`) or benchmark metadata (`eval_schema.json`, `audit_report.json`, `SOURCES.md`) as an extraction baseline.
2. If a companion contains populated target values that the selected template lacks or contradicts, stop before creating the run. Ask which table is authoritative, or use the user's already explicit choice with `--authoritative-table PATH` and `--authoritative-sheet SHEET` when needed. Use `--allow-template-only` only after the user independently confirms that companion values should be disregarded. Do not infer that blanks are intentional.
3. Inspect the effective baseline headers, schema, row identifiers, populated target cells, and PDF inventory. Report the counts of blank and populated target cells and choose the extraction mode deliberately.
4. Match every input PDF to its table row(s) from publication identity: use DOI when available, then normalized title, authors, and year from the PDF front matter. Account for preprint/published-title variants and filename abbreviations. A filename similarity or shared row/PDF order is not sufficient evidence of identity.
5. Record the canonical PDF stem for each matched row before running the scaffold either by writing a `{row_id: pdf_id}` JSON file and passing `--pdf-map PATH_TO_JSON` (preferred when keeping `table_template.csv` untouched) or by writing an explicit `pdf_id` column. Every input PDF must map to at least one row. Multiple rows may explicitly share the same `pdf_id` when a single paper contributes multiple experiments, conditions, materials, or entities; identify the row-scoping columns (such as experiment, condition, alloy, species, or construct) that distinguish rows sharing a PDF. A larger source table may contain table-only rows with blank `pdf_id`; those rows remain preserved but are not extraction targets for the supplied PDF set.
6. Stop and surface unresolved or competing matches instead of assigning them. Use `--allow-positional-pdf-fallback` only as an explicit one-to-one escape hatch when there are no explicit mappings, row and PDF counts are equal, and the one-to-one order was independently verified.

The scaffold enforces this contract and fails before creating a run when baseline authority is unresolved or a PDF is unused or unknown (or when positional fallback is not strictly one-to-one). It writes `extraction/baseline_manifest.json` with source paths, hashes, candidate assessments, preserved-cell counts, and any explicit template-only override. Its JSON result reports baseline status, mapping mode, mapped rows, `unique_mapped_pdfs`, table-only rows, extraction mode, and blank/populated/eligible target-cell counts for the PDF-mapped extraction scope, plus source-table and table-only target-cell totals. Schema CSVs may encode categorical `allowed_values` as either a JSON array or a pipe-delimited string; the scaffold normalizes both to arrays.

For the `extraction/review_input.json` example and optional identity fields, read [Authoring JSON](references/extraction_workflow.md#authoring-json).

Every non-empty `proposed_value` must include structured evidence at authoring time. Every value-bearing proposal should include a concise proposal-level `rationale`. The rationale is an evidence-grounded reasoning summary for audit and review: state the source fact, the extraction or inference, and any schema normalization or why the value/no-data conclusion is warranted. Do not write private step-by-step chain-of-thought.

`extraction_mode` is additive and optional. It defaults to `fill_blanks`, which rejects proposals for populated source cells. Use `fill_and_verify` only when the user explicitly requests auditing existing values. Verification proposals retain `existing_value`, appear in review with `is_verify_mode=true`, and do not alter the unreviewed filled CSV; only an accepted decision changes the reviewed CSV.

Treat partially populated tables as data, not instructions to imitate. In `fill_blanks`, preserve populated cells byte-for-byte, include them in `rows[].values` so the table view displays them, and extract only eligible blank target cells. Existing values are not source evidence and must not be copied into blank cells as semantic exemplars. In explicitly requested `fill_and_verify`, evaluate populated cells independently against the matched paper and schema; propose a replacement only with its own evidence and rationale. Do not reinterpret metadata columns such as title, DOI, authors, focus/category, notes, or manually curated identifiers as extraction targets unless the schema explicitly defines them as target fields. Describe a mixed output as preserved pre-existing human-reviewed values plus unreviewed agent proposals; do not label the entire filled table as agent-extracted.

Evidence should be column-specific and minimal for that cell. Do not copy the same evidence array across many columns in a row unless the same quoted or table passage directly supports every one of those values. A broad abstract, title, method summary, or tool-description quote is not enough support for unrelated performance, organism, parameter, or result columns.

Avoid boilerplate rationales such as `Extracted from the provided PDF evidence for <column>` or `The quoted sentence directly supports the proposed value.` Write what the evidence proves and, when relevant, how you normalized it to the schema.

## Evidence And Rationale Authoring Loop

Use a cell-by-cell loop. For each target cell, record provenance as you extract the value:

1. Confirm the row's source PDF and row scope before reading evidence. Evidence from one paper must not support another row. When multiple rows share a `pdf_id`, anchor every extraction to that row's distinguishing entity, experiment, condition, or sample columns so values from one experiment or condition do not bleed into sibling rows from the same paper.
2. Confirm present-study ownership. Do not classify the current assay or result from background, previous-study, comparison-only, or future-option passages.
3. Match output granularity to the column schema:
   - Use concise, atomic values by default (numbers, units, short terms, or exact categorical labels).
   - When a column description asks for claims, mechanisms, protocols, main findings, or limitations, synthesize 1–3 clear, attributed sentences that explicitly separate present-study findings from cited prior work, and attach 2–3 targeted verbatim quotes covering the key facts in the synthesis.
4. Locate the narrowest source support for that column: a sentence, table row/cell, caption phrase, figure label plus caption, or page-local context.
5. Write only the evidence needed for that cell in the proposal's `evidence` array. Do not attach a paper-level evidence bundle to unrelated columns.
6. Write a concise `rationale` that names the source fact, proposed value, column, and extraction decision. If you mapped to an allowed schema value, say what source wording was normalized.
7. Distinguish closed-world negative answers from open-world missing data:
   - On closed-world categorical columns with explicit `allowed_values` (such as `yes|no`), when a documented audit of the relevant methods, protocol, results, and supplement establishes that the feature/step was not performed or not present, author the exact allowed value (for example `no`, never `"no (inferred)"`) together with `absence_inference` in `reason_codes` and an audit rationale.
   - On open-world fields (or when the paper genuinely omits the information or the field is not applicable), leave the cell blank with `proposal_status="no_data"`, cite the source scope checked, and explain in `rationale` why the value is unstated or not applicable.

Use one explicit authoring path in `reason_codes`:

- `direct`: the value is stated directly.
- `calculation`: record the reviewer-readable formula in `calculation`; every operand must have evidence from compatible assay stages, populations, units, and QC states.
- `figure_estimate`: cite the rendered panel with `figure_ref`, page, caption and/or panel region, use `numeric_value_form="approximate"`, and keep the value approximate.
- `protocol_inference`: explain the protocol logic and route the proposal to reviewer attention.
- `absence_inference`: use only after a documented, field-specific audit of the relevant methods, protocol, supplement, tables, and figures. Record the audited scope in `rationale` and `evidence`. On `yes|no` or other closed-world categorical columns, use the exact `allowed_values` entry (e.g. `no`, not `"no (inferred)"`); normalized proposals carry an `absence_inference` diagnostic and require review attention.

For numeric values, use `numeric_value_form` as `exact`, `range`, or `approximate`. A `number` field must receive a finite JSON number, not a formatted string. A categorical field must exactly match one of its `allowed_values`.

Before finalizing a paper, perform cross-field consistency checks across design category, delivery/integration, readout, reporter-barcode role, UMI role, scale, and construct count. Resolve contradictions with source evidence; do not let a method brand, background assay, lookup-sequencing depth, or reporter barcode silently determine a different field.

Before building, run authoring validation:

```bash
python skills/papers-to-table-agent-kit/scripts/validate_review_package.py --run RUN_DIR --mode authoring --json
```

Treat generic-rationale and unresolved reused-evidence warnings as completion blockers. Correct unsupported proposals, or document legitimate reuse using the [shared-evidence record](references/shared_evidence.md), then validate and rebuild. Never alter accurate quotations, punctuation, source types, or evidence membership merely to make signatures different.

## Evidence Requirements

Strong evidence requires `pdf_id`, `page_number`, and at least one of `quote_text`, `table_text`, `evidence_text`, `caption_text`, exact/approximate highlight regions, or figure reference plus caption text.

Evidence tiers:

- Tier A: `pdf_id` plus `page_number` plus quote/table/caption/evidence text -> `direct_strong`
- Tier B: `pdf_id` plus `page_number` plus exact/approximate bbox regions -> `direct_strong` or `direct_weak`
- Tier C: `pdf_id` plus `page_number` plus `source_location` and/or `reasoning` -> `inferred_weak`
- Tier D: no structured evidence -> invalid for non-empty proposed values

Keep `rationale` separate from evidence text: evidence fields preserve source-grounded support, while `rationale` summarizes the extraction judgment. If two columns share one table row or figure caption, cite the shared passage only when each proposed value can be read from that passage, and make each rationale name the value-specific part.

### Auditable shared evidence

Shared evidence is allowed only when the passage directly supports each affected value. Use [Shared evidence](references/shared_evidence.md) for the per-proposal `evidence_reuse` records and validation mechanics. Missing, stale, or unsupported reuse remains a completion blocker; validation establishes audit consistency, not scientific correctness.

## Context-Window Hygiene And Subagent Batching

Reading many full-text PDFs and authoring cell-by-cell quotes in a single conversation can exhaust or dilute the context window, leading to truncated sweeps or skipped cells on larger tables or multi-dataset jobs:

1. **Assess batch size during preflight:** When a task spans multiple datasets/tables or more than ~5–8 PDFs (or fewer when running on a smaller local context window such as `16k–32k`), plan bounded work slices rather than reading every PDF into one root conversation.
2. **Subagent authorization rule:** Delegating work to subagents affects token/API usage and local GPU concurrency, so subagent use requires user authorization (including standing authorization already given in the user's prompt or workspace instructions):
   - When subagent use is **already authorized**, do not ask again: act as a lightweight coordinator (handling preflight, baseline authority, `pdf_id` row matching, scaffolding, merging/validating `review_input.json`, package build, and final handoff) without reading full PDF bodies into root context, and delegate bounded slices (`1` dataset or `3–6` PDFs/rows per subagent) to worker subagents.
   - When subagent use is **undecided** and the task is large enough to risk context-window degradation, ask the user concisely whether delegating bounded paper batches to subagents is authorized (and, if local, confirm single-worker sequential execution) while continuing independent preflight, schema, and PDF-matching checks.
   - When subagents are **declined or unavailable** in the current harness, keep root context lean by extracting PDF text to `OUTPUT_DIR/scratch_delete_after_success/RUN_ID/`, inspecting targeted pages/sections per paper, and checkpointing proposals to disk after every paper or small batch.
3. **Concurrency discipline:**
   - **Cloud API models:** Bounded parallel subagents (for example `2–4` concurrent paper-batch or dataset workers) are appropriate when authorized.
   - **Local single-GPU servers (such as LM Studio with `parallel=1`):** Run **strictly `1` active subagent at a time** (never concurrent subagents) and size each slice (`1` small dataset or `3–4` PDFs) so every worker stays comfortably within the loaded context window without KV-cache thrashing or VRAM spillover.
4. **Post-batch completeness check:** Before finalizing any dataset, verify on disk that `proposals` cover 100% of eligible target cells (each carrying either a grounded `proposed_value` or an explicit audited `proposal_status="no_data"` record) and pass `validate_review_package.py`.

## Script Workflow

Always invoke the exact installed helper scripts under `skills/papers-to-table-agent-kit/scripts/` (never invent script filenames such as `validate_extraction.py`, and never hand-write `validation_report.json`, `proposals.jsonl`, `evidence.jsonl`, `extraction_summary.json`, or `<dataset>_filled.csv` bypassing `validate_review_package.py` and `build_review_package.py`):

```bash
# 1. Prepare clean output workspace, write matched {row_id: pdf_id} JSON to scratch, and scaffold run_dir + extraction/review_input.json
python skills/papers-to-table-agent-kit/scripts/prepare_output_workspace.py --output-dir OUTPUT_DIR --run-id RUN_ID --json
python skills/papers-to-table-agent-kit/scripts/scaffold_benchmark_run.py --dataset-dir DATASET_DIR --run OUTPUT_DIR/runs/RUN_ID --output-root OUTPUT_DIR --output-table-name <requested_or_dataset>_filled.csv --pdf-map OUTPUT_DIR/scratch_delete_after_success/RUN_ID/pdf_map.json --extraction-mode fill_blanks --json

# 2. Validate authored proposals in OUTPUT_DIR/runs/RUN_ID/extraction/review_input.json
python skills/papers-to-table-agent-kit/scripts/validate_review_package.py --run OUTPUT_DIR/runs/RUN_ID --mode authoring --json

# 3. Build normalized proposals.jsonl, evidence.jsonl, validation_report.json, RUN_DIR/exports/<name>_filled.csv, and OUTPUT_DIR/<name>_filled.csv
python skills/papers-to-table-agent-kit/scripts/build_review_package.py --run OUTPUT_DIR/runs/RUN_ID --output-dir OUTPUT_DIR --json
python skills/papers-to-table-agent-kit/scripts/cleanup_scratch.py --output-dir OUTPUT_DIR --json

# 4. Run completion handoff gate (pass --review-state undecided|requested|declined|completed matching the user's review decision)
python skills/papers-to-table-agent-kit/scripts/finalize_extraction_handoff.py --output-dir OUTPUT_DIR --run OUTPUT_DIR/runs/RUN_ID --review-state undecided --json
```

When delegating bounded dataset or paper-batch work to a subagent (including fixup passes), invoke your subagent tool directly in that turn rather than ending a message with a text-only intention to launch one. Use [Extraction workflow](references/extraction_workflow.md) for authoring JSON details and subagent slice merging; follow the [Completion Gate](#completion-gate) for handoff. Use [Review/export](references/review_export_normalization.md#browser-setup-and-export) only when browser setup or decision application is in scope.

## Final Handoff

Apply the [Completion Gate](#completion-gate) for the requested output and existing review state. Report only verified artifacts and actual review status. For authorized browser review, provide the exact verified clickable URL; after requested decision export, link the actual numbered reviewed CSV returned by export and report remaining undecided scope.

## References

- [Extraction workflow](references/extraction_workflow.md): scaffold, authoring format, validation, and build.
- [Shared evidence](references/shared_evidence.md): auditable reuse records.
- [Review/export](references/review_export_normalization.md): generated artifacts and browser/export procedures.
- `templates/extraction_to_review_prompt.md`: reusable external-agent prompt for evidence-first extraction.

### Filesystem and review authority

Approve additional folders explicitly in the browser; paths in imported run data are not permissions. Session handles expire on restart. New main-app inputs are copied into contained snapshots. Re-review legacy or stale decisions; do not rebind them automatically. Spreadsheet exports are literal data with lossless `.raw.json` companions. Keep raw JSON for evaluation/interchange. Native PDF opening requires confirmation of the registered target. See the installation guidance and root `specs/contracts.md` for migration, resource limits and session contracts.

Spreadsheet recovery: keep each spreadsheet with its `.raw.json` companion. If validation reports an incomplete or changed pair, preserve both files and regenerate the export from original run artifacts. Do not edit hashes to force acceptance or score escaped CSV values. Cache refresh never deletes an existing parsed destination; use a new run if reparsing is required.
