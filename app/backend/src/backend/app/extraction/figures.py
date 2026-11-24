"""Figure scoring, planning, image selection, vision review, candidate selection, and rescue triggers."""

from __future__ import annotations

import base64
import pathlib
import re
import unicodedata
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Optional

from ..ids import generate_evidence_id
from ..provider import ProviderAdapter
from ..retrieval import RetrievalResult
from ..schemas import EvidenceSourceType, SchemaFieldType
from ..style_profiles import StyleProfile
from .adjudication import (
    _coerce_text_value,
    _normalize_rationale,
    _normalize_support_tokens,
)
from .models import (
    CandidateAnswer,
    EvidenceRecord,
    FigureImageSelection,
    FigurePlannerDecision,
    FigurePlannerTarget,
    FigureReference,
    FigureReviewHit,
    FigureShortlistCandidate,
    RecallRescueDecision,
)
from .prompts import (
    CANDIDATE_SELECTION_SCHEMA,
    FIGURE_PLANNER_SCHEMA,
    VISION_EXTRACTION_SCHEMA,
    _normalize_numeric_value_form,
    build_candidate_selection_prompt,
    build_figure_extraction_prompt,
    build_figure_planner_prompt,
)


# ---------------------------------------------------------------------------
# Figure review (T062, T063, T064)
# ---------------------------------------------------------------------------

def _caption_relevance_score(caption: Optional[str], column_name: str, column_description: str) -> float:
    """Heuristic relevance of a figure caption to a column query."""
    if not caption:
        return 0.0
    query_terms = set(re.findall(r"[a-z0-9]+", (column_name + " " + column_description).lower()))
    caption_terms = set(re.findall(r"[a-z0-9]+", caption.lower()))
    if not query_terms:
        return 0.0
    overlap = len(query_terms & caption_terms) / len(query_terms)
    return overlap


_FIGURE_REF_PATTERN = re.compile(
    r"\b(?:fig(?:ure)?\.?\s*)(\d+)([a-z])?(?:\s*[-–]\s*([a-z]))?\b",
    re.IGNORECASE,
)


def _extract_figure_number(figure: dict) -> Optional[int]:
    for source in (figure.get("caption_text"), figure.get("figure_id")):
        if not source:
            continue
        match = re.search(r"(?:fig(?:ure)?\D*)(\d+)", str(source), flags=re.IGNORECASE)
        if match:
            try:
                return int(match.group(1))
            except ValueError:
                continue
    return None


def _extract_figure_references_from_text(text: str) -> list[FigureReference]:
    references: list[FigureReference] = []
    if not text:
        return references
    for m in _FIGURE_REF_PATTERN.finditer(text):
        nums: list[int] = []
        try:
            nums.append(int(m.group(1)))
        except ValueError:
            continue
        panel_hint = None
        start_panel = m.group(2)
        end_panel = m.group(3)
        if start_panel and end_panel:
            panel_hint = f"{start_panel}-{end_panel}"
        elif start_panel:
            panel_hint = start_panel

        start = max(0, m.start() - 140)
        end = min(len(text), m.end() + 220)
        snippet = text[start:end].strip()
        references.append(
            FigureReference(
                reference_text=m.group(0),
                figure_numbers=nums,
                panel_hint=panel_hint,
                context_snippet=snippet[:500],
            )
        )
    return references


def _safe_overlap_score(source_text: str, query_terms: set[str]) -> float:
    if not source_text or not query_terms:
        return 0.0
    src_terms = set(re.findall(r"[a-z0-9]+", source_text.lower()))
    if not src_terms:
        return 0.0
    return len(src_terms & query_terms) / len(query_terms)


def _collect_retrieved_context_snippets(retrieval: Optional[RetrievalResult], max_items: int = 4) -> list[str]:
    if retrieval is None:
        return []
    snippets: list[str] = []
    for chunk in retrieval.chunks[:max_items]:
        snippets.append(chunk.display_text[:300])
    return snippets


def _collect_retrieval_reference_snippets(retrieval: Optional[RetrievalResult]) -> list[FigureReference]:
    if retrieval is None:
        return []
    refs: list[FigureReference] = []
    for chunk in retrieval.chunks:
        refs.extend(_extract_figure_references_from_text(chunk.display_text))
    return refs


def _retrieved_figure_chunk_score(figure: dict, retrieval: Optional[RetrievalResult]) -> float:
    if retrieval is None:
        return 0.0
    figure_ref = str(figure.get("figure_id") or "")
    figure_no = _extract_figure_number(figure)
    for chunk in retrieval.chunks:
        if chunk.chunk_type != "figure":
            continue
        if figure_ref and chunk.figure_ref == figure_ref:
            return 1.0
        if figure_no is not None and figure_no == _extract_figure_number({"figure_id": chunk.figure_ref, "caption_text": chunk.caption_text}):
            return 0.85
    return 0.0


def _collect_document_reference_snippets(doc_dict: dict) -> list[FigureReference]:
    refs: list[FigureReference] = []
    for block in doc_dict.get("blocks", []):
        if block.get("block_type") not in ("paragraph", "caption", "section_heading", "heading"):
            continue
        refs.extend(_extract_figure_references_from_text(str(block.get("text", ""))))
    return refs


def _score_figure_candidate(
    figure: dict,
    column_name: str,
    column_description: str,
    retrieval: Optional[RetrievalResult],
    doc_dict: dict,
) -> FigureShortlistCandidate:
    query_terms = set(re.findall(r"[a-z0-9]+", (column_name + " " + column_description).lower()))
    caption = str(figure.get("caption_text") or "")
    caption_score = _caption_relevance_score(caption, column_name, column_description)

    retrieval_refs = _collect_retrieval_reference_snippets(retrieval)
    document_refs = _collect_document_reference_snippets(doc_dict)
    all_refs = retrieval_refs + document_refs

    figure_no = _extract_figure_number(figure)
    matched_refs: list[FigureReference] = []
    if figure_no is not None:
        matched_refs = [ref for ref in all_refs if figure_no in ref.figure_numbers]
    reference_score = min(1.0, 0.25 * len(matched_refs)) if matched_refs else 0.0

    nearby_context = _find_nearby_text(str(figure.get("figure_id", "")), doc_dict, window=3)
    nearby_context_score = _safe_overlap_score(nearby_context or "", query_terms)
    retrieved_figure_score = _retrieved_figure_chunk_score(figure, retrieval)

    total = (
        (0.35 * caption_score)
        + (0.25 * reference_score)
        + (0.20 * nearby_context_score)
        + (0.20 * retrieved_figure_score)
    )
    if total >= 0.65:
        confidence = "high"
    elif total >= 0.35:
        confidence = "medium"
    else:
        confidence = "low"

    rationale: list[str] = []
    if caption_score > 0:
        rationale.append(f"caption_overlap={caption_score:.2f}")
    if reference_score > 0:
        rationale.append(f"figure_refs={len(matched_refs)}")
    if nearby_context_score > 0:
        rationale.append(f"nearby_context_overlap={nearby_context_score:.2f}")
    if retrieved_figure_score > 0:
        rationale.append(f"retrieved_figure_chunk={retrieved_figure_score:.2f}")

    retrieved_context_snippets = _collect_retrieved_context_snippets(retrieval)
    section_context = None
    if retrieval is not None and retrieval.chunks:
        section_context = next((c.section_context for c in retrieval.chunks if c.section_context), None)

    return FigureShortlistCandidate(
        figure=figure,
        total_score=total,
        caption_score=caption_score,
        reference_score=reference_score,
        nearby_context_score=nearby_context_score,
        confidence=confidence,
        matched_reference_snippets=[ref.context_snippet for ref in matched_refs[:4]],
        retrieved_context_snippets=retrieved_context_snippets,
        nearby_context_excerpt=(nearby_context[:500] if nearby_context else None),
        section_context=section_context,
        rationale=rationale,
    )


def select_relevant_figures(
    figures: list[dict],
    column_name: str,
    column_description: str,
    retrieval: Optional[RetrievalResult] = None,
    doc_dict: Optional[dict] = None,
    max_figures: int = 5,
) -> list[dict]:
    """Select relevant figures using caption + references + local context scoring."""
    if not figures:
        return []
    parsed_doc = doc_dict or {"blocks": [], "figures": figures}
    candidates = [
        _score_figure_candidate(
            figure=fig,
            column_name=column_name,
            column_description=column_description,
            retrieval=retrieval,
            doc_dict=parsed_doc,
        )
        for fig in figures
    ]
    candidates.sort(key=lambda c: c.total_score, reverse=True)

    selected: list[FigureShortlistCandidate] = []
    if candidates and candidates[0].confidence == "high":
        selected.append(candidates[0])
        if len(candidates) > 1 and candidates[1].total_score >= (candidates[0].total_score - 0.12):
            selected.append(candidates[1])
    elif candidates and candidates[0].confidence == "medium":
        selected.extend(candidates[:2])
    elif candidates:
        # Bounded widening only when confidence is low.
        selected.extend(candidates[: min(2, len(candidates))])

    return [candidate.figure for candidate in selected[:max_figures]]


def build_figure_shortlist(
    figures: list[dict],
    column_name: str,
    column_description: str,
    retrieval: Optional[RetrievalResult],
    doc_dict: dict,
    max_figures: int,
) -> list[FigureShortlistCandidate]:
    candidates = [
        _score_figure_candidate(
            figure=fig,
            column_name=column_name,
            column_description=column_description,
            retrieval=retrieval,
            doc_dict=doc_dict,
        )
        for fig in figures
    ]
    candidates.sort(key=lambda c: c.total_score, reverse=True)
    if not candidates:
        return []

    shortlist: list[FigureShortlistCandidate] = []
    if candidates[0].confidence == "high":
        shortlist.append(candidates[0])
        if len(candidates) > 1 and candidates[1].total_score >= (candidates[0].total_score - 0.12):
            shortlist.append(candidates[1])
    elif candidates[0].confidence == "medium":
        shortlist.extend(candidates[: min(2, len(candidates))])
    else:
        shortlist.extend(candidates[: min(2, len(candidates))])

    return shortlist[:max_figures]


async def run_figure_planner(
    *,
    provider: ProviderAdapter,
    text_model_id: str,
    column_name: str,
    column_description: str,
    row_context: dict,
    proposed_value: Optional[str],
    rationale: Optional[str],
    retrieval: Optional[RetrievalResult],
    figures: list[dict],
    max_figures: int,
) -> FigurePlannerDecision:
    if not figures:
        return FigurePlannerDecision(attempted=False, skip_reason="no_figures")
    messages = build_figure_planner_prompt(
        column_name=column_name,
        column_description=column_description,
        row_context=row_context,
        proposed_value=proposed_value,
        rationale=rationale,
        retrieval=retrieval,
        figures=figures,
    )
    result = await provider.chat_complete_structured(
        messages=messages,
        response_schema=FIGURE_PLANNER_SCHEMA,
        model_id=text_model_id,
        max_tokens=1400,
    )
    from ..provider import _validate_against_schema
    _validate_against_schema(result, FIGURE_PLANNER_SCHEMA)
    valid_refs = {str(figure.get("figure_id")) for figure in figures if figure.get("figure_id")}
    targets: list[FigurePlannerTarget] = []
    for raw_target in result.get("target_figures") or []:
        ref = str(raw_target.get("figure_ref") or "")
        if ref not in valid_refs:
            continue
        preferred = str(raw_target.get("preferred_image") or "crop")
        if preferred not in {"crop", "full_page"}:
            preferred = "crop"
        targets.append(
            FigurePlannerTarget(
                figure_ref=ref,
                preferred_image=preferred,
                reason=raw_target.get("reason"),
            )
        )
        if len(targets) >= max_figures:
            break
    return FigurePlannerDecision(
        attempted=True,
        succeeded=True,
        needs_vision=bool(result.get("needs_vision")),
        target_figures=targets,
        rejected_figures=list(result.get("rejected_figures") or []),
        vision_question=result.get("vision_question"),
        planner_confidence=result.get("planner_confidence"),
        skip_reason=result.get("skip_reason") if not targets else None,
        fallback_to_heuristic_shortlist=bool(result.get("needs_vision")) and not targets,
    )


def _shortlist_from_planner(
    *,
    planner_decision: FigurePlannerDecision,
    figures: list[dict],
    retrieval: Optional[RetrievalResult],
    doc_dict: dict,
) -> list[FigureShortlistCandidate]:
    if not planner_decision.target_figures:
        return []
    figure_by_id = {str(figure.get("figure_id")): figure for figure in figures if figure.get("figure_id")}
    selected: list[FigureShortlistCandidate] = []
    for target in planner_decision.target_figures:
        figure = figure_by_id.get(target.figure_ref)
        if not figure:
            continue
        candidate = _score_figure_candidate(
            figure=figure,
            column_name="",
            column_description="",
            retrieval=retrieval,
            doc_dict=doc_dict,
        )
        candidate.rationale = [f"planner_selected={target.preferred_image}"]
        if target.reason:
            candidate.rationale.append(str(target.reason)[:240])
        selected.append(candidate)
    return selected


def _looks_like_explicit_figure_request(column_name: str, column_description: str) -> bool:
    text = f"{column_name} {column_description}"
    return bool(re.search(r"\b(?:fig(?:ure)?\.?|extended data fig(?:ure)?\.?)\s*\d+\b", text, flags=re.IGNORECASE))


def _resolve_artifact_path(run_dir: pathlib.Path, artifact_path: Optional[str]) -> Optional[pathlib.Path]:
    if not artifact_path:
        return None
    from .._security import owned_reference
    return owned_reference(run_dir,artifact_path)


def _display_artifact_path(run_dir: pathlib.Path, path: pathlib.Path) -> str:
    try:
        return str(path.relative_to(run_dir)).replace("\\", "/")
    except ValueError:
        return str(path)


def _encode_image_file_b64(path: pathlib.Path) -> Optional[str]:
    from .._security import no_links, check_limit, ResourceLimits, output_budget, open_read
    policy=output_budget.get();limits=policy[1] if policy else ResourceLimits()
    path=no_links(path);check_limit(limits,"file_bytes",path.stat().st_size)
    try:
        with open_read(path) as f:
            data=f.read(limits.file_bytes+1)
            check_limit(limits,"file_bytes",len(data))
            return base64.b64encode(data).decode("ascii")
    except Exception:
        return None


def _assess_crop_quality(path: pathlib.Path) -> tuple[bool, str]:
    from ..parser_worker import run_image_check
    from .._security import ResourceLimits,output_budget
    policy=output_budget.get()
    return run_image_check(path,policy[1] if policy else ResourceLimits())


def _ensure_lazy_full_page(
    figure: dict,
    run_dir: pathlib.Path,
    *,
    pdf_id: Optional[str] = None,
    doc_dict: Optional[dict] = None,
) -> Optional[pathlib.Path]:
    """Lazily render a figure's full-page PNG on demand if not yet materialized."""
    full_page_path = _resolve_artifact_path(run_dir, figure.get("full_page_path"))
    if full_page_path is not None and full_page_path.exists():
        return full_page_path
    effective_pdf_id = pdf_id or (str(doc_dict.get("pdf_id") or "").strip() if isinstance(doc_dict, dict) else "")
    page_number = int(figure.get("page_number") or 0)
    if not effective_pdf_id or page_number < 1:
        return full_page_path
    pdf_path_str: Optional[str] = None
    try:
        from ..review import get_pdf_asset_path

        staged_pdf = get_pdf_asset_path(run_dir, effective_pdf_id)
        if staged_pdf is not None and staged_pdf.exists():
            pdf_path_str = str(staged_pdf)
    except Exception:
        pdf_path_str = None
    if not pdf_path_str and isinstance(doc_dict, dict):
        candidate_pdf = str(doc_dict.get("pdf_path") or "").strip()
        if candidate_pdf and pathlib.Path(candidate_pdf).exists():
            pdf_path_str = candidate_pdf
    if not pdf_path_str:
        return full_page_path
    from ..parsing import ensure_page_artifact

    rendered = ensure_page_artifact(run_dir, pdf_path_str, effective_pdf_id, page_number)
    return rendered if (rendered is not None and rendered.exists()) else full_page_path


def _select_figure_image(
    figure: dict,
    run_dir: pathlib.Path,
    *,
    column_name: str,
    column_description: str,
    preferred_image: Optional[str] = None,
    pdf_id: Optional[str] = None,
    doc_dict: Optional[dict] = None,
) -> FigureImageSelection:
    """Select the image sent to vision for a figure review attempt."""
    crop_path = _resolve_artifact_path(run_dir, figure.get("crop_path"))
    full_page_path = _resolve_artifact_path(run_dir, figure.get("full_page_path"))
    full_page_exists = bool(full_page_path and full_page_path.exists())

    def _materialize_full_page() -> Optional[pathlib.Path]:
        nonlocal full_page_path, full_page_exists
        if full_page_exists and full_page_path:
            return full_page_path
        rendered = _ensure_lazy_full_page(figure, run_dir, pdf_id=pdf_id, doc_dict=doc_dict)
        if rendered is not None and rendered.exists():
            full_page_path = rendered
            full_page_exists = True
            return rendered
        return None

    if preferred_image == "full_page":
        fp = _materialize_full_page()
        if fp is not None:
            image_b64 = _encode_image_file_b64(fp)
            if image_b64:
                return FigureImageSelection(
                    image_b64=image_b64,
                    image_source="full_page_preferred",
                    image_path=_display_artifact_path(run_dir, fp),
                    failure_reason=None,
                    crop_quality="not_checked",
                    fallback_reason="planner_preferred_full_page",
                )

    if preferred_image is None and _looks_like_explicit_figure_request(column_name, column_description):
        fp = _materialize_full_page()
        if fp is not None:
            image_b64 = _encode_image_file_b64(fp)
            if image_b64:
                return FigureImageSelection(
                    image_b64=image_b64,
                    image_source="full_page_preferred",
                    image_path=_display_artifact_path(run_dir, fp),
                    failure_reason=None,
                    crop_quality="not_checked",
                    fallback_reason="explicit_figure_request",
                )

    fallback_reason: Optional[str] = None
    crop_quality: Optional[str] = None
    if crop_path is None:
        fallback_reason = "missing_crop_path"
    elif not crop_path.exists():
        fallback_reason = "missing_figure_crop"
    else:
        crop_ok, crop_quality = _assess_crop_quality(crop_path)
        if crop_ok:
            image_b64 = _encode_image_file_b64(crop_path)
            if image_b64:
                return FigureImageSelection(
                    image_b64=image_b64,
                    image_source="crop",
                    image_path=_display_artifact_path(run_dir, crop_path),
                    failure_reason=None,
                    crop_quality=crop_quality,
                    fallback_reason=None,
                )
            fallback_reason = "crop_read_failed"
            crop_quality = "unreadable"
        else:
            fallback_reason = f"suspicious_crop_{crop_quality}"

    fp = _materialize_full_page()
    if fp is not None:
        image_b64 = _encode_image_file_b64(fp)
        if image_b64:
            return FigureImageSelection(
                image_b64=image_b64,
                image_source="full_page_fallback",
                image_path=_display_artifact_path(run_dir, fp),
                failure_reason=None,
                crop_quality=crop_quality,
                fallback_reason=fallback_reason,
            )

    return FigureImageSelection(
        image_b64=None,
        image_source=None,
        image_path=None,
        failure_reason=fallback_reason or "missing_figure_image",
        crop_quality=crop_quality,
        fallback_reason=fallback_reason,
    )


def _normalize_value_for_compare(value: Optional[str]) -> str:
    if not value:
        return ""
    lowered = unicodedata.normalize("NFKD", value.lower())
    return re.sub(r"[^a-z0-9]+", "", lowered)


def _values_match(left: Optional[str], right: Optional[str]) -> bool:
    left_norm = _normalize_value_for_compare(left)
    right_norm = _normalize_value_for_compare(right)
    return bool(left_norm and right_norm and left_norm == right_norm)


def _candidate_value_key(value: Optional[str]) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _candidate_selection_needed(
    *,
    candidates: list[CandidateAnswer],
    support: str,
    needs_more_evidence: bool,
    recall_rescue_used: bool,
    state: str,
) -> bool:
    valued = [candidate for candidate in candidates if candidate.value]
    distinct_values = {_candidate_value_key(candidate.value) for candidate in valued if candidate.value}
    has_figure = any(candidate.source == "figure_review" for candidate in candidates)
    has_text = any(candidate.source in {"first_pass_text", "rescued_text", "evidence_recovery"} for candidate in candidates)
    text_figure_conflict = has_figure and has_text and len(distinct_values) > 1
    if len(distinct_values) <= 1:
        return False
    return (
        len(distinct_values) > 1
        or support == "weak_evidence"
        or needs_more_evidence
        or text_figure_conflict
        or (recall_rescue_used and len(valued) > 1)
        or state == "unclear"
        or (has_figure and len(valued) > 1)
    )


async def run_candidate_selection(
    *,
    provider: ProviderAdapter,
    text_model_id: str,
    column_name: str,
    column_description: str,
    row_context: dict,
    candidates: list[CandidateAnswer],
) -> dict:
    messages = build_candidate_selection_prompt(
        column_name=column_name,
        column_description=column_description,
        row_context=row_context,
        candidates=candidates,
    )
    return await provider.chat_complete_structured(
        messages=messages,
        response_schema=CANDIDATE_SELECTION_SCHEMA,
        model_id=text_model_id,
        max_tokens=1024,
    )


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


def _sanitize_figure_quote_text(
    description: Optional[str],
    caption: Optional[str],
) -> Optional[str]:
    cleaned_desc = (description or "").strip()
    if cleaned_desc and cleaned_desc.casefold().rstrip(".") not in _PLACEHOLDER_FIGURE_QUOTES:
        return cleaned_desc
    cleaned_caption = (caption or "").strip()
    return cleaned_caption or None


async def run_figure_review(
    proposal_id: str,
    run_id: str,
    pdf_id: str,
    column_name: str,
    column_description: str,
    doc_dict: dict,
    run_dir: pathlib.Path,
    provider: ProviderAdapter,
    text_model_id: Optional[str],
    vision_model_id: str,
    row_context: Optional[dict] = None,
    retrieval: Optional[RetrievalResult] = None,
    current_proposed_value: Optional[str] = None,
    current_rationale: Optional[str] = None,
    field_type: Optional[SchemaFieldType] = None,
    allowed_values: Optional[list[str]] = None,
    trigger_reasons: Optional[list[str]] = None,
    max_figures: int = 5,
    max_calls: Optional[int] = None,
    max_retries: int = 1,
    planner_enabled: bool = False,
    max_planner_calls: int = 1,
    planner_diagnostics: Optional[dict] = None,
    prompt_bundle_name: Optional[str] = None,
    prompt_bundle_path: Optional[str] = None,
    attempt_diagnostics: Optional[list[dict]] = None,
    vision_cache: Optional[dict[tuple[str, str, str, str, str], dict]] = None,
) -> list[FigureReviewHit]:
    """Proactive figure review (T062): run vision model over relevant figures.

    Targeted: only relevant figures by caption heuristic.
    Returns figure hits that can either support a text proposal or rescue an empty one.
    """
    figures = doc_dict.get("figures", [])
    if not figures:
        return []

    planner_decision = FigurePlannerDecision(attempted=False, skip_reason="disabled")
    if planner_enabled and max_planner_calls > 0 and text_model_id:
        try:
            planner_decision = await run_figure_planner(
                provider=provider,
                text_model_id=text_model_id,
                column_name=column_name,
                column_description=column_description,
                row_context=row_context or {},
                proposed_value=current_proposed_value,
                rationale=current_rationale,
                retrieval=retrieval,
                figures=figures,
                max_figures=max_figures,
            )
        except Exception as exc:
            planner_decision = FigurePlannerDecision(
                attempted=True,
                succeeded=False,
                needs_vision=True,
                fallback_to_heuristic_shortlist=True,
                failure_reason=type(exc).__name__,
            )
    if planner_diagnostics is not None:
        planner_diagnostics.update(planner_decision.model_dump(mode="json"))

    if (
        planner_decision.attempted
        and planner_decision.succeeded
        and not planner_decision.needs_vision
        and not planner_decision.fallback_to_heuristic_shortlist
    ):
        return []

    planner_preferred_by_ref = {
        target.figure_ref: target.preferred_image for target in planner_decision.target_figures
    }
    shortlist = _shortlist_from_planner(
        planner_decision=planner_decision,
        figures=figures,
        retrieval=retrieval,
        doc_dict=doc_dict,
    )
    if not shortlist:
        if planner_diagnostics is not None and planner_decision.attempted:
            planner_diagnostics["fallback_to_heuristic_shortlist"] = True
        shortlist = build_figure_shortlist(
            figures=figures,
            column_name=column_name,
            column_description=column_description,
            retrieval=retrieval,
            doc_dict=doc_dict,
            max_figures=max_figures,
        )
    if not shortlist:
        return []

    figure_hits: list[FigureReviewHit] = []

    calls_attempted = 0
    for candidate in shortlist:
        if max_calls is not None and calls_attempted >= max_calls:
            break
        figure = candidate.figure
        fig_id = figure.get("figure_id", "unknown")
        caption = figure.get("caption_text", "")
        nearby_text = candidate.nearby_context_excerpt or _find_nearby_text(fig_id, doc_dict)

        image_selection = _select_figure_image(
            figure,
            run_dir,
            column_name=column_name,
            column_description=column_description,
            preferred_image=planner_preferred_by_ref.get(str(fig_id)),
            pdf_id=pdf_id,
            doc_dict=doc_dict,
        )
        if image_selection.image_b64 is None:
            if attempt_diagnostics is not None:
                attempt_diagnostics.append(
                    {
                        "figure_id": fig_id,
                        "attempted": False,
                        "succeeded": False,
                        "failure_reason": image_selection.failure_reason or "missing_figure_image",
                        "image_source": image_selection.image_source,
                        "image_path": image_selection.image_path,
                        "crop_quality": image_selection.crop_quality,
                        "fallback_reason": image_selection.fallback_reason,
                    }
                )
            continue

        # Build vision prompt (T063)
        messages = build_figure_extraction_prompt(
            column_name,
            column_description,
            caption,
            nearby_text,
            retrieved_context_snippets=candidate.retrieved_context_snippets,
            figure_reference_snippets=candidate.matched_reference_snippets,
            section_context=candidate.section_context,
            field_type=field_type,
            allowed_values=allowed_values,
            prompt_bundle_name=prompt_bundle_name,
            prompt_bundle_path=prompt_bundle_path,
        )

        try:
            cache_key = (
                str(pdf_id),
                str(fig_id),
                str(image_selection.image_source or ""),
                column_name,
                column_description,
            )
            cache_hit = vision_cache is not None and cache_key in vision_cache
            if cache_hit:
                result = dict(vision_cache[cache_key])
            else:
                calls_attempted += 1
                result = await provider.vision_complete_structured(
                    messages=messages,
                    response_schema=VISION_EXTRACTION_SCHEMA,
                    model_id=vision_model_id,
                    image_b64=image_selection.image_b64,
                    retry_malformed_structured_response=max_retries > 0,
                )
                if vision_cache is not None and isinstance(result, dict):
                    vision_cache[cache_key] = dict(result)
            fig_state = str(result.get("state") or "unclear")
            fig_value = result.get("proposed_value")
            fig_value_text = _coerce_text_value(fig_value, joiner="; ")
            fig_rationale = result.get("rationale")
            fig_description = result.get("figure_description", "")
            fig_numeric_form = _normalize_numeric_value_form(result.get("numeric_value_form"), field_type)
            promoted_unclear_value = bool(fig_state == "unclear" and fig_value_text)
            if attempt_diagnostics is not None:
                attempt_diagnostics.append(
                    {
                        "figure_id": fig_id,
                        "attempted": not cache_hit,
                        "cache_hit": cache_hit,
                        "succeeded": True,
                        "failure_reason": None,
                        "image_source": image_selection.image_source,
                        "image_path": image_selection.image_path,
                        "crop_quality": image_selection.crop_quality,
                        "fallback_reason": image_selection.fallback_reason,
                        "result_state": fig_state,
                        "result_value_present": bool(fig_value_text),
                        "result_value_preview": fig_value_text[:120] if fig_value_text else None,
                        "promoted_unclear_value": promoted_unclear_value,
                    }
                )

            if not fig_value_text:
                if attempt_diagnostics is not None and attempt_diagnostics:
                    attempt_diagnostics[-1]["dropped_reason"] = "missing_proposed_value"
                continue  # This figure doesn't support the field
            if fig_state == "unclear" and not promoted_unclear_value:
                if attempt_diagnostics is not None and attempt_diagnostics:
                    attempt_diagnostics[-1]["dropped_reason"] = "unclear_without_value"
                continue  # This figure doesn't support the field
            hit_state = "inferred" if promoted_unclear_value else (fig_state if fig_state in {"found", "inferred"} else "inferred")

            figure_source_type = (
                EvidenceSourceType.caption_grounded_figure_evidence
                if result.get("caption_relevant")
                else EvidenceSourceType.visual_interpretation_figure_evidence
            )
            ev_id = generate_evidence_id(proposal_id)
            ev = EvidenceRecord(
                evidence_id=ev_id,
                run_id=run_id,
                proposal_id=proposal_id,
                pdf_id=pdf_id,
                source_type=figure_source_type,
                quote_text=_sanitize_figure_quote_text(fig_description, caption),
                page_number=figure.get("page_number"),
                caption_text=caption or None,
                figure_ref=fig_id,
                crop_path=figure.get("crop_path"),
                full_page_path=figure.get("full_page_path"),
                reasoning=fig_rationale,
                anchor_confidence=0.7,
                evidence_rank=99,
                is_primary=False,
                is_figure_derived=True,
                vision_context_bundle={
                    "caption_text": caption or None,
                    "nearby_text": nearby_text,
                    "retrieved_context_snippets": candidate.retrieved_context_snippets,
                    "figure_reference_snippets": candidate.matched_reference_snippets,
                    "section_context": candidate.section_context,
                },
                vision_trigger_reasons=list(trigger_reasons or []),
                shortlist_metadata={
                    "figure_id": fig_id,
                    "total_score": candidate.total_score,
                    "caption_score": candidate.caption_score,
                    "reference_score": candidate.reference_score,
                    "nearby_context_score": candidate.nearby_context_score,
                    "confidence": candidate.confidence,
                    "rationale": candidate.rationale,
                },
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            figure_hits.append(
                FigureReviewHit(
                    proposed_value=fig_value_text,
                    state=hit_state,
                    rationale=fig_rationale,
                    numeric_value_form=fig_numeric_form,
                    evidence=ev,
                    warning_flags=(["vision_state_unclear_with_value"] if promoted_unclear_value else []),
                )
            )
            if attempt_diagnostics is not None and attempt_diagnostics:
                attempt_diagnostics[-1]["accepted_as_hit"] = True
        except Exception as exc:
            if attempt_diagnostics is not None:
                attempt_diagnostics.append(
                    {
                        "figure_id": fig_id,
                        "attempted": True,
                        "succeeded": False,
                        "failure_reason": type(exc).__name__,
                        "failure_message": str(exc)[:240],
                        "image_source": image_selection.image_source,
                        "image_path": image_selection.image_path,
                        "crop_quality": image_selection.crop_quality,
                        "fallback_reason": image_selection.fallback_reason,
                    }
                )
            # Single figure failure does not abort the rest (T052)
            continue

    return figure_hits


def _find_nearby_text(figure_id: str, doc_dict: dict, window: int = 2) -> Optional[str]:
    """Find text blocks near a figure (by reading_order proximity)."""
    figures = {f.get("figure_id"): f for f in doc_dict.get("figures", [])}
    fig = figures.get(figure_id)
    if not fig:
        return None

    blocks = sorted(doc_dict.get("blocks", []), key=lambda b: b.get("reading_order", 0))
    # Find block closest in reading order to the figure's page
    fig_page = fig.get("page_number", 1)
    page_blocks = [b for b in blocks if b.get("page_number") == fig_page]
    if not page_blocks:
        return None
    # Return text of last few blocks on that page as nearby context
    nearby = page_blocks[-window:]
    return " ".join(b.get("text", "") for b in nearby)[:500]


def _looks_numeric_column(column_name: str, column_description: str = "") -> bool:
    text = f"{column_name} {column_description}".lower()
    return bool(
        re.search(
            r"\b(number|count|max|maximum|min|minimum|mean|median|rate|percent|percentage|"
            r"fraction|ratio|proportion|efficiency|length|size|volume|density|thickness|diameter|"
            r"dose|concentration|temperature|fold|score|value|"
            r"sensitivity|specificity|sample\s+size|n\s*=|years?|months?|days?|hours?)\b",
            text,
        )
    )


def _value_looks_numeric(value: Optional[str]) -> bool:
    if not value:
        return False
    stripped = value.strip()
    return bool(re.match(r"^[~<>≤≥±+-]?\s*\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*%?(?:\s*[a-zA-Zµ/%]+)?$", stripped))


def _has_numeric_conflict_in_quotes(
    quotes: list[dict],
    *,
    field_type: Optional[SchemaFieldType] = None,
    column_name: str = "",
    column_description: str = "",
    proposed_value: Optional[str] = None,
) -> bool:
    """Detect genuine numeric conflicts across multiple quotes on numeric-like columns.

    A single quote containing two numbers (e.g. '37 C for 24 h', '[1, 2]', or a year + count)
    is normal scientific prose, not a numeric contradiction. Similarly, non-numeric columns
    should not trigger vision review solely because quotes contain digits.
    """
    if field_type is not None and field_type != SchemaFieldType.number:
        return False
    if field_type is None and (column_name or column_description):
        if not _looks_numeric_column(column_name, column_description) and not _value_looks_numeric(proposed_value):
            return False

    per_quote_numbers: list[set[str]] = []
    for quote in quotes:
        text = str(quote.get("text", "") or "")
        nums = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", text))
        if nums:
            per_quote_numbers.append(nums)
    if len(per_quote_numbers) < 2:
        return False
    # Conflict only if two separate quotes report disjoint numeric values
    first = per_quote_numbers[0]
    return any(nums != first and not nums.issubset(first) and not first.issubset(nums) for nums in per_quote_numbers[1:])


def _retrieval_looks_figure_promising(retrieval: Optional[RetrievalResult]) -> bool:
    if retrieval is None:
        return False
    marker = re.compile(r"\b(fig(?:ure)?\.?\s*\d+|panel\s*[a-z]|chart|plot|graph|image|microscopy)\b", re.IGNORECASE)
    for chunk in retrieval.chunks[:8]:
        text = chunk.display_text or ""
        if chunk.chunk_type in {"caption", "figure"}:
            return True
        if marker.search(text):
            return True
    return False


def _retrieval_has_direct_figure_context(retrieval: Optional[RetrievalResult]) -> bool:
    if retrieval is None:
        return False
    return any(chunk.chunk_type in {"caption", "figure"} for chunk in retrieval.chunks[:8])


def _cell_request_looks_visual(column_name: str, column_description: str) -> bool:
    text = f"{column_name} {column_description}".lower()
    return bool(
        re.search(
            r"\b(figure|fig\.?|panel|plot|chart|graph|diagram|schematic|image|microscopy|"
            r"micrograph|visual|spectrum|diffractogram|chromatogram|gel|map|heatmap|curve|"
            r"photograph|flowchart)\b",
            text,
        )
    )


def _has_usable_quote_payload(quotes: list[dict]) -> bool:
    return any(str(quote.get("text") or "").strip() for quote in quotes)


def should_run_recall_rescue(
    *,
    recall_rescue_enabled: bool,
    rescue_already_used: bool,
    state: str,
    support: Optional[str] = None,
    quotes: Optional[list[dict]] = None,
    retrieval: Optional[RetrievalResult] = None,
    needs_more_evidence: bool = False,
    figure_evidence_count: int = 0,
    text_figure_conflict: bool = False,
    candidate_selection_needs_more_evidence: bool = False,
    per_paper_budget_remaining: Optional[int] = None,
) -> RecallRescueDecision:
    reasons: list[str] = []
    quote_items = quotes or []
    has_quotes = _has_usable_quote_payload(quote_items)
    # Closed-world absence answers (state='inferred', support='inferred_from_evidence',
    # with verbatim governing-section quotes) are intentionally valid inferred_strong
    # proposals and must not trigger uncertainty recovery.
    is_closed_world_inferred_strong = (
        state == "inferred"
        and support == "inferred_from_evidence"
        and has_quotes
        and not needs_more_evidence
    )
    if state == "unclear":
        reasons.append("unclear_state")
    if needs_more_evidence or not has_quotes:
        reasons.append("missing_usable_evidence")
    if support == "weak_evidence" or (
        support == "inferred_from_evidence" and not is_closed_world_inferred_strong
    ):
        reasons.append("weak_or_inferred_evidence")
    if (
        not is_closed_world_inferred_strong
        and _retrieval_looks_figure_promising(retrieval)
        and figure_evidence_count == 0
    ):
        reasons.append("figure_relevant_without_figure_evidence")
    if text_figure_conflict:
        reasons.append("text_figure_conflict")
    if candidate_selection_needs_more_evidence:
        reasons.append("candidate_selection_requested_more_evidence")

    ordered: list[str] = []
    for reason in reasons:
        if reason not in ordered:
            ordered.append(reason)

    if not ordered:
        return RecallRescueDecision(eligible=False, skip_reason="not_needed")
    if rescue_already_used:
        return RecallRescueDecision(eligible=True, trigger_reasons=ordered, skip_reason="already_used")
    if not recall_rescue_enabled:
        return RecallRescueDecision(eligible=True, trigger_reasons=ordered, skip_reason="disabled")
    if per_paper_budget_remaining is not None and per_paper_budget_remaining <= 0:
        return RecallRescueDecision(eligible=True, trigger_reasons=ordered, skip_reason="per_paper_cap_reached")
    return RecallRescueDecision(eligible=True, trigger_reasons=ordered)


def decide_vision_trigger_reasons(
    state: str,
    support: str,
    quotes: list[dict],
    retrieval: Optional[RetrievalResult],
    needs_more_evidence: bool,
    proposed_value: Optional[str],
    column_name: str = "",
    column_description: str = "",
    *,
    field_type: Optional[SchemaFieldType] = None,
    skip_when_strong_text_evidence: bool = True,
) -> list[str]:
    reasons: list[str] = []
    text_unclear = state == "unclear"
    text_weak = support == "weak_evidence" or needs_more_evidence
    text_contradictory = _has_numeric_conflict_in_quotes(
        quotes,
        field_type=field_type,
        column_name=column_name,
        column_description=column_description,
        proposed_value=proposed_value,
    )
    direct_figure_context = _retrieval_has_direct_figure_context(retrieval)
    visual_request = _cell_request_looks_visual(column_name, column_description) and _retrieval_looks_figure_promising(retrieval)
    missing_value = proposed_value is None

    if (
        skip_when_strong_text_evidence
        and state == "found"
        and support == "direct_evidence"
        and not missing_value
        and not needs_more_evidence
        and not visual_request
        and not text_contradictory
    ):
        return []

    if text_unclear:
        reasons.append("text_unclear")
    if text_weak:
        reasons.append("text_weak")
    if text_contradictory:
        reasons.append("text_contradictory")
    if visual_request:
        reasons.append("visual_request")
    if direct_figure_context and (text_unclear or text_weak or text_contradictory or missing_value or visual_request):
        reasons.append("direct_figure_context")
    if missing_value and direct_figure_context:
        reasons.append("figure_rescue_candidate")
    # Stable order + dedupe
    ordered: list[str] = []
    for reason in reasons:
        if reason not in ordered:
            ordered.append(reason)
    return ordered


