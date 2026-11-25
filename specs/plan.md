# Current Plan

This file is the current technical direction and near-term roadmap. It is not a historical implementation plan.

## Technical Direction

- Keep the main app local-first, browser-first, config-first, and **strictly domain- and publisher-general** (driven by table schemas and document structure, never hardcoded journal names or single-domain heuristics).
- Keep run bundles as the cross-tool contract between main app, eval, optimizer, review, and export.
- Keep eval file-driven and separate from extraction, using deterministic normalizers across `L1`–`L4a` (`86.9%` of canonical benchmark cells) and 2-part recall + faithfulness `atomic_checklist_v2` scoring on `L4b` synthesis & author-claim cells (`13.1%`).
- Keep optimizer orchestration-only and explicit about suites (`smoke_suite` `50`, `dev_fast_suite` `115`, `dev_check_suite` `345`, `dev_suite` `393`, `holdout_suite` `273`, `full_suite` `666`), strictly disjoint `DEV` vs. `HOLDOUT` splits, raw winners, recommended defaults, and trust caveats.
- Keep LM Studio provider behavior conservative: serialized access by default, deterministic extraction sampling (`temperature: 0.0`, `reasoning_effort: "none"`), explicit readiness failure, and visible degraded-mode truth.
- Keep active specs small, unversioned (`D015`), rebuild-grade, and owned by the canonical files in `specs/`.
- Keep improvement ideas and experiment results in active support ledgers without letting them replace durable behavior specs.

## Near-Term Roadmap

### Workstream 1 — Release Plots, Flagship Showcases & Platform Verification (Priority 0 — CPU / Release)
- **Programmatic Release Figures (`paper-optimizer docs-plots`):** Batch 4b (`0.8738` paired `DEV`, `+3.38 pp`, `p=0.0074`), blind `holdout_suite` (`0.8270` on `qwen/qwen3.8-27b`, `+13.25 pp` over `google/gemma-4-26b-a4b`), and `recall_rescue_enabled=False` are now verified. Complete any remaining release-chart baselines (`google/gemma-4-e4b` + optional external commercial/local agents), then generate the final docs/README PNG+SVG figures programmatically without manual Illustrator post-processing.
- **End-to-End Showcases & Accurate UI Visuals:** reuse canonical corpora for 1–2 "Reproduce & Extend a Published Meta-Analysis" showcases (e.g., COVID-19 CT cohorts, road-ecology wildlife crossings, or mechanical alloys) paired with refreshed browser screenshots (and an optional future screengrab video) of the real React review UI.
- **Cross-Platform & Live Free-Text Validation:** validate the Batch 2–4 free-text / author-claim (`L4b`) extraction and `atomic_checklist_v2` judge upgrades on `dev_suite` (`393` cells / `48` `L4b` cells), run the manually dispatched macOS native security workflow, and verify Linux browser/Docling/OCR integration.

### Workstream 2 — Iterative & Auto-Optimization Loop Readiness (Priority 1 — Post-Release)
- Use the deterministic 3-stage funnel (`CPU unit + offline recall@12` -> `dev_fast_suite` [`115` high-headroom det cells, ~20 min] -> `dev_check_suite` [`345` det cells, ~65–70 min] -> `holdout_suite` locked until release) with `python scripts/papers_to_table.py optimizer diff` paired cell-flip + guardrail gating (`wins - losses`, `evidence_grounding_precision`, `not_found_f1`, `false_answer_rate_on_not_found`).
- Re-evaluate selected pre-November-2026 confounded ideas (`D3` visual-column override, `E2` scoped max/best prompt guidance, evidence-grounded candidate selection/normalization) or conditional `B1b` candidate memory only when residual `DEV` error counts justify them, while preserving structural rejections (`A3` line-splitting, `B1` blind prompt injection, authoritative batching).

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
