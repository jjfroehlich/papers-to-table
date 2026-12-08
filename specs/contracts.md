# Contracts

- Status: Canonical focused spec
- Owner: Shared Contracts
- Depends on: `spec.md`, `contracts/schemas/*.json`
- Consumed by: main app, eval, optimizer, docs, tests

## Purpose

This file owns the human-readable filesystem and record contracts shared by the main app, eval, optimizer, review UI, and export path. JSON schemas under `contracts/schemas/` own machine-readable validation and should not be copied field-for-field here.

## Schema Files

Current machine-readable schemas:

- `contracts/schemas/run.schema.json`
- `contracts/schemas/config.snapshot.schema.json`
- `contracts/schemas/proposals.schema.json`
- `contracts/schemas/evidence.schema.json`
- `contracts/schemas/decisions.schema.json`
- `contracts/schemas/run_summary.schema.json`
- `contracts/schemas/audit_log.schema.json`
- `contracts/schemas/input_resources.schema.json`
- `contracts/schemas/resource_limits.schema.json`

Schemas are versioned contract checks, not examples. Runtime artifacts may carry additional fields, but required fields and enums in schemas must remain truthful.

Current artifact schema tags are canonical names, not compatibility-version lanes:

- `run.json.artifact_schema_version` must be `main_run_bundle`.
- Every evidence record's `evidence_schema_version` must be `main_evidence`.

Active tooling must reject missing, legacy `.v2`, and unknown values. Archive material may preserve old tags only as historical data.

## Resource and Processing Limits

`resource-limits-v1` is trusted operator configuration, never authority from imported artifacts. Browser launchers supply `PAPER_APP_RESOURCE_LIMITS`; browser-selected config is constrained to these limits. Headless callers may explicitly set `resource_limits`. Unspecified fields use finite defaults in the canonical policy and `resource_limits.schema.json`; unknown versions and nonpositive values fail.

Defaults: 100 MiB/file; 1 GiB and 200 files/upload batch; 2 GiB inputs/run; 1,000 pages/document and 20,000/run; 32 megapixels/render; 20 million extracted characters/document; 5,000 figures/document; 100,000 table rows, 1,000 columns, 2 million populated cells, 1 million characters/cell; XLSX 512 MiB expanded, 10,000 members, 100:1 compression ratio; parser 8 GiB and 600 seconds/document, one worker; generated artifacts 20 GiB/run.

HTTP body accounting precedes multipart materialization and includes chunked requests. Staging uses exclusive files and removes only owned incomplete files. Filesystem-selected inputs use the same file and aggregate input budgets. XLSX preflight counts actual archive expansion and worksheet/shared-string content before workbook loading.

Native PDF parsing/rendering/OCR executes in supervised subprocesses with Windows Job Objects or POSIX memory/CPU/file-size limits. The parent enforces wall time and output accounting, including IPC receive time; failed workers never replace successful parsed output. Missing required isolation is a hard failure. `resource_limit_exceeded` carries `limit`, `observed`, and `maximum`; previous successful outputs remain available. Small configurable limits are used for regression tests, never host exhaustion. Direct table snapshots, provider traces and rendered artifacts use the same checked publication layer. A parser receives only the remaining run-output allowance. Cache copies validate every source path and refuse existing destinations; they never delete an existing successful parse to refresh it.

Shared file reads and publication pin parent directories (Windows handles denying delete sharing; POSIX no-follow directory descriptors). Leaf reads reject links and non-regular files. Exclusive numbered publication and hash-confirmed replacement revalidate their destination. Internal Windows extended-length paths support deep run folders without accepting device paths from artifacts.

## Run Bundle Directory Contract

Selective child runs include `lineage.json` and a matching `selective_rerun` entry in their resolved configuration. The manifest records version `selective-rerun-v1`, parent run identity/content digest/decision revision, selected row/column/PDF identities, frozen match records, a complete row-index-to-stable-ID map (`row_ids`), and inherited accepted decisions. The map preserves identity even when accepted metadata edits change a title. The content digest binds the lineage manifest as well as inputs and review artifacts. Input resources contain a new baseline table, normalized schema and only selected PDFs. All source rows, including matching-created rows, are retained; only accepted parent values populate the baseline. Child decisions cover only newly extracted selected cells. Parent artifacts are never rewritten by rerun preparation. An optional JSON override may change extraction settings; its selected field names, types and allowed values must remain compatible. The child always uses the parent source schema snapshot.

One main-app run writes one run bundle rooted at `{output_dir}/{run_id}/`. The bundle must be consumable from files alone by the browser UI after reload, eval, optimizer, and audit tooling.

Required stable files:

- `run.json` (carries `provider_text_model_quantization`, safe basename-only `provider_text_model_file`, `provider_text_model_params`, `provider_text_model_size_bytes`, and `provider_vision_model_quantization` when exposed by LM Studio `/api/v1/models`, mirrored into `summaries/run_summary.json` and `summaries/reviewer_summary.json`)
- `proposals/proposals.jsonl`

Stable files when produced:

- `config.snapshot.json`
- `inputs/input_summary.json`
- `summaries/run_summary.json`
- `summaries/reviewer_summary.json`
- `review/decisions.jsonl`
- `proposals/proposal_index.json`
- evidence artifacts under `evidence/`
- parsed or page-text-compatible artifacts needed for evidence anchor validation
- matching artifacts for metadata extraction, candidate row scores, ambiguity, staged-new-row truth, multi-row scoped matches (`matched_row_indices` alongside primary `matched_row_index`), and duplicate-row diagnostics. Row score breakdowns include DOI, exact-title bonus, title Jaccard similarity, shorter-title containment, year, first-author, author-overlap, and final-score fields. DOI candidates may originate from explicit DOI columns or DOI-shaped values in common Link/URL columns. A materialized unmatched PDF carries `staged_new_row=true`, remains listed in `matching/unmatched.json`, increments `unmatched` and `staged_new_rows`, and is excluded from the existing-row `matched` count even though extraction is unblocked against its staged row index.
- retrieval artifacts under `retrieval/`, including per-cell retrieval records (scoped by `row_id` when row-scoping context is active on multi-row papers) and prepared per-paper indexes under `retrieval/_indexes/`
- export artifacts under `exports/`

Stable conceptual directories:

- `inputs/`
- `style_profiles/`
- `parsed/`
- `matching/`
- `retrieval/`
- `proposals/`
- `evidence/`
- `review/`
- `summaries/`
- `diagnostics/`
- `exports/`

Directory internals may evolve, but downstream tools must keep finding the stable conceptual categories above.

Prepared retrieval indexes are generated run artifacts, not authored inputs. Each index must carry a schema tag, document fingerprint, document identity, retrieval mode, caption/table inclusion policy, typed scoring context, source-grounded retrieval chunks, candidate chunks, chunk counts, and lexical scoring metadata. Consumers must treat mismatched schema, document, mode, inclusion policy, or typed scoring context as invalid rather than silently reusing the index.

## Stable Identifiers

The canonical filesystem and spreadsheet policy lives in `shared/security.py`; `python scripts/sync_security.py --check` must verify the packaged copies for the main app, Eval, Optimizer and agent kit. Filesystem identifiers use `[A-Za-z0-9][A-Za-z0-9_-]{0,127}` and exclude Windows device names. Artifact paths cannot grant authority; containment and link/junction rejection apply at access time.

Browser output authority uses session-scoped `root_handle` and `run_handle` capabilities. The launcher approves initial roots. Additional folders require prepare/confirm with a 120-second, one-use challenge showing the canonical path and read/write access. Raw `output_dir` API authority is rejected. Identical run IDs in different roots are independent. Restart invalidates handles and challenges; list runs again under an approved root.

Inputs are separately approved and copied into `inputs/resources/`. Resource records bind IDs to contained paths, byte sizes and SHA-256 hashes. Imported config and parsed-document paths cannot redirect PDF, table or schema access. Native PDF opening additionally requires a one-use challenge bound to resource bytes and session; server action provenance is independent of reviewer labels.

Proposal, evidence, decision, eval, and optimizer joins depend on:

- `row_id`
- `column_name`
- `cell_id`

`row_index` may be retained for debug context or fallback display, but it is not the canonical cross-tool join identity.

## Proposal Semantics

Each persisted proposal record represents one target-cell semantic outcome. The canonical proposal record stream is `proposals/proposals.jsonl`; lookup/index files are secondary.

Canonical proposal fields include:

- `proposal_status`: `value_proposed`, `no_data`, `unresolved`, `not_applicable`, `not_attempted`, or `error`
- `evidence_status`: `direct_strong`, `direct_weak`, `inferred_strong`, `inferred_weak`, `no_evidence`, or `not_applicable`
- `review_bucket`: `review`, `attention`, or `diagnostic`
- `reason_codes`: stable explanatory strings with forward-compatible extension
- evidence ids, with one primary evidence item when applicable

`review_bucket` is derived from `proposal_status`, `evidence_status`, and `reason_codes`; serialized values must validate against the derived route. Diagnostic-only global outcomes such as unmatched PDFs, duplicate-row conflicts, or pure retrieval-empty pre-cell failures should remain diagnostics instead of being forced into fake reviewable proposals.

In main-app structured extraction, `proposed_value` is typed as `["string", "null"]` in `json_schema` and numeric fields (`SchemaFieldType.number`) are explicitly instructed to serialize as quoted JSON strings before downstream parsing/normalization. LM Studio model-load diagnostics (`diagnostics/provider_diagnostics.json`) record `f"{role}_model_load"` attempts consistently whether a model is loaded via `lms` CLI (`provider.prefer_lms_cli_gpu_max=true`, single-slot default) or `POST /api/v1/models/load`.

Useful unresolved target-cell outcomes belong in `attention` when they carry rationale, candidate text, ambiguity/conflict context, or manual-edit value. Pure process failures remain `diagnostic`.

## Evidence Semantics

Evidence is attached to proposals and must remain inspectable. Evidence records document source linkage and reviewability for extracted information; they are not claims that a publication's scientific conclusions are externally supported or true.

Supported evidence categories include:

- direct quote evidence
- inferred reasoning
- calculation-based justification
- approximate highlight evidence
- quote-plus-page evidence
- caption-grounded figure evidence
- visual-interpretation figure evidence

Figure-derived evidence must remain distinguishable from text-derived evidence. Retrieval figure chunks are whole-figure chunks, not panel-level persisted retrieval units. Panel reasoning may happen inside a prompt, but the persisted retrieval contract remains figure-level.

Evidence artifacts must preserve enough source text, page reference, quote text, and compatible parsed-document material for eval to distinguish valid anchors, present-but-unvalidated evidence, invalid anchors, and missing evidence.

Retrieval artifacts must preserve source text separately from retrieval-only context. `display_text` remains the source-preserving text used for review and evidence anchoring, while `retrieval_text` may include conservative context used for retrieval scoring. The default typed scoring context may add chunk-type, section, figure, and table markers to `retrieval_text`, but it must not add page-number tokens. Extraction prompt headers may expose section, table, and figure orientation metadata, but prompt passage bodies must remain source-preserving.

Retrieval policy and stats must expose the canonical rerank profile when evidence-aware reranking is applied. Reranking changes only scored chunk ordering before top-k selection; it must not mutate `display_text`, prepared-index chunk text, typed scoring context, or source/evidence anchoring text. Per-cell/run diagnostics should include rerank profile, rerank time, and changed top-k count when available.

Eval join diagnostics must reserve `missing_proposal`, `duplicate_proposals`, `cell_id_mismatch`, and true non-excluded `unmatched_proposal` records for target-cell join failures. Proposals for intentionally excluded or otherwise unscored metadata columns use `excluded_proposal`, `excluded_proposal_count`, and `excluded_proposal_diagnostics` instead of inflating `join_failure_count`.

Figure-review diagnostics are part of the run-bundle evidence contract. Per-cell diagnostics record trigger reasons, planner decisions, shortlisted figures, image source/fallback, attempt result states, dropped/no-hit reasons, accepted hit counts, and persisted useful evidence. Per-run summaries roll these fields up for optimizer comparison.

## Reason Codes And Support Labels

Backend-generated reason codes should be centralized in code constants where practical. JSON accepts arbitrary strings for forward compatibility, but generated reason codes should be stable enough for docs, UI, eval, and optimizer reports.

Common reason-code families:

- explicit absence: `explicitly_not_reported`, `not_reported`
- retrieval/evidence weakness: `retrieval_empty`, `insufficient_evidence`, `ambiguous_evidence`, `conflicting_evidence`
- anchoring: `anchor_fallback`, `approximate_anchor`
- derivation: `calculation`
- applicability/scope: `schema_not_applicable`, `cell_not_targeted`, `column_excluded`
- matching: `pdf_unmatched`, `row_unmatched`, `duplicate_row_conflict`
- runtime failure: `provider_error`, `parser_error`, `invalid_model_output`

Legacy persisted `state` and `support` fields are not part of new proposal records. Current records must use `proposal_status`, `evidence_status`, `review_bucket`, and `reason_codes`.

## Review Decision Contract

New records carry `action_id`; undo records also carry `undo_of`. `reopened` is an audit-only decision restoring pending status, not an exportable value. The authoritative main-app log is `review/decisions.jsonl`; per-proposal history files are legacy caches, not decision authority. One action publishes all records by atomic file replacement while retaining prior audit records. Effective state is the last content-bound record per proposal, with `reopened` interpreted as no current decision. Portable decision logs use the same resolution and retain previous records. Unknown decision values must not authorize export.

Undo accepts an action ID only when it is the most recent action and has not itself been undone. Served browser session identity and existing digest/revision guards apply; offline undo checks the local decision stream. A replacement action restores the prior decision or appends `reopened`. No prior workbook is changed. Legacy records without action IDs remain readable but cannot be targeted by session undo.

New decisions carry a versioned substantive content digest covering source hashes, schema, row identities, proposals and evidence. Generation timestamps and review progress do not change it. Persisted unbound or mismatched decisions remain provenance, never acceptance authority. Re-review is required; migration must not assign a fresh digest to old decisions. Served mutations use per-run locking and compare-and-swap revisions; a conflict requires explicit reload and preservation of unsaved decisions.

Review decisions are first-class artifacts in `review/decisions.jsonl`. Valid decisions are:

- `accepted`
- `accepted_with_edit`
- `confirmed_no_data`
- `rejected`

New decision-source values are:

- `human_individual`
- `human_bulk_accept`
- `human_bulk_selection`
- `automation_accept_all`

Legacy `human_reviewer` remains readable for backward compatibility, but new manual decisions must use the explicit individual or bulk values.

Bulk accept applies only to the currently visible filtered subset. Headless `--accept-all` records automation acceptance explicitly and must not be confused with human review.

An explicit multi-selection bulk decision accepts only proposal IDs selected in the current queue/table view, records `human_bulk_selection`, skips previously reviewed proposals by default, and may replace them only when the reviewer explicitly confirms replacement. Bulk selection supports accepted, rejected, and confirmed-no-data decisions; accepted-with-edit remains an individual action because each edited value is cell-specific.

## Export Contract

`GET /api/runs/{run_handle}/export-preview` returns changes with before/after values, review counts, preserved populated baseline values, destination and fidelity warnings. The response revision must be supplied as `If-Match` on export; clients must not replace this token with a newer revision automatically. Preview and export use the same accepted-only effective decision resolution. A 409 conflict requires refreshing the preview. Partial-review export remains explicit. Portable served review exposes `/api/export-preview`; offline preview precedes decision download.

Spreadsheet exports treat all untrusted text, including headers, as literals. XLSX strings use explicit text cell types. CSV strings beginning with formula prefixes (`=`, `+`, `-`, `@`) after whitespace/control characters receive an apostrophe; numeric values remain numeric, including negative measurements. Every spreadsheet output has a `.raw.json` companion with `literal-spreadsheet-v1`, original values and transformation metadata. Internal evaluation consumes raw typed values only after checking the companion `spreadsheet_sha256` against the spreadsheet bytes. A missing/mismatched hash is an incomplete or changed export and blocks scoring/appending; preserve the pair and regenerate it from original run JSON. Caught publication errors restore the previous pair. Power loss between the two separate file replacements is detected, not represented as an atomic two-file commit. Source formulas retain the existing handling; this change adds no trusted-formula execution.

Export writes new artifacts under `exports/`. The source workbook is never mutated in place.

Exports include only explicitly accepted changes. Rejected, unreviewed, diagnostic, and confirmed-no-data outcomes are not written as accepted cell values. Audit logs must preserve proposal id, cell id, decision, decision source, exported value when applicable, and auto-accept truth.

## Portable Agent-Kit Review Contract

`skills/papers-to-table-agent-kit/` has a separate authoring contract for external agents that bring their own extraction capability. It is not a main-app run bundle input contract.

Agents author `RUN_DIR/extraction/review_input.json`. It references PDFs, the source table, and schema by path; approved inputs are copied into the run and described by a complete resource manifest. `scaffold_benchmark_run.py` supports `--pdf-map` (`{row_id: pdf_id}` JSON) and `--output-table-name` so read-only templates and numbered dataset directories can be scaffolded without mutating source templates.

`build_review_package.py` derives the default extraction artifacts (writing `RUN_DIR/exports/<requested_or_dataset>_filled.csv` and, when `--output-dir OUTPUT_DIR` is supplied, also publishing `OUTPUT_DIR/<requested_or_dataset>_filled.csv`):

- `OUTPUT_DIR/<requested_or_dataset>_filled.csv`
- `RUN_DIR/extraction/proposals.jsonl`
- `RUN_DIR/extraction/evidence.jsonl`
- `RUN_DIR/extraction/validation_report.json`
- `RUN_DIR/extraction/extraction_summary.json`

`finalize_extraction_handoff.py` validates these artifacts and fails handoff on missing outputs, failed validation, generic-rationale warnings, or unjustified reused-evidence warnings. The filled CSV in `exports/` is agent-extracted and not human-reviewed.

The handoff checker reruns authoring and generated validation against current files as well as inspecting the persisted validation report. Unresolved provenance warnings remain blocking even if an older report was successful. Rebuild after correcting authored proposals. Report unresolved blockers without claiming successful completion; a failing checker must not prevent a truthful final response.

Completion depends on output scope and the existing review decision. An explicit `CSV only`/`skip evidence` request permits minimal deliverables without the provenance package or full-package handoff checker; verify table structure, row identities/order, preserved cells, schema values, and requested scope, and disclose omitted provenance and actual review status. This exception does not waive source grounding or schema meaning. For ordinary extraction, require the artifacts above. The portable `SKILL.md` owns baseline authority, preservation rules, evidence requirements, authorization, and the completion-state table. Its workflow-selected references carry the authoring JSON example (`references/extraction_workflow.md`), shared-evidence record mechanics (`references/shared_evidence.md`), and browser/export procedures (`references/review_export_normalization.md`); references/templates defer to the root and are read only when relevant.

`finalize_extraction_handoff.py --review-state` accepts `undecided` (default), `requested`, `declined`, and `completed`. Its JSON always exposes `review_question`; `required_final_prompt` is that exact question only for `undecided`, otherwise null. The exact question is `Do you want to review the results in the browser interface?`. The state argument records the user's existing decision; it does not certify browser availability or completed human review. Undecided review is offered after successful extraction (minimal-output users must be told review needs evidence preparation). Requested review proceeds to setup using existing authorization and returns a verified clickable URL. Declined review is not offered again. Completed review requires inspection of saved decisions and requested exports, accurate reporting of accepted and undecided scope, and the reviewed CSV path when exported. If explicit minimal output excludes the evidence package required by requested browser review, resolve that conflict before dependent package creation.


Automatic acceptance in both extraction skills requires user authorization, including standing authorization already given for the current scope; do not ask again when it applies. An unattended run, extraction request, or export request alone does not establish it. Browser setup authorization does not authorize automatic acceptance, and automatically accepted values are not human-reviewed. Preserve supplied schema meaning: wording clarification may restate an explicit definition, but changes to units, categories, thresholds, evidence criteria, target concepts, populations, assay stages, or absence interpretation must be surfaced before dependent extraction. Use an already authorized choice when it covers the change; otherwise obtain the user's decision while continuing independent checks. Preserve originals and document changes in task-specific copies.

After user-authorized review/export, including applicable standing authorization, the corresponding steps generate:

- `RUN_DIR/human_review/index.html`
- `RUN_DIR/human_review/assets/*`
- `RUN_DIR/human_review/review_package.json`
- `RUN_DIR/human_review/decisions.jsonl`
- `RUN_DIR/human_review/reviewer_summary.json`
- `RUN_DIR/human_review/audit_log_*.json`
- `RUN_DIR/human_review/diagnostics_*.json`
- `OUTPUT_DIR/<stem>_reviewed.csv`

`review_input.json` uses `papers_to_table.review_input.v1`. Its optional additive `extraction_mode` is `fill_blanks` by default or `fill_and_verify` when existing-value verification is explicitly requested. Authored `proposal_id`, `evidence_id`, `cell_id`, and `created_at` are optional. The builder generates stable deterministic IDs when they are absent and validation checks uniqueness and references when they are supplied.

In `fill_blanks`, proposals against populated source cells are invalid. In `fill_and_verify`, normalized populated-cell proposals expose `is_verify_mode=true` and `existing_value`; they remain visible in review but do not overwrite the unreviewed filled CSV. Only an accepted decision changes the reviewed CSV.

The portable scaffold is fail-closed for paper identity. By default every supplied PDF must be assigned to at least one row through an explicit table `pdf_id` that resolves to a PDF stem, filename, label, or canonical identifier. Explicit many-to-one mappings (multiple rows sharing one `pdf_id` for distinct experiments, conditions, or entities in the same paper) are allowed, while table-only rows may retain a blank `pdf_id`. Unknown or unused PDF assignments fail before run artifacts are created. Positional assignment requires explicit `--allow-positional-pdf-fallback`, no explicit mappings, equal row/PDF counts, and independently verified strictly one-to-one ordering. The scaffold reports mapping mode, `mapped_rows`, `unique_mapped_pdfs`, and `unmapped_rows` plus extraction-mode-aware blank, populated, and eligible target-cell counts over PDF-mapped rows; separate source-table and table-only totals describe preserved out-of-scope rows.

The scaffold is also fail-closed for baseline authority. It recursively inspects compatible CSV/XLSX companions and stops before run creation when they contain target values missing from or conflicting with the selected template. `--authoritative-table` (plus optional `--authoritative-sheet`) identifies the approved source; `--allow-template-only` is an explicit override after independent confirmation. Protected benchmark gold tables (`table_gold.csv`, `controls/table_gold_*.csv`) and benchmark metadata files (`eval_schema.json`, `audit_report.json`, `SOURCES.md`) are excluded from companion-table baseline discovery. The generated `baseline_manifest.json` binds the effective source table to its SHA-256 and records preservation provenance. Authoring validation requires every non-empty source target value to appear byte-for-byte in the corresponding `rows[].values` entry.

Portable CSV schemas accept categorical `allowed_values` as either a JSON-array string or pipe-delimited text and normalize both to JSON arrays. Partially populated source values are preserved data, never authoring evidence or implicit semantic exemplars; metadata/context fields are not targets unless included in the schema.

Schema-driven authoring validation requires finite JSON numbers for `number` fields and exact `allowed_values` for categorical fields. `numeric_value_form` is `exact`, `range`, or `approximate`. The `calculation` reason code requires a calculation, `figure_estimate` requires page-specific figure evidence and approximate semantics, and `absence_inference` requires rationale plus structured evidence and routes to attention diagnostics.

Identical evidence signatures across different columns of the same row/PDF remain a provenance warning unless every affected proposal has an auditable `evidence_reuse` object. It has exactly four fields: `column_name`, `proposed_value`, and `rationale` must match the current proposal (including value type), and `source_excerpt` must be a nonempty verbatim substring of a page-specific `quote_text`, `table_text`, `caption_text`, or `evidence_text`. Every group member needs a distinct, non-generic rationale explaining its own value and normalization. The agent must verify direct support in the source; arbitrary substrings are not sufficient scientific justification. This lane covers shared textual support only. Do not alter accurate quotations, punctuation, source types, or evidence membership merely to change signatures.

`build_review_package.py` preserves these optional records unchanged in normalized proposals. Both validation modes reject malformed or stale records, including records outside a duplicate group; absent records or non-distinct rationales leave duplicate reuse unresolved and handoff-blocking. Other evidence/schema checks still apply. These deterministic checks validate audit-record consistency, not scientific correctness. Tests must cover legitimate shared support through build and handoff, absent/partial/malformed/stale records, generic or duplicated rationales, generated tampering behind a stale saved report, and all review-state prompt branches.

Every non-empty proposed value must have at least one structured evidence record and a value-specific rationale. Identical evidence sets across columns remain handoff-blocking unless every affected proposal supplies a valid `evidence_reuse` record binding its current column, typed value, rationale, and a verbatim source excerpt to its page-specific evidence, and the grouped rationales are distinct and non-generic. Missing, partial, or stale attestations are not accepted. Accurate quotations and evidence membership must never be altered merely to evade signature matching. Evidence is tiered for validation and UI labels:

- Tier A: `pdf_id` plus `page_number` plus quote/table/caption/evidence text maps to `direct_strong`.
- Tier B: `pdf_id` plus `page_number` plus exact/approximate bbox regions maps to `direct_strong` or `direct_weak`.
- Tier C: `pdf_id` plus `page_number` plus `source_location` and/or `reasoning` maps to `inferred_weak` and attention.
- Tier D: no structured evidence is invalid for non-empty proposed values.

Generated agent-kit evidence records use `evidence_schema_version="main_evidence"` and must emit main-compatible `source_type` values. Kit-authored text kinds such as `table_text`, `caption_text`, and `evidence_text` are preserved in a separate `authored_evidence_kind` field while normalized `source_type` maps to a main-compatible value such as `direct_quote`.

`validate_review_package.py` must validate authored and generated highlight regions for finite numeric coordinates, positive page references, nonzero area, normalized-coordinate ranges when applicable, and warnings for mixed or otherwise ambiguous coordinate conventions.

## Eval Summary Contract

Eval outputs must preserve stable per-run and comparison artifacts containing:

- explicit scored/unscored state
- `unscored_reason` when applicable
- headline content correctness metrics
- secondary metadata or overall metrics when available
- evidence metrics and anchor-validation totals
- missing-proposal and join-failure accounting
- judge failure and judge-disagreement diagnostics
- structured deterministic failure diagnostics
- compact main-app provenance passthrough needed by optimizer
- canonical proposal-status, evidence-status, review-bucket, and reason-code accounting

Dual-judge runs must preserve per-judge verdicts, request failures, unclear counts, disagreement metrics, response-mode usage, and enough detail for trust reporting.

Per-cell scored records for structured fields must preserve `deterministic_failure_kind` and `adjudication_eligible`. These fields are diagnostic only: current structured scoring remains deterministic, headline correctness metrics are unchanged by future-adjudication eligibility, and no structured judge records are emitted.

Run summaries must include the diagnostic metrics `structured_deterministic_failure_count`, `structured_adjudication_eligible_count`, `structured_adjudication_eligible_failure_rate`, and the compatibility alias `structured_adjudication_eligible_rate`.

Eval schema files (`eval_schema.json`) accept per-column `field_type`, `allowed_values`, `aliases`, `tolerance` (or `numeric_tolerance`), `complexity_tier` (`L1`–`L4b`), `grading_mode` (`deterministic`, `atomic_checklist`, `judge`), `multi_value` (boolean enabling order-insensitive set comparison across comma/semicolon/pipe/`and`-delimited items for `categorical`, `text`, and `numeric` sets while preserving internal `and` inside known phrases and coalescing contiguous numeric intervals such as `40-80; 81-82` → `40-82`; `multi_value` columns use `field_type="text"` in `schema.csv` so browser review edits accept multi-item strings), `checklist_items`, and `cell_checklists` (`row_id` → 2–4 paper-specific binary factual criteria overriding column-generic `checklist_items`). Main-app `schema.csv` files do not use an `answer_mode` column (any legacy `answer_mode` CSV column is silently ignored). Text/categorical normalization preserves Unicode scientific letters (`α`, `β`, `γ`, `μ`) and symbol-only tokens (`+`, `-`, `+/-`) without collapsing them to empty strings. `ScoredCell` carries continuous `cell_score` (`[0.0, 1.0]`) so `atomic_checklist` cells contribute smooth fractional credit to `content_correctness` (`is_correct` uses `>= 2/3` for 3+ item checklists). `L4a` claim-verdict columns use explicit `"not_addressed"` categorical verdicts rather than `"not_found"`, reserving `NOT_FOUND` strictly for missing-value abstention (`not_found_abstention` never triggers when the gold token is a declared categorical `allowed_values` member), and external CSV/XLSX loaders emit abstained `ProposalRecord`s for blank or `NOT_FOUND` target cells rather than dropping them as `missing_proposal`.

## Optimizer Candidate And Result Contract

Optimizer candidate bundles are immutable candidate-specific records. They must preserve:

- candidate id and optional parent lineage
- benchmark id, suite id, and replicate identity when applicable
- prompt bundle id
- text model id and optional vision model id
- optimizer-controlled knob values
- candidate hash

Candidate result rows must preserve:

- schema version
- experiment/study id and study type
- candidate identity and lineage
- benchmark, suite, and replicate identity when applicable
- primary, guardrail, runtime, and diagnostic metrics
- main-app run reference
- eval-output reference
- explicit scored, degraded-score, unscored, or failed state
- decision and decision reason

Optimizer reports must distinguish best raw completed candidate, eligible winner under gates, provisional winner, and recommended default when trust caveats differ.

## Schema-Version And Verification Expectations

Run bundles and evidence record streams must publish explicit schema-version fields. Downstream tools must validate the canonical supported values instead of guessing or accepting legacy unversioned bundles.

Contract verification command:

```bash
python scripts/papers_to_table.py verify-contract --run /abs/path/to/run_bundle
```

Use `--json` for machine-readable output. The verifier checks required files, JSON-schema shape, and cross-file consistency across proposals, evidence, decisions, and audit logs.

### Portable security metadata

The additive v1 authoring `resources` array contains `resource_id`, relative `path`, integer `size`, and 64-hex `sha256`. Generated review packages carry that array, `data_hashes` for normalized proposal/evidence files, and `run_content_digest` (SHA-256 of canonical sorted compact UTF-8 package JSON excluding the digest itself, review_progress and offline_pdfs). These fields establish integrity, not authority to read external paths. Downloaded `papers_to_table.agent_decisions.v1` objects require the matching `run_content_digest` and `decisions` list. Trusted import validates IDs, decisions and edited-value schema before persistence. Standalone files additionally embed `offline_pdfs` indexed by PDF ID with base64 bytes; that transport field is excluded from the digest because resources already bind PDF bytes. Output locations come only from operator arguments or contained defaults, never imported metadata.
