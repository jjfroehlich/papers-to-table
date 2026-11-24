from __future__ import annotations

import re
from typing import Any

from paper_eval.contracts import ComparisonResult, NumericTolerance
from paper_eval.normalize import (
    boolean_format_diagnostics,
    categorical_format_diagnostics,
    normalize_boolean,
    normalize_categorical,
    normalize_deterministic_text,
    normalize_numeric,
    numeric_format_diagnostics,
)

_MULTI_DELIM_RE = re.compile(r"\s*[,;|]\s*")
_OXFORD_CONJ_RE = re.compile(r"\s*([,;|])\s+and\s+", re.IGNORECASE)
_AND_CONJ_RE = re.compile(r"\s+\band\b\s+", re.IGNORECASE)


def compare_boolean(gold_value: Any, proposed_value: Any) -> ComparisonResult:
    normalized_gold = normalize_boolean(gold_value)
    normalized_proposed = normalize_boolean(proposed_value)
    return ComparisonResult(
        is_correct=normalized_gold is not None and normalized_gold == normalized_proposed,
        normalized_gold=normalized_gold,
        normalized_proposed=normalized_proposed,
        diagnostics={
            "gold_boolean": boolean_format_diagnostics(gold_value),
            "proposed_boolean": boolean_format_diagnostics(proposed_value),
            "boolean_parse_success": normalized_gold is not None and normalized_proposed is not None,
            "boolean_contradiction": (
                normalized_gold is not None
                and normalized_proposed is not None
                and normalized_gold != normalized_proposed
            ),
        },
    )


def compare_categorical(
    gold_value: Any,
    proposed_value: Any,
    *,
    aliases: dict[str, str] | None = None,
    allowed_values: list[str] | None = None,
) -> ComparisonResult:
    normalized_gold = normalize_categorical(
        gold_value,
        aliases=aliases,
        allowed_values=allowed_values,
    )
    normalized_proposed = normalize_categorical(
        proposed_value,
        aliases=aliases,
        allowed_values=allowed_values,
    )
    gold_diagnostics = categorical_format_diagnostics(
        gold_value,
        aliases=aliases,
        allowed_values=allowed_values,
    )
    proposed_diagnostics = categorical_format_diagnostics(
        proposed_value,
        aliases=aliases,
        allowed_values=allowed_values,
    )
    return ComparisonResult(
        is_correct=normalized_gold is not None and normalized_gold == normalized_proposed,
        normalized_gold=normalized_gold,
        normalized_proposed=normalized_proposed,
        diagnostics={
            "allowed_values": list(allowed_values or []),
            "gold_categorical": gold_diagnostics,
            "proposed_categorical": proposed_diagnostics,
            "categorical_list_like": bool(gold_diagnostics["list_like"] or proposed_diagnostics["list_like"]),
        },
    )


def _scalar_window(reference_value: float, tolerance: NumericTolerance) -> float:
    return max(tolerance.abs_tol, abs(reference_value) * tolerance.rel_tol)


def compare_numeric(
    gold_value: Any,
    proposed_value: Any,
    *,
    tolerance: NumericTolerance,
    unit: str | None = None,
) -> ComparisonResult:
    normalized_gold = normalize_numeric(gold_value, unit=unit)
    normalized_proposed = normalize_numeric(proposed_value, unit=unit)
    diagnostics: dict[str, Any] = {
        "tolerance": tolerance.to_dict(),
        "gold_numeric_format": numeric_format_diagnostics(gold_value, unit=unit),
        "proposed_numeric_format": numeric_format_diagnostics(proposed_value, unit=unit),
    }
    diagnostics["numeric_parse_success"] = normalized_gold is not None and normalized_proposed is not None

    if normalized_gold is None or normalized_proposed is None:
        return ComparisonResult(
            is_correct=False,
            normalized_gold=normalized_gold.to_dict() if normalized_gold else None,
            normalized_proposed=normalized_proposed.to_dict() if normalized_proposed else None,
            diagnostics=diagnostics,
        )

    diagnostics["gold_numeric"] = normalized_gold.to_dict()
    diagnostics["proposed_numeric"] = normalized_proposed.to_dict()

    if normalized_gold.is_scalar and normalized_proposed.is_scalar:
        gold_scalar = normalized_gold.center
        proposed_scalar = normalized_proposed.center
        absolute_error = abs(proposed_scalar - gold_scalar)
        relative_error = None if gold_scalar == 0 else absolute_error / abs(gold_scalar)
        allowed_error = _scalar_window(gold_scalar, tolerance)
        diagnostics.update(
            {
                "absolute_error": absolute_error,
                "relative_error": relative_error,
                "allowed_error": allowed_error,
            }
        )
        return ComparisonResult(
            is_correct=absolute_error <= allowed_error,
            normalized_gold=normalized_gold.to_dict(),
            normalized_proposed=normalized_proposed.to_dict(),
            diagnostics=diagnostics,
        )

    overlap_lower = max(normalized_gold.lower, normalized_proposed.lower)
    overlap_upper = min(normalized_gold.upper, normalized_proposed.upper)
    overlap = overlap_lower <= overlap_upper

    if not overlap:
        gap = max(
            normalized_proposed.lower - normalized_gold.upper,
            normalized_gold.lower - normalized_proposed.upper,
            0.0,
        )
        allowed_gap = _scalar_window(normalized_gold.center, tolerance)
        diagnostics.update({"interval_overlap": False, "gap": gap, "allowed_gap": allowed_gap})
        is_correct = gap <= allowed_gap
    else:
        diagnostics.update({"interval_overlap": True, "gap": 0.0, "allowed_gap": 0.0})
        is_correct = True

    return ComparisonResult(
        is_correct=is_correct,
        normalized_gold=normalized_gold.to_dict(),
        normalized_proposed=normalized_proposed.to_dict(),
        diagnostics=diagnostics,
    )


def _is_known_phrase(
    text: str,
    *,
    aliases: dict[str, str] | None = None,
    allowed_values: list[str] | None = None,
) -> bool:
    norm = normalize_deterministic_text(text)
    if not norm:
        return False
    if aliases:
        for k, v in aliases.items():
            if normalize_deterministic_text(k) == norm or normalize_deterministic_text(v) == norm:
                return True
    if allowed_values:
        for av in allowed_values:
            if normalize_deterministic_text(av) == norm:
                return True
    return False


def _split_multi_items(
    value: Any,
    *,
    aliases: dict[str, str] | None = None,
    allowed_values: list[str] | None = None,
) -> list[str]:
    if value is None:
        return []
    text = str(value).strip()
    if not text:
        return []
    cleaned = _OXFORD_CONJ_RE.sub(r"\1 ", text)
    chunks = [part.strip() for part in _MULTI_DELIM_RE.split(cleaned) if part.strip()]
    if not chunks:
        return []
    if len(chunks) == 1:
        if _is_known_phrase(chunks[0], aliases=aliases, allowed_values=allowed_values):
            return chunks
        return [part.strip() for part in _AND_CONJ_RE.split(chunks[0]) if part.strip()]
    # Multiple comma/semicolon-separated items: preserve internal 'and' inside earlier items
    # (e.g. 'head and neck cancer, lymph node'), while splitting a trailing 'B and C' list tail
    # unless that trailing chunk itself matches a known alias or allowed value.
    last = chunks[-1]
    if _AND_CONJ_RE.search(last) and not _is_known_phrase(
        last, aliases=aliases, allowed_values=allowed_values
    ):
        tail_parts = [part.strip() for part in _AND_CONJ_RE.split(last) if part.strip()]
        return [*chunks[:-1], *tail_parts]
    return chunks


def _coalesce_contiguous_ranges(items: list[Any]) -> list[Any]:
    """Merge overlapping or integer-contiguous numeric intervals (e.g. 40-80; 81-82 -> 40-82)."""
    if len(items) <= 1 or not any(not n.is_scalar for n in items):
        return items
    ordered = sorted(items, key=lambda n: (n.lower, n.upper))
    merged = [ordered[0]]
    for current in ordered[1:]:
        prev = merged[-1]
        both_int_like = (
            abs(prev.lower - round(prev.lower)) < 1e-9
            and abs(prev.upper - round(prev.upper)) < 1e-9
            and abs(current.lower - round(current.lower)) < 1e-9
            and abs(current.upper - round(current.upper)) < 1e-9
        )
        max_bridge = 1.0 + 1e-9 if both_int_like else 1e-9
        if current.lower <= prev.upper + max_bridge:
            new_lower = min(prev.lower, current.lower)
            new_upper = max(prev.upper, current.upper)
            merged[-1] = type(prev)(
                kind="range" if new_lower != new_upper else "scalar",
                lower=new_lower,
                upper=new_upper,
                approx=prev.approx or current.approx,
                raw_text=f"{new_lower:g}-{new_upper:g}" if new_lower != new_upper else f"{new_lower:g}",
            )
        else:
            merged.append(current)
    return merged


def compare_multi_value(
    gold_value: Any,
    proposed_value: Any,
    *,
    field_type: str,
    aliases: dict[str, str] | None = None,
    allowed_values: list[str] | None = None,
    tolerance: NumericTolerance | None = None,
    unit: str | None = None,
) -> ComparisonResult:
    tol = tolerance or NumericTolerance()
    gold_parts = _split_multi_items(gold_value, aliases=aliases, allowed_values=allowed_values)
    prop_parts = _split_multi_items(proposed_value, aliases=aliases, allowed_values=allowed_values)
    if not gold_parts or not prop_parts:
        return ComparisonResult(
            is_correct=False,
            normalized_gold=gold_parts,
            normalized_proposed=prop_parts,
            diagnostics={"multi_value": True, "empty_side": True},
        )

    if aliases:
        alias_map = {normalize_deterministic_text(k): v for k, v in aliases.items()}
        gold_parts = [alias_map.get(normalize_deterministic_text(p), p) for p in gold_parts]
        prop_parts = [alias_map.get(normalize_deterministic_text(p), p) for p in prop_parts]

    use_numeric = field_type == "numeric"
    if not use_numeric:
        probe_gold = [normalize_numeric(p, unit=unit) for p in gold_parts]
        probe_prop = [normalize_numeric(p, unit=unit) for p in prop_parts]
        if all(n is not None for n in probe_gold) and all(n is not None for n in probe_prop):
            use_numeric = True

    if use_numeric:
        gold_nums = [normalize_numeric(p, unit=unit) for p in gold_parts]
        prop_nums = [normalize_numeric(p, unit=unit) for p in prop_parts]
        if any(n is None for n in gold_nums) or any(n is None for n in prop_nums):
            return ComparisonResult(
                is_correct=False,
                normalized_gold=[n.to_dict() if n else None for n in gold_nums],
                normalized_proposed=[n.to_dict() if n else None for n in prop_nums],
                diagnostics={"multi_value": True, "numeric_parse_success": False},
            )
        valid_gold = [n for n in gold_nums if n is not None]
        valid_prop = [n for n in prop_nums if n is not None]
        if len(valid_gold) != len(valid_prop):
            coalesced_gold = _coalesce_contiguous_ranges(valid_gold)
            coalesced_prop = _coalesce_contiguous_ranges(valid_prop)
            if len(coalesced_gold) == len(coalesced_prop):
                valid_gold = coalesced_gold
                valid_prop = coalesced_prop
            else:
                return ComparisonResult(
                    is_correct=False,
                    normalized_gold=[n.to_dict() for n in valid_gold],
                    normalized_proposed=[n.to_dict() for n in valid_prop],
                    diagnostics={"multi_value": True, "numeric_parse_success": True, "item_count_mismatch": True},
                )
        used: set[int] = set()
        for gn in valid_gold:
            matched_idx = None
            for idx, pn in enumerate(valid_prop):
                if idx in used:
                    continue
                sub = compare_numeric(gn.raw_text or gn.center, pn.raw_text or pn.center, tolerance=tol, unit=unit)
                if sub.is_correct:
                    matched_idx = idx
                    break
            if matched_idx is None:
                return ComparisonResult(
                    is_correct=False,
                    normalized_gold=[n.to_dict() for n in valid_gold],
                    normalized_proposed=[n.to_dict() for n in valid_prop],
                    diagnostics={"multi_value": True, "numeric_parse_success": True, "unmatched_item": gn.to_dict()},
                )
            used.add(matched_idx)
        return ComparisonResult(
            is_correct=True,
            normalized_gold=[n.to_dict() for n in valid_gold],
            normalized_proposed=[n.to_dict() for n in valid_prop],
            diagnostics={"multi_value": True, "numeric_parse_success": True},
        )

    if field_type == "categorical":
        gold_set = sorted(
            {
                v
                for p in gold_parts
                if (v := normalize_categorical(p, aliases=aliases, allowed_values=allowed_values))
            }
        )
        prop_set = sorted(
            {
                v
                for p in prop_parts
                if (v := normalize_categorical(p, aliases=aliases, allowed_values=allowed_values))
            }
        )
    else:
        gold_set = sorted(
            {v for p in gold_parts if (v := normalize_deterministic_text(p, aliases=aliases))}
        )
        prop_set = sorted(
            {v for p in prop_parts if (v := normalize_deterministic_text(p, aliases=aliases))}
        )

    is_correct = bool(gold_set) and gold_set == prop_set
    return ComparisonResult(
        is_correct=is_correct,
        normalized_gold=gold_set,
        normalized_proposed=prop_set,
        diagnostics={
            "multi_value": True,
            "gold_set": gold_set,
            "proposed_set": prop_set,
        },
    )
