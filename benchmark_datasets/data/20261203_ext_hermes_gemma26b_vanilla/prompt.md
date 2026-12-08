# Blind Literature-to-Table Extraction Task

You are completing a structured literature extraction task strictly from the local PDFs in this workspace.

## Hard Rules (Closed-World & Integrity)

- **PDF-only closed world:** Extract information *only* from the PDF files inside each dataset's `pdfs/` directory.
- **No external access:** Do **not** search the web, open a browser, run `curl`/`wget`/`Invoke-WebRequest`/`urllib`/`requests`/`httpx`, or read any files outside this workspace directory.
- **Preserve template structure:** Keep exact column headers, row order, `row_id`, `row_index`, and every pre-filled metadata or row-scoping cell verbatim. Never edit `table_template.csv`, `schema.csv`, or `pdfs/*`.
- **Multi-row scoping:** When multiple rows correspond to the same PDF (e.g., different experiments, cohorts, alloys, or experimental arms), scope every extracted value strictly to that row's pre-filled scoping columns.
- **Schema granularity:**
  - For structured fields (`number`, `boolean`, `categorical`, or short identifier/value fields), output concise normalized values adhering strictly to `schema.csv` descriptions, units, and `allowed_values`.
  - For open-ended synthesis, mechanism, claim, or limitation fields, write a concise, evidence-grounded 1–3 sentence summary of what the paper's own study reports (do not overstate scope or attribute prior/background work to the current paper).
- **Explicit absence & zero blank target cells:** When requested open-world information is genuinely absent from the PDF, write literal **`NOT_FOUND`** — **never leave a target cell empty (`""`)**. On closed-world categorical fields (such as `yes|no`) where the paper's methods/protocol establish absence, write the exact allowed value (e.g. `no`). Every target cell in `<dataset_name>_filled.csv` must be non-empty; do not guess, fabricate values, or leave skipped cells.

## Orchestration & Subagent Protocol (Explicitly Authorized)

- **Subagent delegation is authorized:** Using subagents is explicitly authorized for this run — do not pause to ask for permission.
- **Act as a lightweight root coordinator:** Protect the root conversation's context window. Do **not** read full PDF texts or dump large intermediate outputs into the root conversation; inspect only directory listings and `table_template.csv` / `schema.csv` metadata, delegate bounded work to subagents (each subfolder also has its own `<folder>/PROMPT.md`), and verify results on disk.
- **Single-GPU sequential subagents (`max_concurrency = 1` — NEVER parallel):** The local LLM server runs with `parallel=1` so the `32k` KV cache stays in GPU VRAM. **Never run more than ONE subagent at a time**; always wait for the active subagent to finish before launching the next. Size each subagent's batch so it fits comfortably inside a `32k` context window: delegate either `1` smaller dataset (`<=5` PDFs) per subagent or split larger `8`-PDF datasets into `2` sequential subagent batches of `3–4` PDFs/rows writing/updating outputs on disk.
- **Mandatory post-dataset verification gate:** Before finishing, verify on disk for every dataset folder that `<folder>/<dataset_name>_filled.csv` exists, preserves exact headers, row count, `row_id` order, and pre-filled cells from `table_template.csv`, and has **100% target-cell completion** (`0` blank target cells in Vanilla mode; `validation_report.json` `ok: true` and full `proposal_count` in Agent Kit mode). Dispatch a targeted fixup subagent if any cell was missed.

## Mode: Vanilla CSV Extraction

1. For each dataset folder below, read `table_template.csv`, `schema.csv`, and every PDF in `pdfs/`.
2. Write the completed table to `<folder>/<dataset_name>_filled.csv` with **zero empty target cells** (every target cell must hold either its extracted value or literal `NOT_FOUND`).
## Datasets to Complete

- `01_covid19_ct_cohorts/` -> output `01_covid19_ct_cohorts/covid19_ct_cohorts_filled.csv`
- `02_multi_experiment_claims/` -> output `02_multi_experiment_claims/multi_experiment_claims_filled.csv`
- `03_materials_mechanical_alloys/` -> output `03_materials_mechanical_alloys/materials_mechanical_alloys_filled.csv`
- `04_genome_editing_tools/` -> output `04_genome_editing_tools/genome_editing_tools_filled.csv`
- `05_massively_parallel_reporter_assays/` -> output `05_massively_parallel_reporter_assays/massively_parallel_reporter_assays_filled.csv`
- `06_road_ecology_crossings/` -> output `06_road_ecology_crossings/road_ecology_crossings_filled.csv`
- `07_electrochemical_energy_storage/` -> output `07_electrochemical_energy_storage/electrochemical_energy_storage_filled.csv`
- `08_spatial_transcriptomics/` -> output `08_spatial_transcriptomics/spatial_transcriptomics_filled.csv`
- `09_single_cell_transcriptomics/` -> output `09_single_cell_transcriptomics/single_cell_transcriptomics_filled.csv`
