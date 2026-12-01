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

### Workstream 1 — Canonical App Simplification & Skills Modernization (Completed & Validated)
- **Completed on CPU (`1f72f54`, `5fdc8d3`) & Validated on GPU (`q38d2`, `q38h4`):** eliminated `answer_mode` and task-type prompt hardcoding in favor of one universal schema-driven prompt + KV-cached paper `Section Outline + Abstract` prefix, fixed the empty-table `style_profiles.py` bug + `SchemaFieldType.number` JSON-string rule, consolidated `prompt_bundles/` to `default`, auto-detected multi-row scoping columns, trimmed `app/config.example.json`, and upgraded both `papers-to-table-agent-kit` and `papers-to-table-local-app` (`qwen/qwen3.8-27b` rose `+4.03 pp` on `DEV` [`p=0.0153`] and `+3.86 pp` paired on `HOLDOUT` [`p=0.0428`], reaching `86.79%` across `666/666` cells).

### Workstream 2 — Quantization Provenance, Profiles & Blind Agent Tooling (Completed, `a67be29`)
- **Completed:** automatic LM Studio quantization/weight-basename provenance (`Q4_K_M`, `MXFP4`, `Q4_0`), deterministic `default_profiles.json` policies for `thinkingmachines/inkling-2-mini` & `mistralai/ministral-3-14b-reasoning`, Stage-0 offline `recall@12` evaluation (`scripts/eval_stage0_hybrid_rag.py`, ruling out `bge-small-en-v1.5` RRF at `0.6766` vs. `0.7129` BM25+nudges), and zero-trust blind agent staging/audit scripts (`scripts/stage_blind_agent_benchmark.py`, `scripts/audit_blind_agent_run.py`).

### Workstream 3 — CPU Hardening, Apples-to-Apples GPU Refresh & External Agent Benchmarks (Active, Split into Independent Tracks)
- **Track 3c — CPU Fixes, Plot Polish & Spec/Doc Sync (No GPU / No External Agents):** fix `lm_studio_models.py` unified text+vision context-overwrite & clean single-slot `lms` GPU-max loading, fix `publication_plots.py` multi-series label collisions and restore `Controls` + boxplot styling in `docs/plots/20261130_9dataset_release/`, delete interim plot scratch folders, and sync `specs/{spec,contracts,eval-and-optimizer,improvement-ideas}.md` + `docs/`.
- **Track 3d — Local GPU Apples-to-Apples Completion (LM Studio GPU):** refresh `qwen/qwen3.8-27b` `covid19_ct_cohorts` single-instance runtime (`q38c1`, `~22m`), re-run `google/gemma-4-26b-a4b` (`f_g26`) and `google/gemma-4-e4b` (`f_ge4`) on post-Batch-1 code (`666/666` cells), and run same-weights local agent `codex_local_qwen38_vanilla` (`qwen/qwen3.8-27b @ 32k ctx`).
- **Track 3e — Cloud External Agent Runs & Unified Release Pack (Separate Cloud Track):** execute `codex_sol_vanilla`, `codex_sol_agentkit`, and `agy_neon_vanilla` in `D:\02_Code\02_Benchmarks_Blind\`, audit & score with 2-judge `paper-eval` (`--agent-kit-run` on Agent Kit), render final unified local + agent + control PNG/SVG figures, and update `README.md` + `docs/*`.

### Workstream 4 — Flagship Showcases & Cross-Platform CI (Priority 2)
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
