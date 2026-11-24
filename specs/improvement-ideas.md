# Improvement Ideas

This file is the prioritized backlog of untested or not-yet-resolved improvement ideas covering extraction quality, vision, recovery, and longer-term architecture. Completed deterministic fixes, benchmarked experiments, dev-checks that decide a direction, and rejected ideas belong in `specs/experiment-results.md`.

## Outline

- [Purpose And Rules](#purpose-and-rules)
- [Idea Entry Format](#idea-entry-format)
- [Current Priorities](#current-priorities)
- [Experiment Bundles And Dependencies](#experiment-bundles-and-dependencies)
- [Priority 1: Batch 4b Extraction Quality Bets (CPU Prep Done, GPU Eval Pending)](#priority-1-batch-4b-extraction-quality-bets-cpu-prep-done-gpu-eval-pending)
- [Priority 2: Failure-Driven And Conditional Extraction Bets](#priority-2-failure-driven-and-conditional-extraction-bets)
- [Priority 3: Longer-Term Or Riskier Ideas](#priority-3-longer-term-or-riskier-ideas)
- [Parking Lot](#parking-lot)

## Purpose And Rules

- Ideas are ordered by priority and dependency, not chronology.
- New ideas start here. Once an idea is implemented and benchmarked, dev-checked, rejected, or conceptually ruled out, move the evidence to `specs/experiment-results.md`.
- If a deterministic CPU implementation has landed on `main` (e.g., Batch 1–4a, Batch 3b-0 generality cleanup, Batch 3b-2 model re-baselining & 2-judge `L4b` calibration, Batch 3b-3 `rationale_mode` decision, Batch 4b-1/2/3 CPU prep, Batch CPU-1 derived-calculation prompt grounding, and Batch CPU-2 lazy page rendering) while a specific live GPU ablation remains open, keep only the **unresolved live hypothesis** here and record the landed baseline in `specs/experiment-results.md` / `specs/spec.md`.
- If an idea is rejected, remove the rejected implementation from this file and record the rejection and retest boundary in `specs/experiment-results.md`.
- Do not duplicate completed result tables here.

Entry length guidance:

- Normal idea entries: one compact table with eight rows; keep each detail cell to one to three concise sentences.
- Very small tactical ideas may use shorter detail cells, but should keep the same row labels.
- Each idea must include the problem, direction, why it might work, evidence so far, generality risk, runtime/cost risk, test, and decision criterion.

## Idea Entry Format

Use the same eight-row table for every active idea. Fold implementation notes, guardrails, metrics, and candidate subtypes into `Direction`, `Why it might work`, or `Test` instead of adding ad hoc rows.

```markdown
### Idea Name

| Field | Details |
|---|---|
| **Problem** |  |
| **Direction** |  |
| **Why it might work** |  |
| **Evidence so far** |  |
| **Generality risk** |  |
| **Runtime/cost risk** |  |
| **Test** |  |
| **Decision criterion** |  |
```

## Current Priorities

1. **Benchmark the landed Batch 4b + CPU-1 extraction improvements on `dev_check_suite` (`345` det cells) and `dev_suite` (`355` cells) with `qwen/qwen3.8-27b`:**
   - **Batch 4b-1 + CPU-1 (already on `main`)**: 8-row header-bound Markdown subtable chunking + 2-level hierarchical section-context propagation (`retrieval.py`, verified `+5.7 pp` offline gold recall@12 on `multi_experiment_claims`) + derived-calculation grounding rules (`text_extraction/system.md`, targeting the `19/55` missed `DEV` ratio/count/percentage abstentions).
   - **Batch 4b-2 (already on `main`)**: per-run `(pdf_id, figure_id, image_source, column_name, column_description)` vision cache + `apply_concise_value_guard` on empty-text figure rescue.
   - **Batch 4b-3 (config-gated, `recall_rescue_enabled=False` until live GPU proof)**: closed-world-safe capped uncertainty recovery (`<=2` cells/paper, `top_k=18`, excluding verbatim-anchored `inferred_strong` proposals).
2. **Keep `holdout_suite` (`273` cells across 4 unseen domains) strictly locked** until all `DEV` ablations complete, then run one blind validation pass.
3. **Evaluate conditional Batch 4b-4 / follow-up bets** only if residual `DEV` error counts after Batch 4b-1..3 show a concrete cross-section, lexical-recall, or normalization bottleneck.
4. Preserve strict generality across research fields, publishers, and unknown schemas; never encode publisher-named or benchmark-specific shortcuts in production logic.

## Experiment Bundles And Dependencies

The priority sections below are the active backlog. Completed foundations (Batch 1–4a, Batch 3b-0 generality cleanup, Batch 3b-2 `qwen/qwen3.8-27b` default + `gemma-4-26b-a4b` fast dev-check + 2-judge `L4b` calibration, Batch 3b-3 `rationale_mode=all_proposals`, and Batch CPU-2 lazy page rendering) are recorded in `specs/spec.md` and `specs/experiment-results.md`.

| Bundle | Includes | Suggested ablation ladder | Interpretation |
|---|---|---|---|
| **A. Table-Aware And Schema-Driven Retrieval** | [Table-Aware Retrieval Units](#table-aware-retrieval-units) and [Schema-Driven Per-Cell Retrieval Improvements](#schema-driven-per-cell-retrieval-improvements). | A0: `qwen/qwen3.8-27b` Batch 3b-2 baseline (`0.8328` on `dev_suite`). Step 1 (Batch 4b-1, GPU eval): evaluate landed header-bound subtable chunking + 2-level section hierarchy + CPU-1 derived-calculation prompt grounding on `dev_check_suite` (`345` det cells). Step 2: test additive schema/unit query hints only where offline retrieval misses remain. | Verify that offline recall@12 lift (`0.8007 -> 0.8142`) and derived-calc prompt grounding convert into net `dev_check_suite` accuracy lift. |
| **D. Guarded Vision Acceptance And Caching** | [Targeted Vision Acceptance And Per-Figure Caching](#targeted-vision-acceptance-and-per-figure-caching). | D0: `skip_when_strong_text_evidence=True` + Batch 1 modality-aware figure provenance + Batch 4b-2 vision cache & concise rescue guard. Step 1 (Batch 4b-2, GPU eval): measure cache hits, vision runtime savings, and visual-field accuracy on `dev_check_suite` (`10` visual cells). | Separate call sharing from value-override rules; judge by accepted-correct-per-added-call and `evidence_grounding_precision`. |
| **C. Closed-World-Safe Uncertainty Recovery** | [Closed-World-Safe Uncertainty-Gated Recovery](#closed-world-safe-uncertainty-gated-recovery). | C0: clean baseline after Batch 4b-1/2 (`recall_rescue_enabled=False`). Step 1 (Batch 4b-3, GPU ablation): flip `recall_rescue_enabled=True` with `recall_rescue_max_cells_per_paper=2` and anchored `inferred_strong` exclusion on `dev_check_suite`. | Protect `not_found_f1` and closed-world `inferred` precision; adopt as default only if recovered-correct exceeds recovered-wrong + false fills per added minute. |
| **B & E. Conditional Candidate Memory And Failure-Driven Prompt/Selector Tuning** | [Failure-Driven Prompt Repair](#failure-driven-prompt-repair), [Schema-Conditioned Paper Context](#schema-conditioned-paper-context), [Candidate Selection And Normalization](#candidate-selection-and-normalization), and [Batch-Then-Verify Hybrid](#batch-then-verify-hybrid). | Inspect residual `DEV` (`355` cells) errors after Batch 4b-1..3 before running any further prompt/selector or B1b candidate-memory ablation. | Avoid speculative prompt/selector complexity unless residual `DEV` errors show a concrete bottleneck. |

## Priority 1: Batch 4b Extraction Quality Bets (CPU Prep Done, GPU Eval Pending)

### Table-Aware Retrieval Units

| Field | Details |
|---|---|
| **Problem** | Flattened `table_region` text lost row-header, column-header, subgroup, and unit alignment, while naive line-splitting (rejected A3) bloated prompts; across our 9-dataset benchmark, many `L2`/`L3` target values live in multi-arm tables and nested experiment sections. |
| **Direction** | CPU prep is landed on `main` (`retrieval.py`): 8-row header-bound Markdown subtable chunking (`_split_table_block_into_subtables`) + 2-level hierarchical section-context propagation (`_update_section_hierarchy`, e.g., `Experiment 2 > Participants`). Next step is live GPU verification on `dev_check_suite` (`345` det cells) paired with Batch CPU-1 derived-calculation prompt grounding. |
| **Why it might work** | Header-bound subtable chunks preserve `(arm/alloy/sample, metric+unit) -> value` structure for BM25 and LLM reading without exploding chunk count, and 2-level section breadcrumbs prevent sub-experiment cross-talk on `multi_experiment_claims`. |
| **Evidence so far** | Offline CPU gold recall@12 audit across `DEV` improved `237/296 (0.8007) -> 241/296 (0.8142)` with `+5.7 pp` on `multi_experiment_claims`, `+1.6 pp` on `covid19_ct_cohorts`, and `0` regressions. |
| **Generality risk** | Degrades cleanly to existing block text when PDF table grids are malformed; strictly structural with zero domain names. |
| **Runtime/cost risk** | Negligible (`<=1%` chunk overhead). |
| **Test** | Run `qwen/qwen3.8-27b` on `dev_check_suite` (`345` det cells) and compare per-benchmark accuracy against the `0.8338` Batch 3b-2 baseline (`multi_experiment_claims` `0.7000`, `materials` `0.8700`). |
| **Decision criterion** | Net `dev_check_suite` accuracy gain (especially `multi_experiment_claims` and `materials`) with `<=5%` runtime overhead and no drop in `evidence_grounding_precision`. |

### Targeted Vision Acceptance And Per-Figure Caching

| Field | Details |
|---|---|
| **Problem** | `dev_check_suite` (`10` visual cells) and `holdout_suite` (`15` visual cells) require reading figure panels, schematics, and plot counts, while multiple columns hitting the same figure previously issued duplicate vision calls and empty-text figure rescues bypassed `apply_concise_value_guard`. |
| **Direction** | CPU prep is landed on `main` (`extraction/figures.py`, `pipeline.py`, `orchestrator.py`): per-run `(pdf_id, figure_id, image_source, column_name, column_description)` vision cache (`cache_hit` diagnostics) + concise value guard on empty-text figure rescue. Next step is live GPU verification on `dev_check_suite` and visual-cell error inspection. |
| **Why it might work** | Eliminates duplicate multimodal inference across columns sharing the same figure/query and prevents verbose figure rescue prose from failing strict deterministic scoring. |
| **Evidence so far** | Unit tests pass (`test_batch4b_rescue_and_vision_cache.py`); prior D3 experiment proved `+0.12` upside on figure fields once Batch 1 fixed figure provenance scoring. |
| **Generality risk** | Never allows ungrounded vision guesses to overwrite verbatim-anchored `direct_strong` text on non-visual columns. |
| **Runtime/cost risk** | Net runtime reduction via caching + `skip_when_strong_text_evidence=True`. |
| **Test** | Evaluate on `dev_check_suite` (`345` cells, including visual columns); inspect vision calls, cache hits, adopted rescues, and `evidence_grounding_precision`. |
| **Decision criterion** | Positive or neutral net accuracy with equal or higher `evidence_grounding_precision` and zero non-visual precision regression. |

### Closed-World-Safe Uncertainty-Gated Recovery

| Field | Details |
|---|---|
| **Problem** | Broad recall rescue (C1: `0.46`) and wide prepared-index rescue (C2: `39/47` cells, `20.15m`) previously fired on every `inferred_from_evidence` cell—which would falsely fire on every valid closed-world absence answer (`no`, `none`, `0`, `not_addressed`). |
| **Direction** | CPU prep is landed on `main` (`extraction/figures.py`, `config/models.py`, `pipeline.py`, `orchestrator.py`): verbatim-anchored `inferred_strong` cells skip rescue, and recovery is capped at `retrieval.recall_rescue_max_cells_per_paper=2` using prepared-index `top_k=18`. Default stays `recall_rescue_enabled=False` until live GPU ablation proves net lift. |
| **Why it might work** | Restricting recovery to `<=2` genuine retrieval misses per paper protects `not_found_f1` and closed-world `inferred` precision while recovering missed late-section/table facts at minimal latency cost. |
| **Evidence so far** | Unit tests pass (`test_batch4b_rescue_and_vision_cache.py`); Batch 3b-2 `DEV` error analysis showed remaining abstentions concentrated in a small number of cells per paper. |
| **Generality risk** | Must not coax false fills on genuine open-world `NOT_FOUND` cells. |
| **Runtime/cost risk** | Very low (`<=2` extra text calls per paper when enabled). |
| **Test** | Run single-variable ablation (`recall_rescue_enabled=True` vs. `False`) on `dev_check_suite` (`345` det cells) with `qwen/qwen3.8-27b`; measure recovered-correct, recovered-wrong, `false_answer_rate_on_not_found`, and runtime delta. |
| **Decision criterion** | `recovered_correct > recovered_wrong + false_fills_on_not_found`, preserved `not_found_f1`, and positive `correct_grounded_cells_per_minute` gain before changing default. |

## Priority 2: Failure-Driven And Conditional Extraction Bets

### Failure-Driven Prompt Repair

| Field | Details |
|---|---|
| **Problem** | Batch 3b-2 `DEV` error audit (`qwen/qwen3.8-27b`, `0.8328` on `355` cells) revealed `19/55` missed cells were `unresolved` abstentions on simple derived ratios, percentages, and explicit group counts (`8/10` `UTS-to-YS`, `9/10` `Between-subject groups (N)`, `2` `100%` prevalence cells). |
| **Direction** | **Batch CPU-1** landed the domain-agnostic derived-calculation grounding rule (`state='inferred'`, `source_type='calculation'`, `calculation` formula + verbatim operand quotes) in both `default` and `checklist_guided` bundles. Next step is live GPU verification on `dev_check_suite`, followed by inspecting residual error classes (`>=10` missed cells) before adding any further prompt rules. |
| **Why it might work** | Directly targets the single largest remaining deterministic failure mode (`35%` of all `DEV` misses) without weakening open-world abstention on genuinely missing facts. |
| **Evidence so far** | Direct `DEV` error taxonomy audit on `b3b2_dev_suite_qwen38_rep2` (`19/55` misses); unit tests pass (`test_prompts.py`). |
| **Generality risk** | Strictly domain-agnostic (requires verbatim quoted operands in the paper for every derived calculation). |
| **Runtime/cost risk** | Negligible (`~60` prompt tokens). |
| **Test** | Evaluate on `dev_check_suite` (`345` det cells) as part of the Batch 4b GPU pass; verify `materials` (`UTS-to-YS`) and `multi_experiment_claims` (`Between-subject groups (N)`) lift with zero regression on `not_found_f1`. |
| **Decision criterion** | Net `+2%` or better lift on the targeted derived-calculation cells with `0` regression on `not_found_f1` or `evidence_grounding_precision`. |

### Schema-Conditioned Paper Context

| Field | Details |
|---|---|
| **Problem** | External whole-paper frontier runs see cross-section context simultaneously, whereas per-cell retrieval sees isolated chunks, and naive prompt-injected candidate lists (B1) hurt `e4b` (`0.48`). |
| **Direction** | Treat **Batch 4b-4 (B1b)** as conditional on residual cross-section misses after Batch 4b-1..3 GPU evaluation: mine generic schema-typed candidates over the cached prepared index, measure **offline candidate hit rate on CPU** against missed `DEV` cells first, and expose candidates strictly to selector/verifier or C3 recovery—never injected blindly into every first-pass prompt. |
| **Why it might work** | Offline hit-rate auditing decouples candidate mining quality from prompt distraction, and `qwen/qwen3.8-27b` handles verifier prompts cleanly. |
| **Evidence so far** | Rejected B1 prompt injection (`0.48` on `e4b`, 120 advisory candidates; `experiment-results.md#schema-candidate-census-prompt-injection-b1`). |
| **Generality risk** | Derive candidate extractors strictly from `field_type`, declared units, and general schema patterns—never benchmark column names. |
| **Runtime/cost risk** | Low if deterministic/cached per `(pdf_id, schema_hash)` and consulted only on uncertain or competing-candidate cells. |
| **Test** | Measure offline candidate recall on missed `DEV` cells first; only if high, evaluate verifier-gated B1b on `dev_check_suite`. |
| **Decision criterion** | High offline hit rate on missed `L3` cells and positive net `dev_check_suite` score-per-minute gain. |

### Schema-Driven Per-Cell Retrieval Improvements

| Field | Details |
|---|---|
| **Problem** | After Batch 3b-0 removed legacy MPRA query hints, specific methods instruments, cohort subgroups, or synonymous technical terms may still rank below topical introduction/discussion paragraphs when column names use abstract wording. |
| **Direction** | Test additive, strictly schema-derived lexical expansions (extracting content terms, parenthetical units, and `allowed_values` tokens from the user's `schema.csv`) validated via offline CPU recall@k diffs across the `57` canonical PDFs before any LLM run. |
| **Why it might work** | Improving recall@k in `<2s` of CPU lexical scoring is virtually free compared to second-pass LLM calls. |
| **Evidence so far** | Prepared-index retrieval across 75 cells took `2.0s` total in `main_a4` (`rerank_ms_total: 0.82s`). |
| **Generality risk** | Zero hardcoded domain dictionaries—expansions must come exclusively from the active table schema (`column_name`, `description`, `allowed_values`). |
| **Runtime/cost risk** | Negligible (pure CPU lexical scoring). |
| **Test** | Verify positive offline gold-evidence recall@k diffs on `DEV` PDFs before running `dev_check_suite`. |
| **Decision criterion** | Measurable offline gold-chunk recall@k lift and higher `dev_check_suite` accuracy without runtime regression. |

### Candidate Selection And Normalization

| Field | Details |
|---|---|
| **Problem** | When competing candidates arise across first-pass text, guarded vision (Batch 4b-2), or capped recovery (Batch 4b-3), inconsistent unit/range formatting or tie-breaking can pick the weaker candidate. |
| **Direction** | Pair deterministic schema-driven format normalization (`field_type`, `allowed_values`, `numeric_value_form`) with narrow selector invocation only when genuinely distinct candidates exist (text vs. figure or first-pass vs. C3/B1b), without reintroducing rejected broad selector guardrails (`0.40` / `0.46`). |
| **Why it might work** | Deterministic normalization has zero LLM cost and keeps `proposed_value` clean for human review and export. |
| **Evidence so far** | Rejected broad 2026-06-03 selector guardrails (`0.40`, `0.46`); `candidate_selection` ran 10 times with 5 value changes in `main_a4`. |
| **Generality risk** | Drive normalization strictly from declared `field_type` and `allowed_values`—never benchmark column names. |
| **Runtime/cost risk** | Near-zero for deterministic normalization; low when LLM tie-breaking runs on `<10%` of cells. |
| **Test** | Test deterministic normalizer rules separately from any LLM selector adjustment on `dev_check_suite`. |
| **Decision criterion** | Positive net value-change accuracy (`flips_to_correct > flips_to_wrong`) with minimal runtime impact. |

## Priority 3: Longer-Term Or Riskier Ideas

### Advisory Schema Planning

| Field | Details |
|---|---|
| **Problem** | Schema planning could annotate likely evidence modalities and units once per schema, whereas authoritative planners previously hurt accuracy (`0.50–0.56` vs `0.62`). |
| **Direction** | Revisit only as non-blocking advisory metadata (`planning/column_plan.json`) for retrieval or vision hints—never allowed to skip per-cell extraction or discard retrieved evidence. |
| **Why it might work** | One lightweight per-schema pass could automate visual-field and unit hints on arbitrary user spreadsheets without hardcoded rules. |
| **Evidence so far** | Authoritative deterministic and LLM-primary column planning underperformed per-cell baseline (`experiment-results.md#llm-primary-column-planning`). |
| **Generality risk** | High if planner classifications act as hard filters. |
| **Runtime/cost risk** | Low (amortized once per schema, not per cell). |
| **Test** | Compare on `dev_check_suite` plus unseen non-benchmark schemas only after Batch 4b retrieval/vision gates stabilize. |
| **Decision criterion** | Improves unseen-schema retrieval or vision gating without lowering `dev_check_suite` score. |

### Batch-Then-Verify Hybrid

| Field | Details |
|---|---|
| **Problem** | Direct row/paper batching hurt accuracy (`0.5681` and `0.6040` vs `0.6517`) and failed to speed up runs, yet external whole-paper runs show global paper context helps synthesis fields. |
| **Direction** | Consider batching strictly as an optional global candidate generator whose outputs must be verified cell-by-cell against anchored passages (Bundle B3), never as the direct proposal source. |
| **Why it might work** | One global read can spot cross-section relationships while per-cell verification prevents cross-column contamination. |
| **Evidence so far** | Rejected `Field-Group Deterministic` (`0.6040`, `87.6m`) and `Paper-Batch` (`0.5681`, `88.8m`); depends on B1b proving candidate verification works first. |
| **Generality risk** | Batch prompts can bias adjacent columns toward shared numbers or conditions. |
| **Runtime/cost risk** | High unless it replaces downstream recovery/vision calls. |
| **Test** | Revisit only after B1b verifier-gated paper context succeeds. |
| **Decision criterion** | Beats single-cell + B1b on both accuracy and score-per-minute across `dev_suite`. |

## Parking Lot

Add only low-priority or underspecified ideas here, and promote them into a priority section once they have a clear test path.

- [Ideas for literature showcases and benchmarks](../research/benchmark-candidates.md) catalogs published dual-reviewer reference tables and claim-extraction workflows feeding Workstream 4 showcases.
