from __future__ import annotations

import json
from json import JSONDecodeError
from pathlib import Path
from typing import Any

from paper_eval.contracts import (
    COMPLEXITY_TIER_ALIASES,
    COMPLEXITY_TIERS,
    GRADING_MODES,
    ColumnSchema,
    EvaluatorSchema,
    NumericTolerance,
    canonicalize_field_type,
    supported_field_type_message,
)
from paper_eval.errors import ContractError


DEFAULT_EXCLUDED_SCORE_COLUMNS = ["Title", "Authors", "Publication Year", "DOI", "Journal"]


def _normalize_optional_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return list(value)


def _normalize_optional_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    return dict(value)


def _parse_numeric_tolerance(payload: dict[str, Any] | None) -> NumericTolerance | None:
    if not payload:
        return None
    if not isinstance(payload, dict):
        raise ContractError("Numeric tolerance configuration must be an object when provided.")
    return NumericTolerance(
        abs_tol=float(payload.get("abs_tol", payload.get("abs", 0.0))),
        rel_tol=float(payload.get("rel_tol", payload.get("rel", 0.0))),
    )


def _parse_field_type(value: Any, *, column_name: str) -> str | None:
    canonical = canonicalize_field_type(value)
    if value is not None and str(value).strip() and canonical is None:
        raise ContractError(
            f"Unsupported field_type '{value}' for schema column '{column_name}' ({supported_field_type_message()})."
        )
    return canonical


def _parse_complexity_tier(value: Any, *, column_name: str) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    canonical = COMPLEXITY_TIER_ALIASES.get(text.casefold(), text)
    if canonical not in COMPLEXITY_TIERS:
        raise ContractError(
            f"Unsupported complexity_tier '{value}' for schema column '{column_name}' "
            f"(supported: {', '.join(COMPLEXITY_TIERS)} or aliases a-e)."
        )
    return canonical


def _parse_grading_mode(value: Any, *, column_name: str) -> str | None:
    if value is None:
        return None
    text = str(value).strip().casefold()
    if not text:
        return None
    if text not in GRADING_MODES:
        raise ContractError(
            f"Unsupported grading_mode '{value}' for schema column '{column_name}' "
            f"(supported: {', '.join(GRADING_MODES)})."
        )
    return text


def _parse_cell_checklists(value: Any, *, column_name: str) -> dict[str, tuple[str, ...]]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ContractError(f"Schema column '{column_name}' field 'cell_checklists' must be an object mapping row_id to string lists.")
    parsed: dict[str, tuple[str, ...]] = {}
    for row_id, raw_items in value.items():
        rid = str(row_id).strip()
        if not rid:
            continue
        if not isinstance(raw_items, list):
            raise ContractError(f"Schema column '{column_name}' cell_checklists['{rid}'] must be a list of strings.")
        items = tuple(str(item).strip() for item in raw_items if str(item).strip())
        if not items:
            raise ContractError(f"Schema column '{column_name}' cell_checklists['{rid}'] must not be empty.")
        parsed[rid] = items
    return parsed


def _parse_checklist_items(
    value: Any,
    *,
    column_name: str,
    grading_mode: str | None,
    has_cell_checklists: bool = False,
) -> tuple[str, ...]:
    if value is None:
        if grading_mode == "atomic_checklist" and not has_cell_checklists:
            raise ContractError(
                f"Schema column '{column_name}' uses grading_mode='atomic_checklist' "
                "and must define a non-empty 'checklist_items' list or 'cell_checklists'."
            )
        return ()
    if not isinstance(value, list):
        raise ContractError(f"Schema column '{column_name}' field 'checklist_items' must be a list of strings.")
    items = tuple(str(item).strip() for item in value if str(item).strip())
    if grading_mode == "atomic_checklist" and not items and not has_cell_checklists:
        raise ContractError(
            f"Schema column '{column_name}' uses grading_mode='atomic_checklist' "
            "and must define at least one non-empty checklist item."
        )
    return items


def load_schema(path: Path | None) -> EvaluatorSchema:
    if path is None:
        return EvaluatorSchema(excluded_columns=list(DEFAULT_EXCLUDED_SCORE_COLUMNS))

    if not path.exists():
        raise ContractError(f"Schema file does not exist: {path}")
    if not path.is_file():
        raise ContractError(f"Schema path is not a file: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except JSONDecodeError as exc:
        raise ContractError(f"Invalid JSON in schema file {path}: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ContractError("Schema file must contain a JSON object at the top level.")
    columns_payload = payload.get("columns", {})
    if not isinstance(columns_payload, (dict, list)):
        raise ContractError("Schema 'columns' must be either an object keyed by column name or a list of column objects.")
    columns: dict[str, ColumnSchema] = {}
    if isinstance(columns_payload, list):
        iterable = []
        for index, item in enumerate(columns_payload, start=1):
            if not isinstance(item, dict):
                raise ContractError(f"Schema column entry #{index} must be an object.")
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ContractError(f"Schema column entry #{index} is missing required field 'name'.")
            iterable.append((name, item))
    else:
        iterable = columns_payload.items()

    for column_name, item in iterable:
        if not isinstance(item, dict):
            raise ContractError(f"Schema column '{column_name}' must be an object.")
        grading_mode = _parse_grading_mode(item.get("grading_mode"), column_name=str(column_name))
        cell_checklists = _parse_cell_checklists(item.get("cell_checklists"), column_name=str(column_name))
        columns[column_name] = ColumnSchema(
            name=column_name,
            field_type=_parse_field_type(item.get("field_type"), column_name=str(column_name)),
            description=item.get("description"),
            allowed_values=_normalize_optional_list(item.get("allowed_values")),
            aliases=_normalize_optional_dict(item.get("aliases")),
            scoring_policy=item.get("scoring_policy"),
            numeric_tolerance=_parse_numeric_tolerance(item.get("tolerance") or item.get("numeric_tolerance")),
            complexity_tier=_parse_complexity_tier(item.get("complexity_tier"), column_name=str(column_name)),
            grading_mode=grading_mode,
            checklist_items=_parse_checklist_items(
                item.get("checklist_items"),
                column_name=str(column_name),
                grading_mode=grading_mode,
                has_cell_checklists=bool(cell_checklists),
            ),
            multi_value=bool(item.get("multi_value", False)),
            cell_checklists=cell_checklists,
            unit=str(item.get("unit")).strip() if item.get("unit") is not None and str(item.get("unit")).strip() else None,
        )

    global_tolerance = _parse_numeric_tolerance(
        payload.get("global_numeric_tolerance") or payload.get("numeric_tolerance")
    ) or NumericTolerance()

    scored_columns = _normalize_optional_list(payload.get("scored_columns") or payload.get("target_columns"))
    excluded_columns = list(dict.fromkeys([*DEFAULT_EXCLUDED_SCORE_COLUMNS, *_normalize_optional_list(payload.get("excluded_columns"))]))

    return EvaluatorSchema(
        columns=columns,
        global_numeric_tolerance=global_tolerance,
        scored_columns=[str(value) for value in scored_columns if str(value).strip()],
        excluded_columns=[str(value) for value in excluded_columns if str(value).strip()],
    )
