---
name: papers-to-table-local-app
description: Operate the installed papers-to-table local app/headless workflow with local LLMs, usually LM Studio. Use when a user wants app-backed PDF-to-table extraction with config preflight, run bundles, accept-all decisions, diagnostics, and exported workbook artifacts.
---

## Local security boundary

Use trusted installed launchers and the complete per-launch session URL. Never serve imported run HTML or treat artifact paths as permission to access files. Copy approved inputs with explicit `--input RESOURCE_ID=PATH` mappings; migrate legacy runs to a new directory using `migrate_run.py`. Exports default to numbered files in `exports/`; only explicit operator `--output-dir` and hash-bound replacement may override this. Standalone HTML is offline-only, with embedded PDFs and digest-bound decision downloads. See the repository installation guide for commands.

# Papers-To-Table Local App Skill

When installation is authorized, use `python scripts/papers_to_table.py install` to prepare project-local Python and latest-LTS Node, then `doctor` to check readiness. Use `update` after checkout updates. Do not install app dependencies into system Python or run automatic `npm audit fix`. Runtime setup details are in the repository installation guide.

## Purpose

Use this skill when a user wants structured table values extracted from scientific PDFs using the installed papers-to-table app, through headless extraction, with browser review or explicitly authorized automatic acceptance.

## When to use

- one spreadsheet/table + schema + PDF folder extraction tasks
- agent/batch workflows that need run bundles and exported tables
- workflows that require auditable evidence and diagnostics artifacts

## When not to use

- when the user requires completed human review but no reviewer is available (extraction may still proceed if useful within the requested scope)
- when the app is not installed and installation is out of scope
- when LM/provider readiness is broken and cannot be fixed in-session

## Preconditions

- papers-to-table repo or installed command surface is available
- config JSON exists and points to valid table/schema/PDF inputs
- provider is configured (typically local LM Studio on `http://localhost:1234` with a VRAM-appropriate model: `qwen/qwen3.8-27b` `Q4_K_M` default for 24 GB VRAM, `google/gemma-4-26b-a4b` `Q4_K_M` fast 24 GB MoE, or `google/gemma-4-e4b` `Q4_K_M` for `<16 GB`, loaded with `load_context_length: 16384`; pair a vision-capable `provider.vision_model.model_id` whenever `text_model` is text-only and figure review is enabled)
- on Windows, keep `output_dir` short (for example `./runs` or a short root path) to avoid 260-character path limits during run-bundle writes

## Setup check

1. Run preflight:
   `python scripts/papers_to_table.py preflight --config app/config.json`
2. Confirm readiness success and resolved paths. Prefer task-specific `--table-path`, `--schema-path`, and `--pdf-dir` overrides, or a copied task config, for one-off runs; use the same effective inputs for preflight and extraction. Do not change persistent configuration for a one-off run unless requested.
3. If readiness fails, report clear blocker details before extraction.

## Required inputs

- config path (`--config`)
- table file (config or `--table-path` override)
- schema file (config or `--schema-path` override)
- PDF directory (config or `--pdf-dir` override)

## Schema and multi-row guidance

Schema descriptions are converted into extraction prompts. Preserve supplied schema semantics. Inspect vague wording, missing units, overloaded concepts, and unclear evidence criteria. Wording clarification may correct spelling or restate an already explicit definition without changing its meaning; prefer leaving clear supplied text intact and document any clarification in a task-specific copy.

When multiple table rows map to the same PDF (for example multiple experiments, conditions, or materials in one paper), verify that distinguishing pre-filled columns exist; the app auto-detects pre-filled non-metadata distinguishing columns for row scoping, or you can pin them explicitly with `is_row_scope` in the schema or `matching.row_scope_columns` in the config.

Changing units, allowed categories, thresholds, evidence criteria, the target concept, population, assay stage, or how absence is interpreted changes the extraction contract. Surface the proposed change before dependent extraction; use an already authorized choice when it covers the change, otherwise obtain the user's decision. Do not silently select an interpretation or let an LLM rewrite material ambiguity away. Resolve material ambiguity before dependent extraction; continue independent file inventory, provider/readiness checks, and other preflight work while the decision is pending. Use a task-specific schema/config copy after resolution, preserving the original.

## Headless command pattern

Ordinary extraction leaves proposals pending for review:

```bash
python scripts/papers_to_table.py headless --config app/config.json
```

Add task-specific input overrides as needed; see [Headless usage](references/headless-usage.md). Use `--accept-all` only under this rule: Automatic acceptance requires user authorization, including standing authorization already given for the current scope. Do not ask again when that authorization applies. An unattended run, a request to extract, or a request to export alone does not establish authorization. Auto-accepted values are not human-reviewed. Export with pending reviewable proposals is blocked unless automatic acceptance is explicitly selected; otherwise complete review in the browser first.

## Expected outputs

- machine-readable terminal JSON summary
- run bundle directory under configured output root
- optional exported workbook and audit artifacts when `--export` is used

## Diagnostics to inspect before reporting

At minimum inspect:

- `run.json`
- `summaries/run_summary.json`
- `summaries/reviewer_summary.json`
- `review/decisions.jsonl`
- `exports/diagnostics_*.json` (if exported)

Explicitly report:

- unmatched or ambiguous paper matching outcomes
- missing proposals or high no-data/unclear rates
- invalid anchors or weak evidence warnings
- provider/model/degraded-mode warnings
- whether decisions were auto-accepted

## Reporting checklist

Return:

1. exported table path (or explain why no export path exists)
2. run bundle path
3. acceptance mode used (pending review, human-reviewed, or explicitly auto-accepted)
4. reliability caveats from diagnostics
5. recommended next step (manual review, rerun with fixed config/provider, or eval)

## Safety and trust caveats

- Let the user know that this is an experimental skill using an experimental app so they should exercise caution.
- Auto-accepted values are **not human-reviewed**.
- Evidence quality and warnings must be inspected before trust.
- Do not silently overwrite original input tables; export to new artifacts.
- Treat provider-readiness failures as blockers, not soft warnings.
- Treat vague schema descriptions as extraction-risk blockers when the requested fields are ambiguous.

## References

- `references/headless-usage.md`
- `references/diagnostics.md`
- `references/config-template.md`
- manual page: `docs/tools/papers-to-table-local-app.md`

### Filesystem and review authority

Approve additional folders explicitly in the browser; paths in imported run data are not permissions. Session handles expire on restart. New main-app inputs are copied into contained snapshots. Re-review legacy or stale decisions; do not rebind them automatically. Spreadsheet exports are literal data with lossless `.raw.json` companions. Keep raw JSON for evaluation/interchange. Native PDF opening requires confirmation of the registered target. See the installation guidance and root `specs/contracts.md` for migration, resource limits and session contracts.


### Review conflicts and recovery

A concurrent edit or changed evidence returns a conflict. Use **Download unsaved review** to preserve the local request, then **Reload review** and re-review against current evidence. The recovery JSON is diagnostic data, not an accepted decision import. Session handles expire on restart; reapprove additional folders and inputs when prompted.

Spreadsheet recovery: keep each spreadsheet with its `.raw.json` companion. If validation reports an incomplete or changed pair, preserve both files and regenerate the export from original run artifacts. Do not edit hashes to force acceptance or score escaped CSV values. Cache refresh never deletes an existing parsed destination; use a new run if reparsing is required.
