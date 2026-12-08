# Configuration

The main app reads settings from `app/config.json` (start by copying `app/config.example.json`). In browser mode, `table_path`, `schema_path`, `pdf_dir`, and `output_dir` can stay blank in `app/config.json` and be chosen per run in the UI.

## Minimal example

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
      "model_id": "qwen/qwen3.8-27b",
      "load_context_length": 16384
    }
  }
}
```

## Key settings

The tables below list runtime defaults when a key is omitted. Note that `app/config.example.json` sets `load_context_length: 16384`, `working_context_budget: 14000`, and `figure_review.enabled: true`.

### Inputs, provider, and models

| Setting | Default | Purpose |
| --- | --- | --- |
| `table_path` | — | CSV or XLSX spreadsheet to fill or verify |
| `schema_path` | — | `schema.csv` defining target columns |
| `pdf_dir` | — | Folder containing source PDFs |
| `output_dir` | `"./runs"` | Folder for run bundles and exports |
| `verify_mode` | `false` | Check pre-filled cells against PDFs instead of skipping them (incompatible with `eval_mode`) |
| `provider.token` | `"lm_studio"` | Local provider identifier |
| `provider.base_url` | `"http://localhost:1234"` | Local LM Studio server URL (`localhost` only) |
| `provider.text_model.model_id` | `"qwen/qwen3.8-27b"` | Model ID for text extraction and planning |
| `provider.vision_model.model_id` | `"qwen/qwen3.8-27b"` | Optional model ID for figure review |
| `provider.*.temperature` | `0.0` | Sampling temperature (`0.0` for deterministic local runs) |
| `provider.*.reasoning_effort` | `"none"` | `"none"`, `"low"`, `"medium"`, or `"high"` |
| `provider.text_model.working_context_budget` | `12000` | Prompt context character budget (`14000` in example config) |
| `provider.text_model.load_context_length` | `null` | Model load context window; defaults to `working_context_budget` (`16384` in example config) |

### Parser, matching, retrieval, and figure review

| Setting | Default | Purpose |
| --- | --- | --- |
| `parser.backend` | `"docling"` | Layout parser for blocks, tables, and figures |
| `parser.ocr_enabled` | `false` | Run `ocrmypdf` OCR on scanned image-only PDFs (`ocr_language` defaults to `"en"`) |
| `parser.lazy_page_rendering` | `true` | Render page PNGs on demand rather than upfront |
| `matching.ambiguity_threshold` | `0.15` | Minimum score margin before flagging ambiguous PDF-to-row matches |
| `matching.row_scope_columns` | `[]` | Scoping columns for multi-row PDFs (alternative to `is_row_scope=true` in `schema.csv`) |
| `retrieval.mode` | `"hybrid"` | `"hybrid"` (keyword scoring + query-term coverage) or `"lexical"` (keyword scoring alone) |
| `retrieval.top_k` | `12` | Retrieved chunks per cell before adding up to `max_neighbor_chunks` (`4`) |
| `retrieval.recall_rescue_enabled` | `false` | Optional wider second pass (`top_k` ≥ 18) when first-pass evidence is weak |
| `style_profiles.enabled` | `true` | Infer length and unit formatting from pre-filled cells without calling an LLM |
| `figure_review.enabled` | `false` | Enable selective vision checks on figures (`true` in example config) |
| `figure_review.skip_when_strong_text_evidence` | `true` | Skip vision on non-visual columns when text evidence is already strong |
| `extraction.candidate_selection_enabled` | `true` | Run 1 selector call when text, rescue, or figure candidates conflict |
| `diagnostics.verbose_provider_logging` | `false` | Write full provider request/response logs to `diagnostics/` |

## Common overrides

For GPUs under 16 GB VRAM, switch both text and vision models to `google/gemma-4-e4b`:

```json
"provider": {
  "token": "lm_studio",
  "base_url": "http://localhost:1234",
  "text_model": { "model_id": "google/gemma-4-e4b", "load_context_length": 16384 },
  "vision_model": { "model_id": "google/gemma-4-e4b", "load_context_length": 16384 }
}
```

To audit an existing populated spreadsheet side by side against its PDFs, set `"verify_mode": true` (see [Browser review](../main-app/browser-review.md#verifying-an-already-filled-table-verify-mode)).

## Processing limits

Built-in safety caps protect your machine from oversized files and runaway parses. Default limits allow up to 100 MiB and 1,000 pages per PDF, 2 GiB of inputs per run, and 8 GiB / 10 minutes per parser worker. To raise a cap for a trusted workload, set `resource_limits` in headless config or pass a JSON overrides file when starting browser review:

```bash
python scripts/papers_to_table.py review --resource-limits limits.json
```

For example, `{"file_bytes": 209715200}` raises the per-file cap to 200 MiB (see `specs/contracts/schemas/resource_limits.schema.json` for all field names, or [Troubleshooting](troubleshooting.md#processing-limit-reached)).
