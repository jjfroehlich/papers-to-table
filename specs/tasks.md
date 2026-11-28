# Current Tasks

## Active Backlog

### Batch 1 — Canonical App Simplification, Generality & Doc Drift Cleanup (Workstream 1)
- [x] **Remove `answer_mode` & task-type prompt hardcoding:**
  - Replaced 3-way `concise` / `synthesis` / `narrative` branching and hardcoded author-claim `long_text_note` in `app/backend/src/backend/app/extraction/prompts.py` + benchmark-specific parentheticals in `prompt_bundles/default/text_extraction/system.md` with one universal schema-driven prompt.
  - Removed `answer_mode` from starter CSV (`app/frontend/src/components/RunLaunchSurface.tsx`), `rerun.py`, and user docs (`docs/getting-started/prepare-schema.md`); silently ignore legacy `answer_mode` CSV columns in `ingest.py`. Switched React review components (`ProposalDetailPane.tsx`, `ReviewActionArea.tsx`, `ReviewTableView.tsx`) to adapt prose layout and 5-row `<textarea>` dynamically from value length/newlines (`>80` chars or multiline) and `Quote 1`/`Quote 2` numbering whenever `quotes.length > 1`.
- [x] **Universal paper-prefix orientation & uniform retrieval (`retrieval.py`, `extraction/prompts.py`):**
  - Prepended compact paper `Section Outline` (headings + table/figure inventory) and `Abstract` (capped `1,800` chars) once inside `$row_block` (KV-cached paper-level prompt prefix alongside `Title`/`Authors`/`Year`).
  - Deleted `_is_synthesis_mode()` and `_select_synthesis_thesis_anchors()` from `app/backend/src/backend/app/retrieval.py` and applied `References / Bibliography / Acknowledgments` downweighting (`-0.08`) universally across all fields.
- [x] **Fix empty-table `style_profiles` bug & consolidate `prompt_bundles/`:**
  - Updated `_heuristic_profile()` in `app/backend/src/backend/app/style_profiles.py` so columns with `0` pre-filled values return `None` / inject no style block; removed unused `generation_mode="llm"` style-profile code.
  - Consolidated duplicate `app/backend/src/backend/app/prompt_bundles/` (`checklist_guided`, `context_balanced`) to one canonical `default` bundle while keeping `prompt.bundle_path` support (updated `tools/optimizer/configs/compare_prompts.json`, `tools/optimizer/config.example.json`, and tests).
- [x] **Auto-detect row scoping, support pipe `allowed_values`, & trim config surface:**
  - Auto-detected pre-filled non-metadata distinguishing columns when multiple rows map to the same PDF (`detect_multi_row_scope_columns` in `ingest.py`, wired in `orchestrator.py`; explicit `is_row_scope` / `matching.row_scope_columns` preserved).
  - Verified pipe-delimited `allowed_values` (`yes|no`) alongside JSON arrays in `ingest.py`, fixed `_CellExtractor.__init__` default `recall_rescue_enabled=False`, renamed canonical `retrieval.mode` to `"hybrid"` (keeping `"hybrid_experimental"` in `LEGACY_RETRIEVAL_MODE_ALIASES`), and trimmed `app/config.example.json` to essential operator keys.
- [x] **Fix Markdown documentation drift, update owning specs, & verify CPU test suites:**
  - Updated `docs/getting-started/configuration.md` (`48 MP`, `hybrid`, heuristic style profiles), `docs/getting-started/prepare-schema.md`, `docs/main-app/architecture.md`, `docs/tools/optimizer.md` (`393`/`48`/`666` cells), and owning specs (`specs/spec.md`, `specs/architecture.md`, `specs/contracts.md`, `specs/ui-review-workflow.md`) plus backend, frontend, optimizer, spec-drift, and strict MkDocs checks.
- [ ] **Live `dev_suite` validation (requires LM Studio at `http://127.0.0.1:1234`):**
  - Run `python scripts/papers_to_table.py optimizer dev-check --suite dev_suite --label s_dev_q38` (keep `--label <= 12` chars on Windows) and compare against `tools/optimizer/runs/ft_j1_qdev` (`0.8266` weighted `DEV`, `0.8885` det) via `python scripts/papers_to_table.py optimizer diff`, then record in `specs/experiment-results.md`.

### Batch 2 — Upgrade Both Portable Skills (`agent-kit` & `local-app`) (Workstream 2 — Parallelizable)
- [x] **Fix multi-row PDF blocker & benchmark companion exclusions in `skills/papers-to-table-agent-kit/`:**
  - Allowed explicit many-to-one `row_id -> pdf_id` mappings in `scripts/scaffold_benchmark_run.py` (`assign_row_pdf_ids`, keeping `--allow-positional-pdf-fallback` strictly `1:1`) so multi-experiment (`multi_experiment_claims`, `5` PDFs -> `10` rows) and multi-condition (`materials_mechanical_alloys`, `8` PDFs -> `10` rows) tables scaffold cleanly; reported `unique_mapped_pdfs` alongside `mapped_rows`.
  - Excluded `controls/table_gold_*.csv`, `eval_schema.json`, `audit_report.json`, and `SOURCES.md` in `_discover_companion_tables()`.
  - Updated `SKILL.md` and `references/extraction_workflow.md` with jargon-free multi-row entity scoping (no `answer_mode` or `L4b` terms), schema-driven prose synthesis (1–3 attributed sentences, present-study vs. prior-work separation, 2–3 quotes), and 3-state closed-world `no` (using exact `allowed_values` rather than `"no (inferred)"` on `yes|no` columns) vs. open-world blank/`no_data` rules.
  - Synced `skills/papers-to-table-agent-kit/review_app/` (`ProposalDetailPane.tsx`, `ReviewActionArea.tsx`, `ReviewTableView.tsx`) with length-adaptive 5-row `<textarea>` editing (`>80` chars or multiline), `Quote 1`/`Quote 2` numbering, `line-clamp-3` table clamping, and Node 25/26 `localStorage` test shim (matching `app/frontend/src/test/setup.ts`); rebuilt portable assets via `python scripts/papers_to_table.py exec npm --prefix skills/papers-to-table-agent-kit/review_app run build` and added unit tests in `skills/papers-to-table-agent-kit/tests/test_agent_kit_scripts.py`.
- [x] **Align `skills/papers-to-table-local-app/` & tool manual pages:**
  - Updated `SKILL.md`, `references/config-template.md` (VRAM-tiered LM Studio models: `qwen/qwen3.8-27b` `Q4_K_M` 24 GB default, `google/gemma-4-26b-a4b` `Q4_K_M` fast 24 GB MoE, `google/gemma-4-e4b` `Q4_K_M` `<16 GB`; `load_context_length: 16384`; vision model pairing when `text_model` is text-only; concise Windows output paths; multi-row scoping), `references/diagnostics.md`, `docs/tools/papers-to-table-agent-kit.md`, `docs/tools/papers-to-table-local-app.md`, and `specs/contracts.md`.
  - Added `--agent-kit-run` / `load_agent_kit_run()` in `tools/eval/paper_eval/` (`run_loader.py`, `cli.py`, `tests/test_agent_kit_loader.py`) so Agent Kit `extraction/proposals.jsonl` + `evidence.jsonl` bundles can be scored with `evidence_grounding_precision`.

### Batch 3 — Quantization Provenance & Minimal Convincing Benchmark (Workstream 3)
- [ ] **Automatic LM Studio quantization & weight-basename capture:**
  - Persist `quantization` (`Q4_K_M`, `MXFP4`, `Q4_0`), GGUF basename (never machine-local full paths), `params_string`/`size_bytes`, and vision quantization from `GET /api/v1/models` (`app/backend/src/backend/app/provider/lm_studio_models.py`) into `run.json` -> `run_summary.json` -> `results.csv` -> `docs_plots_manifest.json` + plot labels/tables (`tools/optimizer/paper_optimizer/publication_plots.py`).
- [ ] **Open-weights provider breadth (`full_suite`, `n=1`):**
  - Add `app/backend/src/backend/app/model_profiles/default_profiles.json` policies (`temperature: 0.0`, non-thinking / `json_schema`) for already-downloaded `thinkingmachines/inkling-2-mini` (`26.4B` `inkling2_loop`, `Q4_K_M`, `vision: true`; **must** pass `load_context_length: 16384` because its GGUF metadata advertises `maxContextLength=1048576` — verified `18.27 GiB` GPU VRAM at `16k`) and `mistralai/ministral-3-14b-reasoning` (`14B` `mistral3`, `Q4_K_M`, `vision: true`), gate on `smoke_suite` (`50` cells, short `--label`), and run `full_suite` (`666` cells) alongside existing runs (`ft_j1_qdev` + `ft_j3_qhold`, `ft_j4_g26`, `ft_j4_ge4`) to cover 4 open-weights labs (Alibaba, Google, Thinking Machines, Mistral).
- [ ] **Zero-trust blind agent staging, post-hoc audit & agent runs (`n=1` × `9` datasets = `666` cells):**
  - Add `scripts/stage_blind_agent_benchmark.py` (whitelist-only copy of `table_template.csv`, `schema.csv`, `pdfs/*.pdf` to an external blind directory such as `D:\02_Code\02_Benchmarks_Blind\<run_id>\`; zero `table_gold.csv`, `eval_schema.json`, `controls/`, `SOURCES.md`, `audit_report.json`, or `.git`; stage `skills/papers-to-table-agent-kit/` only for Agent Kit runs) and `scripts/audit_blind_agent_run.py` (input SHA-256 verification, `~/.codex/` & Antigravity `transcript.jsonl` scan for out-of-workspace reads or web/network calls, `0%` verbatim `L4b` string-match canary, and objective start-to-end `runtimes.json` extraction).
  - Run same-weights local agent (`Codex App` GUI + local `qwen/qwen3.8-27b` `Q4_K_M` @ `32k` ctx, 1 session/dataset) and frontier cloud agents (`Codex App` GUI + `GPT-6.2 Sol` Vanilla & `Agent Kit` with `--review-state declined`; `Antigravity` + `Gemini 4 Neon` Vanilla automated via local `ConversationService` HTTP API on the isolated blind project).
  - Score all agent outputs with 2-judge `paper-eval` (`google/gemma-4-26b-a4b` + `openai/gpt-oss-20b`), render unified 9-dataset comparison plots (`paper-optimizer docs-plots --spec`), and update `README.md`, `docs/getting-started/model-choice.md`, `docs/tools/optimizer.md`, and `docs/tools/papers-to-table-agent-kit.md` from the June 2026 3-dataset figures to the 9-dataset release pack.

### Batch 4 — Tracked Retrieval Experiment, Showcases & Cross-Platform Verification (Workstream 4)
- [ ] Run Stage-0 offline `recall@12` evaluation (`<30s`, `0` LLM chat calls) + LM Studio co-residency check for **Hybrid BM25 + Local Embedding RRF** (`text-embedding-bge-small-en-v1.5` [`36 MB`] / `text-embedding-nomic-embed-text-v1.5` [`84 MB`] via `POST http://127.0.0.1:1234/v1/embeddings`) across the 31 cached `DEV` PDFs (`specs/improvement-ideas.md`).
- [ ] Build 1–2 end-to-end "Reproduce & Extend a Published Meta-Analysis" showcases from canonical corpora, paired with refreshed browser screenshots (and optional walkthrough video) of the real React review UI.
- [ ] Run the manually dispatched native security workflow on macOS; verify Linux browser/Docling/OCR integration.

## Blocked

- [ ] None currently recorded.

## Recently Verified

- [x] 2026-11-26 Overnight GPU Validation (Jobs 1–4), `atomic_checklist_v2` Calibration & 9-Dataset Release Plots:
  - **Job 1 (`ft_j1_qdev`, `qwen/qwen3.8-27b` on `dev_suite`, `393` cells / `48` `L4b`):** Paired det diff vs. Batch 4b = **`KEEP`** (`0.8854 -> 0.8885`, `ev_qual` `0.9583 -> 0.9605`, `NOT_FOUND F1` `0.7853 -> 0.8226`, `0` join fails); existing `L4b` rose (`genome_editing` `0.600 -> 0.667`, `mpra` `0.667 -> 0.750`) and new `DEV` `L4b` columns yielded strong headroom (`covid19` `0.542`, `materials` `0.352`, `multi_exp` `0.233`).
  - **Job 2 (`ft_j2_ctrl`, `claim_perturbation` 2-judge calibration across 5 `DEV` datasets):** Exact **`0.0000`** on every dataset (`46/47` perturbed claims flagged with faithfulness penalties, `97.9%` inter-judge agreement).
  - **Job 3 (`ft_j3_qhold`, `qwen/qwen3.8-27b` on `holdout_suite`):** Weighted holdout mean rose **`0.8270 -> 0.8615` (`+3.45 pp`)** with major `L4b` gains (`road_ecology` `0.267 -> 0.567`, `battery` `0.375 -> 0.604`, `scRNA` `0.556 -> 0.667`).
  - **Job 4 (`ft_j4_g26`, `ft_j4_ge4`, 9-dataset `full_suite`):** All `9/9` benchmarks completed cleanly (`0` crashes, `0` join fails) after `security.py` `native_path` `is_relative_to` + `metadata.py` `"Editor:"` hotfixes (`road_ecology` `80/80`, `scRNA` `50/50`): `qwen/qwen3.8-27b` **`0.8389`** (`84.1%` unweighted) > `google/gemma-4-26b-a4b` **`0.7208`** (`73.2%`) > `google/gemma-4-e4b` **`0.6319`** (`63.1%`).
  - **Release Plots:** Generated dual PNG + SVG publication figures in `docs/plots/20261126_9dataset_release/` (`9dataset_scores_all_candidates`, `9dataset_main_plot_readme`, `9dataset_score_vs_runtime`, `9dataset_per_dataset_breakdown`) and embedded them in `docs/tools/benchmark-datasets.md`.

- [x] 2026-11-25 Free-Text / Author-Claim Extraction, `atomic_checklist_v2` Judge, Expanded `DEV` `L4b` Coverage & Infra Fixes (Batches 1–5):
  - Shipped synthesis retrieval/prompts + React prose UI (`c8c8630`), `atomic_checklist_v2` 2-part recall + faithfulness judge + `generate_claim_perturbation()` controls + 4 curated `DEV` `L4b` columns (`+38` cells -> `666` total: `393` `DEV` [`345` det + `48` `L4b`], `273` `HOLDOUT` [`234` det + `39` `L4b`]) + `table_template.csv` ↔ `table_gold.csv` `row_id` parity (`36177f2`), and aligned canonical specs (`6d635f5`).

- [x] 2026-11-25 Batch 4b GPU Ablations (`dev_check_suite`) & Blind Holdout Validation (`holdout_suite`):
  - Kept Batch 4b-1 + 4b-2 + CPU-1 + CPU-2 (`0.8400 -> 0.8738` paired `DEV`, `p=0.0074`), rejected `recall_rescue_enabled=True` (`+1` win / `-1` loss, `+3.9 pp` `FAR`), and verified initial blind `holdout_suite` (`0.8270` on `qwen/qwen3.8-27b`, `+13.25 pp` over `google/gemma-4-26b-a4b`, `p=0.0001`).
