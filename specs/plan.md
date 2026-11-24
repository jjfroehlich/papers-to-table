# Current Plan

This file is the current technical direction and near-term roadmap. It is not a historical implementation plan.

## Technical Direction

- Keep the main app local-first, browser-first, config-first, and **strictly domain- and publisher-general** (driven by table schemas and document structure, never hardcoded journal names or single-domain heuristics).
- Keep run bundles as the cross-tool contract between main app, eval, optimizer, review, and export.
- Keep eval file-driven and separate from extraction, using deterministic normalizers across `L1`–`L4a` (`92.2%` of canonical benchmark cells) and decomposed continuous `atomic_checklist` scoring on `L4b` synthesis cells (`7.8%`).
- Keep optimizer orchestration-only and explicit about suites (`smoke_suite` `50`, `dev_check_suite` `345`, `dev_suite` `355`, `holdout_suite` `273`, `full_suite` `628`), strictly disjoint `DEV` vs. `HOLDOUT` splits, raw winners, recommended defaults, and trust caveats.
- Keep LM Studio provider behavior conservative: serialized access by default, deterministic extraction sampling (`temperature: 0.0`, `reasoning_effort: "none"`), explicit readiness failure, and visible degraded-mode truth.
- Keep active specs small, unversioned (`D015`), rebuild-grade, and owned by the canonical files in `specs/`.
- Keep improvement ideas and experiment results in active support ledgers without letting them replace durable behavior specs.

## Near-Term Roadmap

### Workstream 1 — High-Leverage Extraction Quality Bets & Blind Holdout Gate (Priority 0 — Batch 4b, GPU)
- **Batch 4b-1 + 4b-2 + CPU-1 + CPU-2 (CPU Landed; GPU Eval Next on `dev_check_suite`, `345` det cells):**
  - Benchmark current `main` (header-bound 8-row Markdown subtable chunking + 2-level hierarchical section breadcrumbs in `retrieval.py`, per-figure vision cache + concise value guard on empty-text figure rescue, domain-agnostic derived-calculation prompt grounding targeting `19/55` missed `DEV` cells, and lazy on-demand page rendering) with `qwen/qwen3.8-27b` against the `0.8338` Batch 3b-2 baseline using `paper-optimizer diff`.
- **Batch 4b-3 (Single-Variable GPU Ablation — Closed-World-Safe Capped Uncertainty Recovery, C3):**
  - Evaluate `retrieval.recall_rescue_enabled=True` (`recall_rescue_max_cells_per_paper=2`, `top_k=18`, skipping verbatim-anchored `inferred_strong` cells) on `dev_check_suite`; adopt as default only if `recovered_correct > recovered_wrong + false_fills_on_not_found` and `not_found_f1` holds.
- **Batch 4b-4 (Conditional — Verifier-Gated Paper Candidate Memory, B1b):**
  - Pursue only if cross-section `L3`/`L4b` misses remain after 4b-1..3; measure offline candidate hit rate on CPU first and expose mined candidates strictly to selector/verifier logic rather than every first-pass prompt.
- **Final Blind Holdout Gate:**
  - Run the locked winning configuration **once** on strictly disjoint **`holdout_suite` (`273` cells across 4 unseen domains)** (`road_ecology_crossings`, `electrochemical_energy_storage`, `spatial_transcriptomics`, `single_cell_transcriptomics`) with 2-distinct-judge consensus on `L4b` checklists.

### Workstream 2 — Flagship Showcases, Release Plots & Platform Verification (Priority 1 — CPU / Release)
- **Programmatic Release Figures (`paper-optimizer docs-plots`):** once Batch 4b + blind holdout (+ optional external commercial/local-agent runs) complete, generate the final docs/README PNG+SVG figures programmatically without manual Illustrator post-processing.
- **End-to-End Showcases & Accurate UI Visuals:** reuse canonical corpora for 1–2 "Reproduce & Extend a Published Meta-Analysis" showcases (e.g., COVID-19 CT cohorts, road-ecology wildlife crossings, or mechanical alloys) paired with refreshed browser screenshots (and an optional future screengrab video) of the real React review UI.
- **Cross-Platform Verification:** run the manually dispatched macOS native security workflow and validate Linux browser/Docling/OCR integration.

### Workstream 3 — Iterative & Auto-Optimization Loop Readiness (Priority 2 — Post-Baseline)
- Use the deterministic 3-stage funnel (`CPU unit + offline recall@12` -> `dev_fast_suite` [`115` high-headroom det cells, ~20 min] -> `dev_check_suite` [`345` det cells, ~65–70 min] -> `holdout_suite` locked until release) with `python scripts/papers_to_table.py optimizer diff` paired cell-flip + guardrail gating (`wins - losses`, `evidence_grounding_precision`, `not_found_f1`, `false_answer_rate_on_not_found`).
- Re-evaluate selected pre-November-2026 confounded ideas (`D3` visual-column override, `E2` scoped max/best prompt guidance, evidence-grounded candidate selection/normalization) only when residual `DEV` error counts justify them, while preserving structural rejections (`A3` line-splitting, `B1` blind prompt injection, authoritative batching).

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
