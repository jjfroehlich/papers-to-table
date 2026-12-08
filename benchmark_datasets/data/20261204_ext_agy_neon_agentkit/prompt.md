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
- **Explicit absence & 100% proposal coverage:** Follow `skills/papers-to-table-agent-kit/SKILL.md`: author an explicit proposal in `review_input.json` for **100% of eligible target cells** (using `proposal_status="no_data"` with an audited rationale when open-world information is genuinely absent, and exact `allowed_values` such as `no` with `reason_codes: ["absence_inference"]` for closed-world negative protocol findings). Do not guess, fabricate values, or skip any target cell.

## Orchestration & Subagent Protocol (Explicitly Authorized)

- **Subagent delegation is authorized:** Using subagents is explicitly authorized for this run — do not pause to ask for permission.
- **Act as a lightweight root coordinator:** Protect the root conversation's context window. Do **not** read full PDF texts or dump large intermediate outputs into the root conversation; inspect only directory listings and `table_template.csv` / `schema.csv` metadata, delegate bounded work to subagents (each subfolder also has its own `<folder>/PROMPT.md`), and verify results on disk.
- **Bounded parallel subagents (Cloud profile):** Delegate `1` dataset folder per subagent (or split larger `8`-PDF datasets into `2` paper-batch subagents if helpful). You may launch subagents in bounded parallel waves (for example `2–4` concurrent subagents at a time) so every worker has a clean, unfocused-free context window without reading all 57 PDFs in one conversation.
- **Mandatory post-dataset verification gate:** Before finishing, verify on disk for every dataset folder that `<folder>/<dataset_name>_filled.csv` exists, preserves exact headers, row count, `row_id` order, and pre-filled cells from `table_template.csv`, and has **100% target-cell completion** (`0` blank target cells in Vanilla mode; `validation_report.json` `ok: true` and full `proposal_count` in Agent Kit mode). Dispatch a targeted fixup subagent if any cell was missed.
- **Action over text-only plans:** Whenever launching a dataset subagent or a fixup subagent, invoke your subagent tool directly in that turn — never end a message with a text-only statement like `"I will now launch a subagent"` without calling the tool.

## Mode: Agent Kit (`skills/papers-to-table-agent-kit/`)

1. Read `skills/papers-to-table-agent-kit/SKILL.md` first and follow its extraction workflow end-to-end for every dataset folder below.
2. Keep `<folder>/table_template.csv` untouched: match every row to its canonical PDF stem (from DOI/title/authors/year) and save a `{row_id: pdf_id}` JSON map to `<folder>/scratch_delete_after_success/<dataset_name>/pdf_map.json`, passing `--pdf-map` and `--output-table-name <dataset_name>_filled.csv` to `scaffold_benchmark_run.py`.
3. Use **only** the exact installed helper scripts under `skills/papers-to-table-agent-kit/scripts/` (never invent script names such as `validate_extraction.py` and never hand-write `validation_report.json`, `proposals.jsonl`, `evidence.jsonl`, or `<dataset_name>_filled.csv` bypassing `build_review_package.py`):
   ```bash
   python skills/papers-to-table-agent-kit/scripts/prepare_output_workspace.py --output-dir <folder> --run-id <dataset_name> --json
   # After writing <folder>/scratch_delete_after_success/<dataset_name>/pdf_map.json ({row_id: pdf_id}):
   python skills/papers-to-table-agent-kit/scripts/scaffold_benchmark_run.py --dataset-dir <folder> --run <folder>/runs/<dataset_name> --output-root <folder> --output-table-name <dataset_name>_filled.csv --pdf-map <folder>/scratch_delete_after_success/<dataset_name>/pdf_map.json --extraction-mode fill_blanks --json
   # Author 100% of eligible target-cell proposals + evidence + rationales in <folder>/runs/<dataset_name>/extraction/review_input.json, then run:
   python skills/papers-to-table-agent-kit/scripts/validate_review_package.py --run <folder>/runs/<dataset_name> --mode authoring --json
   python skills/papers-to-table-agent-kit/scripts/build_review_package.py --run <folder>/runs/<dataset_name> --output-dir <folder> --json
   python skills/papers-to-table-agent-kit/scripts/cleanup_scratch.py --output-dir <folder> --json
   python skills/papers-to-table-agent-kit/scripts/finalize_extraction_handoff.py --output-dir <folder> --run <folder>/runs/<dataset_name> --review-state declined --json
   ```
4. Pass `--review-state declined` to `finalize_extraction_handoff.py` because human browser review is not requested during this unattended batch run, and verify `<folder>/<dataset_name>_filled.csv` exists alongside `validation_report.json` (`ok: true`, exact `proposal_count`).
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
