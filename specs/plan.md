# Current Plan

This file is the current technical direction and near-term roadmap. It is not a historical implementation plan.

## Technical Direction

- Keep the main app local-first, browser-first, config-first, and **strictly domain-, publisher-, and task-shape-general** (driven by user schemas and document structure, without hardcoded journal names, single-domain heuristics, or brittle task-type mode switches).
- Keep operator-facing surfaces minimal: users supply `table`, `schema.csv` (`column_name`, `description`, and optional `field_type` / `allowed_values`), and `pdfs/` plus a lean `config.json`, without needing internal mode flags such as `answer_mode`.
- Keep run bundles as the cross-tool contract between main app, eval, optimizer, review, and export, including exact local model quantization and weight-file basename provenance.
- Keep eval file-driven and separate from extraction, using deterministic normalizers across `L1`–`L4a` (`86.9%` of canonical benchmark cells) and 2-part recall + faithfulness `atomic_checklist_v2` scoring on `L4b` synthesis & author-claim cells (`13.1%`).
- Keep optimizer orchestration-only and explicit about suites (`smoke_suite` `50`, `dev_fast_suite` `115`, `dev_check_suite` `345`, `dev_suite` `393`, `holdout_suite` `273`, `full_suite` `666`), strictly disjoint `DEV` vs. `HOLDOUT` splits, raw winners, recommended defaults, and trust caveats.
- Keep LM Studio provider behavior conservative: serialized access by default, deterministic extraction sampling (`temperature: 0.0`, `reasoning_effort: "none"`), explicit readiness failure, and visible degraded-mode truth.
- Keep active specs small, unversioned (`D015`), rebuild-grade, and owned by the canonical files in `specs/`.
- Keep improvement ideas and experiment results in active support ledgers without letting them replace durable behavior specs.

## Near-Term Roadmap

### Workstream 1 — Canonical App Simplification, Generality & Doc Sync (Priority 0 — CPU + `dev_suite` Check)
- **Eliminate `answer_mode` & Task-Type Prompt Hardcoding:** replace 3-way `concise`/`synthesis`/`narrative` prompt branching, author-claim-specific prompt text, and benchmark-specific `system.md` parentheticals with one universal schema-driven prompt; adapt React review editors/typography dynamically from text length and quote count; remove `answer_mode` and `L4b` benchmark jargon from starter CSVs and user guides.
- **Universal Paper-Prefix Context & Uniform Retrieval:** place compact paper `Section Outline` + `Abstract` in the KV-cached paper-level prompt prefix so every cell sees whole-paper structure (including omitted `Methods`) without `answer_mode` slot-stealing, and apply backmatter (`References`/`Acknowledgments`) downweighting universally across all fields.
- **Subsystem & Config Hygiene:** fix `_heuristic_profile()` in `style_profiles.py` so empty template columns (`n == 0`) do not inject contradictory `Expected length: single_value` + `Value shape: free text` guidance; consolidate duplicate `prompt_bundles/` to one canonical `default` bundle; auto-detect multi-row scoping columns; support pipe-delimited `yes|no` `allowed_values`; alias `retrieval.mode = "hybrid"`; trim `app/config.example.json` to essential operator keys; and fix doc drift (`configuration.md` `48 MP`, `prepare-schema.md`, `architecture.md`, `optimizer.md`).

### Workstream 2 — Skills Modernization (`agent-kit` & `local-app`) (Priority 0 — CPU, Parallelizable)
- **Multi-Row & Synthesis Readiness in `papers-to-table-agent-kit`:** allow explicit many-to-one `row_id -> pdf_id` mappings in `scaffold_benchmark_run.py` (unblocking multi-experiment and multi-condition datasets), ignore benchmark `controls/` and `eval_schema.json` during companion discovery, update `SKILL.md` with jargon-free multi-fact synthesis and 3-state closed-world `no` vs. blank guidance, and sync `review_app` multi-line editing and multi-quote display.
- **Align `papers-to-table-local-app` & Tool Docs:** update `local-app` config/diagnostics references for current VRAM-tiered LM Studio defaults and sync `docs/tools/papers-to-table-*.md`.

### Workstream 3 — Quantization Provenance & Minimal Convincing Benchmark (Priority 1 — GPU & External Agents)
- **Automatic Quantization Capture:** record LM Studio model quantization (`Q4_K_M`, `MXFP4`, `Q4_0`), GGUF basename, size, and vision quantization in `run.json`, Eval/Optimizer summaries, and publication plots.
- **Open-Weights Provider Breadth (`full_suite`, `666` cells, `n=1`):** benchmark `thinkingmachines/inkling-2-mini` (`26.4B`, `Q4_K_M`, `18.27 GiB` @ `16k` ctx) and `mistralai/ministral-3-14b-reasoning` (`14B`, `Q4_K_M`) alongside Qwen and Gemma (`smoke_suite` gate -> `full_suite`).
- **Leak-Proof Local & Frontier Agent Comparison (`n=1` × `9` datasets = `666` cells):** stage whitelist-only blind workspaces outside the repo (`table_template.csv`, `schema.csv`, `pdfs/`), run post-hoc transcript/hash/canary audits, compare same-weights local agent (`Codex App` + local `qwen/qwen3.8-27b` @ `32k` ctx) and frontier cloud agents (`Codex App` with `GPT-6.2 Sol` Vanilla + `Agent Kit`; `Antigravity` with `Gemini 4 Neon` Vanilla), and refresh `README.md` and `docs/` plots from the June 2026 3-dataset figures to the unified 9-dataset release pack.

### Workstream 4 — Retrieval Experiments, Flagship Showcases & Cross-Platform CI (Priority 2)
- **Hybrid BM25 + Local Embedding RRF Experiment:** run a `<30s` Stage-0 offline `recall@12` comparison on the 31 cached `DEV` PDFs fusing BM25 with local `bge-small-en-v1.5` / `nomic-embed-text-v1.5` embeddings via RRF against regex-free BM25 before deciding whether an embedding step merits a `dev_suite` GPU test.
- **Showcases & Cross-Platform Verification:** build 1–2 "Reproduce & Extend a Published Meta-Analysis" showcases with refreshed React UI screenshots, run the macOS native security workflow, and verify Linux browser/Docling/OCR integration.

## Deferred / Not Now

- Do not make eval or optimizer separate end-user products.
- Do not replace the browser review workflow with unattended export as the default path.
- Do not hardcode publisher-specific banners, journal lists, or single-domain vocabulary in runtime parsing, retrieval, or extraction logic.
- Do not add broad cloud-provider behavior without preserving local-first defaults and explicit provider locality.
- Do not add new active spec files unless an existing canonical owner cannot hold the durable truth.
- Do not reintroduce a `specs/archive/` directory; Git history preserves superseded specs and ledgers.
- Do not treat improvement ledgers as a replacement for updating `spec.md` and the focused owner when behavior changes.

## Spec-System Direction

The active spec set is intentionally small:

- integrated truth in `spec.md`
- focused truth in `architecture.md`, `contracts.md`, `ui-review-workflow.md`, and `eval-and-optimizer.md`
- durable decisions in `decisions.md`
- active experiment planning/evidence in `improvement-ideas.md`, `experiment-results.md`, and `improvement-loop-agent-prompt.md`
- current direction here
- living status in `tasks.md`
- machine-readable validation in `contracts/schemas/*.json`

Git history is the sole archive for superseded rationale and older task ledgers.
