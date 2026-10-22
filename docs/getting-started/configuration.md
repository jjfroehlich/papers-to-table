# Configuration

The main app uses JSON for configs.

## Configuration Files

- `app/config.example.json`: template config.
- `app/config.json`: config for real runs.

## Minimal Example

```json
{
  "table_path": "../benchmark_datasets/massively_parallel_reporter_assays/table_template.csv",
  "schema_path": "../benchmark_datasets/massively_parallel_reporter_assays/schema.csv",
  "pdf_dir": "../benchmark_datasets/massively_parallel_reporter_assays/pdfs",
  "output_dir": "./runs",
  "provider": {
    "token": "lm_studio",
    "base_url": "http://localhost:1234",
    "text_model": {
      "model_id": "google/gemma-4-e4b"
    }
  }
}
```
Default model provider path is LM Studio at the moment (`provider.token = "lm_studio"`).
The `model_id` must match the model id in LM Studio.

## Current Defaults

- provider token: `lm_studio`
- default vision model: `google/gemma-4-e4b`
- retrieval mode: `hybrid_experimental`
- retrieval top-k: `12`
- recall rescue: disabled
- whole-document mode: disabled
- figure review: disabled (code default); enabled in the example config
- prompt-only vision review: enabled by default when figure review is enabled
- candidate selection: enabled, max one selector call per cell
- default text model: `google/gemma-4-e4b`

## Most Important Parameters

**Input / output**

Can also be configured in the browser interface. 

- `table_path`: the workbook or table you want to fill.
- `schema_path`: the schema that tells the app what each column means.
- `pdf_dir`: the folder containing the source PDFs.
- `output_dir`: where run bundles and exported results are written.

**Provider**

- `provider.base_url`: the local provider endpoint, usually LM Studio (`http://localhost:1234`).
- `provider.text_model.model_id`: the text model used for extraction. 
- `provider.vision_model.model_id`: the vision model used for figure review. 

**Matching**

- `matching.ambiguity_threshold`: how strictly the metadata (title, authors, journal) extracted from a .pdf must match a row before the app flags the match as ambiguous. Lower values (e.g. `0.1`) stricter; higher values (e.g. `0.9`) more permissive.

**Retrieval**

- `retrieval.mode`: how the app builds context for extraction. Two modes are supported: `hybrid_experimental` (default) blends BM25 frequency scoring with a query-term recall component (what fraction of the query's distinct terms appear in a chunk) — weighted 0.7 BM25 + 0.3 recall; `lexical` uses BM25 scoring only. 
- `retrieval.top_k`: how many chunks to include in the extraction context. Default is `12`. 
- `retrieval.recall_rescue_enabled`: whether to do an extra retrieval pass when the initial context looks weak. Disabled by default. 
- `retrieval.whole_document_mode`: whether to fall back to feeding the whole document when retrieval confidence is low. Disabled by default. 
- `retrieval.whole_document_max_chars`: maximum characters to include when `whole_document_mode` is active or triggered by recall rescue. Default is `40000`. 
- `provider.text_model.working_context_budget`: total character budget reserved for the assembled extraction context (retrieved chunks + style examples). The example config uses `25000` for a 32k context window. 
- `provider.text_model.load_context_length`: the context window size to request when loading the text model. Defaults to `null` (derived from `working_context_budget`). When set explicitly, must be ≥ `working_context_budget`. 
- `style_profiles.enabled`: create style examples from existing values in a column, to improve the extraction prompts. Enabled by default. 
- `figure_review.enabled`: vision-model pass over targeted figures. Enabled in the example config, disabled by the code default.
- `figure_review.skip_when_prompt_only_degraded`: when `false`, a vision-capable model may still run with prompt-only JSON if structured vision JSON schema is unavailable. Default is `false`.
- `figure_review.planner_enabled`: when `true`, run one generic text-only planner before figure review to decide whether vision is needed and which figure images to inspect. Default is `true`.
- `figure_review.max_planner_calls_per_cell`: hard cap on planner calls per cell. Default is `1`.
- `figure_review.max_figures_per_cell`: maximum shortlisted figures inspected for one cell. Default is `2`.
- `figure_review.max_calls_per_cell`: hard cap on actual vision calls per cell. Default is `2`.
- `figure_review.max_retries_per_cell`: intended cap for figure-review structured-output retries. Prompt-only schema issues that can be repaired locally are not retried; malformed JSON gets at most one retry. Default is `1`.
- `extraction.candidate_selection_enabled`: when `true`, the app can run one generic selector call if collected candidates conflict or evidence is weak. Default is `true`.
- `extraction.max_candidate_selection_calls_per_cell`: hard cap on selector calls per cell. Default is `1`.
- `diagnostics.verbose_provider_logging`: record detailed provider request/response logs in the run bundle. Useful for debugging and development.

## Processing limits

Defaults suit ordinary literature tables. If a trusted workload exceeds them, change only the relevant bound. Headless configuration accepts `resource_limits`; for browser launches, supply a JSON file:

```bash
python scripts/papers_to_table.py review --resource-limits limits.json
```

For example, `{"file_bytes": 209715200}` allows a 200 MiB file. Browser-selected configuration and imported runs cannot raise launch limits.

| Resource | Default limit |
| --- | --- |
| Individual file | 100 MiB |
| Upload batch | 1 GiB / 200 files |
| Inputs per run | 2 GiB |
| PDF pages | 1,000 per PDF / 20,000 per run |
| Rendered image | 32 megapixels |
| Document extraction | 20 million text characters / 5,000 figures |
| Table | 100,000 rows / 1,000 columns / 2 million populated cells |
| Cell text | 1 million characters |
| Expanded XLSX archive | 512 MiB / 10,000 members / 100:1 expansion ratio |
| Native parser worker | 8 GiB / 10 minutes per document, one worker at a time |
| Run artifacts | 20 GiB |

The [resource-limit schema](https://github.com/jjfroehlich/papers-to-table/blob/main/specs/contracts/schemas/resource_limits.schema.json) lists the available fields. Errors report the limit exceeded; see [Troubleshooting](troubleshooting.md#processing-limit-reached).
