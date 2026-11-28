# Config template reference

Canonical template path: `app/config.example.json`.

Typical local working copy: `app/config.json`.

## Minimum required fields

- `table_path`
- `schema_path`
- `pdf_dir`
- `output_dir` (keep short on Windows, e.g. `./runs` or a short root directory, to avoid 260-character path issues)
- `provider.token` (default `"lm_studio"`)
- `provider.text_model.model_id`

## VRAM-tiered LM Studio defaults

Set `provider.text_model.load_context_length` to `16384` (with `working_context_budget: 14000`) so LM Studio loads a predictable context window without over-allocating KV cache.

| GPU VRAM tier | Recommended `model_id` | Quantization | Notes |
| --- | --- | --- | --- |
| 24 GB (default accuracy) | `qwen/qwen3.8-27b` | `Q4_K_M` | Multimodal; can serve as both `text_model` and `vision_model` |
| 24 GB (faster MoE) | `google/gemma-4-26b-a4b` | `Q4_K_M` | Multimodal MoE; faster throughput than 27B dense |
| `<16 GB` | `google/gemma-4-e4b` | `Q4_K_M` | Compact multimodal model for smaller GPUs |

## Vision model pairing

- When `figure_review.enabled` is `true` and `provider.text_model.model_id` is multimodal (such as the three defaults above), set `provider.vision_model.model_id` to the same model ID to avoid swapping models in VRAM.
- When `provider.text_model.model_id` is text-only, either pair a vision-capable `provider.vision_model.model_id` (such as `qwen/qwen3.8-27b` or `google/gemma-4-e4b`) or explicitly set `figure_review.enabled: false`.

## Retrieval and multi-row scoping

- Default retrieval uses `"retrieval": {"mode": "hybrid", "top_k": 12}`.
- When multiple rows share one PDF (for example multiple experiments, conditions, or materials in one paper), the app automatically detects pre-filled non-metadata distinguishing columns as row scope. To override or pin scope columns explicitly, mark `is_row_scope` in the schema or set `matching.row_scope_columns` in the config.
