from __future__ import annotations

import csv
import random
import re
from pathlib import Path
from typing import Any, Sequence

from paper_eval._security import check_table_file, write_spreadsheet_csv
from paper_eval.errors import ContractError
from paper_eval.normalize import is_empty_value, is_not_found_sentinel

_NUMERIC_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])(?P<num>[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+))")


def load_gold_table_rows(
    path: Path,
    *,
    sheet_name: str | None = None,
) -> tuple[list[dict[str, str]], list[str]]:
    if not path.exists() or not path.is_file():
        raise ContractError(f"Gold input does not exist: {path}")
    check_table_file(path)
    suffix = path.suffix.casefold()
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = [str(name) for name in (reader.fieldnames or []) if name is not None]
            if not fieldnames:
                raise ContractError(f"Gold CSV '{path}' is empty or missing a header row.")
            rows = [
                {field: "" if row.get(field) is None else str(row.get(field)) for field in fieldnames}
                for row in reader
            ]
        return rows, fieldnames
    if suffix in {".xlsx", ".xlsm"}:
        try:
            from openpyxl import load_workbook
        except ModuleNotFoundError as exc:
            raise ContractError("Reading XLSX gold tables requires openpyxl.") from exc
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            if sheet_name:
                if sheet_name not in workbook.sheetnames:
                    raise ContractError(f"Worksheet '{sheet_name}' not found in '{path}'.")
                worksheet = workbook[sheet_name]
            else:
                worksheet = workbook[workbook.sheetnames[0]]
            raw_rows = list(worksheet.iter_rows(values_only=True))
        finally:
            workbook.close()
        if not raw_rows:
            raise ContractError(f"Gold XLSX '{path}' is empty.")
        fieldnames = [str(cell).strip() if cell is not None else "" for cell in raw_rows[0]]
        fieldnames = [name for name in fieldnames if name]
        rows: list[dict[str, str]] = []
        for raw_row in raw_rows[1:]:
            row_dict = {
                fieldnames[idx]: ("" if idx >= len(raw_row) or raw_row[idx] is None else str(raw_row[idx]))
                for idx in range(len(fieldnames))
            }
            if any(value.strip() for value in row_dict.values()):
                rows.append(row_dict)
        return rows, fieldnames
    raise ContractError(f"Unsupported gold file type: {path.suffix}")


def generate_within_paper_distractor(
    rows: Sequence[dict[str, Any]],
    scored_columns: Sequence[str],
    *,
    seed: int = 42,
) -> list[dict[str, str]]:
    """Permute non-empty scored values across columns within each paper row.

    Preserves plausible in-paper strings while violating column-level extraction accuracy.
    """
    rng = random.Random(seed)
    target_cols = list(scored_columns)
    output: list[dict[str, str]] = []
    for row in rows:
        new_row = {key: ("" if value is None else str(value)) for key, value in row.items()}
        populated_cols = [
            col
            for col in target_cols
            if col in new_row and not is_empty_value(new_row[col]) and not is_not_found_sentinel(new_row[col])
        ]
        if len(populated_cols) >= 2:
            original_values = [new_row[col] for col in populated_cols]
            # Deterministic derangement via cyclic shift >= 1 (randomized offset when > 2)
            shift = 1 if len(populated_cols) == 2 else rng.randint(1, len(populated_cols) - 1)
            rotated = original_values[shift:] + original_values[:shift]
            # If any position still matches (e.g. duplicate values in row), try other shifts
            if any(a == b for a, b in zip(original_values, rotated)):
                for candidate_shift in range(1, len(populated_cols)):
                    candidate = original_values[candidate_shift:] + original_values[:candidate_shift]
                    if sum(a != b for a, b in zip(original_values, candidate)) > sum(
                        a != b for a, b in zip(original_values, rotated)
                    ):
                        rotated = candidate
            for col, value in zip(populated_cols, rotated):
                new_row[col] = value
        output.append(new_row)
    return output


def _perturb_number_token(token: str, rng: random.Random, min_rel_delta: float, max_rel_delta: float) -> str:
    has_commas = "," in token
    clean = token.replace(",", "")
    try:
        numeric_value = float(clean)
    except ValueError:
        return token

    if "." in clean:
        decimals = len(clean.split(".", 1)[1])
    else:
        decimals = 0

    sign = -1.0 if rng.random() < 0.5 else 1.0
    rel_delta = rng.uniform(min_rel_delta, max_rel_delta)
    if numeric_value == 0.0:
        perturbed = sign * (1.0 if decimals == 0 else round(0.25, decimals))
    else:
        perturbed = numeric_value * (1.0 + sign * rel_delta)
        if decimals == 0 and round(perturbed) == round(numeric_value):
            perturbed = numeric_value + (1.0 if sign > 0 else -1.0)

    if decimals > 0:
        formatted = f"{perturbed:,.{decimals}f}" if has_commas else f"{perturbed:.{decimals}f}"
    else:
        rounded = int(round(perturbed))
        formatted = f"{rounded:,}" if has_commas else str(rounded)
    return formatted


def generate_numeric_perturbation(
    rows: Sequence[dict[str, Any]],
    scored_columns: Sequence[str],
    *,
    seed: int = 42,
    min_rel_delta: float = 0.15,
    max_rel_delta: float = 0.30,
) -> list[dict[str, str]]:
    """Perturb numeric tokens in scored columns by ±[min_rel_delta, max_rel_delta]."""
    if min_rel_delta <= 0 or max_rel_delta < min_rel_delta:
        raise ContractError("Numeric perturbation requires 0 < min_rel_delta <= max_rel_delta.")
    rng = random.Random(seed)
    target_set = set(scored_columns)
    output: list[dict[str, str]] = []
    for row in rows:
        new_row = {key: ("" if value is None else str(value)) for key, value in row.items()}
        for col in scored_columns:
            if col not in target_set or col not in new_row:
                continue
            raw_val = new_row[col]
            if is_empty_value(raw_val) or is_not_found_sentinel(raw_val):
                continue
            new_row[col] = _NUMERIC_TOKEN_RE.sub(
                lambda match: _perturb_number_token(match.group("num"), rng, min_rel_delta, max_rel_delta),
                raw_val,
            )
        output.append(new_row)
    return output


def write_negative_control_table(
    rows: Sequence[dict[str, Any]],
    fieldnames: Sequence[str],
    output_path: Path,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_spreadsheet_csv(output_path, list(rows), list(fieldnames))
    return output_path
