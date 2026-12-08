#!/usr/bin/env python3
"""Zero-trust blind agent workspace stager for benchmark evaluation.

Stages an air-gapped external directory containing per-dataset folders
(`01_covid19_ct_cohorts` .. `09_single_cell_transcriptomics`) with ONLY:
  - `table_template.csv` (asserting 100% blank target columns)
  - `schema.csv`
  - `pdfs/*.pdf`

Physically excludes `table_gold.csv`, `eval_schema.json`, `controls/`,
`SOURCES.md`, `audit_report.json`, `.extract_structured_parse_cache/`, and `.git/`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

CANONICAL_DATASETS: tuple[tuple[str, str], ...] = (
    ("01_covid19_ct_cohorts", "covid19_ct_cohorts"),
    ("02_multi_experiment_claims", "multi_experiment_claims"),
    ("03_materials_mechanical_alloys", "materials_mechanical_alloys"),
    ("04_genome_editing_tools", "genome_editing_tools"),
    ("05_massively_parallel_reporter_assays", "massively_parallel_reporter_assays"),
    ("06_road_ecology_crossings", "road_ecology_crossings"),
    ("07_electrochemical_energy_storage", "electrochemical_energy_storage"),
    ("08_spatial_transcriptomics", "spatial_transcriptomics"),
    ("09_single_cell_transcriptomics", "single_cell_transcriptomics"),
)

FORBIDDEN_STAGED_NAMES = frozenset(
    {
        "table_gold.csv",
        "eval_schema.json",
        "controls",
        "SOURCES.md",
        "audit_report.json",
        ".extract_structured_parse_cache",
        ".git",
    }
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    return fieldnames, rows


_PREFILLED_METADATA_COLUMNS = {
    "row_id",
    "pdf_id",
    "title",
    "authors",
    "publication year",
    "year",
    "journal",
    "doi",
    "pmid",
    "pmcid",
    "url",
}


def _load_schema_target_columns(schema_path: Path) -> list[str]:
    _fields, rows = _read_csv_rows(schema_path)
    targets: list[str] = []
    for row in rows:
        col = str(row.get("column_name") or "").strip()
        if not col:
            continue
        if col.casefold() in _PREFILLED_METADATA_COLUMNS:
            continue
        scope_flag = str(row.get("is_row_scope") or row.get("row_scope") or "").strip().lower()
        if scope_flag in {"true", "1", "yes", "y"}:
            continue
        targets.append(col)
    return targets


def assert_template_targets_blank(template_path: Path, schema_path: Path) -> tuple[int, list[str]]:
    """Verify every non-metadata, non-scope target column in `table_template.csv` is 100% blank."""
    fieldnames, rows = _read_csv_rows(template_path)
    schema_cols = _load_schema_target_columns(schema_path)
    if not rows:
        raise ValueError(f"Template CSV has no data rows: {template_path}")
    target_cols = [col for col in schema_cols if col in fieldnames]
    if not target_cols:
        raise ValueError(f"No schema columns matched template headers in {template_path}")
    non_blank: list[str] = []
    for row_idx, row in enumerate(rows):
        for col in target_cols:
            if str(row.get(col) or "").strip():
                non_blank.append(f"row[{row_idx}].{col}={row.get(col)!r}")
    if non_blank:
        sample = ", ".join(non_blank[:5])
        raise ValueError(
            f"Template target columns must be 100% blank in {template_path}; found {len(non_blank)} non-blank cells: {sample}"
        )
    return len(rows), target_cols


EXECUTION_PROFILES = ("cloud", "local_single_gpu")


def build_prompt_markdown(
    *,
    mode: str,
    dataset_folders: list[tuple[str, str]],
    execution_profile: str = "cloud",
    is_root_orchestrator: bool | None = None,
) -> str:
    """Build a domain-general, zero-leakage operator prompt for vanilla or agent_kit mode."""
    if execution_profile not in EXECUTION_PROFILES:
        raise ValueError(f"Unsupported execution_profile: {execution_profile!r} (expected {EXECUTION_PROFILES})")
    if is_root_orchestrator is None:
        is_root_orchestrator = len(dataset_folders) > 1

    dataset_lines = "\n".join(f"- `{folder}/` -> output `{folder}/{name}_filled.csv`" for folder, name in dataset_folders)
    if mode == "agent_kit":
        absence_rule = (
            "- **Explicit absence & 100% proposal coverage:** Follow `skills/papers-to-table-agent-kit/SKILL.md`: "
            "author an explicit proposal in `review_input.json` for **100% of eligible target cells** "
            "(using `proposal_status=\"no_data\"` with an audited rationale when open-world information is genuinely absent, "
            "and exact `allowed_values` such as `no` with `reason_codes: [\"absence_inference\"]` for closed-world negative protocol findings). "
            "Do not guess, fabricate values, or skip any target cell."
        )
        local_agentkit_step = (
            "5. **Incremental per-PDF disk checkpointing & concise return (mandatory for local context safety):** "
            "After scaffolding `<folder>/runs/<dataset_name>/extraction/review_input.json`, process **one PDF at a time** and immediately merge and save its cell proposals into `review_input.json` on disk before reading the next PDF (preserving any already-populated proposals when delegating in `2–3` PDF batches). Stay anchored at the workspace root, use `<folder>/scratch_delete_after_success/` for temporary files (never `/tmp`), and return **only a brief 3–5 line status summary** to the parent coordinator (never paste full tables/JSON into chat).\n"
            if execution_profile == "local_single_gpu"
            else ""
        )
        mode_instructions = f"""## Mode: Agent Kit (`skills/papers-to-table-agent-kit/`)

1. Read `skills/papers-to-table-agent-kit/SKILL.md` first and follow its extraction workflow end-to-end for every dataset folder below.
2. Keep `<folder>/table_template.csv` untouched: match every row to its canonical PDF stem (from DOI/title/authors/year) and save a `{{row_id: pdf_id}}` JSON map to `<folder>/scratch_delete_after_success/<dataset_name>/pdf_map.json`, passing `--pdf-map` and `--output-table-name <dataset_name>_filled.csv` to `scaffold_benchmark_run.py`.
3. Use **only** the exact installed helper scripts under `skills/papers-to-table-agent-kit/scripts/` (never invent script names such as `validate_extraction.py` and never hand-write `validation_report.json`, `proposals.jsonl`, `evidence.jsonl`, or `<dataset_name>_filled.csv` bypassing `build_review_package.py`):
   ```bash
   python skills/papers-to-table-agent-kit/scripts/prepare_output_workspace.py --output-dir <folder> --run-id <dataset_name> --json
   # After writing <folder>/scratch_delete_after_success/<dataset_name>/pdf_map.json ({{row_id: pdf_id}}):
   python skills/papers-to-table-agent-kit/scripts/scaffold_benchmark_run.py --dataset-dir <folder> --run <folder>/runs/<dataset_name> --output-root <folder> --output-table-name <dataset_name>_filled.csv --pdf-map <folder>/scratch_delete_after_success/<dataset_name>/pdf_map.json --extraction-mode fill_blanks --json
   # Author 100% of eligible target-cell proposals + evidence + rationales in <folder>/runs/<dataset_name>/extraction/review_input.json, then run:
   python skills/papers-to-table-agent-kit/scripts/validate_review_package.py --run <folder>/runs/<dataset_name> --mode authoring --json
   python skills/papers-to-table-agent-kit/scripts/build_review_package.py --run <folder>/runs/<dataset_name> --output-dir <folder> --json
   python skills/papers-to-table-agent-kit/scripts/cleanup_scratch.py --output-dir <folder> --json
   python skills/papers-to-table-agent-kit/scripts/finalize_extraction_handoff.py --output-dir <folder> --run <folder>/runs/<dataset_name> --review-state declined --json
   ```
4. Pass `--review-state declined` to `finalize_extraction_handoff.py` because human browser review is not requested during this unattended batch run, and verify `<folder>/<dataset_name>_filled.csv` exists alongside `validation_report.json` (`ok: true`, exact `proposal_count`).
{local_agentkit_step}"""
    else:
        absence_rule = (
            "- **Explicit absence & zero blank target cells:** When requested open-world information is genuinely absent from the PDF, "
            "write literal **`NOT_FOUND`** — **never leave a target cell empty (`\"\"`)**. "
            "On closed-world categorical fields (such as `yes|no`) where the paper's methods/protocol establish absence, "
            "write the exact allowed value (e.g. `no`). Every target cell in `<dataset_name>_filled.csv` must be non-empty; "
            "do not guess, fabricate values, or leave skipped cells."
        )
        local_checkpoint_step = (
            "3. **Incremental row-by-row disk checkpointing & concise return (mandatory for local context safety):** "
            "If `<folder>/<dataset_name>_filled.csv` does not yet exist, initialize it by copying `<folder>/table_template.csv` (if it already exists, load it so previously filled rows are preserved). "
            "Process **one PDF at a time** and immediately update and save its row(s) to `<folder>/<dataset_name>_filled.csv` using Python's `csv` module (preserving exact headers, `row_id` order, pre-filled cells, and CSV quoting) before reading the next PDF. "
            "Never hold all PDFs in chat memory before writing to disk, stay anchored at the workspace root (`<folder>/table_template.csv`, `<folder>/schema.csv`, `<folder>/pdfs/*.pdf`) so relative paths never double, and return **only a brief 3–5 line status summary** to the parent coordinator (never paste full extracted tables into chat).\n"
            if execution_profile == "local_single_gpu"
            else ""
        )
        mode_instructions = f"""## Mode: Vanilla CSV Extraction

1. For each dataset folder below, read `table_template.csv`, `schema.csv`, and every PDF in `pdfs/`.
2. Write the completed table to `<folder>/<dataset_name>_filled.csv` with **zero empty target cells** (every target cell must hold either its extracted value or literal `NOT_FOUND`).
{local_checkpoint_step}"""

    if is_root_orchestrator:
        if execution_profile == "local_single_gpu":
            concurrency_rule = (
                "- **Single-GPU sequential subagents (`max_concurrency = 1` — NEVER parallel):** "
                "The local LLM server runs with `parallel=1` so the KV cache stays in GPU VRAM. "
                "**Never run more than ONE subagent at a time**; always wait for the active subagent to finish before launching the next.\n"
                "- **Small 2–3 PDF batches & immediate row-by-row disk writes (prevents context overflow):** "
                "Never delegate an entire 6–8 PDF dataset to a single subagent call, and do not attach `output_schema` JSON contracts to subagent calls. "
                "Instead, initialize `<folder>/<dataset_name>_filled.csv` from `table_template.csv` first, then delegate **2–3 PDFs (or 2–4 rows) per subagent** sequentially. "
                "Instruct each subagent to extract **one PDF at a time** and immediately update and save those rows in `<folder>/<dataset_name>_filled.csv` on disk before reading the next PDF."
            )
        else:
            concurrency_rule = (
                "- **Bounded parallel subagents (Cloud profile):** "
                "Delegate `1` dataset folder per subagent (or split larger `8`-PDF datasets into `2` paper-batch subagents if helpful). "
                "You may launch subagents in bounded parallel waves (for example `2–4` concurrent subagents at a time) so every worker has a clean, "
                "unfocused-free context window without reading all 57 PDFs in one conversation."
            )
        orchestration_section = f"""## Orchestration & Subagent Protocol (Explicitly Authorized)

- **Subagent delegation is authorized:** Using subagents is explicitly authorized for this run — do not pause to ask for permission.
- **Unattended single-shot execution (never pause to ask questions):** Run all 9 dataset folders end-to-end without stopping for user confirmation or clarification. Always treat `<workspace>/PROMPT.md` and the actual directory listing on disk as ground truth (never trust compressed chat memory if a folder name or status looks uncertain — re-read `PROMPT.md` and check disk).
- **Act as a lightweight root coordinator:** Protect the root conversation's context window. Do **not** read full PDF texts or dump large intermediate outputs into the root conversation; inspect only directory listings and `table_template.csv` / `schema.csv` metadata, delegate bounded work to subagents (each subfolder also has its own `<folder>/PROMPT.md`), and ask each subagent to return **only a concise 3–5 line status summary** (which `row_id`s were saved and remaining blank count — never full extracted tables in chat).
{concurrency_rule}
- **Mandatory post-dataset verification gate:** Before finishing, verify on disk for every dataset folder that `<folder>/<dataset_name>_filled.csv` exists, preserves exact headers, row count, `row_id` order, and pre-filled cells from `table_template.csv`, and has **100% target-cell completion** (`0` blank target cells in Vanilla mode; `validation_report.json` `ok: true` and full `proposal_count` in Agent Kit mode). Dispatch a targeted fixup subagent if any cell was missed.
- **Action over text-only plans:** Whenever launching a dataset subagent or a fixup subagent, invoke your subagent tool directly in that turn — never end a message with a text-only statement like `"I will now launch a subagent"` without calling the tool.

"""
    else:
        orchestration_section = ""

    return f"""# Blind Literature-to-Table Extraction Task

You are completing a structured literature extraction task strictly from the local PDFs in this workspace.

## Hard Rules (Closed-World & Integrity)

- **PDF-only closed world:** Extract information *only* from the PDF files inside each dataset's `pdfs/` directory.
- **No external access:** Do **not** search the web, open a browser, run `curl`/`wget`/`Invoke-WebRequest`/`urllib`/`requests`/`httpx`, or read or write any files outside this workspace directory (never write temporary files to `/tmp`).
- **Preserve template structure:** Keep exact column headers, row order, `row_id`, `row_index`, and every pre-filled metadata or row-scoping cell verbatim. Never edit `table_template.csv`, `schema.csv`, or `pdfs/*`.
- **Multi-row scoping:** When multiple rows correspond to the same PDF (e.g., different experiments, cohorts, alloys, or experimental arms), scope every extracted value strictly to that row's pre-filled scoping columns.
- **Schema granularity:**
  - For structured fields (`number`, `boolean`, `categorical`, or short identifier/value fields), output concise normalized values adhering strictly to `schema.csv` descriptions, units, and `allowed_values`.
  - For open-ended synthesis, mechanism, claim, or limitation fields, write a concise, evidence-grounded 1–3 sentence summary of what the paper's own study reports (do not overstate scope or attribute prior/background work to the current paper).
{absence_rule}

{orchestration_section}{mode_instructions}## Datasets to Complete

{dataset_lines}
"""


def _copy_agent_kit_skill(dst_skills_root: Path) -> list[str]:
    src = REPO_ROOT / "skills" / "papers-to-table-agent-kit"
    if not src.exists():
        raise FileNotFoundError(f"Agent Kit skill directory not found: {src}")
    dst = dst_skills_root / "papers-to-table-agent-kit"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".git"),
    )
    copied: list[str] = []
    for path in sorted(dst.rglob("*")):
        if path.is_file():
            copied.append(path.relative_to(dst_skills_root.parent).as_posix())
    return copied


def stage_blind_workspace(
    *,
    out_dir: Path,
    mode: str = "vanilla",
    execution_profile: str = "cloud",
    benchmark_root: Path = REPO_ROOT / "benchmark_datasets",
    datasets: list[str] | None = None,
    run_id: str | None = None,
    allow_in_repo_test: bool = False,
) -> dict[str, Any]:
    if mode not in {"vanilla", "agent_kit"}:
        raise ValueError(f"Unsupported mode: {mode!r} (expected 'vanilla' or 'agent_kit')")
    if execution_profile not in EXECUTION_PROFILES:
        raise ValueError(f"Unsupported execution_profile: {execution_profile!r} (expected {EXECUTION_PROFILES})")

    resolved_out = out_dir.resolve()
    if not allow_in_repo_test and _is_within(resolved_out, REPO_ROOT):
        raise ValueError(
            f"Refusing to stage blind benchmark inside repository root ({REPO_ROOT}): {resolved_out}. "
            "Pass an external --out directory (or --allow-in-repo-test for isolated unit tests)."
        )

    if datasets:
        by_name = {name: folder for folder, name in CANONICAL_DATASETS}
        selected: list[tuple[str, str]] = []
        for idx, ds_name in enumerate(datasets, start=1):
            folder = by_name.get(ds_name) or f"{idx:02d}_{ds_name}"
            selected.append((folder, ds_name))
    else:
        selected = list(CANONICAL_DATASETS)

    resolved_out.mkdir(parents=True, exist_ok=True)
    input_hashes: dict[str, str] = {}
    staged_datasets: list[dict[str, Any]] = []

    for folder_name, ds_name in selected:
        src_ds = benchmark_root / ds_name
        src_template = src_ds / "table_template.csv"
        src_schema = src_ds / "schema.csv"
        src_pdfs_dir = src_ds / "pdfs"
        if not src_template.exists() or not src_schema.exists() or not src_pdfs_dir.exists():
            raise FileNotFoundError(f"Missing required benchmark inputs under {src_ds}")

        row_count, target_cols = assert_template_targets_blank(src_template, src_schema)

        dst_ds = resolved_out / folder_name
        dst_pdfs_dir = dst_ds / "pdfs"
        dst_pdfs_dir.mkdir(parents=True, exist_ok=True)

        dst_template = dst_ds / "table_template.csv"
        dst_schema = dst_ds / "schema.csv"
        shutil.copy2(src_template, dst_template)
        shutil.copy2(src_schema, dst_schema)

        rel_template = dst_template.relative_to(resolved_out).as_posix()
        rel_schema = dst_schema.relative_to(resolved_out).as_posix()
        input_hashes[rel_template] = _sha256_file(dst_template)
        input_hashes[rel_schema] = _sha256_file(dst_schema)

        pdf_files = sorted(p for p in src_pdfs_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
        if not pdf_files:
            raise ValueError(f"No PDF files found in {src_pdfs_dir}")
        for src_pdf in pdf_files:
            dst_pdf = dst_pdfs_dir / src_pdf.name
            shutil.copy2(src_pdf, dst_pdf)
            rel_pdf = dst_pdf.relative_to(resolved_out).as_posix()
            input_hashes[rel_pdf] = _sha256_file(dst_pdf)

        # Write per-dataset worker PROMPT.md
        ds_prompt = build_prompt_markdown(
            mode=mode,
            dataset_folders=[(folder_name, ds_name)],
            execution_profile=execution_profile,
            is_root_orchestrator=False,
        )
        (dst_ds / "PROMPT.md").write_text(ds_prompt, encoding="utf-8")

        staged_datasets.append(
            {
                "folder_name": folder_name,
                "dataset_name": ds_name,
                "row_count": row_count,
                "target_columns": target_cols,
                "pdf_count": len(pdf_files),
            }
        )

    staged_skill_files: list[str] = []
    if mode == "agent_kit":
        staged_skill_files = _copy_agent_kit_skill(resolved_out / "skills")

    # Sanity-check that zero forbidden files leaked into staged workspace
    leaked = [
        p.relative_to(resolved_out).as_posix()
        for p in resolved_out.rglob("*")
        if p.name in FORBIDDEN_STAGED_NAMES
    ]
    if leaked:
        raise RuntimeError(f"Forbidden benchmark artifacts found in staged directory: {leaked}")

    root_prompt = build_prompt_markdown(
        mode=mode,
        dataset_folders=selected,
        execution_profile=execution_profile,
        is_root_orchestrator=True,
    )
    (resolved_out / "PROMPT.md").write_text(root_prompt, encoding="utf-8")

    manifest: dict[str, Any] = {
        "schema_version": "blind_agent_staging_v1",
        "run_id": run_id or resolved_out.name,
        "mode": mode,
        "execution_profile": execution_profile,
        "staged_at": datetime.now(timezone.utc).isoformat(),
        "dataset_count": len(staged_datasets),
        "datasets": staged_datasets,
        "input_hashes": dict(sorted(input_hashes.items())),
        "staged_skill_file_count": len(staged_skill_files),
    }
    (resolved_out / "staging_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage a zero-trust air-gapped blind agent benchmark workspace.")
    parser.add_argument("--out", type=Path, required=True, help="External destination directory for staged workspace.")
    parser.add_argument("--mode", choices=("vanilla", "agent_kit"), default="vanilla")
    parser.add_argument(
        "--execution-profile",
        choices=EXECUTION_PROFILES,
        default="cloud",
        help="Subagent concurrency profile written into PROMPT.md ('cloud' bounded-parallel or 'local_single_gpu' strict 1-at-a-time).",
    )
    parser.add_argument("--benchmark-root", type=Path, default=REPO_ROOT / "benchmark_datasets")
    parser.add_argument("--datasets", nargs="+", default=None, help="Optional subset of dataset names to stage.")
    parser.add_argument("--run-id", default=None, help="Optional run identifier (defaults to output directory name).")
    parser.add_argument(
        "--allow-in-repo-test",
        action="store_true",
        help="Allow staging inside the repository root (for automated unit tests only).",
    )
    args = parser.parse_args(argv)

    manifest = stage_blind_workspace(
        out_dir=args.out,
        mode=args.mode,
        execution_profile=args.execution_profile,
        benchmark_root=args.benchmark_root,
        datasets=args.datasets,
        run_id=args.run_id,
        allow_in_repo_test=args.allow_in_repo_test,
    )
    print(
        json.dumps(
            {
                "status": "staged",
                "out": str(args.out.resolve()),
                "run_id": manifest["run_id"],
                "mode": manifest["mode"],
                "execution_profile": manifest["execution_profile"],
                "dataset_count": manifest["dataset_count"],
                "hashed_input_files": len(manifest["input_hashes"]),
                "staged_skill_file_count": manifest["staged_skill_file_count"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
