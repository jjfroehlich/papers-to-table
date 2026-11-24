"""JSON repair, schema validation, and structured-output response helpers."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from .models import StructuredOutputError


# ---------------------------------------------------------------------------
# JSON repair helper (T052)
# ---------------------------------------------------------------------------

def _try_repair_json(raw: str) -> Optional[dict]:
    parsed, _meta = _try_repair_json_with_metadata(raw)
    return parsed


def _try_repair_json_with_metadata(raw: str) -> tuple[Optional[dict], dict[str, Any]]:
    """Bounded JSON repair attempt for common LLM output artifacts."""
    cleaned, wrapper_meta = _strip_json_wrappers(raw)
    metadata: dict[str, Any] = {
        **wrapper_meta,
        "balanced_object_extracted": False,
        "parsed_from": None,
        "trailing_comma_repaired": False,
        "failure_stage": None,
        "validation_error": None,
    }
    parsed, trailing_comma_fixed = _parse_json_candidate(cleaned)
    if isinstance(parsed, dict):
        metadata["parsed_from"] = "cleaned"
        metadata["trailing_comma_repaired"] = trailing_comma_fixed
        return parsed, metadata

    balanced = _extract_balanced_json_object(cleaned)
    if balanced is not None:
        metadata["balanced_object_extracted"] = True
        parsed, trailing_comma_fixed = _parse_json_candidate(balanced)
        if isinstance(parsed, dict):
            metadata["parsed_from"] = "balanced_object"
            metadata["trailing_comma_repaired"] = trailing_comma_fixed
            return parsed, metadata

    metadata["failure_stage"] = "malformed_json"
    return None, metadata


def _strip_json_wrappers(raw: str) -> tuple[str, dict[str, Any]]:
    cleaned = raw.strip()
    wrappers_removed = False
    fences_removed = False
    without_wrappers = re.sub(r"<(think|analysis)[^>]*>.*?</\1>", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    if without_wrappers != cleaned:
        wrappers_removed = True
        cleaned = without_wrappers
    if "```" in cleaned:
        lines = cleaned.splitlines()
        next_cleaned = "\n".join(line for line in lines if not line.strip().startswith("```"))
        if next_cleaned != cleaned:
            fences_removed = True
            cleaned = next_cleaned
    return cleaned.strip(), {
        "wrapper_tags_removed": wrappers_removed,
        "code_fences_removed": fences_removed,
    }


def _extract_balanced_json_object(text: str) -> Optional[str]:
    for start_index, char in enumerate(text):
        if char != "{":
            continue
        depth = 0
        in_string = False
        escaped = False
        for index in range(start_index, len(text)):
            current = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif current == "\\":
                    escaped = True
                elif current == '"':
                    in_string = False
                continue
            if current == '"':
                in_string = True
            elif current == "{":
                depth += 1
            elif current == "}":
                depth -= 1
                if depth == 0:
                    return text[start_index:index + 1]
    return None


def _escape_control_chars_in_strings(text: str) -> str:
    """Escape raw newline/carriage-return/tab characters inside JSON string literals."""
    out: list[str] = []
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                out.append(ch)
                escaped = False
            elif ch == "\\":
                out.append(ch)
                escaped = True
            elif ch == '"':
                out.append(ch)
                in_string = False
            elif ch == "\n":
                out.append("\\n")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\t":
                out.append("\\t")
            else:
                out.append(ch)
        else:
            if ch == '"':
                in_string = True
            out.append(ch)
    return "".join(out)


def _parse_json_candidate(candidate: Optional[str]) -> tuple[Optional[object], bool]:
    if not candidate:
        return None, False
    repaired_candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
    escaped_candidate = _escape_control_chars_in_strings(repaired_candidate)
    for index, raw_candidate in enumerate((candidate, repaired_candidate, escaped_candidate)):
        try:
            return json.loads(raw_candidate), index > 0 and raw_candidate != candidate
        except json.JSONDecodeError:
            continue
    return None, False


def _schema_allows_type(schema: dict[str, Any], expected_type: str) -> bool:
    allowed_types = schema.get("type")
    if allowed_types is None:
        return False
    if isinstance(allowed_types, list):
        return expected_type in [str(item) for item in allowed_types]
    return str(allowed_types) == expected_type


def _coerce_schema_text_value(value: object) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        text = value
    elif isinstance(value, list):
        parts = [part for item in value if (part := _coerce_schema_text_value(item))]
        text = "\n".join(parts)
    elif isinstance(value, dict):
        if "text" in value:
            return _coerce_schema_text_value(value.get("text"))
        text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    else:
        text = str(value)
    stripped = text.strip()
    return stripped or None


def _is_extraction_state_schema(schema: dict[str, Any]) -> bool:
    enum_values = schema.get("enum")
    if not isinstance(enum_values, list):
        return False
    return {"found", "inferred", "unclear"}.issubset({str(item) for item in enum_values})


def _normalize_extraction_state_value(value: object, proposed_value: object = None) -> object:
    if value is None:
        return "found" if _coerce_schema_text_value(proposed_value) else "unclear"
    if not isinstance(value, str):
        return value
    normalized = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
    if normalized in {"found", "inferred", "unclear"}:
        return normalized
    if normalized in {"yes", "present", "visible", "clear", "success", "succeeded"}:
        return "found"
    if normalized == "possible":
        return "inferred"
    if normalized in {"propose", "proposed", "propose_value", "proposed_value"}:
        return "found" if _coerce_schema_text_value(proposed_value) else "unclear"
    return value


def _describe_schema_repairs(original: object, normalized: object, schema: dict[str, Any]) -> list[str]:
    repairs: list[str] = []
    if not isinstance(original, dict) or not isinstance(normalized, dict):
        return repairs
    properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    state_schema = properties.get("state")
    if (
        isinstance(state_schema, dict)
        and _is_extraction_state_schema(state_schema)
        and original.get("state") != normalized.get("state")
    ):
        repairs.append("state_synonym_normalized")
    numeric_schema = properties.get("numeric_value_form")
    if (
        isinstance(numeric_schema, dict)
        and original.get("numeric_value_form") != normalized.get("numeric_value_form")
    ):
        repairs.append("numeric_value_form_normalized")
    for field_name in schema.get("required", []):
        if field_name not in original and field_name in normalized:
            repairs.append(f"missing_{field_name}_defaulted")
    return repairs


def _normalize_value_for_schema(value: object, schema: dict[str, Any]) -> object:
    if value is None:
        return None

    if "enum" in schema and None in schema["enum"] and isinstance(value, str):
        stripped = value.strip().lower()
        if stripped in {"", "n/a", "na", "none", "null", "not applicable", "not_applicable"}:
            return None

    if _schema_allows_type(schema, "integer") and isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            return int(stripped)

    if _schema_allows_type(schema, "string") and not isinstance(value, str):
        coerced = _coerce_schema_text_value(value)
        if coerced is not None:
            return coerced

    if isinstance(value, dict) and _schema_allows_type(schema, "array") and not _schema_allows_type(schema, "object"):
        item_schema = schema.get("items") if isinstance(schema.get("items"), dict) else {}
        return [_normalize_value_for_schema(value, item_schema)]

    if isinstance(value, dict):
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        normalized = dict(value)
        for field_name, field_schema in properties.items():
            if field_name in normalized:
                normalized[field_name] = _normalize_value_for_schema(normalized[field_name], field_schema)
        state_schema = properties.get("state")
        if isinstance(state_schema, dict) and _is_extraction_state_schema(state_schema):
            normalized["state"] = _normalize_extraction_state_value(
                normalized.get("state"),
                normalized.get("proposed_value"),
            )
        for field_name in schema.get("required", []):
            if field_name in normalized:
                continue
            field_schema = properties.get(field_name)
            if not isinstance(field_schema, dict):
                continue
            if _schema_allows_type(field_schema, "null"):
                normalized[field_name] = None
            elif _schema_allows_type(field_schema, "array"):
                normalized[field_name] = []
            elif _schema_allows_type(field_schema, "boolean"):
                normalized[field_name] = False
        return normalized

    if isinstance(value, list) and _schema_allows_type(schema, "array"):
        item_schema = schema.get("items") if isinstance(schema.get("items"), dict) else {}
        return [_normalize_value_for_schema(item, item_schema) for item in value]

    return value


def _value_matches_json_type(value: object, expected_type: str) -> bool:
    if expected_type == "null":
        return value is None
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return (isinstance(value, int) or isinstance(value, float)) and not isinstance(value, bool)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "object":
        return isinstance(value, dict)
    if expected_type == "array":
        return isinstance(value, list)
    return True


def _validate_against_schema(value: object, schema: dict, path: str = "$") -> None:
    allowed_types = schema.get("type")
    if allowed_types is not None:
        type_options = allowed_types if isinstance(allowed_types, list) else [allowed_types]
        if not any(_value_matches_json_type(value, str(option)) for option in type_options):
            expected = ", ".join(str(option) for option in type_options)
            actual = type(value).__name__
            raise StructuredOutputError(f"Schema validation failed at {path}: expected {expected}, got {actual}.")

    if "enum" in schema and value not in schema["enum"]:
        raise StructuredOutputError(f"Schema validation failed at {path}: value {value!r} is not in enum {schema['enum']!r}.")

    if value is None:
        return

    if isinstance(value, dict):
        required = schema.get("required", [])
        for field_name in required:
            if field_name not in value:
                raise StructuredOutputError(f"Schema validation failed at {path}: missing required field '{field_name}'.")
        for field_name, field_schema in schema.get("properties", {}).items():
            if field_name in value:
                _validate_against_schema(value[field_name], field_schema, f"{path}.{field_name}")
        return

    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            _validate_against_schema(item, schema["items"], f"{path}[{index}]")


def _parse_and_validate_response_with_details(
    raw: str,
    response_schema: dict,
    *,
    allow_degraded_normalization: bool = False,
) -> tuple[dict, dict[str, Any]]:
    parsed, details = _try_repair_json_with_metadata(raw)
    if allow_degraded_normalization and isinstance(parsed, dict):
        original_parsed = parsed
        normalized = _normalize_value_for_schema(parsed, response_schema)
        if isinstance(normalized, dict):
            parsed = normalized
            details["degraded_normalization_used"] = normalized != original_parsed
            repairs = _describe_schema_repairs(original_parsed, normalized, response_schema)
            if repairs:
                details["degraded_normalization_repairs"] = repairs
    if not isinstance(parsed, dict):
        error = StructuredOutputError(f"LM Studio returned malformed JSON after bounded recovery: {raw[:200]}")
        error.details = details
        raise error
    try:
        _validate_against_schema(parsed, response_schema)
    except StructuredOutputError as error:
        details["failure_stage"] = "schema_validation"
        details["validation_error"] = str(error)
        error.details = details
        raise
    details["failure_stage"] = "ok"
    return parsed, details


def _parse_and_validate_response(raw: str, response_schema: dict) -> dict:
    parsed, _details = _parse_and_validate_response_with_details(raw, response_schema)
    return parsed


def _should_retry_structured_output_error(error: StructuredOutputError) -> bool:
    details = getattr(error, "details", None)
    if isinstance(details, dict) and details.get("failure_stage") == "schema_validation":
        return False
    return getattr(error, "reason", None) != "structured_backend_incompatible"


def _classify_lm_studio_response_error(status_code: int, body_text: str) -> tuple[Optional[str], Optional[str]]:
    body_preview = body_text[:300]
    if status_code == 400 and re.search(r"failed to process regex|regex|grammar", body_text, flags=re.IGNORECASE):
        return (
            "structured_backend_incompatible",
            f"LM Studio rejected structured-output grammar/regex constraints: {body_preview}",
        )
    return None, None


def _fallback_modes_for(structured_mode: str) -> list[str]:
    if structured_mode == "json_schema":
        return ["json_schema", "json_object", "none"]
    if structured_mode == "json_object":
        return ["json_object", "none"]
    return ["none"]


def _coerce_message_content(raw: Any) -> str:
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        parts: list[str] = []
        for item in raw:
            coerced = _coerce_message_content(item)
            if coerced:
                parts.append(coerced)
        return "\n".join(parts).strip()
    if isinstance(raw, dict):
        if "text" in raw:
            return _coerce_message_content(raw.get("text"))
        return json.dumps(raw, ensure_ascii=False, sort_keys=True)
    return str(raw)


def _structured_message_content(message: dict[str, Any]) -> tuple[str, str]:
    """Return structured-output text from LM Studio message payloads.

    Some reasoning models can place the final JSON in `reasoning_content` while
    leaving the normal assistant `content` empty even when thinking is disabled.
    Treat that as a recoverable transport quirk instead of rejecting the model.
    """

    raw_content = message.get("content")
    content = _coerce_message_content(raw_content) if raw_content is not None else ""
    if content.strip():
        return content, "content"
    raw_reasoning_content = message.get("reasoning_content")
    reasoning_content = _coerce_message_content(raw_reasoning_content) if raw_reasoning_content is not None else ""
    if reasoning_content.strip():
        return reasoning_content, "reasoning_content"
    return content, "content"

