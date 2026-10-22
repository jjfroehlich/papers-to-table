"""Batch 6: Export pipeline — content-only XLSX export, audit log, diagnostics.

Tasks covered: T096 (XLSX export with changed-cell highlighting),
T097 (unsupported-feature warnings), T098 (audit log),
T099 (diagnostics JSON + completed-with-warnings).
"""
from __future__ import annotations
from .input_snapshots import resource_path
from ._security import literal_xlsx, literal_worksheet, atomic_json

import pathlib
from datetime import datetime, timezone
from typing import Any, Optional

import openpyxl
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter

from .artifacts import read_json, write_json
from .extraction import load_proposals
from .ingest import load_table, xlsx_data_start_row
from .matching import load_unmatched, load_ambiguous, load_conflicts
from .review import get_export_candidates, get_latest_decision
from .schemas import WarningCategory

# Yellow fill for changed cells (T096)
HIGHLIGHT_FILL = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")

# ---------------------------------------------------------------------------
# T097 — Unsupported-feature detection
# ---------------------------------------------------------------------------

_UNSUPPORTED_LABELS: dict[str, str] = {
    "formulas": "Cell formulas will not be preserved in the exported workbook",
    "conditional_formatting": "Conditional formatting will not be preserved in the exported workbook",
    "named_ranges": "Named ranges will not be preserved in the exported workbook",
    "charts": "Charts will not be preserved in the exported workbook",
    "auto_filter": "Auto-filter will not be preserved in the exported workbook",
    "frozen_panes": "Frozen panes will not be preserved in the exported workbook",
    "merged_cells": "Merged cells will not be preserved in the exported workbook",
    "cell_comments": "Cell comments will not be preserved in the exported workbook",
    "hidden_rows": "Hidden rows will not be preserved in the exported workbook",
    "hidden_columns": "Hidden columns will not be preserved in the exported workbook",
    "macros": "Macros are not supported and will be stripped from the exported workbook",
}


def detect_unsupported_features(wb: openpyxl.Workbook) -> list[str]:
    """Inspect an openpyxl workbook for features outside the MVP fidelity boundary.

    Returns a list of human-readable warning strings for each detected feature.
    The exported workbook is content-only — formulas, filters, frozen panes,
    hidden rows/columns, merged cells, conditional formatting, comments, named
    ranges, charts, shapes, and macros are all outside the MVP guarantee.
    """
    found: list[str] = []

    for ws in wb.worksheets:
        # Formulas
        if not _flag_found(found, "formulas"):
            for row in ws.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str) and cell.value.startswith("="):
                        found.append(_UNSUPPORTED_LABELS["formulas"])
                        break
                if _flag_found(found, "formulas"):
                    break

        # Conditional formatting
        if not _flag_found(found, "conditional_formatting"):
            if ws.conditional_formatting:
                found.append(_UNSUPPORTED_LABELS["conditional_formatting"])

        # Auto-filter
        if not _flag_found(found, "auto_filter"):
            if ws.auto_filter and ws.auto_filter.ref:
                found.append(_UNSUPPORTED_LABELS["auto_filter"])

        # Frozen panes
        if not _flag_found(found, "frozen_panes"):
            if ws.freeze_panes:
                found.append(_UNSUPPORTED_LABELS["frozen_panes"])

        # Merged cells
        if not _flag_found(found, "merged_cells"):
            if ws.merged_cells.ranges:
                found.append(_UNSUPPORTED_LABELS["merged_cells"])

        # Comments
        if not _flag_found(found, "cell_comments"):
            if ws._comments:  # type: ignore[attr-defined]
                found.append(_UNSUPPORTED_LABELS["cell_comments"])

        # Hidden rows
        if not _flag_found(found, "hidden_rows"):
            for row_dim in ws.row_dimensions.values():
                if row_dim.hidden:
                    found.append(_UNSUPPORTED_LABELS["hidden_rows"])
                    break

        # Hidden columns
        if not _flag_found(found, "hidden_columns"):
            for col_dim in ws.column_dimensions.values():
                if col_dim.hidden:
                    found.append(_UNSUPPORTED_LABELS["hidden_columns"])
                    break

        # Charts
        if not _flag_found(found, "charts"):
            if getattr(ws, "_charts", None):
                found.append(_UNSUPPORTED_LABELS["charts"])

    # Named ranges (workbook-level)
    if not _flag_found(found, "named_ranges"):
        try:
            if wb.defined_names and list(wb.defined_names):
                found.append(_UNSUPPORTED_LABELS["named_ranges"])
        except Exception:
            pass

    # Macros (.xlsm vba)
    if not _flag_found(found, "macros"):
        if getattr(wb, "vba_archive", None):
            found.append(_UNSUPPORTED_LABELS["macros"])

    return found


def _flag_found(found: list[str], key: str) -> bool:
    """Return True if the label for 'key' is already in the found list."""
    label = _UNSUPPORTED_LABELS.get(key, "")
    return label in found


# ---------------------------------------------------------------------------
# T096 — Content-only XLSX export with changed-cell highlighting
# ---------------------------------------------------------------------------

def generate_xlsx_export(
    run_dir: pathlib.Path,
    candidates: list[dict],
    source_table_path: str,
) -> pathlib.Path:
    """Generate a content-only XLSX with only accepted changes applied.

    Rules:
    - Content-only: values are copied from the source workbook without
      formulas, formatting, filters, frozen panes, merged cells,
      conditional formatting, comments, named ranges, charts, or macros.
    - Accepted-only: only proposals with an explicit accepted or
      accepted_with_edit decision are written. Unreviewed, confirmed_no_data,
      and rejected are not written.
    - Changed cells are highlighted with a yellow fill.
    - The output is always an XLSX file even when the input was CSV.

    Returns the path to the written XLSX file.
    """
    # Build a map: (row_index, column_name) → export_value from candidates
    # To do this, we need to recover row_index from row_id.  We load the
    # source table, recompute row_id for each row, and build the mapping.
    from .ids import row_id_for_run

    source_path = pathlib.Path(source_table_path)
    df = load_table(str(source_path))

    row_id_to_index: dict[str, int] = {}
    for i in range(len(df)):
        title = str(df.iloc[i].get("Title", "") if "Title" in df.columns else "")
        rid = row_id_for_run(run_dir, i, title)
        row_id_to_index[rid] = i

    synthetic_rows: dict[int, dict[str, object]] = {}
    from .matching import load_match_results

    for match_result in load_match_results(run_dir):
        row_index = match_result.get("matched_row_index")
        if not isinstance(row_index, int) or row_index < len(df):
            continue
        metadata = match_result.get("extracted_metadata") if isinstance(match_result.get("extracted_metadata"), dict) else {}
        row = {str(column): "" for column in df.columns}
        authors = metadata.get("authors")
        if "Title" in row:
            row["Title"] = str(metadata.get("title") or match_result.get("matched_row_title") or match_result.get("pdf_id") or "")
        if "Authors" in row:
            row["Authors"] = "; ".join(str(item).strip() for item in authors if str(item).strip()) if isinstance(authors, list) else str(authors or "")
        if "Publication Year" in row:
            row["Publication Year"] = str(metadata.get("year") or "")
        if "DOI" in row:
            row["DOI"] = str(metadata.get("doi") or "")
        synthetic_rows[row_index] = row
        row_id_to_index[row_id_for_run(run_dir, row_index, str(row.get("Title", "")))] = row_index

    # Map: (row_index, column_name) → export_value
    changes: dict[tuple[int, str], str] = {}
    for cand in candidates:
        row_id = cand.get("row_id", "")
        row_index = row_id_to_index.get(row_id)
        if row_index is None:
            continue
        col = cand.get("column_name", "")
        export_value = cand.get("export_value") or cand.get("proposed_value") or ""
        changes[(row_index, col)] = export_value

    # Read source as raw xlsx (or create from csv if needed)
    if source_path.suffix.lower() in (".xlsx", ".xls"):
        try:
            source_wb = openpyxl.load_workbook(str(source_path), data_only=True)
        except Exception:
            source_wb = None
    else:
        source_wb = None

    out_wb = openpyxl.Workbook()
    out_ws = out_wb.active
    assert out_ws is not None

    if source_wb is not None:
        # Keep export aligned with ingest/table loading, which treats the first
        # worksheet as the source table even when a schema sheet is marked active.
        src_ws = source_wb.worksheets[0]
        assert src_ws is not None
        # Copy all cell values (not formulas/formatting) from source
        for row in src_ws.iter_rows():
            for cell in row:
                val = cell.value
                # Strip formulas; export as empty string
                if isinstance(val, str) and val.startswith("="):
                    val = ""
                out_ws.cell(row=cell.row, column=cell.column, value=val)
    else:
        # Source is CSV — write header + rows from DataFrame
        header = list(df.columns)
        for col_idx, col_name in enumerate(header, start=1):
            out_ws.cell(row=1, column=col_idx, value=col_name)
        for row_idx, (_, row_series) in enumerate(df.iterrows(), start=2):
            for col_idx, col_name in enumerate(header, start=1):
                out_ws.cell(row=row_idx, column=col_idx, value=row_series[col_name])

    # Determine column positions from the header row (row 1)
    col_name_to_col_idx: dict[str, int] = {}
    for cell in out_ws[1]:  # type: ignore[index]
        if cell.value is not None:
            col_name_to_col_idx[str(cell.value)] = cell.column

    for row_index, row_values in sorted(synthetic_rows.items()):
        xlsx_row = row_index + xlsx_data_start_row(str(source_path))
        for col_name, value in row_values.items():
            col_idx = col_name_to_col_idx.get(col_name)
            if col_idx is None:
                continue
            out_ws.cell(row=xlsx_row, column=col_idx, value=value)

    # Apply accepted changes and highlight
    for (row_index, col_name), export_value in changes.items():
        # row_index is 0-based; data starts on row 2 normally or row 3 when row 2 stores inline descriptions.
        xlsx_row = row_index + xlsx_data_start_row(str(source_path))
        col_idx = col_name_to_col_idx.get(col_name)
        if col_idx is None:
            continue
        cell = out_ws.cell(row=xlsx_row, column=col_idx)
        literal_xlsx(cell,export_value)
        cell.fill = HIGHLIGHT_FILL

    # Write to exports/
    exports_dir = run_dir / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out_path = exports_dir / f"workbook_{ts}.xlsx"
    raw = literal_worksheet(out_ws)
    raw['original_changes']=[{'row_index':row,'column_name':col,'value':value} for (row,col),value in changes.items()]
    import io
    from ._security import publish
    buffer=io.BytesIO(); out_wb.save(buffer)
    import hashlib
    raw["spreadsheet_sha256"]=hashlib.sha256(buffer.getvalue()).hexdigest()
    actual=publish(out_path,buffer.getvalue())
    atomic_json(actual.with_suffix(actual.suffix+'.raw.json'), raw)
    return actual


# ---------------------------------------------------------------------------
# T098 — Audit log generation
# ---------------------------------------------------------------------------

def generate_audit_log(
    run_dir: pathlib.Path,
    candidates: list[dict],
) -> pathlib.Path:
    """Generate a JSON audit log for all accepted changes.

    Each record includes: row_id, column_name, old_value, new_value,
    proposal_source, reviewer_decision, decision_timestamp,
    review_decision_id.
    """
    # Build proposal_id → proposal for old-value lookup
    proposals = load_proposals(run_dir)
    proposal_map = {p.proposal_id: p for p in proposals}

    pre_export_lookup: dict[tuple[str, str], Any] = {}
    try:
        config_snapshot = read_json(run_dir / "config.snapshot.json")
        source_table_path = str(resource_path(run_dir, "table_path"))
        if isinstance(source_table_path, str) and source_table_path.strip():
            from .ids import row_id_for_run
            source_df = load_table(source_table_path)
            for i in range(len(source_df)):
                title = str(source_df.iloc[i].get("Title", "") if "Title" in source_df.columns else "")
                row_id = row_id_for_run(run_dir, i, title)
                for column_name in source_df.columns:
                    pre_export_lookup[(row_id, str(column_name))] = source_df.iloc[i].get(column_name)
    except Exception:
        pre_export_lookup = {}

    records: list[dict] = []
    for cand in candidates:
        proposal_id = cand.get("proposal_id", "")
        proposal = proposal_map.get(proposal_id)
        old_value: Optional[str] = None
        if proposal and proposal.is_verify_mode:
            old_value = proposal.existing_value
        elif proposal:
            # In normal mode, old value is what was in the cell before (unknown at export time;
            # record None to be honest rather than guessing)
            old_value = None

        record = {
            "row_id": cand.get("row_id"),
            "column_name": cand.get("column_name"),
            "cell_id": cand.get("cell_id"),
            "old_value": old_value,
            "new_value": cand.get("export_value") or cand.get("proposed_value"),
            "pre_export_cell_value": pre_export_lookup.get((str(cand.get("row_id")), str(cand.get("column_name")))),
            "proposal_source": {
                "proposal_id": proposal_id,
                "pdf_id": cand.get("pdf_id"),
            },
            "reviewer_decision": cand.get("decision"),
            "decision_source": cand.get("decision_source"),
            "auto_accepted": cand.get("decision_source") == "automation_accept_all",
            "edited_value": cand.get("edited_value"),
            "reviewer_note": cand.get("reviewer_note"),
            "review_decision_id": cand.get("review_decision_id"),
            "decision_timestamp": cand.get("decided_at"),
        }
        records.append(record)

    exports_dir = run_dir / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    audit_path = exports_dir / f"audit_log_{ts}.json"
    lineage_path = run_dir / "lineage.json"
    write_json(audit_path, {"generated_at": ts, "entries": records, **({"lineage": read_json(lineage_path)} if lineage_path.exists() else {})})
    return audit_path


# ---------------------------------------------------------------------------
# T099 — Diagnostics JSON
# ---------------------------------------------------------------------------

def generate_diagnostics(
    run_dir: pathlib.Path,
    run_data: dict,
    unsupported_feature_warnings: list[str],
) -> pathlib.Path:
    """Generate a diagnostics JSON file for the run.

    Collects:
    - run-level warnings from run.json
    - matching failures (unmatched, ambiguous, blocked)
    - proposal-level canonical outcomes by status, evidence status, review bucket, and reason code
    - unsupported workbook feature warnings
    - completed_with_warnings summary
    """
    # Run-level warnings from run.json
    run_warnings = run_data.get("warnings", [])

    # Matching outcomes
    try:
        unmatched = load_unmatched(run_dir)
    except Exception:
        unmatched = []
    try:
        ambiguous = load_ambiguous(run_dir)
    except Exception:
        ambiguous = []
    try:
        conflicts = load_conflicts(run_dir)
    except Exception:
        conflicts = []

    # Proposal-level diagnostics
    proposals = load_proposals(run_dir)
    by_status: dict[str, list[dict]] = {}
    by_evidence_status: dict[str, list[dict]] = {}
    by_review_bucket: dict[str, list[dict]] = {}
    by_reason_code: dict[str, list[dict]] = {}

    for p in proposals:
        item = {
            "proposal_id": p.proposal_id,
            "cell_id": p.cell_id,
            "column_name": p.column_name,
            "proposal_status": p.proposal_status.value,
            "evidence_status": p.evidence_status.value,
            "review_bucket": p.review_bucket.value,
            "reason_codes": list(p.reason_codes),
        }
        by_status.setdefault(p.proposal_status.value, []).append(item)
        by_evidence_status.setdefault(p.evidence_status.value, []).append(item)
        by_review_bucket.setdefault(p.review_bucket.value, []).append(item)
        for reason_code in p.reason_codes:
            by_reason_code.setdefault(reason_code, []).append(item)

    status = run_data.get("status", "")
    completed_with_warnings = status == "completed_with_warnings"

    diag: dict[str, Any] = {
        "run_id": run_data.get("run_id"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run_status": status,
        "completed_with_warnings": completed_with_warnings,
        "run_warnings": run_warnings,
        "matching": {
            "unmatched_count": len(unmatched),
            "unmatched": unmatched,
            "ambiguous_count": len(ambiguous),
            "ambiguous": ambiguous,
            "duplicate_row_conflicts_count": len(conflicts),
            "duplicate_row_conflicts": conflicts,
        },
        "proposals": {
            "total": len(proposals),
            "by_status": {key: {"count": len(value), "items": value} for key, value in sorted(by_status.items())},
            "by_evidence_status": {key: {"count": len(value), "items": value} for key, value in sorted(by_evidence_status.items())},
            "by_review_bucket": {key: {"count": len(value), "items": value} for key, value in sorted(by_review_bucket.items())},
            "by_reason_code": {key: {"count": len(value), "items": value} for key, value in sorted(by_reason_code.items())},
        },
        "unsupported_workbook_features": {
            "warnings_count": len(unsupported_feature_warnings),
            "warnings": unsupported_feature_warnings,
            "fidelity_boundary": (
                "Export is content-only. Formulas, filters, frozen panes, "
                "hidden rows/columns, merged cells, conditional formatting, "
                "comments, named ranges, charts, shapes, and macros are not "
                "preserved in the exported workbook."
            ),
        },
    }

    exports_dir = run_dir / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    diag_path = exports_dir / f"diagnostics_{ts}.json"
    write_json(diag_path, diag)
    return diag_path


# ---------------------------------------------------------------------------
# run_export — orchestrate T096-T099 in one call
# ---------------------------------------------------------------------------

def run_export(
    run_dir: pathlib.Path,
    output_dir: str,
    run_id: str,
) -> dict:
    """Orchestrate the full export pipeline for a completed run.

    Steps:
    1. Read run.json and config snapshot.
    2. Resolve source workbook/table path.
    3. Detect unsupported workbook features (T097).
    4. Get accepted export candidates (T079/accepted-only).
    5. Generate XLSX export (T096).
    6. Generate audit log (T098).
    7. Generate diagnostics JSON (T099).
    8. Return a summary dict with paths and warnings.

    Raises ValueError if the run does not exist or is not in a completed state.
    """
    run_json_path = run_dir / "run.json"
    if not run_json_path.exists():
        raise ValueError(f"run.json not found for run {run_id}")

    run_data = read_json(run_json_path)
    status = run_data.get("status", "")
    if status not in ("completed", "completed_with_warnings"):
        raise ValueError(
            f"Run {run_id} is in status '{status}'; export is only available for "
            "completed or completed_with_warnings runs."
        )

    # Resolve source table path
    config_snap_path = run_dir / "config.snapshot.json"
    table_path = str(resource_path(run_dir, "table_path"))

    from ._security import check_table_file
    check_table_file(table_path)
    # Detect unsupported features (best-effort on XLSX only)
    unsupported_warnings: list[str] = []
    source_path = pathlib.Path(table_path)
    if source_path.suffix.lower() in (".xlsx", ".xls") and source_path.exists():
        try:
            # Load without data_only so formulas are visible as strings
            wb_for_detection = openpyxl.load_workbook(str(source_path), data_only=False)
            unsupported_warnings = detect_unsupported_features(wb_for_detection)
        except Exception:
            pass

    # Get accepted-only export candidates
    candidates = get_export_candidates(run_dir)

    # Generate XLSX export (T096)
    xlsx_path = generate_xlsx_export(run_dir, candidates, table_path)

    # Generate audit log (T098)
    audit_path = generate_audit_log(run_dir, candidates)

    # Generate diagnostics (T099)
    diag_path = generate_diagnostics(run_dir, run_data, unsupported_warnings)

    result: dict = {
        "run_id": run_id,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "accepted_changes_count": len(candidates),
        "workbook_path": str(xlsx_path),
        "audit_log_path": str(audit_path),
        "diagnostics_path": str(diag_path),
        "unsupported_feature_warnings": unsupported_warnings,
        "unsupported_feature_warnings_count": len(unsupported_warnings),
        "fidelity_boundary": (
            "Content-only export. Formulas, filters, frozen panes, hidden rows/columns, "
            "merged cells, conditional formatting, comments, named ranges, charts, shapes, "
            "and macros are not preserved."
        ),
    }
    from ._security import sha256
    from .decision_binding import content_digest
    decision_log = run_dir / "review/decisions.jsonl"
    run_data["last_export"] = {
        "decision_revision": sha256(decision_log) if decision_log.exists() else "initial",
        "content_digest": content_digest(run_dir),
        "exported_at": result["exported_at"],
        "accepted_changes_count": result["accepted_changes_count"],
        "workbook_path": result["workbook_path"],
        "audit_log_path": result["audit_log_path"],
        "diagnostics_path": result["diagnostics_path"],
    }
    write_json(run_json_path, run_data)
    write_json(run_dir / "exports" / "latest_export.json", result)
    return result
