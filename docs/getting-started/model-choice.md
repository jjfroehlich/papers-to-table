# Model Choice

Start with `qwen/qwen3.8-27b` (`Q4_K_M`) on a 24 GB GPU — it is the checked-in default and top-scoring local model across the 9-dataset benchmark (`86.7%` cell-weighted across `666/666` cells in `198.9 min`). `thinkingmachines/inkling-2-mini` (`Q4_K_M`, `85.7%`, #1 on 4 of 9 domains) is a strong #2 24 GB option. For faster 24 GB iteration, use `google/gemma-4-26b-a4b` (`Q4_K_M`, `78.8%` in `135.1 min`); on lower-VRAM machines (`<16 GB`), use `google/gemma-4-e4b` (~6.3 GB `Q4_K_M`, `63.3%` in `122.7 min`).

Model choice affects extraction quality, runtime, memory use, and structured-output reliability. A larger or slower model is not automatically better for every paper or field, so treat the choices below as practical starting points.

## Practical Choices (9-Dataset `Q4_K_M` Benchmark, RTX 3090 24 GB)

| Goal | Model | Quantization | 9-Dataset Mean | Scored Cells | Wall Time (9 datasets) | Guidance |
|---|---|---|---:|---:|---:|---|
| **Default (24 GB VRAM)** | `qwen/qwen3.8-27b` | `Q4_K_M` | **86.7%** | 666 / 666 | 198.9 min | Best overall accuracy (`DEV 86.0%`, `HOLDOUT 87.8%`), strong grounding, and low hallucination on `NOT_FOUND`. Use `load_context_length: 16384`. |
| **Strong #2 (24 GB VRAM)** | `thinkingmachines/inkling-2-mini` | `Q4_K_M` | **85.7%** | 665 / 666 | 385.5 min | Within `1.0 pp` of Qwen (`#1` on 4 of 9 domains: COVID-19 CT, Genome Editing, Materials Alloys, Spatial Tx); slower wall time. |
| **Fast 24 GB MoE** | `google/gemma-4-26b-a4b` | `Q4_K_M` | **78.8%** | 664 / 666 | **135.1 min** | Fast MoE tier (~1.5× faster than Qwen 27B) with strong accuracy (`DEV 80.7%`, `HOLDOUT 76.0%`) for rapid iterations. |
| **Low-VRAM (`<16 GB`)** | `google/gemma-4-e4b` | `Q4_K_M` | 63.3% | 666 / 666 | **122.7 min** | Compact (~6.3 GB) vision-capable option when 18 GB models do not fit in VRAM. |
| **14B Alternative** | `mistralai/ministral-3-14b-reasoning` | `Q4_K_M` | 60.8% | 666 / 666 | 164.1 min | Completes all `666` cells cleanly with `0` crashes, but trails 26–27B options on harder domains. |

*Measured apples-to-apples across all 9 canonical datasets (`5` `DEV` + `4` `HOLDOUT`, `57` PDFs, `666` cells including 2-judge `atomic_checklist_v2` `L4b` synthesis cells, `temperature=0.0`) on post-Batch-1 code with `Q4_K_M` weights and recorded `model_file`/`model_params` provenance. See [Benchmark Datasets](../tools/benchmark-datasets.md#9-dataset-local-model-comparison-november-2026-5-open-weights-models-q4_k_m) and `specs/experiment-results.md` for full per-dataset breakdowns.*

![9-dataset 5-model local comparison](../plots/20261130_9dataset_release/9dataset_scores_all_candidates.png)

*Content correctness across all 9 domains (each dot is one benchmark dataset) alongside calibration controls (`Gold control 100.0%`, `Within-paper distractor 15.6%`, `Claim perturb. (L4b) 0.0%`).*

![9-dataset score versus runtime](../plots/20261130_9dataset_release/9dataset_score_vs_runtime.png)

*Cell-weighted 9-dataset accuracy versus total workstation runtime (RTX 3090 24 GB, `Q4_K_M`).*

## Earlier Spring 2026 Comparison Snapshot

| Model | Tested quantization | Content-correctness | Comparison runtime |
|---|---|---:|---:|
| `google/gemma-4-e4b` | `Q4_K_M` | 55.4% | 1.33 h |
| `google/gemma-4-12b` | `Q4_K_M` | 64.7% | 1.87 h |
| `qwen/qwen3.6-27b` | `Q4_K_M` | 65.6% | 3.25 h |
| `google/gemma-4-12b-qat` | `Q4_0` | 67.8% | 2.93 h |

These are results from optimizer run `20260615_004637_compare_models`, which covered three benchmark datasets, 15 papers, 31 target columns, and three replicates on an RTX 3090 workstation. See the [full model and GGUF quantization table](../tools/optimizer.md#model-quantization) for all 11 local candidates. `QAT` is part of the model family name; the tested runtime file was quantized as `Q4_0`.

## Quality Across Tested Candidates

![Scores for local models, external baselines, failures, and score-calibration controls](../plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_scores_of_all_candidates.jpg)

*Content-correctness scores from the 2026-06-15 model comparison. Gray points are replicate scores, blue lines are medians, black lines are means, and the numbers above the boxes give those means to one decimal percentage point. External agent baselines and gold-derived controls provide context but are not local model candidates. See [Interpreting benchmark scores](../tools/benchmark-datasets.md#interpreting-benchmark-scores) before treating the values as literal error rates.*

## Quality Versus Runtime (Spring 2026 Historical Sweep)

The main lesson from the spring-2026 sweep still holds: more runtime did not consistently produce a higher score. In that earlier comparison, regular Gemma 12B offered a strong balance before `qwen/qwen3.8-27b` (quality default) and `google/gemma-4-26b-a4b` (fast 24 GB MoE) established the newer 345-cell frontier above.

![Average benchmark score plotted against runtime for tested models](../plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_score_vs_runtime.jpg)

*Average content-correctness versus comparison runtime for the same run. Local-model timings were measured on the benchmark workstation with 16 cores, 32 threads, 32 GB RAM, and an RTX 3090 GPU. The pale points are results on the external commercial Codex app with GPT-5.5 xhigh.*

## Change And Check A Model

1. Download and load the intended model quantization in LM Studio.
2. Set `provider.text_model.model_id` in `app/config.json` to the exact LM Studio model identifier.
3. Keep `provider.vision_model.model_id` aligned when you want the same model to handle targeted figure review, or configure a separate compatible vision model deliberately.
4. Run preflight before extraction:

```bash
python scripts/papers_to_table.py preflight --config app/config.json
```

For a controlled one-benchmark comparison, use the [Optimizer development check](../tools/optimizer.md#development-check) with `--model MODEL_ID` rather than comparing models from unrelated runs.

Record the exact GGUF filename or equivalent weight revision when publishing new benchmark results. A model ID without its quantization is not a complete reproducibility record.
