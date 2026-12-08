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
- [Candidate Literature Showcases & Future Benchmarks](#candidate-literature-showcases--future-benchmarks)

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

1. **Completed Bundle S & Next Benchmarks (recorded in `specs/experiment-results.md`):**
   - Universal Paper-Prefix Context & Task-Agnostic Simplification was **Verified & Kept** across all 9 domains (`q38d2` `DEV`: `0.8266 -> 0.8669` [`+4.03 pp`, `p=0.0153`]; `q38h4` `HOLDOUT`: `0.8615 -> 0.9001` paired [`+3.86 pp`, `p=0.0428`], `86.74%` across `666/666` cells after the `q38c1` single-instance `covid19` rerun).
   - Hybrid BM25 + Local Embedding RRF (`text-embedding-bge-small-en-v1.5`) was **Rejected at Stage 0** (`recall@12` `0.6766` vs. `0.7129` current BM25 + typed nudges across `30` `DEV` PDFs / `303` cells).
2. **Evidence-driven active priorities (from post-Bundle-S 666-cell miss & vision-ROI analysis):**
   - **Priority 1 (highest ROI):** (1) `L4b` Author-Claim Faithfulness & Scope Grounding (`54.7%` of all remaining Qwen 3.8 27B loss is in `L4b`, with `18/29` exact zeros triggered by `checklist_faithfulness_contradiction`), (2) Vision Trigger Pre-Filter & Planner Calibration (figure review consumes `20.8%` of extraction time [`25.8m` Qwen / `66.9m` Inkling] while skipping `92.7%` of triggered cells on Qwen, yet succeeds on `14/16` reviewed cells), and (3) Deterministic Normalization & Concise-List Selection (narrowly targeting verbose multi-value leakage inside the `24` deterministic `wrong_value` misses).
   - **Priority 2 (conditional / lower leverage):** `Schema-Driven Per-Cell Retrieval`, `Schema-Conditioned Paper Context` (`B1b`), `Advisory Schema Planning`, and `Batch-Then-Verify Hybrid` — only `6` `DEV` (`11` total) deterministic `false_NOT_FOUND` misses remain across `579` cells, so retrieval recall is no longer the primary bottleneck.
3. Preserve strict generality across research fields, publishers, and unknown schemas; never encode publisher-named, benchmark-specific, or task-type-hardcoded shortcuts in production logic. Validate every candidate through the deterministic 3-stage funnel (`CPU` offline audit -> `dev_fast_suite` -> `dev_check_suite` + `optimizer diff`).

## Experiment Bundles And Dependencies

The priority sections below are the active backlog. Completed foundations (Batch 1–4a, Batch 3b-0 generality cleanup, Batch 3b-2 `qwen/qwen3.8-27b` default + `gemma-4-26b-a4b` fast dev-check + 2-judge `L4b` calibration, Batch 3b-3 `rationale_mode=all_proposals`, Batch 4b-1/2 + CPU-1/2 kept at `+3.38 pp`, Batch 4b-3 `recall_rescue_enabled=True` rejected, 2026-11-26 Free-Text / Author-Claim + `atomic_checklist_v2` 9-dataset validation, and 2026-11-30 Bundle S universal paper-prefix kept / `bge-small` RRF rejected) are recorded in `specs/spec.md` and `specs/experiment-results.md`.

| Bundle | Includes | Suggested ablation ladder | Interpretation |
|---|---|---|---|
| **F. `L4b` Faithfulness & Scope Grounding** | [`L4b` Author-Claim Faithfulness & Scope Grounding](#l4b-author-claim-faithfulness-and-scope-grounding). | Audit the `18` `checklist_faithfulness_contradiction` `DEV` cells on CPU first, then test a narrow synthesis grounding guardrail or quote-verification pass on `dev_suite` (`48` `L4b` cells). | Highest accuracy headroom (`54.7%` of all remaining loss). |
| **D. Vision Trigger Pre-Filter & Planner Calibration** | [Vision Trigger Pre-Filter And Planner Calibration](#vision-trigger-pre-filter-and-planner-calibration). | Audit the `204` planner-skipped cells in `run_stats.json` on CPU first to measure risk-free runtime savings before testing any planner/trigger threshold change on `dev_check_suite`. | Highest runtime-efficiency win (`~15%` wall-clock savings) plus targeted `L3` rescue headroom. |
| **E. Concise-List Normalization & Selector** | [Candidate Selection And Normalization](#candidate-selection-and-normalization). | Isolate deterministic schema-driven normalization on `DEV` `wrong_value` misses before changing any LLM selector prompt. | Zero-LLM-cost cleanup for verbose list / multi-value leakage. |
| **A & B. Conditional Retrieval & Paper Context** | [Schema-Driven Per-Cell Retrieval Improvements](#schema-driven-per-cell-retrieval-improvements), [Schema-Conditioned Paper Context](#schema-conditioned-paper-context), [Advisory Schema Planning](#advisory-schema-planning), and [Batch-Then-Verify Hybrid](#batch-then-verify-hybrid). | Only revisit if offline CPU `top_k=12` checks on the `6` `DEV` `false_NOT_FOUND` cells prove genuine retrieval misses. | Low leverage until `L4b` faithfulness and vision-trigger overhead are addressed. |

## Priority 1: Failure-Driven And Conditional Extraction Bets

### `L4b` Author-Claim Faithfulness And Scope Grounding

| Field | Details |
|---|---|
| **Problem** | Across all 9 datasets (`666` cells), `qwen/qwen3.8-27b` scores `93.1%` on deterministic `L1`–`L4a` cells but `44.4%` on `L4b` author-claim/synthesis cells (`54.7%` of all remaining loss: `48.33 / 88.33` cell-equivalents), with `18/29` exact-`0.0` `L4b` cells zeroed by `checklist_faithfulness_contradiction` (plus `3` scope/attribution penalties). |
| **Direction** | Audit the `DEV` `L4b` `faithfulness_reason` logs on CPU first to classify over-extrapolation vs. cross-experiment scope mixing, then test a narrow synthesis-grounding prompt constraint (state only claims/numbers directly present in the cited verbatim quotes and explicitly bound to the active row scope) or a lightweight `L4b`-only quote-faithfulness verification check. |
| **Why it might work** | Most zeroed `L4b` proposals already capture the core claim but add an ungrounded specific detail or mix arms/experiments; preventing over-extrapolation recovers full checklist credit without needing broader retrieval. |
| **Evidence so far** | Post-Bundle-S `q38d2`/`q38c1`/`q38h4` miss audit: `L4b` mean `44.4%` (`37.7%` `DEV`, `52.8%` `HOLDOUT`), `18` faithfulness-contradiction zeros (`multi_experiment_claims` caveats `6.7%`, `materials` mechanism `20.0%`, `road_ecology` management `21.9%`), whereas `Inkling 2 Mini` reaches `50.7%` on the exact same `L4b` cells. |
| **Generality risk** | Low if phrased purely as a general evidence-faithfulness and row-scope attribution rule for open-ended text fields—never mentioning benchmark names or specific claim types. |
| **Runtime/cost risk** | Zero for a prompt-grounding refinement; low (`<=13%` of cells) if adding an `L4b`-only verification pass. |
| **Test** | Offline CPU audit of `DEV` `L4b` `faithfulness_reason` strings first, then `dev_suite` (`393` cells, `48` `L4b`) paired diff against `q38d2`/`q38c1` using the 2-judge `atomic_checklist_v2` panel. |
| **Decision criterion** | Significant `DEV` `L4b` lift (`>= +5 pp`, fewer faithfulness contradictions) with zero regression on `L1`–`L4a` deterministic accuracy (`>= 93%`) and `NOT_FOUND` F1. |

### Vision Trigger Pre-Filter And Planner Calibration

| Field | Details |
|---|---|
| **Problem** | Figure review consumes `20.8%` of total extraction time on `qwen/qwen3.8-27b` (`25.8m / 124.2m`, `220` triggered cells) and `20.4%` on `Inkling 2 Mini` (`66.9m / 327.9m`, `270` triggered cells), yet Qwen's LLM planner skips `204/220` (`92.7%`) of triggered cells—mostly non-visual text/metadata/abstention cells—while `14/16` (`87.5%`) of actually reviewed cells succeed (`9` rescues). |
| **Direction** | Audit the `204` planner-skipped cells in `diagnostics/run_stats.json` on CPU to identify safe deterministic pre-filters before invoking the LLM planner (e.g., skip planner when `text_unclear` occurs on non-visual metadata/text fields with zero figure-caption overlap), and check whether Qwen's planner is overly conservative on genuinely visual `L3` cells compared to `Inkling 2 Mini` (`75` approvals, `90.5%` `L3` vs. Qwen's `16` approvals, `87.8%` `L3`). |
| **Why it might work** | Eliminating wasted planner LLM calls on clearly non-visual cells cuts `~15%` wall-clock runtime with zero quality loss, while preserving or slightly sharpening vision routing on true figure/chart fields. |
| **Evidence so far** | Post-Bundle-S `run_stats.json` ROI rollup: `covid19` (`28` trig → `0` rev, `3.0m`), `materials` (`46` trig → `1` rev, `5.1m`), `multi_exp` (`25` trig → `0` rev, `2.6m`), `road_ecology` (`27` trig → `0` rev, `2.8m`); meanwhile `electrochemical` (`4/5` rescued), `genome_editing` (`3/6` rescued), and `spatial` (`2/2` rescued) showed high vision value. |
| **Generality risk** | Low if pre-filtering uses only generic schema `field_type`/modality cues and retrieved figure-caption overlap—never dataset or column names. |
| **Runtime/cost risk** | Strongly positive (net runtime reduction of `~10–18%` on local GPUs). |
| **Test** | CPU replay on existing `DEV` `run_stats.json` to verify `0` lost rescues among newly pre-filtered cells, then `dev_check_suite` paired diff (`optimizer diff`). |
| **Decision criterion** | Meaningful runtime reduction (`>= 10%`) with non-negative `dev_check_suite` score and `0` lost vision rescues (or net `L3` accuracy gain if planner calibration is tested separately). |

### Candidate Selection And Normalization

| Field | Details |
|---|---|
| **Problem** | Of the `40` remaining deterministic (`L1`–`L4a`) misses across `579` cells on `qwen/qwen3.8-27b`, `24` (`18` `DEV`) are non-empty `wrong_value` mismatches—many driven by verbose lists or multi-value leakage (e.g., full cell-line descriptions instead of concise names, `fly, human` vs. `fly`, `FCC, L12` vs. `FCC`) or inconsistent tie-breaking when competing candidates exist. |
| **Direction** | Pair deterministic schema-driven format normalization (`field_type`, `allowed_values`, `numeric_value_form`, concise-list discipline) with narrow selector invocation only when genuinely distinct candidates exist (text vs. figure or first-pass vs. recovery), without reintroducing rejected broad selector guardrails (`0.40` / `0.46`). |
| **Why it might work** | Deterministic normalization has zero LLM cost, fixes formatting/conciseness misses cleanly, and keeps `proposed_value` crisp for human review and export. |
| **Evidence so far** | Post-Bundle-S `DEV` miss audit shows `mpra :: Model system` (`20%`, `4/5` verbose-list misses) and multi-value leakage (`Species`, `Crystal structure phase`, `Library sequence origin`) dominate deterministic `wrong_value` errors; rejected broad 2026-06-03 selector guardrails (`0.40`, `0.46`) remain excluded. |
| **Generality risk** | Drive normalization strictly from declared `field_type` and `allowed_values`—never benchmark column names. |
| **Runtime/cost risk** | Near-zero for deterministic normalization; low when LLM tie-breaking runs on `<10%` of cells. |
| **Test** | Audit `DEV` `wrong_value` misses on CPU first; test deterministic normalizer rules separately from any LLM selector adjustment on `dev_check_suite`. |
| **Decision criterion** | Positive net value-change accuracy (`flips_to_correct > flips_to_wrong`) with zero runtime regression. |

## Priority 2: Longer-Term Or Riskier Ideas

### Schema-Driven Per-Cell Retrieval Improvements

| Field | Details |
|---|---|
| **Problem** | After Bundle S, only `11` deterministic `false_NOT_FOUND` misses remain across `579` cells (`6` on `DEV`), so retrieval recall is no longer the primary bottleneck—though abstract column wording can still rank methods/cohort chunks below introduction/discussion paragraphs on a handful of cells. |
| **Direction** | Audit whether the `6` `DEV` `false_NOT_FOUND` cells actually missed `top_k=12` on CPU first; only if true retrieval misses exist, test additive, strictly schema-derived lexical expansions (`column_name`, `description`, parenthetical units, `allowed_values`) validated via offline CPU `recall@12` diffs (`> 0.7129`) before any LLM run. |
| **Why it might work** | Improving `recall@12` in `<2s` of CPU lexical scoring is virtually free compared to second-pass LLM calls. |
| **Evidence so far** | Stage-0 offline benchmark (`stage0_hybrid_rag.json`) established `0.7129` `recall@12` for current BM25 + typed nudges (beating `bge-small` RRF `0.6766`); only `6` `DEV` deterministic `false_NOT_FOUND` misses remain post-Bundle-S. |
| **Generality risk** | Zero hardcoded domain dictionaries—expansions must come exclusively from the active table schema (`column_name`, `description`, `allowed_values`). |
| **Runtime/cost risk** | Negligible (pure CPU lexical scoring). |
| **Test** | Verify positive offline gold-evidence `recall@12` diffs on `DEV` PDFs before running `dev_check_suite`. |
| **Decision criterion** | Measurable offline gold-chunk `recall@12` lift (`> 0.7129`) and higher `dev_check_suite` accuracy without runtime regression. |

### Schema-Conditioned Paper Context

| Field | Details |
|---|---|
| **Problem** | External whole-paper frontier runs see cross-section context simultaneously, whereas per-cell retrieval sees isolated chunks, and naive prompt-injected candidate lists (`B1`) hurt `e4b` (`0.48`). |
| **Direction** | Treat **Batch 4b-4 (`B1b`)** as strictly conditional on residual cross-section misses after `L4b` faithfulness grounding: mine generic schema-typed candidates over the cached prepared index, measure **offline candidate hit rate on CPU** against missed `DEV` cells first, and expose candidates strictly to selector/verifier—never injected blindly into every first-pass prompt. |
| **Why it might work** | Offline hit-rate auditing decouples candidate mining quality from prompt distraction, and `qwen/qwen3.8-27b` handles verifier prompts cleanly. |
| **Evidence so far** | Rejected `B1` prompt injection (`0.48` on `e4b`, `120` advisory candidates; `experiment-results.md#rejected-or-superseded-ideas`); Bundle S paper-prefix already lifted `L4a` to `95.7%` and `L3` to `87.8%`. |
| **Generality risk** | Derive candidate extractors strictly from `field_type`, declared units, and general schema patterns—never benchmark column names. |
| **Runtime/cost risk** | Low if deterministic/cached per `(pdf_id, schema_hash)` and consulted only on uncertain or competing-candidate cells. |
| **Test** | Measure offline candidate recall on missed `DEV` cells first; only if high, evaluate verifier-gated `B1b` on `dev_check_suite`. |
| **Decision criterion** | High offline hit rate on missed `L3` cells and positive net `dev_check_suite` score-per-minute gain. |

### Advisory Schema Planning

| Field | Details |
|---|---|
| **Problem** | Schema planning could annotate likely evidence modalities and units once per schema, whereas authoritative planners previously hurt accuracy (`0.50–0.56` vs `0.62`). |
| **Direction** | Revisit only as non-blocking advisory metadata (`planning/column_plan.json`) for retrieval or vision hints—never allowed to skip per-cell extraction or discard retrieved evidence. |
| **Why it might work** | One lightweight per-schema pass could automate visual-field and unit hints on arbitrary user spreadsheets without hardcoded rules. |
| **Evidence so far** | Authoritative deterministic and LLM-primary column planning underperformed per-cell baseline (`experiment-results.md#rejected-or-superseded-ideas`). |
| **Generality risk** | High if planner classifications act as hard filters. |
| **Runtime/cost risk** | Low (amortized once per schema, not per cell). |
| **Test** | Compare on `dev_check_suite` plus unseen non-benchmark schemas only if unseen-schema retrieval or vision gating misses warrant it. |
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

- None currently recorded.

## Candidate Literature Showcases & Future Benchmarks

These published syntheses and reference tables are candidate leads for Workstream 4 showcases ("Reproduce & Extend a Published Meta-Analysis") or future benchmark expansion. Four earlier leads from this curation list are already implemented in the 9 canonical datasets under `benchmark_datasets/`: **COVID-19 CT diagnostic accuracy** (`covid19_ct_cohorts`), **road ecology wildlife crossings** (`road_ecology_crossings`, Hlatshwayo et al.), **single-cell transcriptomics** (`single_cell_transcriptomics`, Svensson et al.), and **multi-experiment psychological replications** (`multi_experiment_claims`, Open Science Collaboration RPP).

### Unbuilt Leads With Identified Reference Tables

| Study | Corpus & candidate fields | Reference material & notes |
| --- | --- | --- |
| **Exercise training & skeletal-muscle mitochondrial/capillary growth** (Mølmen et al.) | 353 mitochondrial / 131 capillary articles; modality, duration, sessions/week, participant count, assay, pre/post outcomes. | Open article lists Supplementary Information 4–5 as source lists; full dataset/code on request ([DOI](https://doi.org/10.1007/s40279-024-02120-2)). |
| **Urbanization & pollinators** (Liang et al.) | 133 studies; taxon, habitat comparator, urbanization metric, richness/abundance, sampling context. | Public Dryad effect-size workbook; supports comparing source-reported vs. derived effects ([DOI](https://doi.org/10.1111/ele.14277) · [Dryad](https://doi.org/10.5061/dryad.dv41ns23r)). |
| **Telomere length & chronological age** (Ye et al.) | 414 samples (236 cross-sectional / 46 longitudinal studies); sample size, age stats, tissue, assay, correlation/slope. | Dual-reviewer Supplementary Data File 1; some values from author correspondence or corrected for analysis ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC10529491/)). |
| **Organic farming & biodiversity** (Tuck et al.) | 94 publications, 184 observations; crop, taxon, sampling unit/scale, organic vs. conventional richness. | Dryad extraction CSV, codebook & R script; some outcomes digitized and landscape metrics from Google Earth ([DOI](https://doi.org/10.1111/1365-2664.12219) · [Dryad](https://doi.org/10.5061/dryad.609t7)). |
| **Hiring discrimination correspondence experiments** (Lippens et al.) | 169 studies, 306 experiments; applications, callbacks by group, region, callback definition. | Public dataset distinguishing interview invitations from broader positive replies; 12 missing counts via authors ([DOI](https://doi.org/10.1016/j.euroecorev.2022.104315) · [Dataset](https://doi.org/10.34740/kaggle/dsv/4142915)). |
| **Stream hydromorphological restoration** (Haase et al.) | 66 studies, 582 effect sizes; outcome/units, intervention, comparator type, time since restoration, sample sizes, means/SDs. | Joined Dryad reference + extracted-data CSVs and codebook; response ratios are derived values ([Dryad](https://doi.org/10.5061/dryad.m37pvmdjq)). |

### Other Unbuilt Literature Leads

- **Ecology & agriculture:** Forest recovery after agricultural abandonment (133–348 studies; [PMC5677348](https://pmc.ncbi.nlm.nih.gov/articles/PMC5677348/) · [Dryad](https://doi.org/10.5061/dryad.k3479)), biochar & staple-crop yield (192 pubs; [PubMed](https://pubmed.ncbi.nlm.nih.gov/41531082/)), microplastics & plant/soil health (180–228 articles; [DOI](https://doi.org/10.1016/j.scitotenv.2024.174655)), ocean acidification sensitivity (Kroeker et al., 228 studies; [DOI](https://doi.org/10.1111/gcb.12179)), reduced lawn mowing & wild-bee richness (Lerman et al.; [ScienceDirect](https://www.sciencedirect.com/science/article/pii/S0006320717306201)), and Global Camera Trapping Inventory ([PMC13662580](https://pmc.ncbi.nlm.nih.gov/articles/PMC13662580/)).
- **Biomedicine & materials:** Nanoparticle accumulation in tumours (Wilhelm et al., 117 pubs + later synthesis; [DOI](https://doi.org/10.1038/natrevmats.2016.14)), and senescence & IL-6/IL-8 secretome (Basisty et al.; [PMC6964821](https://pmc.ncbi.nlm.nih.gov/articles/PMC6964821/)).
- **Education, economics & bioarchaeology:** Active learning in undergraduate STEM (Freeman et al., 225 studies; [DOI](https://doi.org/10.1073/pnas.1319030111)), practice quizzes & classroom performance (Yang et al., 222 studies; [DOI](https://doi.org/10.1037/bul0000309)), cash transfers & household outcomes (Bastagli et al., 165 studies; [Cambridge](https://www.cambridge.org/core/journals/journal-of-social-policy/article/abs/impact-of-cash-transfers-a-review-of-the-evidence-from-low-and-middleincome-countries/F8273371A30A504CBDCAFA32BF6F2EAD)), adult stature before/after farming (Stock et al., 3,507 skeletons / 366 sites; [PMC9942808](https://pmc.ncbi.nlm.nih.gov/articles/PMC9942808/)), skeletal vs. ancient-DNA sex agreement ([PMC10092627](https://pmc.ncbi.nlm.nih.gov/articles/PMC10092627/)), missing-data reporting in bioarchaeology (Wissler et al.; [DOI](https://doi.org/10.1002/ajpa.24609)), and reuse of UK skeletal collections (Lewis et al., 112 papers / 240 records; [DOI](https://doi.org/10.15184/aqy.2026.10328)).

### Suitability Criteria & Claim-Extraction Extension

- **Benchmark suitability:** Prioritize corpora with accessible primary PDFs, routinely populated fields traceable to a specific publication/sample/comparator/time point, and clear separation between values printed in the source versus values from author correspondence, figure digitization, external data, or post-hoc calculations. For multi-observation papers, target one clearly identified comparison per row and score value, scope/units, supporting passage, and abstention separately (see `docs/tools/benchmark-datasets.md`).
- **Reviewer-agent claim-extraction extension:** Explore producing a source-linked inventory of a paper's main claims and subclaims (scope, qualifiers, claim hierarchy, and separate passage links to where each claim is stated vs. supported by results), evaluated against dual-reader annotations for missed claims, unsupported additions, scope/qualifier errors, and passage localization—testing variable-length claim lists if fixed-column schemas omit distinct claims.
