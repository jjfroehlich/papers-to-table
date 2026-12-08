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

### Workstream 4 — Flagship Showcases & Cross-Platform CI
- **Showcases & Cross-Platform Verification:** build 1–2 "Reproduce & Extend a Published Meta-Analysis" showcases with refreshed React UI screenshots, run the macOS native security workflow, and verify Linux browser/Docling/OCR integration.
- **Active Extraction Priorities (tracked in `specs/improvement-ideas.md`):** target the remaining post-Bundle-S quality and runtime headroom—`L4b` author-claim faithfulness & scope grounding, vision trigger pre-filtering & planner calibration, and deterministic concise-list normalization—plus modular benchmarking of future dense 24 GB local models (e.g., upcoming `Qwen 4 27B`).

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
