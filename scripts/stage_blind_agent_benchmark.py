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


def build_prompt_markdown(*, mode: str, dataset_folders: list[tuple[str, str]]) -> str:
    """Build a domain-general, zero-leakage operator prompt for vanilla or agent_kit mode."""
    dataset_lines = "\n".join(f"- `{folder}/` -> output `{folder}/{name}_filled.csv`" for folder, name in dataset_folders)
    if mode == "agent_kit":
        mode_instructions = """## Mode: Agent Kit (`skills/papers-to-table-agent-kit/`)

1. Read `skills/papers-to-table-agent-kit/SKILL.md` first and follow its extraction workflow end-to-end for every dataset folder below.
2. For each dataset folder:
   - Run the scaffold, extraction authoring (`review_input.json`), package builder (`build_review_package.py`), and handoff checker (`finalize_extraction_handoff.py`).
   - Pass `--review-state declined` to `finalize_extraction_handoff.py` because human browser review is not requested during this unattended batch run.
   - Ensure `<dataset>_filled.csv` is written in the dataset folder (and keep the run bundle under `<folder>/runs/`).
"""
    else:
        mode_instructions = """## Mode: Vanilla CSV Extraction

1. For each dataset folder below, read `table_template.csv`, `schema.csv`, and every PDF in `pdfs/`.
2. Write the completed table to `<folder>/<dataset_name>_filled.csv`.
"""

    return f"""# Blind Literature-to-Table Extraction Task

You are completing a structured literature extraction task strictly from the local PDFs in this workspace.

## Hard Rules (Closed-World & Integrity)

- **PDF-only closed world:** Extract information *only* from the PDF files inside each dataset's `pdfs/` directory.
- **No external access:** Do **not** search the web, open a browser, run `curl`/`wget`/`Invoke-WebRequest`/`urllib`/`requests`/`httpx`, or read any files outside this workspace directory.
- **Preserve template structure:** Keep exact column headers, row order, `row_id`, `row_index`, and every pre-filled metadata or row-scoping cell verbatim. Never edit `table_template.csv`, `schema.csv`, or `pdfs/*`.
- **Multi-row scoping:** When multiple rows correspond to the same PDF (e.g., different experiments, cohorts, alloys, or experimental arms), scope every extracted value strictly to that row's pre-filled scoping columns.
- **Schema granularity:**
  - For structured fields (`number`, `boolean`, `categorical`, or short identifier/value fields), output concise normalized values adhering strictly to `schema.csv` descriptions, units, and `allowed_values`.
  - For open-ended synthesis, mechanism, claim, or limitation fields, write a concise, evidence-grounded 1–3 sentence summary of what the paper's own study reports (do not overstate scope or attribute prior/background work to the current paper).
- **Explicit absence:** Only leave a cell blank or write `NOT_FOUND` when the requested information is genuinely absent from the PDF. Do not guess or fabricate values.

{mode_instructions}
## Datasets to Complete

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
    benchmark_root: Path = REPO_ROOT / "benchmark_datasets",
    datasets: list[str] | None = None,
    run_id: str | None = None,
    allow_in_repo_test: bool = False,
) -> dict[str, Any]:
    if mode not in {"vanilla", "agent_kit"}:
        raise ValueError(f"Unsupported mode: {mode!r} (expected 'vanilla' or 'agent_kit')")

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

        # Write per-dataset PROMPT.md
        ds_prompt = build_prompt_markdown(mode=mode, dataset_folders=[(folder_name, ds_name)])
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

    root_prompt = build_prompt_markdown(mode=mode, dataset_folders=selected)
    (resolved_out / "PROMPT.md").write_text(root_prompt, encoding="utf-8")

    manifest: dict[str, Any] = {
        "schema_version": "blind_agent_staging_v1",
        "run_id": run_id or resolved_out.name,
        "mode": mode,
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
