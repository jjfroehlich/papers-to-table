"""Proposal state adjudication, evidence recovery, rationale normalization, and diagnostics helpers."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Optional

from ..ids import generate_evidence_id
from ..proposal_semantics import (
    ANCHOR_FALLBACK,
    APPROXIMATE_ANCHOR,
    CALCULATION,
    CELL_NOT_TARGETED,
    CONFLICTING_EVIDENCE,
    INSUFFICIENT_EVIDENCE,
    INVALID_MODEL_OUTPUT,
    PDF_UNMATCHED,
    PROVIDER_ERROR,
    RETRIEVAL_EMPTY,
    build_semantics,
    semantics_from_extraction,
)
from ..prompts import load_prompt_text, render_prompt_template
from ..provider import ProviderAdapter
from ..retrieval import RetrievalResult
from ..schemas import (
    EvidenceSourceType,
    EvidenceStatus,
    NumericValueForm,
    ProposalStatus,
    ReviewBucket,
    SchemaFieldType,
)
from .anchoring import _normalize_for_match, anchor_evidence, resolve_quote_page_number
from .models import EvidenceRecord, FigureReviewHit, RecallRescueDecision, _coerce_text_value
from .prompts import _build_context_block


# ---------------------------------------------------------------------------
# Proposal state adjudication (T058, T058a)
# ---------------------------------------------------------------------------

_ABSTENTION_PHRASES = frozenset({
    "not reported",
    "not stated",
    "not specified",
    "not mentioned",
    "not available",
    "not applicable",
    "not provided",
    "not disclosed",
    "not given",
    "no data",
    "no information",
    "none reported",
    "none stated",
    "none specified",
    "unknown",
    "n/a",
    "na",
    "unclear",
    "cannot be determined",
    "not_found",
    "not found",
})

_PROSE_TOPIC_PREFIXES = (
    "the study ",
    "this study ",
    "the paper ",
    "this paper ",
    "the authors ",
    "the method involves ",
    "the methods involve ",
    "the article ",
    "this article ",
    "according to the ",
    "in this study ",
    "in this paper ",
)


def apply_concise_value_guard(
    proposed_value: Optional[str],
    state: str,
    *,
    field_type: Optional[SchemaFieldType] = None,
    allowed_values: Optional[list[str]] = None,
    is_long_text: bool = False,
    enabled: bool = True,
) -> tuple[Optional[str], str, list[str], bool]:
    """Normalize explicit abstention phrases and flag meta-commentary prose leakage.

    Returns:
        (guarded_value, guarded_state, added_warning_flags, downgrade_to_weak)
    """
    if not enabled or not proposed_value or state in {"unclear", "error", "blocked", "skipped"}:
        return proposed_value, state, [], False

    cleaned = str(proposed_value).strip()
    if not cleaned:
        return None, "unclear", [], False

    norm_lower = re.sub(r"[\s]+", " ", cleaned.lower()).rstrip(".;:!? ")
    allowed_norm = {
        re.sub(r"[\s]+", " ", str(v).strip().lower()).rstrip(".;:!? ")
        for v in (allowed_values or [])
        if str(v).strip()
    }

    # Rule 1: Explicit abstention phrases -> normalize to unclear (unless explicitly allowed)
    if norm_lower in _ABSTENTION_PHRASES and norm_lower not in allowed_norm:
        return None, "unclear", ["abstention_phrase_normalized"], False

    # Rule 2: Sentence-style meta-commentary prose leakage on non-long-text fields
    if not is_long_text:
        word_count = len(cleaned.split())
        if word_count >= 12 and any(norm_lower.startswith(prefix) for prefix in _PROSE_TOPIC_PREFIXES):
            if field_type in {SchemaFieldType.number, SchemaFieldType.boolean, SchemaFieldType.categorical}:
                return None, "unclear", ["prose_value_guard_triggered"], False
            return proposed_value, state, ["prose_value_guard_triggered"], True

    return proposed_value, state, [], False


def adjudicate_state(
    raw_state: str,
    proposed_value: Optional[str],
    quotes: list[dict],
    is_verify_mode: bool = False,
) -> tuple[str, str]:
    """Map raw model state to str + str.

    T058a: prefer unclear over guesses with weak support.
    """
    normalized_value = _coerce_text_value(proposed_value, joiner="; ")
    if not normalized_value:
        return "unclear", "blocked"

    has_any_quote = bool(quotes)

    if raw_state == "found":
        if any(q.get("source_type") == "direct_quote" for q in quotes):
            return "found", "direct_evidence"
        if any(q.get("source_type") != "direct_quote" for q in quotes):
            return "found", "inferred_from_evidence"
        else:
            return "inferred", "inferred_from_evidence"

    elif raw_state == "inferred":
        if has_any_quote:
            return "inferred", "inferred_from_evidence"
        else:
            return "inferred", "weak_evidence"

    else:  # unclear or unknown
        return "unclear", "blocked"


def determine_support_label(
    state: str,
    evidence_records: list[EvidenceRecord],
    proposed_value: Optional[str] = None,
    field_type: Optional[SchemaFieldType] = None,
) -> str:
    if state == "error":
        return "error"
    if state in ("blocked", "skipped", "unclear"):
        return "blocked"
    if any(
        ev.source_type == EvidenceSourceType.direct_quote
        and _quote_directly_supports_value(ev.quote_text, proposed_value, field_type)
        for ev in evidence_records
    ):
        return "direct_evidence"
    if evidence_records:
        return "inferred_from_evidence"
    return "weak_evidence"


def _evidence_status_from_internal_support(
    *,
    state: str,
    support: str,
    evidence_records: list[EvidenceRecord],
    proposed_value: Optional[str],
    reason_codes: list[str],
) -> EvidenceStatus:
    if state == "error" or support == "error":
        return EvidenceStatus.not_applicable
    if state in {"blocked", "skipped"}:
        return EvidenceStatus.not_applicable
    if not evidence_records:
        return EvidenceStatus.no_evidence
    inferred = support == "inferred_from_evidence" or any(
        ev.source_type in {EvidenceSourceType.inferred_reasoning, EvidenceSourceType.calculation}
        for ev in evidence_records
    )
    weak = (
        support == "weak_evidence"
        or INSUFFICIENT_EVIDENCE in reason_codes
        or any(ev.source_type in {EvidenceSourceType.quote_plus_page, EvidenceSourceType.approximate_highlight} for ev in evidence_records)
    )
    if inferred:
        return EvidenceStatus.inferred_weak if weak else EvidenceStatus.inferred_strong
    return EvidenceStatus.direct_weak if weak else EvidenceStatus.direct_strong


def _canonical_semantics_kwargs(
    *,
    state: str,
    support: str,
    proposed_value: Optional[str],
    evidence_records: list[EvidenceRecord],
    reason_codes: list[str],
) -> dict[str, object]:
    evidence_status = _evidence_status_from_internal_support(
        state=state,
        support=support,
        evidence_records=evidence_records,
        proposed_value=proposed_value,
        reason_codes=reason_codes,
    )
    semantics = semantics_from_extraction(
        raw_state=state,
        evidence_status_hint=evidence_status.value,
        proposed_value=proposed_value,
        evidence_count=len(evidence_records),
        reason_codes=reason_codes,
    )
    return {
        "proposal_status": semantics.proposal_status,
        "evidence_status": semantics.evidence_status,
        "review_bucket": semantics.review_bucket,
        "reason_codes": semantics.reason_codes,
    }


def _semantics_fields(
    proposal_status: ProposalStatus | str,
    evidence_status: EvidenceStatus | str,
    reason_codes: list[str] | None = None,
) -> dict[str, object]:
    semantics = build_semantics(proposal_status, evidence_status, reason_codes or [])
    return {
        "proposal_status": semantics.proposal_status,
        "evidence_status": semantics.evidence_status,
        "review_bucket": semantics.review_bucket,
        "reason_codes": semantics.reason_codes,
    }


def _normalize_support_text(text: Optional[str]) -> str:
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKD", text.lower())
    normalized = re.sub(r"[^a-z0-9.%\s-]+", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def _normalize_support_tokens(text: Optional[str]) -> set[str]:
    normalized = _normalize_support_text(text)
    tokens = set()
    for token in normalized.split():
        if len(token) > 3 and token.endswith("s"):
            token = token[:-1]
        tokens.add(token)
    return tokens


def _quote_directly_supports_value(
    quote_text: Optional[str],
    proposed_value: Optional[str],
    field_type: Optional[SchemaFieldType],
) -> bool:
    if not quote_text or not proposed_value:
        return False
    quote_norm = _normalize_support_text(quote_text)
    value_norm = _normalize_support_text(proposed_value)
    if not quote_norm or not value_norm:
        return False
    if value_norm in quote_norm:
        return True

    quote_tokens = _normalize_support_tokens(quote_text)
    value_tokens = _normalize_support_tokens(proposed_value)
    if not value_tokens:
        return False
    overlap = len(quote_tokens & value_tokens) / len(value_tokens)
    # Numeric answers should match all normalized value tokens exactly, while
    # text/categorical answers allow limited phrasing variation once most of the
    # proposed-value tokens are grounded in the quote.
    threshold = 1.0 if field_type == SchemaFieldType.number else 0.66
    return overlap >= threshold


# ---------------------------------------------------------------------------
# Evidence recovery pass (T060)
# ---------------------------------------------------------------------------

async def attempt_evidence_recovery(
    proposal_id: str,
    run_id: str,
    pdf_id: str,
    column_name: str,
    column_description: str,
    retrieval: Optional[RetrievalResult],
    doc_dict: dict,
    provider: ProviderAdapter,
    text_model_id: str,
    caps,  # ProviderCapabilities
    prompt_bundle_name: Optional[str] = None,
    prompt_bundle_path: Optional[str] = None,
) -> Optional[EvidenceRecord]:
    """One narrow recovery pass when initial evidence is missing or unusable.

    T060: single bounded recovery attempt, not a retry loop.
    Asks the model to produce a quote that can be anchored.
    """
    if retrieval is None or not retrieval.chunks:
        return None

    context_passages = "\n".join(
        f"[page {c.page_number}] {c.display_text}" for c in retrieval.chunks[:6]
    )
    recovery_messages = [
        {
            "role": "system",
            "content": load_prompt_text(
                "evidence_recovery_system",
                bundle=prompt_bundle_name,
                bundle_path=prompt_bundle_path,
            ),
        },
        {
            "role": "user",
            "content": render_prompt_template(
                "evidence_recovery_user",
                {
                    "column_name": column_name,
                    "column_description": column_description,
                    "context_passages": context_passages,
                },
                bundle=prompt_bundle_name,
                bundle_path=prompt_bundle_path,
            ),
        },
    ]

    recovery_schema = {
        "type": "object",
        "properties": {
            "quote": {"type": "string"},
            "page": {"type": ["integer", "null"]},
        },
        "required": ["quote", "page"],
    }

    try:
        result = await provider.chat_complete_structured(
            messages=recovery_messages,
            response_schema=recovery_schema,
            model_id=text_model_id,
            max_tokens=256,
        )
        quote_text = _coerce_text_value(result.get("quote"), joiner=" ") or ""
        page_num = result.get("page")
        if not quote_text:
            return None

        source_type, exact_regions, approx_regions, confidence = anchor_evidence(
            quote_text, page_num, doc_dict
        )
        resolved_page = (
            (exact_regions[0].get("page") if exact_regions else None)
            or (approx_regions[0].get("page") if approx_regions else None)
            or resolve_quote_page_number(
                quote_text,
                page_num,
                doc_dict,
                retrieval_chunks=(retrieval.chunks if retrieval else None),
            )
        )

        ev_id = generate_evidence_id(proposal_id)
        return EvidenceRecord(
            evidence_id=ev_id,
            run_id=run_id,
            proposal_id=proposal_id,
            pdf_id=pdf_id,
            source_type=source_type,
            quote_text=quote_text,
            page_number=resolved_page,
            exact_highlight_regions=exact_regions or None,
            approximate_highlight_regions=approx_regions or None,
            anchor_confidence=confidence,
            evidence_rank=99,  # will be re-ranked
            is_primary=False,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
    except Exception:
        return None




# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _proposal_value_for_persistence(
    *,
    proposal_status: ProposalStatus,
    proposed_value: Optional[str],
) -> Optional[str]:
    if proposal_status == ProposalStatus.unresolved and str(proposed_value or "").strip().lower() in {
        "",
        "unclear",
        "no value proposed",
        "not_found",
        "not found",
    }:
        return None
    return proposed_value


def _normalize_rationale(rationale: Optional[str]) -> Optional[str]:
    """Ensure rationale is compact markdown bullets (T053a)."""
    if isinstance(rationale, list):
        bullet_lines = []
        for item in rationale[:3]:
            text = _coerce_text_value(item, joiner=" ")
            if not text:
                continue
            bullet_lines.append(f"- {_ensure_terminal_punctuation(text)}")
        return "\n".join(bullet_lines) or None

    rationale_text = _coerce_text_value(rationale, joiner="\n")
    if not rationale_text:
        return None
    stripped = rationale_text.strip()

    # Some local models serialize an intended JSON list into a markdown string,
    # producing lines such as ``- [.`` and ``- "Sentence.",.``. Recognize
    # that narrow pattern before accepting an already-bulleted rationale.
    raw_lines = [line.strip() for line in stripped.splitlines() if line.strip()]
    has_serialized_list_debris = any(
        re.fullmatch(r"[-*]\s*\[\s*\.?", line)
        or re.search(r'"\s*,\s*\.\s*$', line)
        or (
            re.match(r'^[-*]\s*\["', line)
            and re.search(r",\s*\.\s*$", line)
        )
        for line in raw_lines
    )
    if has_serialized_list_debris:
        cleaned_lines: list[str] = []
        for line in raw_lines:
            value = re.sub(r"^[-*]\s+", "", line).strip()

            # A second observed failure shape places the entire intended list
            # on one markdown line, for example ``- ["First.", "Second."] ,.``.
            # Decode only JSON string literals so a partly malformed list can
            # still be recovered without treating ordinary brackets as syntax.
            if value.startswith("["):
                decoder = json.JSONDecoder()
                cursor = 0
                decoded_items: list[str] = []
                while cursor < len(value):
                    quote_index = value.find('"', cursor)
                    if quote_index < 0:
                        break
                    try:
                        decoded, consumed = decoder.raw_decode(value[quote_index:])
                    except json.JSONDecodeError:
                        cursor = quote_index + 1
                        continue
                    cursor = quote_index + consumed
                    if isinstance(decoded, str) and decoded.strip():
                        decoded_items.append(decoded.strip())

                if decoded_items:
                    for item in decoded_items:
                        # A comma immediately before the model's closing quote
                        # is list punctuation, not useful sentence punctuation.
                        item = item.rstrip().removesuffix(",").rstrip()
                        if item:
                            cleaned_lines.append(f"- {_ensure_terminal_punctuation(item)}")
                        if len(cleaned_lines) == 3:
                            break
                    if len(cleaned_lines) == 3:
                        break
                    continue

            value = re.sub(r"^\[\s*\.?\s*", "", value).strip()
            value = re.sub(r"\s*\]\s*\.?\s*$", "", value).strip()
            if not value:
                continue

            started_with_quote = value.startswith('"')
            if started_with_quote:
                value = value[1:].lstrip()
            # Remove punctuation introduced outside the quoted list item while
            # preserving terminal punctuation that belongs to the sentence.
            value = re.sub(r'"\s*,?\s*\.\s*$', "", value).strip()
            value = re.sub(r",\s*\.\s*$", ".", value).strip()
            if started_with_quote and value.endswith('"'):
                value = value[:-1].rstrip()
            if started_with_quote:
                value = value.removesuffix(",").rstrip()
            if not value:
                continue
            cleaned_lines.append(f"- {_ensure_terminal_punctuation(value)}")
            if len(cleaned_lines) == 3:
                break
        return "\n".join(cleaned_lines) or None

    # Preserve well-formed markdown bullets exactly.
    if stripped.startswith("- ") or stripped.startswith("* "):
        return stripped

    line_items = [line.strip() for line in stripped.splitlines() if line.strip()]
    if len(line_items) > 1:
        return "\n".join(f"- {_ensure_terminal_punctuation(line)}" for line in line_items[:3])

    sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+(?=[A-Z(])", stripped) if item.strip()]
    if not sentences:
        return None
    bullet_lines = [f"- {_ensure_terminal_punctuation(sentence)}" for sentence in sentences[:3]]
    if len(sentences) > 3:
        bullet_lines.append("- ...")
    return "\n".join(bullet_lines)


def _ensure_terminal_punctuation(text: str) -> str:
    value = text.strip()
    if not value:
        return value
    if value[-1] in ".!?":
        return value
    return f"{value}."


def _classify_failure_attribution(
    *,
    state: str,
    proposed_value: Optional[str],
    retrieval: Optional[RetrievalResult],
    doc_dict: dict,
    evidence_records: list[EvidenceRecord],
    provider_mode_str: str,
    metadata_resolution: Optional[object],
    warning_flags: list[str],
) -> Optional[str]:
    if state not in {"unclear", "error", "blocked"}:
        return None
    if metadata_resolution is not None:
        failure_attribution = getattr(metadata_resolution, "failure_attribution", None)
        if isinstance(failure_attribution, str) and failure_attribution:
            return failure_attribution
    if provider_mode_str in {"unavailable", "disabled"}:
        return "contract_invalid"
    if evidence_records:
        return "evidence_ambiguity"
    retrieval_chunks = retrieval.chunks if retrieval is not None else []
    if retrieval is not None and not retrieval_chunks:
        return "retrieval_miss"
    if not str(doc_dict.get("full_text") or "").strip():
        return "parser_gap"
    if "needs_more_evidence" in warning_flags:
        return "evidence_ambiguity"
    if proposed_value:
        return "evidence_ambiguity"
    return "extraction_miss"


def _get_provider_diagnostics_cursor(provider: ProviderAdapter) -> Optional[int]:
    if not any("get_diagnostics_cursor" in cls.__dict__ for cls in type(provider).mro()):
        return None
    getter = getattr(provider, "get_diagnostics_cursor", None)
    if not callable(getter):
        return None
    try:
        value = getter()
    except Exception:
        return None
    if hasattr(value, "__await__"):
        return None
    try:
        return int(value)
    except Exception:
        return None


def _get_provider_diagnostics_since(provider: ProviderAdapter, cursor: Optional[int]) -> list[dict]:
    if cursor is None:
        return []
    if not any("get_diagnostics_since" in cls.__dict__ for cls in type(provider).mro()):
        return []
    getter = getattr(provider, "get_diagnostics_since", None)
    if not callable(getter):
        return []
    try:
        results = getter(cursor)
    except Exception:
        return []
    if hasattr(results, "__await__"):
        return []
    return [dict(item) for item in results or [] if isinstance(item, dict)]


def _summarize_provider_attempts(attempts: list[dict]) -> Optional[dict]:
    if not attempts:
        return None
    request_kinds: dict[str, int] = {}
    outcomes: dict[str, int] = {}
    retry_count = 0
    repair_count = 0
    total_duration_ms = 0.0
    last_error: Optional[dict] = None
    for attempt in attempts:
        request_kind = str(attempt.get("request_kind") or "unknown")
        outcome = str(attempt.get("outcome") or "unknown")
        request_kinds[request_kind] = request_kinds.get(request_kind, 0) + 1
        outcomes[outcome] = outcomes.get(outcome, 0) + 1
        if attempt.get("phase") == "retry":
            retry_count += 1
        details = attempt.get("error_details")
        if isinstance(details, dict) and details.get("degraded_normalization_used"):
            repair_count += 1
        total_duration_ms += float(attempt.get("duration_ms", 0.0) or 0.0)
        if outcome != "success":
            last_error = {
                "request_kind": request_kind,
                "structured_mode": attempt.get("structured_mode"),
                "error_reason": attempt.get("error_reason"),
                "error_message": attempt.get("error_message"),
                "http_status": attempt.get("http_status"),
            }
    return {
        "attempt_count": len(attempts),
        "failure_count": sum(1 for attempt in attempts if str(attempt.get("outcome") or "") != "success"),
        "total_duration_ms": round(total_duration_ms, 3),
        "request_kinds": request_kinds,
        "outcomes": outcomes,
        "retry_count": retry_count,
        "repair_count": repair_count,
        "last_error": last_error,
    }


def _normalized_text_for_match(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _value_mentioned_in_retrieval(text: Optional[str], retrieval: Optional[RetrievalResult]) -> bool:
    normalized = _normalized_text_for_match(text)
    if len(normalized) < 4 or retrieval is None:
        return False
    return any(
        normalized in _normalized_text_for_match((chunk.display_text or "") + " " + (chunk.retrieval_text or ""))
        for chunk in retrieval.chunks
    )


def _parser_gap_signals(doc_dict: dict) -> list[str]:
    signals: list[str] = []
    if doc_dict.get("fallback_used"):
        signals.append("parser_fallback_used")
    if doc_dict.get("ocr_used"):
        signals.append("ocr_used")
    if doc_dict.get("parse_warnings"):
        signals.append("parse_warnings_present")
    return signals


def _build_retrieval_diagnostics(
    *,
    doc_dict: dict,
    retrieval: Optional[RetrievalResult],
    state: str,
    support: str,
    proposed_value: Optional[str],
    quotes: list[dict],
    evidence_records: list[EvidenceRecord],
    needs_more_evidence: bool,
    recall_rescue_used: bool,
    recall_rescue_decision: RecallRescueDecision,
    whole_document_used: bool,
    whole_document_decision: dict[str, object],
    warning_flags: list[str],
) -> dict:
    parser_signals = _parser_gap_signals(doc_dict)
    retrieval_chunks = retrieval.chunks if retrieval is not None else []
    chunk_types = [str(chunk.chunk_type) for chunk in retrieval_chunks[:5]]
    exact_evidence = sum(1 for ev in evidence_records if ev.source_type == EvidenceSourceType.direct_quote)
    approximate_evidence = sum(1 for ev in evidence_records if ev.source_type == EvidenceSourceType.approximate_highlight)
    fallback_evidence = sum(1 for ev in evidence_records if ev.source_type == EvidenceSourceType.quote_plus_page)
    figure_evidence = sum(1 for ev in evidence_records if ev.is_figure_derived)
    quoted_text_present = any(_value_mentioned_in_retrieval(quote.get("text"), retrieval) for quote in quotes)
    proposed_value_present = _value_mentioned_in_retrieval(proposed_value, retrieval)

    signals = list(parser_signals)
    if not retrieval_chunks:
        signals.append("no_retrieval_chunks")
    if recall_rescue_used:
        signals.append("recall_rescue_used")
    if whole_document_used:
        signals.append("whole_document_used")
    if approximate_evidence:
        signals.append("approximate_highlight_only")
    if fallback_evidence:
        signals.append("quote_plus_page_fallback")
    if proposed_value_present:
        signals.append("proposed_value_seen_in_retrieval")
    if quoted_text_present:
        signals.append("quote_seen_in_retrieval")
    if figure_evidence:
        signals.append("figure_evidence_present")

    classification = "not_needed"
    if "provider_error" in warning_flags or state == "error":
        classification = "provider_failure"
    elif state in ("blocked", "skipped"):
        classification = "blocked_upstream"
    elif not retrieval_chunks:
        classification = "parser_source_gap" if parser_signals else "retrieval_miss"
    elif exact_evidence == 0 and (approximate_evidence > 0 or fallback_evidence > 0):
        classification = "evidence_anchoring_gap"
    elif recall_rescue_used or whole_document_used:
        classification = "retrieval_policy_limit"
    elif (state == "unclear" or needs_more_evidence or support == "weak_evidence") and (proposed_value_present or quoted_text_present):
        classification = "reasoning_gap"
    elif state == "unclear" or needs_more_evidence or support == "weak_evidence":
        classification = "retrieval_miss"
    elif parser_signals and exact_evidence == 0:
        classification = "parser_source_gap"

    return {
        "classification": classification,
        "signals": signals,
        "query": retrieval.query if retrieval is not None else None,
        "request_mode": retrieval.request_mode if retrieval is not None else None,
        "retrieval_mode": retrieval.mode if retrieval is not None else None,
        "top_k": retrieval.top_k if retrieval is not None else None,
        "retrieved_chunk_count": len(retrieval_chunks),
        "top_chunk_types": chunk_types,
        "parser_gap_signals": parser_signals,
        "quote_count": len(quotes),
        "exact_evidence_count": exact_evidence,
        "approximate_evidence_count": approximate_evidence,
        "fallback_evidence_count": fallback_evidence,
        "figure_evidence_count": figure_evidence,
        "proposed_value_seen_in_retrieval": proposed_value_present,
        "quoted_text_seen_in_retrieval": quoted_text_present,
        "recall_rescue_eligible": recall_rescue_decision.eligible,
        "recall_rescue_trigger_reasons": list(recall_rescue_decision.trigger_reasons),
        "recall_rescue_skip_reason": recall_rescue_decision.skip_reason,
        "whole_document_eligible": bool(whole_document_decision.get("eligible")),
        "whole_document_skip_reason": whole_document_decision.get("skip_reason"),
    }


def _build_figure_review_diagnostics(
    *,
    triggered: bool,
    trigger_reasons: list[str],
    shortlist_metadata: list[dict],
    figure_review_calls: int,
    figure_review_ms: float,
    figure_hits: list[FigureReviewHit],
    attempt_diagnostics: list[dict],
    ranked_evidence: list[EvidenceRecord],
    figure_rescued_value: bool,
    suppressed_reason: Optional[str] = None,
) -> dict:
    figure_evidence_persisted = sum(1 for ev in ranked_evidence if ev.is_figure_derived)
    useful = figure_evidence_persisted > 0 or figure_rescued_value
    attempted = any(bool(item.get("attempted")) for item in attempt_diagnostics)
    succeeded = any(bool(item.get("succeeded")) for item in attempt_diagnostics)
    failed = any(bool(item.get("attempted")) and not bool(item.get("succeeded")) for item in attempt_diagnostics)
    succeeded_without_hit = sum(
        1
        for item in attempt_diagnostics
        if bool(item.get("succeeded")) and item.get("dropped_reason")
    )
    promoted_unclear_values = sum(1 for item in attempt_diagnostics if bool(item.get("promoted_unclear_value")))
    accepted_hit_count = sum(1 for item in attempt_diagnostics if bool(item.get("accepted_as_hit")))
    value_present_count = sum(1 for item in attempt_diagnostics if bool(item.get("result_value_present")))
    dropped_reason_counts: dict[str, int] = {}
    result_state_counts: dict[str, int] = {}
    for item in attempt_diagnostics:
        result_state = item.get("result_state")
        if result_state:
            key = str(result_state)
            result_state_counts[key] = result_state_counts.get(key, 0) + 1
        dropped_reason = item.get("dropped_reason")
        if dropped_reason:
            key = str(dropped_reason)
            dropped_reason_counts[key] = dropped_reason_counts.get(key, 0) + 1
    failure_reason = next(
        (
            str(item.get("failure_reason"))
            for item in reversed(attempt_diagnostics)
            if item.get("failure_reason")
        ),
        None,
    )
    return {
        "triggered": triggered,
        "attempted": attempted,
        "succeeded": succeeded,
        "failed": failed,
        "suppressed": suppressed_reason is not None,
        "trigger_reasons": list(trigger_reasons),
        "suppressed_reason": suppressed_reason,
        "failure_reason": failure_reason,
        "shortlist_size": len(shortlist_metadata),
        "review_calls": figure_review_calls,
        "review_ms": round(figure_review_ms, 3),
        "hit_count": len(figure_hits),
        "succeeded_without_hit_count": succeeded_without_hit,
        "promoted_unclear_value_count": promoted_unclear_values,
        "accepted_hit_count": accepted_hit_count,
        "value_present_count": value_present_count,
        "dropped_reason_counts": dropped_reason_counts,
        "result_state_counts": result_state_counts,
        "useful": useful,
        "figure_evidence_persisted": figure_evidence_persisted,
        "rescued_value": figure_rescued_value,
        "attempts": attempt_diagnostics[:10],
    }


def _normalize_quotes_payload(value: Any) -> list[dict]:
    if value is None:
        return []
    raw_items = value if isinstance(value, list) else [value]
    normalized: list[dict] = []
    for item in raw_items:
        if isinstance(item, dict):
            quote_text = _coerce_text_value(item.get("text"), joiner=" ")
            if not quote_text:
                continue
            page = item.get("page")
            if isinstance(page, str) and page.strip().isdigit():
                page = int(page.strip())
            normalized.append(
                {
                    "text": quote_text,
                    "page": page,
                    "source_type": _coerce_text_value(item.get("source_type"), joiner="_") or "direct_quote",
                }
            )
        else:
            quote_text = _coerce_text_value(item, joiner=" ")
            if quote_text:
                normalized.append({"text": quote_text, "page": None, "source_type": "direct_quote"})
    return normalized


