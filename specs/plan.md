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

### Workstream 1 — Canonical App Simplification & Skills Modernization (CPU Completed; GPU Validation Pending)
- **Completed on CPU (`1f72f54`, `5fdc8d3`):** eliminated `answer_mode` and task-type prompt hardcoding in favor of one universal schema-driven prompt + KV-cached paper `Section Outline + Abstract` prefix, fixed the empty-table `style_profiles.py` bug, consolidated `prompt_bundles/` to `default`, auto-detected multi-row scoping columns, trimmed `app/config.example.json`, upgraded both `papers-to-table-agent-kit` (multi-row `pdf_id` scaffolding, protected `controls/` exclusion, jargon-free synthesis/absence rules, `review_app` rebuild, `--agent-kit-run` Eval loader) and `papers-to-table-local-app`, and synced docs/specs.
- **Pending Live GPU Check:** validate simplified `main` on `dev_suite` (`qwen/qwen3.8-27b`) via `paper-optimizer diff` against `ft_j1_qdev` during the overnight GPU window.

### Workstream 2 — CPU Prep for Quantization Provenance & Minimal Convincing Benchmark (Priority 0 — CPU Only)
- **Automatic Quantization Capture:** extract LM Studio model quantization (`Q4_K_M`, `MXFP4`, `Q4_0`), weight/variant basename (never machine-local full paths), `params_string`/`size_bytes`, and vision quantization from `GET /api/v1/models` (`lm_studio_models.py` `_ensure_role_model_ready`) into `run.json`, Eval `run_summary.json` / judge records, Optimizer `results.csv`, and publication plots (`publication_plots.py`).
- **Model Profiles & Stage-0 Hybrid RAG Harness:** add `default_profiles.json` non-thinking `json_schema` policies (`temperature: 0.0`) for `thinkingmachines/inkling-2-mini` (`inkling2_loop`) and `mistralai/ministral-3-14b-reasoning`, plus a reusable CLI/script to run the `<30s` Stage-0 offline `recall@12` comparison for `Hybrid BM25 + Local Embedding RRF` when LM Studio is up.
- **Zero-Trust Blind Agent Staging & Post-Hoc Audit Tooling:** build `scripts/stage_blind_agent_benchmark.py` (whitelist-only external staging of `table_template.csv`, `schema.csv`, `pdfs/` + standardized prompts; zero gold, `eval_schema.json`, `controls/`, `SOURCES.md`, or `.git`) and `scripts/audit_blind_agent_run.py` (SHA-256 input checks, `~/.codex/` & Antigravity `transcript.jsonl` path/network audit, `0%` verbatim `L4b` canary, and objective start-to-end `runtimes.json` + harvest into Eval-ready tables).

### Workstream 3 — Overnight GPU Validation & Minimal Convincing Benchmark Execution (Priority 1 — GPU & External Agents)
- **Overnight Local GPU Batch:** (1) run the `<30s` Stage-0 Hybrid RAG `recall@12` screen; (2) run `dev_suite` (`qwen/qwen3.8-27b`, `--label s_dev_q38`) + `optimizer diff` against `ft_j1_qdev` (and refresh `holdout_suite` if `DEV` shifts materially); (3) gate `thinkingmachines/inkling-2-mini` (`26.4B`, `Q4_K_M`, `load_context_length: 16384`, `18.27 GiB` VRAM) and `mistralai/ministral-3-14b-reasoning` (`14B`, `Q4_K_M`) on `smoke_suite` (`50` cells) -> `full_suite` (`666` cells).
- **Local & Frontier Agent Runs (`n=1` × `9` datasets = `666` cells):** compare same-weights local agent (`Codex App` + local `qwen/qwen3.8-27b` @ `32k` ctx) and frontier cloud agents (`Codex App` with `GPT-6.2 Sol` Vanilla + `Agent Kit`; `Antigravity` with `Gemini 4 Neon` Vanilla), score with 2-judge `paper-eval`, render unified 9-dataset PNG/SVG plots (`paper-optimizer docs-plots --spec`), and refresh `README.md` and `docs/` plots from the June 2026 3-dataset figures to the 9-dataset release pack.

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
