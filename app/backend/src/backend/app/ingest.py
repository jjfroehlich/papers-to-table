from __future__ import annotations
from ._security import check_table_file, ResourceLimits

import csv
import io
import json
import pathlib
import shutil
from typing import Optional

import openpyxl
import pandas as pd

TRIVIAL_PLACEHOLDERS = {"n/a", "na", "tbd", "tba", "unknown", "-", "--", "none", "?"}
REQUIRED_METADATA_COLS = {"Title", "Authors", "Publication Year"}


def _read_text_with_encoding_fallback(path: str | pathlib.Path) -> str:
    last_error: UnicodeDecodeError | None = None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return pathlib.Path(path).read_text(encoding=encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    return pathlib.Path(path).read_text(encoding="utf-8-sig")


def _normalize_cell_text(value: object) -> str:
    return str(value or "").strip()


def _read_active_worksheet_rows(path: str, row_numbers: tuple[int, ...]) -> dict[int, list[str]]:
    check_table_file(path)
    workbook = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        worksheet = workbook.worksheets[0]
        return {
            row_number: [_normalize_cell_text(cell.value) for cell in worksheet[row_number]]
            for row_number in row_numbers
        }
    finally:
        workbook.close()


def _looks_like_inline_description_row(header_values: list[str], row_values: list[str]) -> bool:
    header_set = {value for value in header_values if value}
    described_columns = [value for value in row_values[: len(header_values)] if value]
    if not header_set or len(described_columns) < max(3, len(header_set) // 2):
        return False

    metadata_expectations = {
        "Title": {"title", "paper", "publication"},
        "Authors": {"author", "authors", "publication"},
        "Publication Year": {"year", "publication", "date"},
    }
    for metadata_column, expected_terms in metadata_expectations.items():
        if metadata_column not in header_set:
            continue
        column_index = header_values.index(metadata_column)
        if column_index >= len(row_values):
            return False
        description_text = row_values[column_index].lower()
        if not description_text or not any(term in description_text for term in expected_terms):
            return False

    repeated_headers = 0
    for header_value, row_value in zip(header_values, row_values):
        if header_value and row_value and row_value.lower() == header_value.lower():
            repeated_headers += 1
    if repeated_headers > 1:
        return False

    return True


def xlsx_data_start_row(path: str) -> int:
    p = pathlib.Path(path)
    if p.suffix.lower() not in (".xlsx", ".xlsm", ".xltx", ".xltm", ".xls") or not p.exists():
        return 2
    try:
        rows = _read_active_worksheet_rows(path, (1, 2))
    except Exception:
        return 2
    return 3 if _looks_like_inline_description_row(rows.get(1, []), rows.get(2, [])) else 2


def load_table(path: str, limits=None) -> pd.DataFrame:
    """Load table from CSV (BOM-safe) or XLSX, normalize missing values to empty string."""
    check_table_file(path,limits)
    p = pathlib.Path(path)
    if p.suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(path, dtype=str, skiprows=[1] if xlsx_data_start_row(path) == 3 else None)
        for col in df.columns:
            df[col] = df[col].fillna("")
        return df
    else:
        content = _read_text_with_encoding_fallback(path)
        df = pd.read_csv(io.StringIO(content), dtype=str)
        df = df.fillna("")
        return df


def _normalize_allowed_values(value: object) -> Optional[list[str]]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none"}:
        return None
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            values = [str(item).strip() for item in parsed if str(item).strip()]
            return values or None
    except (ValueError, TypeError):
        if text.startswith(("[", "{")):
            raise ValueError("Invalid categorical allowed_values JSON; provide a JSON list or separated values")
    if text.startswith(("[", "{")):
        raise ValueError("Categorical allowed_values must be a JSON list")

    separator = "|" if "|" in text else ";" if ";" in text else ","
    values = [item.strip() for item in text.split(separator) if item.strip()]
    return values or None


def _parse_bool_flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    return text in {"true", "1", "yes", "y"}


def _schema_row_to_dict(row: dict) -> dict:
    # Legacy 'answer_mode' columns in older schema CSVs are intentionally ignored.
    field_type = str(row.get("field_type", "") or "").strip() or None
    description = _normalize_cell_text(
        row.get("description")
        or row.get("improved_description")
        or row.get("column_description")
    )
    return {
        "column_name": _normalize_cell_text(row.get("column_name")),
        "description": description,
        "field_type": field_type,
        "allowed_values": _normalize_allowed_values(row.get("allowed_values")),
        "is_row_scope": _parse_bool_flag(row.get("is_row_scope") if "is_row_scope" in row else row.get("row_scope")),
    }


def _load_inline_schema_from_table(table_path: str) -> list[dict]:
    rows = _read_active_worksheet_rows(table_path, (1, 2))
    header_values = rows.get(1, [])
    row_values = rows.get(2, [])
    if not _looks_like_inline_description_row(header_values, row_values):
        return []

    schema: list[dict] = []
    for header_value, description in zip(header_values, row_values):
        if not header_value or not description:
            continue
        schema.append(
            {
                "column_name": header_value,
                "description": description,
                "field_type": None,
                "allowed_values": None,
                "is_row_scope": False,
            }
        )
    return schema


def load_schema(schema_path: Optional[str], table_path: str, limits=None) -> list[dict]:
    check_table_file(schema_path or table_path, limits)
    """Load schema from CSV or embedded XLSX sheet."""
    if schema_path:
        p = pathlib.Path(schema_path)
        if p.suffix.lower() == ".csv":
            content = _read_text_with_encoding_fallback(schema_path)
            reader = csv.DictReader(io.StringIO(content))
            return [_schema_row_to_dict(row) for row in reader]
    tp = pathlib.Path(table_path)
    if tp.suffix.lower() in (".xlsx", ".xls"):
        try:
            df = pd.read_excel(table_path, sheet_name="Schema", dtype=str)
            if "column_name" in df.columns:
                return [_schema_row_to_dict(r.to_dict()) for _, r in df.iterrows()]
        except Exception:
            pass
        try:
            inline_schema = _load_inline_schema_from_table(table_path)
            if inline_schema:
                return inline_schema
        except Exception:
            pass
    return []


def validate_metadata_columns(df: pd.DataFrame) -> list[str]:
    """Validate that Title, Authors, Publication Year exist. Returns error list."""
    errors = []
    for col in REQUIRED_METADATA_COLS:
        if col not in df.columns:
            errors.append(f"Required metadata column missing: '{col}'")
    return errors


def validate_schema_columns(schema: list[dict]) -> list[str]:
    """Validate schema has column_name and description fields."""
    errors = []
    allowed_field_types = {"text", "number", "categorical", "boolean"}
    for i, col in enumerate(schema):
        if not col.get("column_name"):
            errors.append(f"Schema row {i}: missing column_name")
        if not col.get("description"):
            errors.append(
                f"Schema row {i}: missing description for column '{col.get('column_name', '')}'"
            )
        field_type = col.get("field_type")
        field_type_value = getattr(field_type, "value", field_type)
        if field_type and field_type not in allowed_field_types:
            errors.append(
                f"Schema row {i}: invalid field_type '{field_type}' for column "
                f"'{col.get('column_name', '')}'"
            )
        allowed_values = col.get("allowed_values")
        if allowed_values and field_type_value != "categorical":
            errors.append(
                f"Schema row {i}: allowed_values require field_type='categorical' for column "
                f"'{col.get('column_name', '')}'"
            )
    return errors


def is_trivial_placeholder(value: str) -> bool:
    return value.strip().lower() in TRIVIAL_PLACEHOLDERS


def classify_cell_eligibility(
    value: str,
    verify_mode: bool = False,
    eval_mode: bool = False,
) -> str:
    """Returns 'eligible', 'already_filled', 'placeholder', or 'ineligible'."""
    if not value or value.strip() == "":
        return "eligible"
    if is_trivial_placeholder(value):
        return "placeholder"
    if verify_mode or eval_mode:
        return "eligible"
    return "already_filled"


_ROW_SCOPE_AUTO_EXCLUDE = frozenset({
    "row_id", "row_index", "DOI", "Doi", "doi", "Link", "URL", "Url", "url",
})


def resolve_row_scope_columns(
    df: pd.DataFrame,
    schema: list[dict],
    configured_scope_columns: Optional[list[str]] = None,
) -> tuple[list[str], list[str]]:
    """Resolve explicit row-scoping columns from config and schema.

    Returns:
        (ordered_scope_columns, validation_errors)
    """
    errors: list[str] = []
    ordered: list[str] = []
    seen: set[str] = set()
    df_columns = set(df.columns)

    for raw_col in configured_scope_columns or []:
        col = str(raw_col or "").strip()
        if not col:
            continue
        if col not in df_columns:
            errors.append(f"Configured matching.row_scope_columns entry not found in table: '{col}'")
            continue
        if col not in seen:
            seen.add(col)
            ordered.append(col)

    for col_def in schema:
        if _parse_bool_flag(col_def.get("is_row_scope")):
            col = str(col_def.get("column_name") or "").strip()
            if col and col in df_columns and col not in seen:
                seen.add(col)
                ordered.append(col)

    return ordered, errors


def infer_candidate_scope_columns(
    df: pd.DataFrame,
    schema: list[dict],
    explicit_scope_columns: Optional[list[str]] = None,
) -> list[str]:
    """Return explicit scope columns, or conservative non-target, non-metadata columns."""
    if explicit_scope_columns:
        return list(explicit_scope_columns)
    target_set = set(get_target_columns(df, schema, include_required_metadata=True))
    candidates: list[str] = []
    for col in df.columns:
        col_str = str(col)
        if col_str in REQUIRED_METADATA_COLS or col_str in target_set or col_str in _ROW_SCOPE_AUTO_EXCLUDE:
            continue
        candidates.append(col_str)
    return candidates


def detect_multi_row_scope_columns(
    df: pd.DataFrame,
    match_results: list[object],
    *,
    existing_scope_columns: Optional[list[str]] = None,
) -> list[str]:
    """Auto-detect pre-filled non-metadata columns that distinguish rows sharing a PDF.

    Runs on the extraction DataFrame (already masked in eval_mode so target
    columns cannot leak) and preserves explicit scope columns first.
    """
    ordered: list[str] = list(existing_scope_columns or ())
    seen: set[str] = set(ordered)

    multi_row_groups: list[list[int]] = []
    for mr in match_results or []:
        if isinstance(mr, dict):
            blocked = bool(mr.get("blocked"))
            indices = mr.get("matched_row_indices")
        else:
            blocked = bool(getattr(mr, "blocked", False))
            indices = getattr(mr, "matched_row_indices", None)
        if blocked or not isinstance(indices, list) or len(indices) <= 1:
            continue
        valid_indices = [int(i) for i in indices if isinstance(i, int) and 0 <= i < len(df)]
        if len(valid_indices) > 1:
            multi_row_groups.append(valid_indices)

    if not multi_row_groups:
        return ordered

    for col in df.columns:
        col_str = str(col)
        if col_str in seen or col_str in REQUIRED_METADATA_COLS or col_str in _ROW_SCOPE_AUTO_EXCLUDE:
            continue
        distinguishes_group = False
        for group in multi_row_groups:
            values = [str(df.iloc[idx].get(col_str, "") or "").strip() for idx in group]
            if all(v and not is_trivial_placeholder(v) for v in values) and len(set(values)) > 1:
                distinguishes_group = True
                break
        if distinguishes_group:
            seen.add(col_str)
            ordered.append(col_str)

    return ordered


def extract_row_scope_context(
    row_dict: dict,
    *,
    explicit_scope_columns: Optional[list[str]] = None,
    target_columns: Optional[set[str] | list[str]] = None,
    current_column: Optional[str] = None,
    max_fields: int = 6,
    max_value_chars: int = 300,
) -> dict[str, str]:
    """Extract leakage-safe row-scoping key/value pairs for retrieval and extraction prompts."""
    target_set = set(target_columns or ())
    if current_column:
        target_set.add(current_column)

    scope_context: dict[str, str] = {}
    if explicit_scope_columns:
        candidate_keys = list(explicit_scope_columns)
    else:
        candidate_keys = [
            str(k)
            for k in row_dict.keys()
            if str(k) not in REQUIRED_METADATA_COLS
            and str(k) not in target_set
            and str(k) not in _ROW_SCOPE_AUTO_EXCLUDE
        ]

    for key in candidate_keys:
        if key in target_set or key in REQUIRED_METADATA_COLS:
            continue
        raw_val = row_dict.get(key)
        text = str(raw_val or "").strip()
        if not text or is_trivial_placeholder(text):
            continue
        if len(text) > max_value_chars:
            text = text[: max_value_chars - 3].rstrip() + "..."
        scope_context[key] = text
        if len(scope_context) >= max_fields:
            break
    return scope_context


def get_eligible_cells(
    df: pd.DataFrame,
    schema: list[dict],
    verify_mode: bool = False,
    eval_mode: bool = False,
    row_scope_columns: Optional[list[str]] = None,
) -> list[dict]:
    """Return list of eligible cells: {row_id, row_index, column_name, current_value, eligibility}."""
    from .ids import generate_row_id

    target_cols = set(
        get_target_columns(
            df,
            schema,
            include_required_metadata=verify_mode or eval_mode,
            row_scope_columns=row_scope_columns,
        )
    )

    eligible = []
    for row_idx, row in df.iterrows():
        title = str(row.get("Title", ""))
        row_id = generate_row_id(int(row_idx), title)
        for col_name in target_cols:
            if col_name not in df.columns:
                continue
            value = str(row.get(col_name, ""))
            eligibility = classify_cell_eligibility(value, verify_mode, eval_mode)
            if eligibility in ("eligible", "placeholder") or (
                (verify_mode or eval_mode) and eligibility == "already_filled"
            ):
                eligible.append(
                    {
                        "row_id": row_id,
                        "row_index": int(row_idx),
                        "column_name": col_name,
                        "current_value": value,
                        "eligibility": eligibility,
                    }
                )
    return eligible


def get_target_columns(
    df: pd.DataFrame,
    schema: list[dict],
    *,
    include_required_metadata: bool = False,
    row_scope_columns: Optional[list[str]] = None,
) -> list[str]:
    schema_scope_cols = {
        col["column_name"] for col in schema if _parse_bool_flag(col.get("is_row_scope"))
    }
    excluded_scope_cols = schema_scope_cols | set(row_scope_columns or ())
    schema_cols = {col["column_name"] for col in schema}
    return [
        column
        for column in df.columns
        if column in schema_cols
        and column not in excluded_scope_cols
        and (include_required_metadata or column not in REQUIRED_METADATA_COLS)
    ]


def create_masked_working_dataframe(
    df: pd.DataFrame,
    schema: list[dict],
    *,
    row_scope_columns: Optional[list[str]] = None,
) -> tuple[pd.DataFrame, dict]:
    masked_df = df.copy(deep=True)
    target_columns = get_target_columns(masked_df, schema, row_scope_columns=row_scope_columns)
    masked_non_empty_count = 0

    for column_name in target_columns:
        column_values = masked_df[column_name].fillna("")
        masked_non_empty_count += sum(1 for value in column_values if str(value).strip())
        masked_df[column_name] = ""

    return masked_df, {
        "target_columns": target_columns,
        "target_cell_count": len(masked_df.index) * len(target_columns),
        "masked_non_empty_cell_count": masked_non_empty_count,
    }


def build_eval_snapshot_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Build an eval-ready table snapshot with stable join columns."""
    from .ids import generate_row_id

    snapshot_df = df.copy(deep=True)
    snapshot_df = snapshot_df.drop(columns=["row_id", "row_index"], errors="ignore")
    row_indices = [int(row_idx) for row_idx in snapshot_df.index]
    row_ids = [
        generate_row_id(int(row_idx), str(snapshot_df.loc[row_idx].get("Title", "")))
        for row_idx in snapshot_df.index
    ]

    snapshot_df.insert(0, "row_id", row_ids)
    snapshot_df.insert(1, "row_index", row_indices)
    return snapshot_df


def persist_eval_table_snapshot(destination_path: str, snapshot_df: pd.DataFrame) -> None:
    """Persist an eval-ready table snapshot with stable join columns."""
    from ._security import no_links
    destination = no_links(destination_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    if destination.suffix.lower() in (".xlsx", ".xlsm", ".xltx", ".xltm", ".xls"):
        from ._security import literal_xlsx,atomic_json,_atomic_bytes
        wb=openpyxl.Workbook();ws=wb.active
        rows=[list(snapshot_df.columns),*snapshot_df.fillna('').values.tolist()]
        for row_index,row in enumerate(rows,1):
            for column,value in enumerate(row,1):literal_xlsx(ws.cell(row_index,column),value)
        buffer=io.BytesIO();wb.save(buffer);wb.close()
        atomic_json(destination.with_suffix(destination.suffix+'.raw.json'),{'export_format_version':'literal-spreadsheet-v1','rows':rows})
        _atomic_bytes(destination,buffer.getvalue())
        return

    from ._security import _atomic_bytes
    _atomic_bytes(destination, snapshot_df.to_csv(index=False).encode("utf-8"))


def persist_table_snapshot(source_path: str, destination_path: str) -> None:
    from ._security import no_links
    destination = no_links(destination_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    from ._security import _atomic_bytes, check_output_write
    source=no_links(source_path)
    check_output_write(destination,source.stat().st_size)
    _atomic_bytes(destination,source.read_bytes())


def persist_masked_working_copy(
    source_path: str,
    destination_path: str,
    schema: list[dict],
    masked_df: pd.DataFrame,
) -> None:
    """Persist the masked working copy using a format-compatible writer.

    .xlsx/.xlsm/.xltx/.xltm files are copied via openpyxl so the workbook keeps its
    existing sheet/cell structure while target cells are blanked. Legacy .xls files
    fall back to pandas Excel writing, and non-Excel inputs fall back to CSV output.
    """
    from ._security import no_links
    source = no_links(source_path)
    from ._security import no_links
    destination = no_links(destination_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    if source.suffix.lower() in (".xlsx", ".xlsm", ".xltx", ".xltm"):
        workbook = openpyxl.load_workbook(source)
        worksheet = workbook.worksheets[0]
        header_map = {
            str(cell.value).strip(): index
            for index, cell in enumerate(worksheet[1], start=1)
            if cell.value is not None
        }
        for column_name in get_target_columns(masked_df, schema):
            column_index = header_map.get(column_name)
            if column_index is None:
                continue
            for row_index in range(xlsx_data_start_row(str(source)), worksheet.max_row + 1):
                worksheet.cell(row=row_index, column=column_index).value = ""
        import io
        from ._security import _atomic_bytes
        buffer=io.BytesIO();workbook.save(buffer);workbook.close()
        _atomic_bytes(destination,buffer.getvalue())
        return

    if source.suffix.lower() == ".xls":
        raise ValueError("Legacy XLS is unsupported; convert to XLSX or CSV")
        return

    from ._security import _atomic_bytes
    _atomic_bytes(destination,masked_df.to_csv(index=False).encode("utf-8"))
