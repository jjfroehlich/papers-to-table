# Improvement Ideas

This file is the prioritized backlog of untested or not-yet-resolved improvement ideas covering extraction quality, vision, recovery, and longer-term architecture. Completed deterministic fixes, benchmarked experiments, dev-checks that decide a direction, and rejected ideas belong in `specs/experiment-results.md`.

## Outline

- [Purpose And Rules](#purpose-and-rules)
- [Idea Entry Format](#idea-entry-format)
- [Current Priorities](#current-priorities)
- [Experiment Bundles And Dependencies](#experiment-bundles-and-dependencies)
- [Priority 1: Failure-Driven And Conditional Extraction Bets](#priority-1-failure-driven-and-conditional-extraction-bets)
- [Priority 2: Longer-Term Or Riskier Ideas](#priority-2-longer-term-or-riskier-ideas)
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

1. **Canonical Simplification & Task-Agnostic Context (Priority 1 below):**
   - Validate [Universal Paper-Prefix Context & Task-Agnostic Simplification](#universal-paper-prefix-context-and-task-agnostic-simplification) (`Abstract + Section Outline` in cached paper prefix, universal schema-granularity prompt, removal of `answer_mode` slot-stealing, and empty-table `style_profiles` bug fix) on `dev_suite` (`qwen/qwen3.8-27b`) via `optimizer diff` against `ft_j1_qdev` (`0.8266` weighted `DEV`).
   - Run the `<30s` Stage-0 offline `recall@12` screen for [Hybrid BM25 And Local Embedding RRF Retrieval](#hybrid-bm25-and-local-embedding-rrf-retrieval) across the 31 cached `DEV` PDFs before deciding whether an embedding model is worth adding to live extraction.
2. **Next iterative / auto-optimization candidates (Priority 1–2 below):**
   - Only pursue residual failure-driven bets (`Schema-Driven Per-Cell Retrieval`, `Candidate Selection And Normalization`, `Schema-Conditioned Paper Context` B1b, or confounded pre-Nov-2026 `D3`/`E2`) using the deterministic 3-stage funnel (`CPU` -> `dev_fast_suite` -> `dev_check_suite` + `optimizer diff`).
3. Preserve strict generality across research fields, publishers, and unknown schemas; never encode publisher-named, benchmark-specific, or task-type-hardcoded shortcuts in production logic.

## Experiment Bundles And Dependencies

The priority sections below are the active backlog. Completed foundations (Batch 1–4a, Batch 3b-0 generality cleanup, Batch 3b-2 `qwen/qwen3.8-27b` default + `gemma-4-26b-a4b` fast dev-check + 2-judge `L4b` calibration, Batch 3b-3 `rationale_mode=all_proposals`, Batch 4b-1/2 + CPU-1/2 kept at `+3.38 pp`, Batch 4b-3 `recall_rescue_enabled=True` rejected, and 2026-11-26 Free-Text / Author-Claim + `atomic_checklist_v2` 9-dataset validation) are recorded in `specs/spec.md` and `specs/experiment-results.md`.

| Bundle | Includes | Suggested ablation ladder | Interpretation |
|---|---|---|---|
| **S. Canonical Simplification & Hybrid RAG** | [Universal Paper-Prefix Context And Task-Agnostic Simplification](#universal-paper-prefix-context-and-task-agnostic-simplification), [Hybrid BM25 And Local Embedding RRF Retrieval](#hybrid-bm25-and-local-embedding-rrf-retrieval). | 1. Validate universal paper-prefix + `answer_mode` removal + empty-table `style_profiles` fix on `dev_suite`. 2. Benchmark offline `recall@12` of BM25 + local embedding RRF (`<30s`) before any live LLM test. | Simplifies architecture and removes regex task-shape heuristics while preserving or lifting `0.8389` 9-dataset accuracy. |
| **A. Schema-Driven Per-Cell Retrieval** | [Schema-Driven Per-Cell Retrieval Improvements](#schema-driven-per-cell-retrieval-improvements). | Test additive schema/unit/allowed-value query hints only where offline CPU recall@12 misses remain on the 666-cell corpus. | Verify offline recall@12 lift before running `dev_fast_suite` / `dev_check_suite`. |
| **B & E. Conditional Candidate Memory And Failure-Driven Prompt/Selector Tuning** | [Schema-Conditioned Paper Context](#schema-conditioned-paper-context), [Candidate Selection And Normalization](#candidate-selection-and-normalization), and [Batch-Then-Verify Hybrid](#batch-then-verify-hybrid). | Inspect residual `DEV` (`393` cells, including `48` `L4b` author-claim cells) errors after Bundle S before running any further prompt/selector or B1b candidate-memory ablation. | Avoid speculative prompt/selector complexity unless residual `DEV` errors show a concrete bottleneck. |

## Priority 1: Failure-Driven And Conditional Extraction Bets

### Universal Paper-Prefix Context And Task-Agnostic Simplification

| Field | Details |
|---|---|
| **Problem** | `answer_mode` (`concise` / `synthesis` / `narrative`) relies on English column-name regexes, injects hardcoded author-claim instructions even on general protocol/cohort summaries, and steals 3 of 12 retrieval slots for `Abstract/Intro/Conclusion`; meanwhile `_heuristic_profile()` in `style_profiles.py` injects contradictory `Expected length: single_value` + `Value shape: free text` when template columns have `0` pre-filled cells (`56%` of benchmark PDFs also exceed `14k` tokens, ruling out full-text stuffing on 24 GB VRAM). |
| **Direction** | Prepend a compact paper `Section Outline` + `Abstract` (~300–400 tokens total) once in the KV-cached paper-level prompt prefix alongside `Title`/`Authors`/`Year`, replace `answer_mode` prompt branching with one universal schema-granularity + present-study + multi-quote prompt, remove `answer_mode` slot-stealing from `retrieval.py` (keeping universal `-0.08` backmatter downweighting), and make `_heuristic_profile()` a no-op when `filled_values` is empty. |
| **Why it might work** | Prefix KV-caching gives every cell whole-paper orientation and missing-section visibility (e.g., omitted `Methods`) at near-zero token cost while freeing all 12 retrieval slots for query-driven passages and removing contradictory `single_value` style instructions on prose columns. |
| **Evidence so far** | `ft_j1_qdev` (`0.8266` `DEV`, `0.8885` det) and `ft_j3_qhold` (`0.8615` `HOLDOUT`) proved global thesis context + multi-quote attribution lift `L4b` by `+6.7` to `+30.0 pp`; corpus token audit (`57` PDFs: `p50=14.1k`, `p90=35.3k`, `max=56.1k`) confirms compact prefix + `top_k=12` fits `16k` VRAM cleanly. |
| **Generality risk** | Very low — eliminates English keyword mode-classification regexes, claim-specific prompt branches, and user-facing `answer_mode` options. |
| **Runtime/cost risk** | Low (~300–400 extra shared-prefix tokens computed once per paper in LM Studio's KV cache). |
| **Test** | Unit tests + `dev_suite` (`393` cells: `345` det + `48` `L4b`, `qwen/qwen3.8-27b`) compared against `ft_j1_qdev` via `paper-optimizer diff`. |
| **Decision criterion** | Non-inferior or higher `dev_suite` deterministic and `L4b` scores (`Δ >= -0.005` with net cell wins >= 0 and intact grounding/`NOT_FOUND` guardrails) while deleting `answer_mode` complexity. |

### Hybrid BM25 And Local Embedding RRF Retrieval

| Field | Details |
|---|---|
| **Problem** | Pure lexical retrieval (`0.7 * BM25 + 0.3 * coverage`) misses passages when user schema phrasing (`"Main clinical conclusion"`, `"Sample preparation workflow"`, `"Limitations"`) shares zero keywords with the sentences stating those facts, which previously forced hand-tuned `+0.12`/`+0.10` regex score nudges in `retrieval.py`. |
| **Direction** | Test classic Within-Document Hybrid RAG: combine lexical BM25 rankings with dense cosine-similarity rankings from a tiny local embedding model (e.g., `bge-small-en-v1.5` [`36 MB`] or `nomic-embed-text-v1.5` [`84 MB`] via LM Studio `POST /v1/embeddings`, cached per parsed document) using parameter-free Reciprocal Rank Fusion (`1/(60 + r_bm25) + 1/(60 + r_embed)`), without regex score nudges. |
| **Why it might work** | BM25 captures exact identifiers, units, and accessions (`GSE...`, alloy compositions), while dense embeddings capture semantic equivalence across arbitrary phrasing without task-specific regexes. |
| **Evidence so far** | Both GGUF embedding models (`36 MB` and `84 MB`) are already available locally in LM Studio; lexical prepared-index scoring takes `<30 ms/paper`. |
| **Generality risk** | Low for domain/schema generality (strictly more general than English keyword regexes), though requiring an embedding model in LM Studio adds setup friction if made mandatory rather than optional/bundled. |
| **Runtime/cost risk** | Stage-0 offline test is `<30s` total; in live runs, embedding ~80 chunks once per paper adds `<0.5s/paper` unless LM Studio swaps models when VRAM is tight (must verify co-residency with `18.3 GiB` LLMs on 24 GB VRAM). |
| **Test** | **Stage 0 (`<30s`, 0 LLM chat calls):** measure offline gold-quote `recall@12` across all 31 cached `DEV` PDFs comparing (a) regex-free BM25+coverage, (b) current BM25 + typed regex nudges, and (c) Hybrid BM25 + Embedding RRF, plus verify LM Studio co-residency so loading embeddings never evicts the main LLM. Promote to `dev_fast_suite` / `dev_suite` only if Stage 0 wins clearly. |
| **Decision criterion** | Clear offline `recall@12` gain over lexical BM25 across `DEV` (especially `L3`/`L4b` misses), zero LLM eviction in LM Studio, and positive paired `optimizer diff` on `dev_suite`. |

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

## Priority 2: Longer-Term Or Riskier Ideas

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
