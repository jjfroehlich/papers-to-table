from __future__ import annotations

from collections import Counter
from pathlib import Path, PureWindowsPath
import re
from typing import Iterable

from paper_eval._security import contained
from paper_eval.contracts import EvidenceItem, EvidenceValidationResult

_WHITESPACE_RE = re.compile(r"\s+")
_FIGURE_SOURCE_TYPES = {
    "visual_interpretation_figure_evidence",
    "caption_grounded_figure_evidence",
}
_PLACEHOLDER_FIGURE_QUOTES = {
    "not applicable",
    "n/a",
    "na",
    "none",
    "null",
    "-",
    "--",
    "not reported",
    "not stated",
}


def validate_evidence_anchors(
    evidence_items: Iterable[EvidenceItem],
    *,
    page_text_by_page: dict[int, str] | None = None,
    page_text_by_pdf: dict[str, dict[int, str]] | None = None,
    page_count: int | None = None,
    run_dir: Path | None = None,
) -> EvidenceValidationResult:
    items = list(evidence_items)
    if not items:
        return EvidenceValidationResult(
            outcome="missing_evidence",
            anchor_valid=False,
            evidence_present_but_unvalidated=False,
            diagnostics={
                "evidence_item_count": 0,
                "validated_evidence_item_count": 0,
                "anchor_valid_count": 0,
                "anchor_valid_rate": None,
                "anchor_invalid_count": 0,
                "anchor_invalid_rate": None,
                "evidence_present_but_unvalidated_count": 0,
                "evidence_present_but_unvalidated_rate": None,
                "reason_counts": {},
                "outcome_counts": {"missing_evidence": 1},
                "evidence_items": [],
            },
        )

    page_text_by_page = page_text_by_page or {}
    page_text_by_pdf = page_text_by_pdf or {}
    item_diagnostics: list[dict[str, object]] = []
    saw_present_but_unvalidated = False
    saw_invalid_anchor = False
    outcome_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()

    for item in items:
        item_result = _validate_single_anchor(
            item,
            page_text_by_page=page_text_by_page,
            page_text_by_pdf=page_text_by_pdf,
            page_count=page_count,
            run_dir=run_dir,
        )
        item_diagnostics.append(item_result)
        outcome_counts[str(item_result["outcome"])] += 1
        if item_result.get("reason"):
            reason_counts[str(item_result["reason"])] += 1
        if item_result["outcome"] == "evidence_present_but_unvalidated":
            saw_present_but_unvalidated = True
        elif item_result["outcome"] == "anchor_invalid":
            saw_invalid_anchor = True

    anchor_valid_count = outcome_counts.get("anchor_valid", 0)
    evidence_present_but_unvalidated_count = outcome_counts.get("evidence_present_but_unvalidated", 0)
    anchor_invalid_count = outcome_counts.get("anchor_invalid", 0)
    if anchor_valid_count:
        outcome = "anchor_valid"
    elif evidence_present_but_unvalidated_count > 0:
        outcome = "evidence_present_but_unvalidated"
    elif saw_invalid_anchor:
        outcome = "anchor_invalid"
    else:
        outcome = "missing_evidence"

    return EvidenceValidationResult(
        outcome=outcome,
        anchor_valid=anchor_valid_count > 0,
        evidence_present_but_unvalidated=evidence_present_but_unvalidated_count > 0 and anchor_valid_count == 0,
        diagnostics={
            "evidence_item_count": len(items),
            "validated_evidence_item_count": anchor_valid_count,
            "anchor_valid_count": anchor_valid_count,
            "anchor_valid_rate": anchor_valid_count / len(items),
            "anchor_invalid_count": anchor_invalid_count,
            "anchor_invalid_rate": anchor_invalid_count / len(items),
            "evidence_present_but_unvalidated_count": evidence_present_but_unvalidated_count,
            "evidence_present_but_unvalidated_rate": evidence_present_but_unvalidated_count / len(items),
            "reason_counts": dict(sorted(reason_counts.items())),
            "outcome_counts": _complete_outcome_counts(outcome_counts),
            "evidence_items": item_diagnostics,
        },
    )


def _complete_outcome_counts(outcome_counts: Counter[str]) -> dict[str, int]:
    expected = (
        "missing_evidence",
        "anchor_valid",
        "anchor_invalid",
        "evidence_present_but_unvalidated",
    )
    return {key: int(outcome_counts.get(key, 0)) for key in expected}


def _is_figure_derived_item(item: EvidenceItem) -> bool:
    raw = item.raw or {}
    if raw.get("is_figure_derived") is True:
        return True
    source_type = str(raw.get("source_type") or "").strip().casefold()
    return source_type in _FIGURE_SOURCE_TYPES


def _is_placeholder_figure_quote(quote_text: str) -> bool:
    cleaned = quote_text.strip().casefold().rstrip(".")
    return not cleaned or cleaned in _PLACEHOLDER_FIGURE_QUOTES


def _figure_asset_exists(run_dir: Path, raw: dict[str, object]) -> bool | None:
    asset_candidates = [
        str(raw.get(key)).strip()
        for key in ("crop_path", "full_page_path")
        if isinstance(raw.get(key), str) and str(raw.get(key)).strip()
    ]
    if not asset_candidates:
        return None
    for rel_path in asset_candidates:
        posix_rel = PureWindowsPath(rel_path).as_posix()
        try:
            candidate = contained(run_dir, posix_rel)
        except Exception:
            continue
        if candidate.exists():
            return True
    return False


def _validate_figure_anchor(
    item: EvidenceItem,
    diagnostic: dict[str, object],
    *,
    page_count: int | None,
    run_dir: Path | None,
) -> dict[str, object]:
    page = item.page
    raw = item.raw or {}
    quote_text = (item.quote_text or "").strip()
    caption_text = str(raw.get("caption_text") or "").strip()

    if page is None or page <= 0:
        diagnostic["outcome"] = "anchor_invalid"
        diagnostic["reason"] = "missing_or_invalid_page"
        return diagnostic
    if page_count is not None and page > page_count:
        diagnostic["outcome"] = "anchor_invalid"
        diagnostic["reason"] = "page_out_of_bounds"
        return diagnostic

    has_figure_ref = any(
        isinstance(raw.get(key), str) and bool(str(raw.get(key)).strip())
        for key in ("figure_ref", "crop_path", "full_page_path")
    )
    if not has_figure_ref:
        diagnostic["outcome"] = "anchor_invalid"
        diagnostic["reason"] = "missing_figure_reference"
        return diagnostic

    if _is_placeholder_figure_quote(quote_text) and not caption_text:
        diagnostic["outcome"] = "anchor_invalid"
        diagnostic["reason"] = "placeholder_figure_quote"
        return diagnostic

    if run_dir is not None:
        asset_check = _figure_asset_exists(run_dir, raw)
        if asset_check is False:
            diagnostic["outcome"] = "evidence_present_but_unvalidated"
            diagnostic["reason"] = "missing_figure_asset"
            return diagnostic

    diagnostic["outcome"] = "anchor_valid"
    diagnostic["reason"] = "figure_provenance_located"
    return diagnostic


def _validate_single_anchor(
    item: EvidenceItem,
    *,
    page_text_by_page: dict[int, str],
    page_text_by_pdf: dict[str, dict[int, str]],
    page_count: int | None,
    run_dir: Path | None,
) -> dict[str, object]:
    page = item.page
    quote_text = (item.quote_text or "").strip()
    diagnostic = {
        "evidence_id": item.evidence_id,
        "page": page,
        "quote_text": quote_text,
        "outcome": "missing_evidence",
        "reason": None,
    }

    if _is_figure_derived_item(item):
        return _validate_figure_anchor(
            item,
            diagnostic,
            page_count=page_count,
            run_dir=run_dir,
        )

    if page is None or page <= 0:
        diagnostic["outcome"] = "anchor_invalid"
        diagnostic["reason"] = "missing_or_invalid_page"
        return diagnostic
    if not quote_text:
        diagnostic["outcome"] = "anchor_invalid"
        diagnostic["reason"] = "missing_quote_text"
        return diagnostic
    if page_count is not None and page > page_count:
        diagnostic["outcome"] = "anchor_invalid"
        diagnostic["reason"] = "page_out_of_bounds"
        return diagnostic

    source_text = _resolve_source_text(item, page_text_by_page, page_text_by_pdf)
    if source_text is None:
        diagnostic["outcome"] = "evidence_present_but_unvalidated"
        diagnostic["reason"] = "no_persisted_text_available"
        return diagnostic

    if _quote_is_locatable(quote_text, source_text):
        diagnostic["outcome"] = "anchor_valid"
        diagnostic["reason"] = "quote_located"
        return diagnostic

    normalized_source_text = _resolve_normalized_source_text(item)
    if normalized_source_text is not None and _quote_is_locatable(quote_text, normalized_source_text):
        diagnostic["outcome"] = "anchor_valid"
        diagnostic["reason"] = "normalized_quote_located"
        return diagnostic

    diagnostic["outcome"] = "evidence_present_but_unvalidated"
    diagnostic["reason"] = "quote_not_locatable"
    return diagnostic


def _resolve_source_text(
    item: EvidenceItem,
    page_text_by_page: dict[int, str],
    page_text_by_pdf: dict[str, dict[int, str]],
) -> str | None:
    raw = item.raw
    for key in ("page_text", "page_content", "source_text", "text"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            return value
    if item.page is None:
        return None
    pdf_id = raw.get("pdf_id")
    if isinstance(pdf_id, str) and pdf_id.strip():
        pdf_pages = page_text_by_pdf.get(pdf_id.strip())
        if pdf_pages:
            value = pdf_pages.get(item.page)
            if isinstance(value, str) and value.strip():
                return value
    value = page_text_by_page.get(item.page)
    if isinstance(value, str) and value.strip():
        return value
    return None


def _resolve_normalized_source_text(item: EvidenceItem) -> str | None:
    value = item.raw.get("normalized_source_text")
    if isinstance(value, str) and value.strip():
        return value
    return None


def _quote_is_locatable(quote_text: str, source_text: str) -> bool:
    normalized_quote = _normalize_search_text(quote_text)
    normalized_source = _normalize_search_text(source_text)
    return bool(normalized_quote) and normalized_quote in normalized_source


def _normalize_search_text(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", value).strip().casefold()
