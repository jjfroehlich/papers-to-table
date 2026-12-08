# papers-to-table Integrated Specification

- Status: Canonical integrated spec
- Owner: System Integration
- Depends on: `architecture.md`, `contracts.md`, `ui-review-workflow.md`, `eval-and-optimizer.md`, `contracts/schemas/*.json`
- Consumed by: README, AGENTS, docs, app, eval, optimizer, tests

This file is the integrated product and system truth. Focused specs own deeper detail, but a capable coding agent should understand the whole current system from this file alone.

## 1. Product Purpose

papers-to-table is a local-first paper-to-table review app. It ingests scientific PDFs plus a structured spreadsheet and schema, generates source-linked cell proposals, supports human review in a browser UI, and exports audited workbook updates. Target fields can request technical parameters, descriptions of reported results, or claims made in a publication. Proposal evidence lets reviewers inspect where extracted information came from; the app does not evaluate whether publication claims are scientifically supported or true, which requires downstream systems outside the app.

The monorepo has three coordinated surfaces:

- Main app: extraction, review, export, and run-bundle emission.
- Eval companion: scores run bundles or external filled tables against gold data.
- Optimizer companion: orchestrates bounded candidate studies using the main app and eval.

Eval and optimizer support the main app. They do not redefine the product.

The repo also ships `skills/papers-to-table-agent-kit/` as a portable extraction and optional-review handoff for external agents. It does not run the main app, FastAPI backend, LM Studio provider path, or local extraction pipeline. The agent authors evidence-backed proposals in `RUN_DIR/extraction/review_input.json`; kit scripts validate and normalize them, write a filled CSV in `exports/` plus extraction provenance, and build a local review UI only after the user opts in.

## 2. Operating Principles

Local-only operation includes mandatory filesystem capabilities, separately approved input snapshots, digest-bound decisions and literal spreadsheet exports. See `contracts.md` for authority and artifact contracts and `eval-and-optimizer.md` for conservative judge consensus. Imported run metadata never grants filesystem access or raises processing limits. Parent-pinned reads/publication, complete output-writer accounting and verified spreadsheet/JSON pairs enforce these boundaries; interrupted pairs require regeneration from original run data. LM Studio endpoints must be validated loopback addresses; requests disable proxies and redirects.

Repo-wide requirements:

- local-first by default
- browser UI is the primary human operator surface
- JSON config is the authoritative advanced-control surface
- run bundles are the cross-tool artifact contract
- source workbooks are never mutated in place
- unknown or obsolete provider identifiers fail early and clearly
- degraded, fallback, and readiness truth must stay explicit in runtime, UI, tests, docs, specs, and artifacts
- current behavior must be reconstructible from the active spec set without reading archive material

## 3. Main-App Inputs And Outputs

Inputs:

- one table file, normally CSV or XLSX when supported by current runtime paths
- one schema file whose descriptions are extraction instructions
- one PDF directory
- one JSON config

The config controls provider selection, parser behavior, retrieval settings, prompt bundle, diagnostics, figure review, candidate selection, and default paths.

`app/config.example.json` is the checked-in template. `app/config.json` is the normal local operator config. Browser mode may leave `table_path`, `schema_path`, `pdf_dir`, and `output_dir` blank so the operator can choose them per run.

Outputs:

- one run bundle under `{output_dir}/{run_id}/`
- proposal, evidence, review, summary, diagnostic, and export artifacts
- an exported workbook copy only after explicit accepted decisions
- audit artifacts explaining what was proposed, decided, and exported

## 4. Run Modes

The browser launch form requires Check inputs before Start. Checks expose readiness, table/schema previews and blank/populated target-cell counts; PDF matching remains unknown until parsing. A successful check is invalidated by selection/config changes. Completed reviewable runs can create linked selective reruns: accepted parent values become the child baseline, and only selected pending/rejected cells are extracted using frozen PDF mappings. These runs have explicit lineage and do not mutate or resume the parent.

### 4.1 Normal Browser Review

The default workflow:

1. operator starts the local app
2. operator selects the runs directory whose existing bundles should be listed, or keeps the default `app/runs/`
3. operator chooses or confirms table, schema, PDF, and new-run output paths
4. preflight resolves inputs and checks readiness
5. extraction starts only if readiness passes
6. operator reviews proposals in the browser
7. operator accepts, edits, rejects, or confirms no data
8. export writes a new workbook and audit artifacts

Run discovery and new-run output are separate controls. The Runs panel keeps one active directory, persists the last successfully activated directory in browser storage, and scopes list refreshes and live events to that root. The Create Run output path remains an independent per-run destination. `review --runs-dir PATH` provides a launch-specific initial review root and takes precedence over saved browser state without changing run-bundle contracts.

### 4.2 Verify Mode

Verify mode supports reviewer comparison on already-filled cells. It must preserve explicit run-mode truth and must not blur into normal extraction.

### 4.3 Eval Mode

Eval mode is for leakage-aware benchmark runs. It must use an app-owned masked working copy for target cells and preserve gold/masked provenance in the run bundle. Gold target values must not be exposed to extraction prompts.

### 4.4 Headless / Agent Mode

Headless mode is a stable non-UI automation path. It must:

- run extraction from terminal inputs
- return machine-readable status
- write the same run-bundle contract as browser mode
- reject unattended export when reviewable proposals remain pending unless the caller passes explicit `--accept-all`
- record `automation_accept_all` decisions when `--accept-all` is used

Headless auto-accept is additive. It must not silently change the default human-review workflow. The Local App skill's ordinary command omits `--accept-all`; automatic acceptance requires user authorization, including standing authorization already given for the current scope. Do not ask again when it applies; an unattended extraction or export request alone does not establish it. One-off runs prefer task-specific path overrides or copied configs, with identical effective inputs for preflight and extraction. Preserve supplied schema semantics: spelling or wording clarification may not change units, categories, thresholds, evidence criteria, target concepts, populations, assay stages, or absence interpretation. Surface material changes or ambiguity before dependent extraction, use an already authorized choice when it covers the change, and otherwise obtain the user's decision while continuing independent preflight; retain original schemas/configs and document approved changes in task-specific copies.

## 5. Backend Pipeline Phases

The backend extraction pipeline is phase-separated:

1. resolve config and selected paths
2. preflight provider, input, parser, and output readiness
3. initialize provider capabilities and model residency, including structured-output negotiation
4. create the run bundle skeleton, input snapshots, config snapshot, early summaries, and diagnostics directories
5. load table and schema, classify target-cell eligibility, and create eval-mode gold/masked snapshots when needed
6. parse PDFs into normalized documents, page images, figures, captions, and diagnostics
7. match PDFs to table rows and stage unmatched PDF rows when allowed
8. generate style profiles once per column when enabled and filled cells exist, otherwise use heuristic or schema-only guidance
9. build or load a per-paper prepared retrieval index and retrieve text, table, caption, and figure-level evidence for each eligible target cell
10. produce text-model proposals through the provider adapter
11. run at most one selective recall-rescue pass when enabled and evidence-quality signals justify it
12. run optional targeted figure review for cells whose evidence triggers vision review
13. run at most one candidate-selection call when competing or weak candidates require adjudication
14. merge, normalize, validate, and filter proposal candidates deterministically
15. persist one best proposal per cell with evidence, diagnostics, and provider metadata
16. write final summaries, provider diagnostics, reviewer summaries, artifact inventory, and model cleanup results

The optimizer must not start eval until the candidate extraction run has completed proposal production, written final summaries, and left the run bundle readable from disk.

## 6. Row And PDF Matching

By default, each PDF matches at most one row. When a table contains multiple rows for the same paper disambiguated by pre-filled row-scoping columns (declared via schema `is_row_scope=true`, `matching.row_scope_columns`, or inferred conservatively from pre-filled non-target, non-metadata columns), a single PDF may match all scoped sibling rows for that paper (`matched_row_indices`), provided the score gap to the highest-scoring non-sibling runner-up still clears the ambiguity threshold. Two distinct PDFs claiming any overlapping row remain blocked as `duplicate_row_conflict`.

Matching is a distinct stage before proposal generation. It uses extracted metadata and front-matter diagnostics, preserves candidate-score breakdowns, and surfaces unmatched, ambiguous, and duplicate-row cases explicitly. Front-matter title and venue extraction uses publisher-agnostic structural rules (skipping `page_header`/`page_footer` blocks, generic masthead banners such as `Contents lists available` / `Journal homepage` / `Available online at`, ISSN lines, and bare URLs, while detecting publication venues via structural venue keywords and citation markers rather than hardcoded publisher names). DOI matching reads explicit DOI columns first and then standard DOI-shaped identifiers (after URL-decoding) in common Link/URL columns; normalization removes URL prefixes, trailing parser punctuation, and generic preprint/repository version suffixes (`vN`, `.vN`, `/vN`) plus Crossref component suffixes (`.0XX`, `.gXXX`, `.sXXX`, `.tXXX`) before equality comparison. An exact DOI keeps its weighted score but does not receive the automatic `0.95` identifier floor when an available extracted title sharply contradicts that row (`Jaccard < 0.40` and shorter-title containment `< 0.60`), allowing a strong title candidate to win without hiding the identifier conflict in diagnostics. Title scoring records both symmetric token Jaccard similarity and shorter-title containment. In addition to exact titles, a clear candidate receives the high-confidence title floor when both titles contain at least six distinct normalized tokens and either Jaccard similarity is at least `0.85` or shorter-title containment is at least `0.90`. This bounded lane covers parser truncation and minor preprint-to-publication title changes without bypassing runner-up ambiguity checks.

If a PDF does not match an existing row, the normal browser workflow stages a new row from extracted paper metadata when available and generates proposals for schema-defined target cells. The materialized result carries `staged_new_row=true`; matching summaries count it under both `unmatched` and `staged_new_rows`, exclude it from the existing-row `matched` count, and retain it in `matching/unmatched.json` with its staged row index and unblocked extraction state. Ambiguous and duplicate-row conflicts remain blocked or diagnostic rather than silently coerced.

Verify/evaluation eligibility includes required metadata columns only when explicitly present in the supplied schema; normal blank filling excludes those matching fields. Explicit row-scoping columns (`is_row_scope=true` or `matching.row_scope_columns`) are excluded from target extraction and preserved unmasked in `eval_mode` so scoped rows remain disambiguated without target-answer leakage.

Metadata extraction has its own lane. Parser-first metadata truth, ambiguity, source, and failure attribution must remain visible in matching artifacts and downstream summaries.

## 7. Retrieval And Extraction

Extraction is schema-first. Column name, description, optional type metadata, row context, and paper metadata define what reported information should be extracted.

Current defaults:

- retrieval mode: `hybrid` (legacy `"hybrid_experimental"` alias accepted)
- retrieval top-k: `12`
- retrieval neighbor-window cap (`retrieval.max_neighbor_chunks`): `4` (expanded in rank order, skipping bare heading stubs)
- recall rescue: disabled by default (`retrieval.recall_rescue_max_cells_per_paper: 2` cap when enabled; verbatim-anchored closed-world `inferred_strong` answers are excluded from recall-rescue triggers)
- whole-document mode: disabled by default
- style-profile generation mode (`style_profiles.generation_mode`): deterministic zero-LLM `heuristic` (columns with `0` pre-filled values return `None` and inject no style block)
- extraction rationale mode (`extraction.rationale_mode`): `all_proposals` by default (`weak_only` and `disabled` optional for speed ablations)
- concise-value / target-vs-topic guard (`extraction.concise_value_guard_enabled`): `true` by default
- lazy on-demand page rendering (`parser.lazy_page_rendering`): `true` by default (defers rasterizing full PDF page PNGs during parse; `ensure_page_artifact()` / `get_page_image_path()` and vision full-page fallbacks materialize only requested pages on demand while preserving figure-crop extraction)
- default text & vision model in config example: `qwen/qwen3.8-27b` (`load_context_length: 16384`; `google/gemma-4-26b-a4b` recommended for fast 24 GB dev-checks, `google/gemma-4-e4b` documented for low-VRAM `<16 GB` setups)

Retrieval should remain row-aware and column-aware rather than defaulting to whole-document prompts. When multiple rows map to the same PDF, pre-filled non-metadata columns that distinguish sibling rows are auto-detected (in addition to optional explicit `is_row_scope=true` / `matching.row_scope_columns` declarations) on the extraction DataFrame so target columns never leak in `eval_mode`. When pre-filled row-scoping context (`row_scope_context`) is present for a row, leakage-safe scoping key-value pairs are appended to the per-cell retrieval query and forwarded into extraction prompts alongside the target column (after the per-paper metadata prefix to preserve KV-cache reuse across cells of the same paper). Whole-document and recall-rescue paths are bounded configured modes and must remain explicit in artifacts. Prompt passage assembly prioritizes primary retrieved chunks ahead of neighbor chunks before sorting by `(page_number, reading_order)`, preventing early-page neighbor expansion from truncating high-scoring late-page passages. Default text-extraction user prompts place static instructions and per-paper row context—including `Title`, `Authors`, `Publication Year`, a compact `Section Outline` (headings + table/figure inventory), and `Abstract` (capped at `1,800` chars)—inside `$row_block` ahead of per-column target fields to maximize local KV-cache prefix reuse across cells of the same paper while giving every cell whole-paper orientation without stealing retrieval slots.

Schema rows (`schema.csv` or embedded `Schema` worksheet) support optional `field_type`, `allowed_values` (pipe-delimited such as `yes|no` or JSON array), and `is_row_scope` (`true`/`false`); any legacy `answer_mode` CSV column is silently ignored. Extraction uses one canonical prompt bundle (`prompt_bundles/default/`, with `prompt.bundle_path` supported for custom Optimizer experiments) and one universal schema-driven prompt: `proposed_value` defaults to compact table-cell values and expands to 1–3 information-dense factual sentences when `column_name` or `description` asks for a summary, claim, mechanism, protocol, comparison, limitation, recommendation, or explanation (`max_tokens=4096` for `text` fields, `2048` for structured fields). The universal prompt enforces **present-study vs. prior-work attribution** (never reporting cited background statements as this study's finding), **multi-quote grounding** (`2–3` verbatim `direct_quote` items in `quotes[]` when distinct pillars come from different sentences or sections), **open-world missingness** (`proposed_value=null`, `state='unclear'` when a parameter is unmeasured, an asked-for recommendation/limitation is absent, or the governing Methods/section is omitted from the PDF), **explicit closed-world schema absence rules** (`no`, `none`, `0`, or `not_addressed` with `state='inferred'` and `source_type='inferred_reasoning'` quoting the governing protocol/figure/scope passage when that section is present in the paper without the target item), and **grounded derived calculations** (`state='inferred'`, `source_type='calculation'`, explicit `calculation` formula, and verbatim quotes of every operand when a requested ratio, percentage, difference, or count follows directly from values reported in the paper). Verbatim quotes on `inferred_reasoning` and `calculation` evidence records still run PDF highlight anchoring while preserving their `inferred_reasoning`/`calculation` `source_type`. The post-extraction concise-value guard deterministically normalizes explicit abstention phrases (`"Not reported"`, `"Not stated"`, `"Not mentioned"`, etc., unless listed in `allowed_values`) to `unclear` (`abstention_phrase_normalized`) and rejects sentence-style meta-commentary prose leakage on structured (`number`/`boolean`/`categorical`) fields (`prose_value_guard_triggered`).

Parser and retrieval chunk typing reclassify page 1–2 abstract paragraphs following `Abstract`/`Summary` headings (or starting with `Abstract`) as `abstract` blocks/chunks so evidence-aware reranking demotes broad abstract passages consistently, while excluding ultra-short bare `section` heading stubs (`<40` chars without digits) from BM25 candidate scoring while preserving them for `section_context` and reading order.

Retrieval persists a prepared per-paper/per-run index under `retrieval/_indexes/` and reuses it across cells with the same document, retrieval mode, caption/table inclusion policy, and typed scoring context. Each prepared index carries schema version, document fingerprint, PDF id, retrieval mode, caption/table policy, typed scoring context, source-grounded chunks, candidate chunks, chunk counts, and lexical scoring metadata. Disk loads must reject mismatched document fingerprints, mode, inclusion policy, or typed scoring context and rebuild rather than silently using stale indexes. Per-cell and per-run diagnostics report whether the index source was `built`, `disk`, or `memory`, along with index path, schema tag, load/build time, and load error if a stale or invalid index was ignored.

Retrieval chunks keep separate source-preserving `display_text` and contextual `retrieval_text`. Large Markdown `table_region` blocks (`>=900` chars with `>8` data rows) are deterministically split into compact header-bound subtable chunks (`8` rows per chunk) that preserve the table caption/preamble, exact Markdown header/separator lines, and original `source_block_id` / `page_number` / `bbox` so BM25 length normalization does not bury multi-kilobyte tables. Section tracking maintains a domain-general 2-level hierarchy (e.g., `"Experiment 2 > Participants"`, `"2. Experimental procedure > 2.1. Tensile testing"`) so inner subsections under enumerated scopes (`Experiment N`, `Study N`, `Cohort N`, `Case N`, etc.) retain their parent scope in `section_context` and `retrieval_text`. Current retrieval scoring text canonically prepends conservative typed markers for chunk type, section context, existing figure references, and table-region status. Page-number tokens are deliberately excluded from scoring text. Extraction prompt passage headers may also expose typed orientation metadata such as section, figure reference, and table marker while the passage body remains source text that reviewers can audit. This typed scoring behavior is part of the main app, not an operator config flag.

After lexical or hybrid scoring and before top-k selection, current retrieval applies a canonical, uniform evidence-aware reranking pass across all fields (with no task-type slot-stealing). The reranker is additive, deterministic, and domain-general: count-like queries expand only with domain-general count terms, numeric queries receive small boosts for numeric values and table chunks, visual/figure queries receive small boosts for caption/figure chunks, identifier/method queries receive small boosts for acronym/hyphenated/digit-bearing source identifiers, References/Bibliography/Acknowledgments/backmatter chunks receive a universal `-0.08` demotion, and broad `abstract`/`section` chunks receive a small demotion (`-0.02`, since the Abstract and Section Outline are already in the shared paper prefix). This is main-app behavior, not a durable operator config flag. Retrieval policy and run stats expose `rerank_profile=evidence_aware_v1`, rerank time, and the count of changed top-k positions so optimizer reports can separate retrieval behavior from model behavior. Isolated parser staging uses Windows extended-length paths (`\\?\` via `native_path()`), compact `.p-` temp prefixes, and `ResourceLimits.render_pixels = 48_000_000` (48 MP) to admit wide journal pages safely while blocking raster bombs; PDF front-matter title matching skips sidebar metadata headings (`Editor:`, `Academic Editor:`, `Edited by:`, `Citation:`, etc.).

The app persists one best proposal per eligible target cell. It should prefer `proposal_status=unresolved` over weak guessing when current-paper evidence is not strong enough.

Style profiles may improve output format from existing filled cells, but they are formatting aids, not semantic labels or hidden row-level answer leakage. Eval mode must avoid target-answer leakage.

## 8. Provider Policy And Structured Output

The default live local provider path is LM Studio.

- Config token: `lm_studio`
- Operator label: `LM Studio`
- Locality: `local` unless configured otherwise

Provider readiness must distinguish provider reachability, model availability, model load failures, negotiated structured-output mode, degraded fallback, extraction-contract validity, and model-management diagnostics.

The bounded structured-output recovery ladder is:

1. `json_schema`
2. `json_object`
3. prompt-only JSON with app-side parsing when explicitly allowed

Prompt-only fallback is degraded and must be recorded as such. If no compatible validated path exists, the run must fail or emit explicit cell-level failures rather than silently treating unstructured output as successful.

LM Studio is treated as one shared local server unless configured otherwise. Load, unload, structured-output probes, text completions, vision completions, and eval judge completions acquire the shared lock by default. Structured-output readiness probes use `max_tokens=512` so reasoning-capable or verbose local models do not truncate the probe payload. Timeout, lock, model-management, and classified operational failure diagnostics must be persisted.

During `ensure_model_availability`, requested text and vision model IDs are merged by retaining the maximum non-`None` required load context per `model_id` (so unified multimodal setups where `vision_model_id == text_model_id` and `vision_load_context_length` is unset never overwrite `text_load_context_length` or keep an undersized instance resident alongside a fresh larger instance), and `_plan_model_unloads` unloads any duplicate loaded instances beyond the single chosen compatible instance. When loading a model sequentially (`max_concurrent_requests == 1`) with `provider.prefer_lms_cli_gpu_max: true` (the default; overridable in JSON config, disabled by `PAPERS_TO_TABLE_LMS_CLI_GPU_MAX=0`, and bypassed when a custom or mocked HTTP transport is active in tests), the provider discovers `lms` via `PATH` or `~/.lmstudio/bin/lms(.exe)` and prefers `lms load <model_id> --gpu max --parallel 1 -y [--context-length <ctx>]`, recording `f"{role}_model_load"` in `provider_diagnostics.json` alongside model-management events and falling back cleanly to `POST /api/v1/models/load` if `lms` is unavailable or returns non-zero.

Model request profiles (`app/backend/src/backend/app/model_profiles/default_profiles.json`) default factual structured extraction to deterministic sampling (`temperature: 0.0`) and minimal/non-thinking execution (`reasoning_effort: "none"` for Gemma, Qwen, and Ministral reasoning families; `reasoning_effort: "low"` for `thinkingmachines/inkling-2-mini`, which rejects `"none"` server-side; and `chat_template_kwargs_defaults.enable_thinking: false` for Qwen and Inkling) to control replicate variance and latency. Operators may override sampling and `reasoning_effort` (`"none" | "low" | "medium" | "high"`) per model via `provider.text_model` / `provider.vision_model` in JSON config. Because the extraction `json_schema` types `proposed_value` as `["string", "null"]`, `_build_field_contract` in `extraction/prompts.py` explicitly instructs models to emit `SchemaFieldType.number` values as quoted JSON strings (e.g., `"42.5"`, not bare unquoted numbers) so grammar-constrained decoding never forces numeric answers to `null`.

During LM Studio model readiness checks (`GET /api/v1/models`), the provider extracts and normalizes model provenance—`quantization` (normalizing `{"name": "Q4_K_M", ...}` dicts or strings to canonical quantization tags), `model_file_basename` (safe basename only from `selected_variant`/`selectedVariant`/`path`, never persisting machine-local full paths), `params_string`, `size_bytes`, and `architecture`—and propagates `provider_text_model_quantization`, `provider_text_model_file`, `provider_text_model_params`, `provider_text_model_size_bytes`, and `provider_vision_model_quantization` into `diagnostics/provider_model_management.json`, `run.json`, `summaries/run_summary.json`, and `summaries/reviewer_summary.json`.

Operational failure classifications should distinguish client disconnect, channel error, model-load canceled, timeout, model unavailable, and load/unload conflict-like failures when observable.

## 9. Figure Review And Candidate Selection

The main path is text/table/caption extraction. Vision is optional supplemental evidence.

Figure review requirements:

- persisted retrieval figure chunks are whole-figure chunks only
- vision is targeted and evidence-gated, not blanket page analysis
- direct figure context alone is not enough to call vision when strong non-visual text evidence exists; `figure_review.skip_when_strong_text_evidence` defaults to `true`, skipping figure review when `state == "found"`, `support == "direct_evidence"`, a non-empty value is present, and the column is not explicitly visual (and restricting numeric-conflict triggers to multi-quote numeric disagreements on numeric-like columns rather than digits appearing inside a single quote)
- the app may inspect a crop, full-page fallback, or planner-preferred full page
- planner responses must satisfy the planner schema; missing or mistyped fields cannot silently suppress vision. Invalid planner output records failure and falls back to the bounded heuristic shortlist
- prompt-only vision responses may be repaired for recoverable schema issues
- a figure response proposing a value must place the extracted answer in `proposed_value`; empty-text figure rescue runs through `apply_concise_value_guard` so abstention phrases (`"Not reported"`, `"N/A"`) are not promoted, and per-run vision caching reuses structured results for identical `(pdf_id, figure_id, image_source, column_name, column_description)` queries with `cache_hit: true` diagnostics
- figure evidence sanitizes placeholder descriptions (such as `"Not applicable"` / `"N/A"`) before storing `quote_text`, falling back to `caption_text` when available, and text/recovered quote anchoring backfills `page_number` from matched blocks, figure captions, or retrieval chunks when the model omits `page`
- diagnostics record actual calls, retries, image source, fallback reason, repair status, failure/suppression reason, no-hit outcomes, dropped result states, accepted figure hits, planner skip reasons, and per-run ROI rollups

Candidate selection is optional and bounded to one selector call per cell by default. Candidate sources are generic: first-pass text, rescued text, evidence recovery, and figure review. Figure candidates may support or compete with text candidates, but must directly answer the cell request before overriding strong text evidence. If text and figure conflict without a clear winner, selection should keep stronger text evidence or return unresolved.

## 10. Review And Export Semantics

Review safety includes proposal-scoped drafts, typed editors, guarded mutations, audit-preserving action undo, and search-aware selection. Evidence match labels describe source anchoring rather than answer correctness. Export previews and final export share effective decision resolution and are revision-bound. See `ui-review-workflow.md` for operator behavior and `contracts.md` for action and lineage records.

Valid explicit review outcomes:

- accepted
- accepted with edit
- confirmed no data
- rejected

Decision sources for new artifacts:

- `human_individual`
- `human_bulk_accept`
- `human_bulk_selection`
- `automation_accept_all`

Legacy `human_reviewer` remains readable for backward compatibility.

The default browser review viewport is a compact review bar plus three-panel workspace: proposal queue, proposal detail/decision controls, and evidence/PDF inspection. The center pane leads with a centered, visually distinct pale-grey Field context card that reads as non-interactive, followed by Value and Evidence. Separate collapsed Details and Diagnostics disclosures sit below Evidence; their compact uppercase headers match the other center-pane section labels and place a clear state triangle immediately beside the label. Details contains field description and paper metadata. Diagnostics retains muted review, proposal, evidence, and reason-code flags, then shows only reviewer-relevant exceptions: competing or unclear candidates with readable source names, Selection ambiguity or failure, exceptional Retrieval outcomes or nonstandard evidence routes, and Metadata conflicts or failure. Redundant evidence-item counts, routine single-candidate selection, normal zero counts, raw diagnostic tokens, provider timings, raw model responses, internal queries, and figure-planning details are excluded from the primary surface. Both disclosures retain their open or closed state while navigating between proposals, and neither repeats the proposed value or rationale. Decision controls are horizontally centered at the bottom of the center pane. Run-level diagnostics remain secondary and opened intentionally.

In queue and table modes, a plain click selects one proposal, Ctrl/Command-click toggles proposals, and Shift-click selects the contiguous list range or proposal-containing table rectangle from the last anchor. Table mode also supports primary-button drag selection across a rectangle, selecting only proposal-backed cells inside it. An explicit selection bar applies Accept, Reject, or Confirm no data only after confirmation. Reviewed proposals are skipped by default and are replaced only after the reviewer checks the replacement control.

Figure-derived and quote-plus-page fallback flags remain provenance, not standalone warning categories in review. Weak evidence still produces a warning; run-level fallback counts remain visible.

Review shortcuts use spatially related controls: `A` or left arrow and `D` or right arrow move between proposals; `W` or up arrow accepts and `S` or down arrow rejects; Ctrl/Command plus left or right arrow switches evidence; and `E` focuses the edit control. Shift is reserved for range/rectangle selection. Shortcuts never fire while the operator is typing in a form control.

The Run tab exposes a Runs-directory selector above the run list. Manual paths and the local native folder chooser must resolve to an existing allowed directory before activation. The chooser uses Tk on Windows and other supported graphical systems and the Finder chooser through `osascript` on macOS; when a chooser is unavailable, the inline error directs the operator to manual path entry. Cancellation or validation failure preserves the current root. Switching roots clears the selected run and reconnects run listing and live updates; review, decisions, evidence, abort, and export remain bound to each run's recorded `output_dir`.

The selected-run detail exposes **Start human review** only for `completed` and `completed_with_warnings` runs. It enters the same gated review workspace as the top-level Review tab and does not create or mutate a run bundle.

Export writes a new workbook and audit artifacts. Export includes only accepted and accepted-with-edit changes. The source workbook is never mutated in place.

## 11. Run Bundle And Shared Contracts

The run bundle rooted at `{output_dir}/{run_id}/` is the stable artifact contract consumed from files alone.

Current canonical artifact tags:

- `run.json.artifact_schema_version`: `main_run_bundle`
- evidence records' `evidence_schema_version`: `main_evidence`

These are stable current-contract identifiers, not semver-style compatibility channels. Active producers must write the canonical tags. Active consumers and verification tools must reject missing, old `.v2`, or unknown artifact tags clearly instead of accepting legacy bundles by default.

Stable categories include:

- inputs
- style profiles
- parsed artifacts
- matching artifacts
- retrieval artifacts
- proposals
- evidence
- review decisions
- summaries
- diagnostics
- exports

Stable join identity:

- `row_id`
- `column_name`
- `cell_id`

Proposal/evidence semantics are canonical-only: `proposal_status`, `evidence_status`, derived/validated `review_bucket`, and `reason_codes`. Legacy persisted `state` and `support` fields are not part of new proposal records.

Machine-readable schemas live under `specs/contracts/schemas/` and are consumed by:

```bash
python scripts/papers_to_table.py verify-contract --run /abs/path/to/run_bundle
```

### 11.1 Portable Agent-Kit Review Contract

The portable agent kit owns a separate authoring contract for external agents. One task uses `OUTPUT_DIR`, with final CSVs at its root and run provenance under `OUTPUT_DIR/runs/RUN_ID/`. The only authored control artifact is `RUN_DIR/extraction/review_input.json`; it references PDFs, source tables, and schemas by path instead of copying them into the run.

The default build writes `RUN_DIR/exports/<requested_or_dataset>_filled.csv` (and, when `--output-dir OUTPUT_DIR` is supplied, also publishes `OUTPUT_DIR/<requested_or_dataset>_filled.csv`) together with:

- `OUTPUT_DIR/<requested_or_dataset>_filled.csv`
- `RUN_DIR/extraction/proposals.jsonl`
- `RUN_DIR/extraction/evidence.jsonl`
- `RUN_DIR/extraction/validation_report.json`
- `RUN_DIR/extraction/extraction_summary.json`

The filled CSV contains unreviewed agent proposals alongside any preserved existing values. Ordinary evidence-backed extraction requires `finalize_extraction_handoff.py` to validate required artifacts, the saved report, and current authoring/generated provenance. Explicit minimal-output requests (`CSV only` or `skip evidence`) instead require the requested deliverables and table/schema/scope checks, with provenance omission disclosed; they do not require a full package or its checker. Source grounding is still required. Blockers may be reported without claiming completion.

Review state controls handoff: undecided review ends with `Do you want to review the results in the browser interface?`; requested review uses existing authorization to set up and verify a clickable URL; declined or completed review is not offered again. Completed review is reported only after inspecting saved decisions and requested exports. The checker's `--review-state` records this choice and suppresses the prompt for non-undecided states; it does not verify browser setup or human review. Resolve conflicting minimal-output and browser-review requests before dependent evidence-package creation. Detailed state contracts are in `contracts.md`. The portable skill root retains baseline authority, preservation, evidence requirements, authorization, and the completion-state table. Workflow-selected references carry the authoring JSON example, shared-evidence record mechanics, and browser/export procedures; they are read only as needed. Automatic acceptance uses the same authorization rule as the Local App skill, including applicable standing authorization; unattended execution alone does not authorize it or make results human-reviewed.

When requested, `launch_review_servers.py` builds `RUN_DIR/human_review/`, starts and probes detached localhost servers, and returns exact URLs ending in `/human_review/index.html`. Applied decisions write `OUTPUT_DIR/<stem>_reviewed.csv`; only accepted and accepted-with-edit values populate that file.

Where the portable package exposes equivalent proposal, evidence, row, and column data, its review UI follows the main review interaction, including explicit Ctrl/Command and Shift multi-selection, guarded bulk decisions, nearest-pending focus retention after a confirmed multi-selection action, stable source group ordering and collapsed/expanded state across decision refreshes, exclusion of collapsed-group proposals from automatic navigation, Field-before-Value hierarchy, persistent Details and exception-oriented Diagnostics disclosures, centered controls, and the same spatial proposal/evidence keyboard shortcuts. Portable-only static-download and localhost-writeback behavior remains intact. A loaded PDF document is paired with its `pdf_id`, and page rendering is deferred and cancelled during paper switches so a destroyed PDF.js document cannot be reused.

`review_input.json` uses `papers_to_table.review_input.v1`. The additive `extraction_mode` defaults to `fill_blanks`; explicitly requested existing-value audits use `fill_and_verify`. `proposal_id`, `evidence_id`, `cell_id`, and `created_at` are optional authoring fields. When absent, `build_review_package.py` generates stable deterministic IDs; when present, validation checks uniqueness and references.

Default blank filling rejects proposals against populated cells. Verify-mode proposals expose the recorded existing value in review and cannot change the unreviewed filled CSV; only an accepted decision updates the reviewed CSV. Validation enforces schema number/category contracts and derivation requirements for calculations, figure estimates, and absence inference while retaining the v1 contract identifier.

Before portable extraction, agents audit target-cell occupancy and explicitly match PDFs to rows from publication identity using DOI, normalized title, authors, and year (passing either `--pdf-map` `{row_id: pdf_id}` JSON plus optional `--output-table-name` to keep read-only templates untouched, or an explicit `pdf_id` column). The scaffold requires every supplied PDF to map to at least one row through `pdf_id` (allowing multiple rows to share a `pdf_id` for multi-experiment/condition papers), permits table-only rows with no PDF, and fails before writing run artifacts for unused or unknown PDF mappings (or duplicate mappings under positional fallback). Positional mapping is an explicit fallback only for datasets with no explicit mappings, equal row/PDF counts, and independently verified ordering. Scaffold output reports mapping mode and mapped/table-only rows together with total, blank, populated, and extraction-mode-eligible target-cell counts over PDF-mapped rows; source-table and table-only target-cell totals describe preserved rows outside extraction scope.

Before counting blanks, the portable scaffold recursively assesses compatible companion CSV/XLSX tables for target values absent from or conflicting with the selected template. Such candidates fail before run creation unless the operator selects an authoritative table explicitly or confirms a template-only override. Protected benchmark gold is excluded. An explicit authoritative source is merged into a run-local baseline without changing row order or metadata, and `baseline_manifest.json` records source paths, hashes, candidate assessments, and preservation counts. Validation rejects a changed baseline hash or any non-empty source target value omitted or altered in `rows[].values`, ensuring pre-existing values remain visible in review. Mixed outputs distinguish preserved pre-existing human-reviewed cells from unreviewed agent proposals.

Existing values in partially populated tables are preserved data rather than evidence or semantic exemplars. Metadata/context columns remain outside extraction unless the schema declares them as targets. Portable CSV schemas normalize both JSON-array and pipe-delimited `allowed_values` encodings.

Every non-empty proposed value must carry at least one structured Tier A/B/C evidence record and a concise value-specific rationale. Strong direct evidence requires `pdf_id`, `page_number`, and quote/table/caption/evidence text, exact/approximate bbox regions, or `figure_ref` plus `caption_text`. Page-plus-reasoning evidence remains reviewable but is visibly labeled weak/attention. Region-bearing evidence must validate finite numeric coordinates, positive pages, nonzero area, normalized-coordinate ranges when applicable, and emit warnings for ambiguous coordinate conventions. Generic rationales and unjustified evidence reuse are handoff-blocking provenance warnings. Legitimate shared textual support uses per-proposal `evidence_reuse` records binding the current column, typed value, rationale, and a verbatim supporting excerpt. Both validation modes recognize this additive v1 record, reject malformed/stale records, and require distinct value-specific rationales across the group; normalization preserves the audit record. See `contracts.md` for exact fields and checks. Never change accurate quotations or other evidence solely to evade signatures. Structural validation does not prove scientific support. Legitimate identical-evidence reuse requires a valid proposal-level `evidence_reuse` attestation that binds the current column, typed value, rationale, and a verbatim source excerpt to page-specific evidence; every proposal in the group must attest, and its rationale must be distinct and non-generic. Accurate source text and evidence membership must not be changed to manufacture a different signature.

The kit's generated evidence stream uses the canonical `main_evidence` tag plus main-compatible `source_type` values so downstream audit tooling can reuse evidence semantics. Kit-specific text evidence kinds are preserved separately in `authored_evidence_kind`. The generated bundle is not a main-app run bundle unless an optional later `main_compat/` export is explicitly generated and validated.

## 12. Eval Companion

Eval is CLI-first and file-driven. It reads run bundles or external filled tables, scores against gold data, keeps correctness and evidence metrics separate, preserves dual-judge details, and writes stable output artifacts under the caller's output directory.

Eval phases:

1. load and validate run bundle or external table plus gold data
2. join proposals to gold cells by stable row and column identity
3. resolve canonical field types from proposal metadata, eval schema, or inference
4. score structured fields and explicit deterministic text overrides
5. record structured deterministic failure diagnostics without changing structured correctness
6. collect judge-backed text cells, including normalized exact matches by default
7. execute judging in judge-major batches grouped by judge label, provider, model, and settings
8. merge per-judge verdicts back into scored cells
9. aggregate metrics, evidence audits, comparison rows, and output artifacts

Dual-judge runs must preserve per-judge verdicts and disagreement metrics instead of collapsing uncertainty away. Judge consensus is unversioned: a single decisive judge resolves cells for fast local dev runs, while 2+ judges require distinct model identities and unanimous agreement for final/holdout benchmark panels.

Eval accepts canonical field types `boolean`, `categorical`, `numeric`, and `text`, with aliases such as `bool`, `enum`, `number`, and `free_text`. Unknown field types fail early. Schema columns may optionally declare `complexity_tier` (`L1`, `L2`, `L3`, `L4a`, `L4b`), `grading_mode` (`deterministic`, `atomic_checklist`, `judge`), `multi_value` (order-insensitive set matching across comma/semicolon/conjunction-separated items for `categorical`, `text`, or `numeric` sets), `checklist_items`, and per-row `cell_checklists` (`row_id` → paper-specific binary `YES`/`NO` items). Deterministic `text` fields honor configured `aliases` and canonicalize `Figure X` ↔ `Fig. X`; numeric normalization strips common scientific units/percent signs, scale words (`thousand`, `million`, `billion`), `point ± spread` suffixes, and labeled dispersion parentheticals (`(IQR, ...)` / `(SD, ...)`); and explicit gold `NOT_FOUND` sentinels are scored deterministically as abstention calibration (`is_gold_not_found=true`, 0 judge calls, also honoring categorical `not_found` verdict aliases). Run summaries report reviewer-oriented metrics (`selective_precision`, `abstention_rate`, `evidence_grounding_precision`, `not_found_precision`/`recall`/`f1`, `false_answer_rate_on_not_found`, `correct_grounded_cells_per_minute`, `accuracy_by_complexity_tier`, and `checklist_score_mean`), and `paper-eval generate-controls` produces deterministic `within_paper_distractor` and `numeric_perturbation` negative-control tables. Inference prioritizes allowed values, then numeric parsing, then clear boolean vocabulary; bare `0`/`1` numeric pairs must not infer boolean. Structured fields remain deterministic-only, but scored structured cells preserve `deterministic_failure_kind` and `adjudication_eligible` diagnostics plus aggregate structured-failure counts. Structured LLM adjudication is deferred unless normal eval diagnostics show that likely deterministic false negatives materially affect benchmark interpretation.

Eval join diagnostics distinguish true target-cell join failures from proposals for intentionally excluded metadata columns. A proposal for a schema-excluded or otherwise unscored column is emitted as `excluded_proposal`, counted in `excluded_proposal_count`, and listed in `excluded_proposal_diagnostics`; it must not increment `join_failure_count` or true `unmatched_proposal_count`. Non-excluded proposals without matching gold cells remain `unmatched_proposal` join failures.

## 13. Optimizer Companion

Optimizer is orchestration-only. It loads explicit candidate bundles and search spaces, launches main-app and eval runs, distinguishes compare and optimize workflows, and reports raw winners separately from recommended defaults when trust caveats differ.

Canonical execution is:

```text
candidate x suite x benchmark x replicate
```

One-benchmark suites are supported. `smoke`, `dev`, and `holdout` are convenience aliases that resolve into explicit suites.

Optimizer phases:

1. resolve study preset, suite, benchmarks, replicates, candidates, and search space
2. materialize candidate bundle and resolved app config overlay
3. launch main app in headless/eval mode
4. validate completed run-bundle artifacts
5. launch eval against the completed run bundle
6. validate eval summary artifacts
7. write candidate result rows
8. aggregate replicate, benchmark, suite, and study summaries
9. rank raw winners, apply trust caveats, and write reports, plots, and recommendation metadata

Optimizer is sequential by default. Future parallel mode must be explicit and preserve local provider locking and model-residency safety.

Canonical model comparisons score completed external-agent tables (and Agent Kit run packages via `--agent-kit-run`, validating quote anchors against PDF page text via `fitz`, `pypdf`, or `pypdfium2`) plus gold-derived positive and negative controls through the same Eval path as local candidates. External systems and controls remain visible in comparison rows and replicate distributions but are excluded from winner selection, recommended-default rationale, and benchmark-best plots. Replicate-distribution boxplots show each candidate mean as a compact numeric label above that candidate's highest plotted observation, with enough automatic y-axis headroom to avoid clipping. For the bounded `content_correctness`/`correctness` replicate distribution, the report boxplot uses a lower y-axis bound of zero while retaining automatic upper scaling. Optimizer also provides a programmatic publication-grade documentation plot generator (`paper-optimizer docs-plots`, backed by `publication_plots.py` and `scripts/render_9dataset_release_plots.py`) that outputs dual raster (`PNG`/`JPG`) and editable vector (`SVG`) figures in the minimalist steel-blue/neutral-gray docs style (grouped boxplots with optional hero bar underlay, truthful `domain` vs. `benchmark` vs. `replicate` point labels, failed/stalled-candidate slots, collision-avoiding direct-labeled score-vs-runtime scatters, multi-domain benchmark breakdowns, domain-by-system heatmaps, and `L1`–`L4b` difficulty-tier charts) without requiring manual Illustrator post-processing, plus a deterministic paired cell-diff tool (`paper-optimizer diff`, backed by `diff.py`) that compares baseline vs. candidate runs cell-by-cell (`wins`, `losses`, `ties`, exact sign-test p-value, per-benchmark deltas, and guardrail violations) to emit machine-readable `keep`/`tie`/`reject` decisions for iterative and automated optimization loops.


## 14. Benchmark Datasets

The canonical curated benchmark corpus lives at repository root under `benchmark_datasets/` (`9` datasets, `57` PDFs, `64` rows, `666` target cells across `7` scientific and engineering domains: `579` deterministic `L1`–`L4a` [`(a)`–`(d)` structured fields, `86.9%`] + `87` `L4b` [`(e)` claim synthesis] `atomic_checklist` cells [`13.1%`]), split into strictly disjoint `DEV` (`393` cells across `31` PDFs: `345` deterministic + `48` `L4b` [`12.2%`]) and `HOLDOUT` (`273` cells across `26` PDFs: `234` deterministic + `39` `L4b` [`14.3%`]) partitions in `tools/optimizer/configs/benchmark_suites.json`:

Active `DEV` datasets:

- `covid19_ct_cohorts` (`8` PDFs, `88` cells: `80` deterministic + `8` `L4b`)
- `multi_experiment_claims` (`5` PDFs, `10` scoped rows, `80` cells: `60` deterministic + `20` `L4b`)
- `materials_mechanical_alloys` (`8` PDFs, `10` scoped rows, `110` cells: `100` deterministic + `10` `L4b`)
- `genome_editing_tools` (`5` PDFs, `55` cells: `50` deterministic + `5` `L4b`)
- `massively_parallel_reporter_assays` (`5` PDFs, `60` cells: `55` deterministic + `5` `L4b`)

Active `HOLDOUT` datasets:

- `road_ecology_crossings` (`8` PDFs, `80` cells: `64` deterministic + `16` `L4b`)
- `electrochemical_energy_storage` (`8` PDFs, `88` cells: `80` deterministic + `8` `L4b`)
- `spatial_transcriptomics` (`5` PDFs, `55` cells: `45` deterministic + `10` `L4b`)
- `single_cell_transcriptomics` (`5` PDFs, `50` cells: `45` deterministic + `5` `L4b`)

Each active dataset exposes app-facing inputs through `table_template.csv` and `schema.csv`, source PDFs under `pdfs/`, human-curated answers in `table_gold.csv`, rubric/tolerance metadata in `eval_schema.json`, provenance in `SOURCES.md`, CPU audit metrics in `audit_report.json`, and generated negative controls in `controls/`. `scripts/audit_benchmarks.py` enforces `schema.csv` ↔ `eval_schema.json` field-type/allowed-values symmetry, row-matching integrity, positive/negative control separation, and the 3-model Frontier Oracle Ceiling Gate (`>= 95%` union accuracy across `ext_codex`, `ext_kitchin`, and `ext_agentkit`).

External comparison outputs and gold-derived control tables live under `benchmark_datasets/data/`. The canonical controls include the gold positive control, a weak within-cell word-order shuffle, and a strong cross-field value derangement. Negative controls preserve headers, row identity, metadata, and the target blank/non-empty mask; their checked-in tables are generated deterministically from the active templates and gold tables, with source hashes, seeds, and change counts recorded in generation manifests. Failed external workflow attempts without complete filled tables may be documented, but they must not be assigned fabricated scores or registered as scored external results.

## 15. Command Surface

Primary wrapper commands:

- `python scripts/papers_to_table.py install`
- `python scripts/papers_to_table.py update`
- `python scripts/papers_to_table.py doctor`
- `python scripts/papers_to_table.py exec <tool> [arguments...]`
- `python scripts/papers_to_table.py review`
- `python scripts/papers_to_table.py preflight --config app/config.json`
- `python scripts/papers_to_table.py headless --config app/config.json --accept-all --export`
- `python scripts/papers_to_table.py verify-contract --run /abs/path/to/run_bundle`
- `python scripts/papers_to_table.py eval --run /abs/run --gold /abs/gold.csv --schema /abs/schema.json --out /abs/eval_out`
- `python scripts/papers_to_table.py optimizer compare-models`
- `python scripts/papers_to_table.py optimizer compare-models --initial-model MODEL_ID`
- `python scripts/papers_to_table.py optimizer dev-check`
- `python scripts/papers_to_table.py optimizer diff --baseline BASELINE_DIR --candidate CANDIDATE_DIR`
- `python scripts/papers_to_table.py optimizer full-benchmark`
- `python scripts/papers_to_table.py optimizer full-benchmark --initial-model MODEL_ID`
- `python scripts/papers_to_table.py docs serve`
- `python scripts/papers_to_table.py docs build`

Optimizer wrapper commands support `--label` where applicable. `dev-check` materializes from `tools/optimizer/configs/benchmark_suites.json`, defaults to `qwen/qwen3.8-27b` on `dev_fast_suite` (`115` deterministic cells across `multi_experiment_claims` + `massively_parallel_reporter_assays_det`, `0` judge calls), accepts `--suite` (`smoke_suite`, `dev_fast_suite`, `dev_check_suite`, `dev_suite`) or `--benchmark-id` overrides, and blocks holdout suites/benchmarks unless `--allow-holdout` is passed explicitly.

Installation automatically manages latest-LTS Node and an isolated Python environment; Python and provider/model setup remain prerequisites. Updates are explicit, startup checks are offline, and failed or stale setup prevents application launch with actionable guidance. Runtime selection, integrity checks, migration, and readiness contracts are owned by `architecture.md` under Wrapper Command Surface.

## 16. Diagnostics And Failure Truth

The system must remain truthful about:

- input and output path readiness
- parser availability and fallback
- provider reachability and model availability
- structured-output mode and degraded fallback
- row/PDF matching ambiguity
- metadata extraction failures
- evidence weakness and fallback anchors
- retrieval typed scoring, reranking, prepared-index reuse, and changed top-k diagnostics
- recall rescue and whole-document eligibility, use, and skips
- figure planner and figure-review attempts, suppression, failures, repairs, and no-hit outcomes
- candidate-selection attempts and value changes
- headless auto-accepted decisions
- LM Studio lock waits, timeouts, channel errors, client disconnects, and model-load cancellation
- eval judge failures and disagreements
- optimizer low-replicate, degraded-score, unscored, failed, or trust-caveated outcomes

Silent fallback to demo, stub, disabled, or misleadingly successful behavior is not acceptable.

## 17. Documentation And Maintenance Surface

Active current truth lives in:

- `specs/README.md`
- `specs/spec.md`
- `specs/architecture.md`
- `specs/contracts.md`
- `specs/ui-review-workflow.md`
- `specs/eval-and-optimizer.md`
- `specs/decisions.md`
- `specs/improvement-ideas.md`
- `specs/experiment-results.md`
- `specs/plan.md`
- `specs/tasks.md`
- `specs/contracts/schemas/*.json`

`README.md` is the concise repository entry point. `docs/` is the operator/developer manual. `skills/` contains reusable external agent procedures. Root `AGENTS.md` owns change-scoped reading and verification requirements, and `specs/README.md` routes spec ownership. Localized changes use focused verification; end-to-end product work retains install-through-export completion. Resolve inconsistencies caused by or necessary to the requested change and report unrelated drift separately.

Original project software and documentation are distributed under the Apache
License 2.0, with attribution recorded in the root `NOTICE`. Dependency
licenses and rights in bundled vendor assets, scientific papers, benchmark
source PDFs, datasets, models, and other third-party material remain separate
and are not overridden by the project license.

The manual is generated with MkDocs Material. Local preview and build remain
available through the repository wrapper commands. The root
`.readthedocs.yaml` is the canonical hosted-build configuration: it uses the
MkDocs configuration at `tools/docs/mkdocs.yml`, installs the pinned docs-only
dependencies from `tools/docs/requirements.txt`, and targets Read the Docs
Community after the repository becomes public. A private repository is not an
assumed Community build path; hosting it directly requires Read the Docs
Business or another private-repository-capable host.

Git history is the sole archive for superseded specs and old ledgers. Current behavior must be completely defined by the active canonical spec set.

Drift-prevention rules:

- update `spec.md` and the focused owner when substantial behavior, architecture, workflow, config, artifact, provider, UI, eval, optimizer, or CLI behavior changes
- update JSON schemas when machine-readable contract requirements change
- update README/docs/tests/screenshots in the same pass when their truth changes
- do not fix drift by duplicating the same statement across many files
- promote durable truth into the owning canonical spec, replace stale references, and remove obsolete duplicates

### Local review trust boundary

Browser review is local-only and launch-authenticated. Imported run directories are data, never executable UI or filesystem authorization. Agent-kit inputs are copied into contained resources; exports are numbered and replacement is explicit. Offline HTML remains self-contained and API-isolated. The architecture specification owns the exact session, resource, migration and export contracts.
