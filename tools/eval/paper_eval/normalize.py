from __future__ import annotations

import math
import re
from typing import Any, Callable

from paper_eval.contracts import NormalizedNumber

_BOOLEAN_TRUE = {"true", "yes", "present", "positive", "1"}
_BOOLEAN_FALSE = {"false", "no", "absent", "negative", "0"}
_CLEAR_BOOLEAN_TRUE = {"true", "yes", "present", "positive"}
_CLEAR_BOOLEAN_FALSE = {"false", "no", "absent", "negative"}
_MULTISPACE_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w]+", re.UNICODE)
_APPROX_PREFIX_RE = re.compile(r"^(?:~|≈|(?:about|approx\.?|approximately|ca\.?)\s+)", re.IGNORECASE)
_NUMBER_RE = r"[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?"
_RANGE_RE = re.compile(
    rf"^\s*(?P<left>{_NUMBER_RE})\s*(?:to|-|–|—)\s*(?P<right>{_NUMBER_RE})\s*$",
    re.IGNORECASE,
)
_NUMERIC_RE = re.compile(rf"^\s*(?P<value>{_NUMBER_RE})\s*$")
_PLUS_MINUS_SCALAR_RE = re.compile(
    rf"^\s*(?P<value>{_NUMBER_RE})\s*(?:±|\+/-)\s*(?P<spread>{_NUMBER_RE})\s*$"
)
_SCALE_WORD_RE = re.compile(
    rf"^\s*(?P<value>{_NUMBER_RE})\s*(?P<scale>thousand|million|billion)\s*$",
    re.IGNORECASE,
)
_LABELED_DISPERSION_PAREN_RE = re.compile(
    r"\s*\(\s*(?:iqr|sd|se|sem|95%\s*ci|ci|range)\b[^)]*\)\s*$",
    re.IGNORECASE,
)
_KNOWN_UNIT_SUFFIX_RE = re.compile(
    r"\s*(?:wt\s*%|at\.?\s*%|%|mm|µm|μm|um|nm|cm|km|bp|kb|mb|"
    r"years?|yrs?|days?|hours?|hrs?|mins?|minutes?|sec|seconds?|"
    r"cells?|patients?|participants?|subjects?|individuals?|species|cycles?|"
    r"mpa|gpa|kpa|hv|mah\s*/\s*g|mah\s*g\s*[-−]1|a\s*/\s*g|a\s*g\s*[-−]1|"
    r"wh\s*/\s*kg|w\s*/\s*kg|m2\s*/\s*g|m²\s*/\s*g|g\s*/\s*cm3|g\s*/\s*cm³|"
    r"°\s*c|deg\s*c)\s*$",
    re.IGNORECASE,
)
_FIGURE_PREFIX_RE = re.compile(r"^figure\s+(?=\d)")
_TRAILING_PAREN_RE = re.compile(r"^(?P<outer>.+?)\s*\((?P<inner>[^()]+)\)\s*$")
_NUMERIC_TOKEN_RE = re.compile(_NUMBER_RE)
_INEQUALITY_RE = re.compile(r"(<=|>=|<|>|≤|≥)")
_PLUS_MINUS_RE = re.compile(r"(±|\+/-)")
_RANGE_LIKE_RE = re.compile(rf"{_NUMBER_RE}\s*(?:to|-|–|—)\s*{_NUMBER_RE}")
_BOOLEAN_CUE_RE = re.compile(
    r"(^\s*[+-]\s*$|\+/-|"
    r"\b(?:y|n|yes|no|true|false|present|absent|positive|negative|"
    r"detected|undetected|reported|unreported|available|unavailable)\b)",
    re.IGNORECASE,
)


_NOT_FOUND_SENTINELS = {"not_found", "not found"}
_ABSTAINED_PROPOSAL_STATUSES = {"unresolved", "abstained", "not_found"}

CANONICAL_CLAIM_VERDICT_ALIASES: dict[str, str] = {
    "supported": "supported",
    "support": "supported",
    "confirmed": "supported",
    "contradicted": "contradicted",
    "refuted": "contradicted",
    "contradicts": "contradicted",
    "partial": "partial",
    "partially supported": "partial",
    "partially_supported": "partial",
    "mixed": "partial",
    "not_reported": "not_reported",
    "not reported": "not_reported",
    "not_addressed": "not_addressed",
    "not addressed": "not_addressed",
    "unaddressed": "not_addressed",
    "not found": "not_reported",
    "not_found": "not_reported",
    "unreported": "not_reported",
}


def normalize_whitespace(value: str) -> str:
    return _MULTISPACE_RE.sub(" ", value).strip()


def is_empty_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return normalize_whitespace(value) == ""
    return False


def is_not_found_sentinel(value: Any) -> bool:
    if value is None or not isinstance(value, str):
        return False
    return normalize_whitespace(value).casefold() in _NOT_FOUND_SENTINELS


def is_abstained_proposal(proposed_value: Any, proposal_status: str | None = None) -> bool:
    if proposal_status is not None and normalize_whitespace(str(proposal_status)).casefold() in _ABSTAINED_PROPOSAL_STATUSES:
        return True
    if is_empty_value(proposed_value):
        return True
    return is_not_found_sentinel(proposed_value)


def normalize_boolean(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value == 1:
            return True
        if value == 0:
            return False
        return None
    text = normalize_whitespace(str(value)).casefold()
    if text in _BOOLEAN_TRUE:
        return True
    if text in _BOOLEAN_FALSE:
        return False
    return None


def is_clear_boolean_value(value: Any) -> bool:
    if isinstance(value, bool):
        return True
    if value is None or isinstance(value, (int, float)):
        return False
    text = normalize_whitespace(str(value)).casefold()
    return text in _CLEAR_BOOLEAN_TRUE or text in _CLEAR_BOOLEAN_FALSE


def boolean_format_diagnostics(value: Any) -> dict[str, Any]:
    text = "" if value is None else normalize_whitespace(str(value))
    normalized = normalize_boolean(value)
    return {
        "parse_success": normalized is not None,
        "normalized_value": normalized,
        "clear_boolean_vocabulary": is_clear_boolean_value(value),
        "boolean_like_cue": bool(text and _BOOLEAN_CUE_RE.search(text)),
    }


def canonicalize_category_text(value: Any) -> str | None:
    if is_empty_value(value):
        return None
    raw = normalize_whitespace(str(value)).casefold()
    text = _PUNCT_RE.sub(" ", raw.replace("_", " "))
    cleaned = normalize_whitespace(text)
    return cleaned if cleaned else raw


def _strip_plural_s(token: str) -> str:
    if len(token) > 2 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _is_lexical_abbrev_pair(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right:
        return True
    for short, long_text in ((left, right), (right, left)):
        short_base = _strip_plural_s(short)
        long_base = _strip_plural_s(long_text)
        if short_base == long_base:
            return True
        short_tokens = short.split()
        long_tokens = long_text.split()
        if len(short_tokens) == 1 and len(long_tokens) == 1:
            if len(short_base) >= 3 and (
                long_base.startswith(short_base) or long_base.endswith(short_base)
            ):
                return True
        if len(short_tokens) == 1 and len(long_tokens) >= 2:
            if "and" in long_tokens or "or" in long_tokens:
                continue
            long_bases = [_strip_plural_s(t) for t in long_tokens]
            if len(short_base) >= 2 and short_base in long_bases:
                return True
            initials_all = "".join(t[0] for t in long_tokens if t)
            content_tokens = [
                t for t in long_tokens if t not in {"of", "the", "in", "for", "a", "an", "to", "by", "with"}
            ]
            initials_content = "".join(t[0] for t in content_tokens if t)
            if len(short_base) >= 2 and short_base in {initials_all, initials_content}:
                return True
            if long_tokens[-1] in {"cell", "cells"} and len(long_tokens) >= 3:
                initials_no_cell = "".join(t[0] for t in long_tokens[:-1] if t)
                if len(short_base) >= 2 and short_base == initials_no_cell:
                    return True
    return False


def _resolve_parenthetical_alias(
    raw_text: str,
    canon_fn: Callable[[str], str],
    alias_map: dict[str, str],
    allowed_map: dict[str, str] | None = None,
) -> str | None:
    if not alias_map and not allowed_map:
        return None
    match = _TRAILING_PAREN_RE.match(raw_text.strip())
    if not match:
        return None
    outer_norm = canon_fn(match.group("outer"))
    inner_norm = canon_fn(match.group("inner"))
    if not outer_norm or not inner_norm:
        return None

    known_targets: set[str] = set(alias_map.values())
    if allowed_map:
        known_targets.update(allowed_map.values())

    def _lookup(norm: str) -> str | None:
        if norm in alias_map:
            target = alias_map[norm]
            if allowed_map and target in allowed_map:
                return allowed_map[target]
            return target
        if allowed_map and norm in allowed_map:
            return allowed_map[norm]
        if norm in known_targets:
            return norm
        singular = _strip_plural_s(norm)
        if singular != norm:
            if singular in alias_map:
                target = alias_map[singular]
                if allowed_map and target in allowed_map:
                    return allowed_map[target]
                return target
            if allowed_map and singular in allowed_map:
                return allowed_map[singular]
            if singular in known_targets:
                return singular
        return None

    outer_hit = _lookup(outer_norm)
    inner_hit = _lookup(inner_norm)

    if outer_hit is not None and inner_hit is not None:
        if outer_hit == inner_hit:
            return outer_hit
        return None

    if outer_hit is not None and inner_hit is None:
        if _is_lexical_abbrev_pair(outer_norm, inner_norm) or _is_lexical_abbrev_pair(outer_hit, inner_norm):
            return outer_hit
        return None
    if inner_hit is not None and outer_hit is None:
        if _is_lexical_abbrev_pair(outer_norm, inner_norm) or _is_lexical_abbrev_pair(outer_norm, inner_hit):
            return inner_hit
        return None
    return None


def normalize_categorical(
    value: Any,
    *,
    aliases: dict[str, str] | None = None,
    allowed_values: list[str] | None = None,
) -> str | None:
    if is_empty_value(value):
        return None

    def canonicalize(text: str) -> str:
        return canonicalize_category_text(text) or ""

    raw_text = str(value)
    normalized = canonicalize(raw_text)
    alias_map = {canonicalize(key): canonicalize(mapped) for key, mapped in (aliases or {}).items()}
    allowed_map = {canonicalize(item): canonicalize(item) for item in (allowed_values or [])}

    direct_hit = normalized in alias_map or normalized in allowed_map
    normalized = alias_map.get(normalized, normalized)
    if allowed_map:
        normalized = allowed_map.get(normalized, normalized)
    if not direct_hit and (alias_map or allowed_map):
        resolved = _resolve_parenthetical_alias(raw_text, canonicalize, alias_map, allowed_map or None)
        if resolved is not None:
            normalized = resolved

    return normalized


def categorical_format_diagnostics(
    value: Any,
    *,
    aliases: dict[str, str] | None = None,
    allowed_values: list[str] | None = None,
) -> dict[str, Any]:
    raw_canonical = canonicalize_category_text(value)
    alias_map = {
        (canonicalize_category_text(key) or ""): (canonicalize_category_text(mapped) or "")
        for key, mapped in (aliases or {}).items()
    }
    alias_target = alias_map.get(raw_canonical or "")
    normalized = normalize_categorical(value, aliases=aliases, allowed_values=allowed_values)
    allowed_canonical = {canonicalize_category_text(item) for item in (allowed_values or [])}
    text = "" if value is None else normalize_whitespace(str(value))
    token_count = len((raw_canonical or "").split())
    return {
        "raw_canonical": raw_canonical,
        "normalized_value": normalized,
        "alias_hit": alias_target is not None,
        "alias_target": alias_target,
        "allowed_value_match": normalized in allowed_canonical if allowed_values else None,
        "list_like": bool(re.search(r"[,;/|]|\band\b", text, re.IGNORECASE)) and token_count > 1,
    }


def normalize_text_for_match(value: Any) -> str | None:
    if is_empty_value(value):
        return None
    raw = normalize_whitespace(str(value)).casefold()
    text = _PUNCT_RE.sub(" ", raw.replace("_", " "))
    cleaned = normalize_whitespace(text)
    return cleaned if cleaned else raw


def normalize_deterministic_text(
    value: Any,
    *,
    aliases: dict[str, str] | None = None,
) -> str | None:
    normalized = normalize_text_for_match(value)
    if normalized is None:
        return None

    def _canon(raw: Any) -> str:
        base = normalize_text_for_match(raw) or ""
        return _FIGURE_PREFIX_RE.sub("fig ", base)

    raw_text = str(value)
    canonical = _canon(raw_text)
    if aliases:
        alias_map = {_canon(k): _canon(v) for k, v in aliases.items()}
        if canonical in alias_map:
            canonical = alias_map[canonical]
        else:
            resolved = _resolve_parenthetical_alias(raw_text, _canon, alias_map)
            if resolved is not None:
                canonical = resolved
    return canonical


def text_overlap_diagnostics(gold_value: Any, proposed_value: Any) -> dict[str, Any]:
    normalized_gold = normalize_text_for_match(gold_value)
    normalized_proposed = normalize_text_for_match(proposed_value)
    gold_tokens = normalized_gold.split() if normalized_gold else []
    proposed_tokens = normalized_proposed.split() if normalized_proposed else []
    gold_token_set = set(gold_tokens)
    proposed_token_set = set(proposed_tokens)
    overlap_count = len(gold_token_set & proposed_token_set)
    union_count = len(gold_token_set | proposed_token_set)
    return {
        "normalized_exact_match": normalized_gold is not None and normalized_gold == normalized_proposed,
        "gold_token_count": len(gold_tokens),
        "proposed_token_count": len(proposed_tokens),
        "token_overlap_count": overlap_count,
        "token_overlap_ratio": None if union_count == 0 else overlap_count / union_count,
    }


def _parse_float(text: str) -> float:
    return float(text.replace(",", ""))


def _strip_declared_unit_suffix(text: str, unit: str | None) -> str:
    if not unit or not unit.strip():
        return text
    cleaned_unit = normalize_whitespace(unit)
    # Build a flexible trailing-unit pattern allowing optional whitespace around '/', '*', '·', '^', '-'
    parts = re.split(r"(\s*[/·*^\-−]\s*|\s+)", cleaned_unit)
    regex_parts: list[str] = []
    for part in parts:
        if not part:
            continue
        stripped_part = part.strip()
        if stripped_part in {"/", "·", "*", "^", "-", "−"}:
            if stripped_part in {"-", "−"}:
                regex_parts.append(r"\s*[-−]\s*")
            else:
                regex_parts.append(r"\s*" + re.escape(stripped_part) + r"\s*")
        elif not stripped_part:
            regex_parts.append(r"\s+")
        else:
            regex_parts.append(re.escape(stripped_part))
    pattern = re.compile(r"\s*" + "".join(regex_parts) + r"\s*$", re.IGNORECASE)
    return pattern.sub("", text).strip()


def numeric_format_diagnostics(value: Any, *, unit: str | None = None) -> dict[str, Any]:
    text = "" if value is None else normalize_whitespace(str(value))
    normalized = normalize_numeric(value, unit=unit)
    numeric_tokens = _NUMERIC_TOKEN_RE.findall(text)
    has_alpha_unit = bool(re.search(rf"{_NUMBER_RE}\s*[A-Za-zµμ]+", text))
    return {
        "parse_success": normalized is not None,
        "normalized_value": normalized.to_dict() if normalized else None,
        "numeric_token_count": len(numeric_tokens),
        "has_numeric_token": bool(numeric_tokens),
        "has_percent": "%" in text,
        "has_unit": has_alpha_unit,
        "has_inequality": bool(_INEQUALITY_RE.search(text)),
        "has_plus_minus": bool(_PLUS_MINUS_RE.search(text)),
        "range_like": bool(_RANGE_LIKE_RE.search(text)),
        "list_like": len(numeric_tokens) > 1 and bool(re.search(r"[,;]", text)) and not _RANGE_LIKE_RE.search(text),
    }


def normalize_numeric(value: Any, *, unit: str | None = None) -> NormalizedNumber | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        numeric_value = float(value)
        return NormalizedNumber(
            kind="scalar",
            lower=numeric_value,
            upper=numeric_value,
            approx=False,
            raw_text=str(value),
        )

    text = normalize_whitespace(str(value))
    if text == "":
        return None

    approx = False
    stripped = text
    approx_match = _APPROX_PREFIX_RE.match(stripped)
    if approx_match:
        approx = True
        stripped = stripped[approx_match.end() :].strip()

    if not _INEQUALITY_RE.search(stripped):
        stripped = _LABELED_DISPERSION_PAREN_RE.sub("", stripped).strip()
        stripped = _strip_declared_unit_suffix(stripped, unit)
        stripped = _KNOWN_UNIT_SUFFIX_RE.sub("", stripped).strip()

    scale_multipliers = {"thousand": 1e3, "million": 1e6, "billion": 1e9}
    scale_match = _SCALE_WORD_RE.match(stripped)
    if scale_match:
        numeric_value = _parse_float(scale_match.group("value")) * scale_multipliers[scale_match.group("scale").casefold()]
        return NormalizedNumber(
            kind="scalar",
            lower=numeric_value,
            upper=numeric_value,
            approx=approx,
            raw_text=text,
        )

    pm_match = _PLUS_MINUS_SCALAR_RE.match(stripped)
    if pm_match:
        numeric_value = _parse_float(pm_match.group("value"))
        return NormalizedNumber(
            kind="scalar",
            lower=numeric_value,
            upper=numeric_value,
            approx=approx,
            raw_text=text,
        )

    range_match = _RANGE_RE.match(stripped)
    if range_match:
        left = _parse_float(range_match.group("left"))
        right = _parse_float(range_match.group("right"))
        lower, upper = sorted((left, right))
        return NormalizedNumber(
            kind="interval",
            lower=lower,
            upper=upper,
            approx=approx,
            raw_text=text,
        )

    numeric_match = _NUMERIC_RE.match(stripped)
    if numeric_match:
        numeric_value = _parse_float(numeric_match.group("value"))
        return NormalizedNumber(
            kind="scalar",
            lower=numeric_value,
            upper=numeric_value,
            approx=approx,
            raw_text=text,
        )

    return None
