# Model Choice

Start with `qwen/qwen3.8-27b` on a 24 GB GPU (it is the checked-in default and top-scoring local model across all 5 DEV benchmark domains). On lower-VRAM machines (`<16 GB`), use `google/gemma-4-e4b` (~6.3 GB `Q4_K_M`); for faster 24 GB dev-check iterations, use `google/gemma-4-26b-a4b` (~40% faster MoE).

Model choice affects extraction quality, runtime, memory use, and structured-output reliability. A larger or slower model is not automatically better for every paper or field, so treat the choices below as practical starting points.

## Practical Choices (Latest 345-Cell DEV Benchmark, RTX 3090 24 GB)

| Goal | Model | Quantization | 345-Cell DEV Mean | Wall Time (345 cells) | Guidance |
|---|---|---|---:|---:|---|
| **Default (24 GB VRAM)** | `qwen/qwen3.8-27b` | `Q4_K_M` | **83.4%** | 69.5 min | Best overall accuracy, grounding (`89–100%`), and near-zero hallucination on `NOT_FOUND` (`0–6%`). Use `load_context_length: 16384`. |
| **Fast 24 GB dev-check** | `google/gemma-4-26b-a4b` | `Q4_K_M` | **78.6%** | **41.7 min** | Fastest tested model (~40% faster than Qwen3.8-27B and faster than E4B) with strong selective precision. |
| **Low-VRAM (`<16 GB`)** | `google/gemma-4-e4b` | `Q4_K_M` | 69.6% | 48.0 min | Compact (~6.3 GB) vision-capable option when 18 GB models do not fit in VRAM. |

*Measured on `dev_check_suite` (5 DEV datasets, 31 PDFs, 345 deterministic cells, `temperature=0.0`, `reasoning_effort="none"`). See `specs/experiment-results.md` for full per-dataset and `L4b` checklist breakdowns.*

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
