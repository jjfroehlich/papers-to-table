# Configuration

The main app is configured via a JSON file:

- `app/config.example.json`: checked-in template with recommended defaults.
- `app/config.json`: your local config for real runs.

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
      "model_id": "qwen/qwen3.8-27b"
    }
  }
}
```

Currently the default provider is LM Studio (`provider.token = "lm_studio"`), and `model_id` must match the exact model ID shown in LM Studio.

## Current Defaults

- **Provider:** `lm_studio` (`http://localhost:1234`)
- **Text & vision model:** `qwen/qwen3.8-27b` (`load_context_length: 16384`; use `google/gemma-4-e4b` on low-VRAM `<16 GB` machines or `google/gemma-4-26b-a4b` for faster 24 GB dev checks)
- **Retrieval:** `hybrid`, `top_k: 12` (recall rescue and whole-document mode off)
- **Figure review:** off in code defaults, enabled in `config.example.json` (prompt-only vision fallback allowed)
- **Candidate selection:** enabled, max 1 selector call per cell

## Key Parameters

### Inputs & Outputs
*(Can also be picked directly in the browser UI.)*

- `table_path`: spreadsheet you want to fill or verify.
- `schema_path`: CSV defining what each target column means.
- `pdf_dir`: folder containing your PDFs.
- `output_dir`: where run bundles and exported workbooks are saved.

### Provider
- `provider.base_url`: local provider URL (usually `http://localhost:1234`).
- `provider.text_model.model_id` / `provider.vision_model.model_id`: models used for text extraction and figure review.
- `provider.text_model.temperature` / `provider.vision_model.temperature`: deterministic extraction default `0.0`.
- `provider.text_model.reasoning_effort` / `provider.vision_model.reasoning_effort`: defaults to `"none"` for fast, deterministic structured extraction.
- `provider.text_model.working_context_budget`: character budget for assembled prompt context (checked-in default is `14000` for a `16384`-token window).
- `provider.text_model.load_context_length`: context window requested when loading the model (checked-in default `16384`; `null` derives from `working_context_budget`; if set, must be ≥ `working_context_budget`).

### Parser, Matching & Retrieval
- `parser.lazy_page_rendering`: renders PDF page PNGs on demand (only when a figure crop/full-page review or browser PDF viewer requests a specific page) rather than pre-rendering every page during parsing (default `true`).
- `matching.ambiguity_threshold`: controls how strict PDF-to-row matching is before flagging ambiguity (lower like `0.1` is stricter; higher like `0.9` is looser).
- `matching.row_scope_columns`: optional list of pre-filled table columns (e.g. `["Target Experiment"]` or `["Cohort", "Arm"]`) used to disambiguate multiple rows belonging to the same PDF and scope retrieval/extraction prompts. Pre-filled non-metadata columns that distinguish rows sharing a PDF are also auto-detected; you can mark scoping columns explicitly in config or with `is_row_scope=true` in the schema.
- `retrieval.mode`: `hybrid` (default, 0.7 BM25 + 0.3 query-term recall; legacy `"hybrid_experimental"` alias accepted) or `lexical` (BM25 only).
- `retrieval.top_k`: number of retrieved chunks sent to the model (default `12`).
- `retrieval.max_neighbor_chunks`: caps rank-ordered neighbor chunk expansion per cell (default `4`).
- `retrieval.recall_rescue_enabled` / `retrieval.recall_rescue_max_cells_per_paper` / `retrieval.whole_document_mode`: optional fallback passes when initial evidence is weak (both fallback passes off by default; when enabled, recall rescue caps at `recall_rescue_max_cells_per_paper` = `2` cells/paper using prepared-index `top_k=18` while skipping verbatim-anchored `inferred_strong` cells; whole-document context caps at `whole_document_max_chars`, default `20000`).
- `style_profiles.enabled`: derives deterministic zero-LLM heuristic format profiles from existing pre-filled cells (default `true`; columns with `0` pre-filled cells inject no style block).

### Figure Review, Selection & Diagnostics
- `figure_review.enabled`: enables targeted vision checks on relevant figures.
- `figure_review.skip_when_strong_text_evidence`: skips figure review when first-pass text already has a confident, verbatim-anchored answer on a non-visual column (default `true`).
- `figure_review.planner_enabled`: runs a text-only planner first to decide if vision is needed and which figures to inspect (default `true`, max `1` planner call, `2` figures, `2` vision calls, `1` retry per cell).
- `figure_review.skip_when_prompt_only_degraded`: set `true` to skip vision when structured JSON schema mode isn't available (default `false`).
- `extraction.candidate_selection_enabled`: runs at most `1` selector call when collected candidates conflict or look weak (default `true`).
- `extraction.rationale_mode`: controls model-authored rationales (`"all_proposals"` default, `"weak_only"`, or `"disabled"`).
- `extraction.concise_value_guard_enabled`: normalizes explicit abstention phrases (`"Not reported"`, `"Not stated"`, etc.) to `unclear` and flags sentence-style prose leakage on short fields (default `true`).
- `diagnostics.verbose_provider_logging`: saves detailed provider request/response logs for debugging.

## Processing limits

The default limits cover typical literature reviews. If a trusted workload needs higher bounds, raise only what you need—either via `resource_limits` in headless config or by passing a JSON file to `review`:

```bash
python scripts/papers_to_table.py review --resource-limits limits.json
```

For example, `{"file_bytes": 209715200}` raises the per-file cap to 200 MiB. Browser-selected configs and imported runs can't override launch limits.

| Resource | Default limit |
| --- | --- |
| Individual file | 100 MiB |
| Upload batch | 1 GiB / 200 files |
| Inputs per run | 2 GiB |
| PDF pages | 1,000 per PDF / 20,000 per run |
| Rendered image | 48 megapixels |
| Document extraction | 20 million text characters / 5,000 figures |
| Table | 100,000 rows / 1,000 columns / 2 million populated cells |
| Cell text | 1 million characters |
| Expanded XLSX archive | 512 MiB / 10,000 members / 100:1 expansion ratio |
| Native parser worker | 8 GiB / 10 minutes per document, one worker at a time |
| Run artifacts | 20 GiB |

See the [resource-limit schema](https://github.com/jjfroehlich/papers-to-table/blob/main/specs/contracts/schemas/resource_limits.schema.json) for all field names, and [Troubleshooting](troubleshooting.md#processing-limit-reached) if you hit a cap.
