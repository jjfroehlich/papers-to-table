"""Per-cell extraction orchestrator (T057)."""

from __future__ import annotations

import pathlib
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Optional

from ..artifacts import hash_json_data
from ..ids import generate_evidence_id, generate_proposal_id
from ..metadata import resolve_metadata_field
from ..proposal_semantics import (
    ANCHOR_FALLBACK,
    APPROXIMATE_ANCHOR,
    CALCULATION,
    CONFLICTING_EVIDENCE,
    INSUFFICIENT_EVIDENCE,
    INVALID_MODEL_OUTPUT,
    PROVIDER_ERROR,
    RETRIEVAL_EMPTY,
    semantics_from_extraction,
)
from ..provider import ProviderAdapter
from ..retrieval import RetrievalResult
from ..schemas import (
    AnswerMode,
    EvidenceSourceType,
    EvidenceStatus,
    NumericValueForm,
    ProposalStatus,
    ReviewBucket,
    SchemaFieldType,
)
from ..style_profiles import StyleProfile
from .adjudication import (
    _build_figure_review_diagnostics,
    _build_retrieval_diagnostics,
    _canonical_semantics_kwargs,
    _classify_failure_attribution,
    _coerce_text_value,
    _evidence_status_from_internal_support,
    _get_provider_diagnostics_cursor,
    _get_provider_diagnostics_since,
    _normalize_quotes_payload,
    _normalize_rationale,
    _proposal_value_for_persistence,
    _quote_directly_supports_value,
    _semantics_fields,
    _summarize_provider_attempts,
    adjudicate_state,
    apply_concise_value_guard,
    attempt_evidence_recovery,
    determine_support_label,
)
from .anchoring import anchor_evidence, rank_evidence, resolve_quote_page_number
from .figures import (
    _candidate_selection_needed,
    _candidate_value_key,
    _cell_request_looks_visual,
    _has_numeric_conflict_in_quotes,
    _has_usable_quote_payload,
    _looks_like_explicit_figure_request,
    _values_match,
    build_figure_shortlist,
    decide_vision_trigger_reasons,
    run_candidate_selection,
    run_figure_planner,
    run_figure_review,
    should_run_recall_rescue,
)
from .models import (
    CandidateAnswer,
    EvidenceRecord,
    FigurePlannerDecision,
    FigureReviewHit,
    ProposalRecord,
    RecallRescueDecision,
)
from .persistence import persist_evidence, persist_proposal
from .prompts import (
    _normalize_numeric_value_form,
    _normalize_text_extraction_result,
    _select_text_extraction_schema,
    build_text_extraction_prompt,
    build_whole_document_context,
    get_prompt_identity,
    is_long_text_field,
    resolve_answer_mode,
)


# ---------------------------------------------------------------------------
# Per-cell extraction orchestrator (T057)
# ---------------------------------------------------------------------------


class _CellExtractor:
    """Phased execution coordinator for a single extract_cell() invocation."""

    def __init__(
        self,
    run_id: str,
    pdf_id: str,
    row_id: str,
    cell_id: str,
    column_name: str,
    column_description: str,
    row_context: dict,
    doc_dict: dict,
    run_dir: pathlib.Path,
    provider: ProviderAdapter,
    text_model_id: str,
    retrieval: Optional[RetrievalResult] = None,
    style_profile: Optional[StyleProfile] = None,
    field_type: Optional[SchemaFieldType] = None,
    allowed_values: Optional[list[str]] = None,
    caps=None,  # ProviderCapabilities
    vision_model_id: Optional[str] = None,
    is_verify_mode: bool = False,
    existing_value: Optional[str] = None,
    recall_rescue_enabled: bool = True,
    whole_document_mode: bool = False,
    whole_document_max_chars: int = 12000,
    provider_mode_str: str = "unknown",
    artifact_context: Optional[dict] = None,
    max_figures_for_review: int = 5,
    max_figure_review_calls_per_cell: Optional[int] = None,
    max_figure_review_retries_per_cell: int = 1,
    figure_planner_enabled: bool = True,
    max_figure_planner_calls_per_cell: int = 1,
    skip_figure_review_when_prompt_only_degraded: bool = False,
    skip_figure_review_when_strong_text_evidence: bool = True,
    candidate_selection_enabled: bool = True,
    max_candidate_selection_calls_per_cell: int = 1,
    rationale_mode: str = "all_proposals",
    row_scope_context: Optional[dict[str, str]] = None,
    answer_mode: Optional[AnswerMode | str] = None,
    concise_value_guard_enabled: bool = True,
    stats_sink: Optional[dict[str, object]] = None,
    retrieval_cache: Optional[dict[tuple[str, str, bool, bool], Any]] = None,
    recall_rescue_max_cells_per_paper: Optional[int] = None,
    recall_rescue_counts_by_pdf: Optional[dict[str, int]] = None,
    figure_vision_cache: Optional[dict[tuple[str, str, str, str, str], dict]] = None,
    ) -> None:
        self.run_id = run_id
        self.pdf_id = pdf_id
        self.row_id = row_id
        self.cell_id = cell_id
        self.column_name = column_name
        self.column_description = column_description
        self.row_context = row_context
        self.doc_dict = doc_dict
        self.run_dir = run_dir
        self.provider = provider
        self.text_model_id = text_model_id
        self.retrieval = retrieval
        self.style_profile = style_profile
        self.field_type = field_type
        self.allowed_values = allowed_values
        self.caps = caps
        self.vision_model_id = vision_model_id
        self.is_verify_mode = is_verify_mode
        self.existing_value = existing_value
        self.recall_rescue_enabled = recall_rescue_enabled
        self.whole_document_mode = whole_document_mode
        self.whole_document_max_chars = whole_document_max_chars
        self.provider_mode_str = provider_mode_str
        self.artifact_context = artifact_context
        self.max_figures_for_review = max_figures_for_review
        self.max_figure_review_calls_per_cell = max_figure_review_calls_per_cell
        self.max_figure_review_retries_per_cell = max_figure_review_retries_per_cell
        self.figure_planner_enabled = figure_planner_enabled
        self.max_figure_planner_calls_per_cell = max_figure_planner_calls_per_cell
        self.skip_figure_review_when_prompt_only_degraded = skip_figure_review_when_prompt_only_degraded
        self.skip_figure_review_when_strong_text_evidence = skip_figure_review_when_strong_text_evidence
        self.candidate_selection_enabled = candidate_selection_enabled
        self.max_candidate_selection_calls_per_cell = max_candidate_selection_calls_per_cell
        self.rationale_mode = rationale_mode
        self.row_scope_context = dict(row_scope_context) if row_scope_context else None
        self.explicit_answer_mode = answer_mode
        self.concise_value_guard_enabled = concise_value_guard_enabled
        self.stats_sink = stats_sink
        self.retrieval_cache = retrieval_cache
        self.recall_rescue_max_cells_per_paper = recall_rescue_max_cells_per_paper
        self.recall_rescue_counts_by_pdf = recall_rescue_counts_by_pdf
        self.figure_vision_cache = figure_vision_cache
        self.proposal_id = generate_proposal_id(self.run_id, self.cell_id)
        self.now = datetime.now(timezone.utc).isoformat()
        if self.field_type is not None and not isinstance(self.field_type, SchemaFieldType):
            try:
                self.field_type = SchemaFieldType(str(self.field_type))
            except ValueError:
                self.field_type = None
        self.artifact_context = self.artifact_context or {}
        self.cell_started = perf_counter()
        self.text_model_ms = 0.0
        self.evidence_anchoring_ms = 0.0
        self.figure_review_ms = 0.0
        self.evidence_recovery_ms = 0.0
        self.recall_rescue_retrieval_ms = 0.0
        self.recall_rescue_retrieval_prep_ms = 0.0
        self.text_model_calls = 0
        self.evidence_anchor_attempts = 0
        self.figure_review_calls = 0
        self.recall_rescue_used = False
        self.whole_document_used = False
        self.recall_rescue_decision = RecallRescueDecision(eligible=False, skip_reason="not_evaluated")
        self.whole_document_decision: dict[str, object] = {
            "eligible": False,
            "used": False,
            "skip_reason": "not_evaluated",
        }
        self.needs_more = False
        self.figure_hits: list[FigureReviewHit] = []
        self.figure_attempts: list[dict] = []
        self.concise_guard_flags: list[str] = []
        self.candidate_selection_calls = 0
        self.candidate_selection_value_changed = False
        self.candidate_answers_payload: Optional[list[dict]] = None
        self.selection_diagnostics: Optional[dict] = None
        self.figure_planner_diagnostics: Optional[dict] = None
        self.provider_diag_cursor = _get_provider_diagnostics_cursor(self.provider)
        self.provider_diag_summary: Optional[dict] = None
        self.retrieval_diag_summary: Optional[dict] = None
        self.figure_review_diag_summary: Optional[dict] = None


        self.run_mode = str(self.artifact_context.get("run_mode") or ("verify" if self.is_verify_mode else "normal"))
        self.prompt_bundle_name = self.artifact_context.get("prompt_bundle_name")
        self.prompt_bundle_path = self.artifact_context.get("prompt_bundle_path")
        self.prompt_version = self.artifact_context.get("prompt_version")
        self.prompt_hash = self.artifact_context.get("prompt_hash")
        self.schema_hash = self.artifact_context.get("schema_hash")
        self.schema_version = self.artifact_context.get("schema_version")
        self.config_hash = self.artifact_context.get("config_hash")
        self.config_snapshot_path = self.artifact_context.get("config_snapshot_path")
        self.parser_identity = self.artifact_context.get("parser_identity")
        self.parser_version = self.artifact_context.get("parser_version")
        self.style_profile_mode = self.artifact_context.get("style_profile_mode")
        self.gold_table_source_reference = self.artifact_context.get("gold_table_source_reference")
        self.gold_table_hash = self.artifact_context.get("gold_table_hash")
        self.gold_table_snapshot_path = self.artifact_context.get("gold_table_snapshot_path")
        self.masked_working_table_path = self.artifact_context.get("masked_working_table_path")
        self.masked_working_table_hash = self.artifact_context.get("masked_working_table_hash")

        self.answer_mode = resolve_answer_mode(
            self.column_name,
            self.column_description,
            field_type=self.field_type,
            explicit_answer_mode=self.explicit_answer_mode,
        )
        self.long_text = self.answer_mode in {AnswerMode.synthesis, AnswerMode.narrative}
        self.response_schema, self.response_schema_profile = _select_text_extraction_schema(self.caps)
        self.metadata_resolution = resolve_metadata_field(self.column_name, self.column_description, self.doc_dict)


    def _finalize_stats(self, proposal: Optional[ProposalRecord] = None) -> None:
        if self.stats_sink is None:
            return
        self.stats_sink.update(
            {
                "response_schema_profile": self.response_schema_profile,
                "cell_total_ms": round((perf_counter() - self.cell_started) * 1000.0, 3),
                "text_model_ms": round(self.text_model_ms, 3),
                "text_model_calls": self.text_model_calls,
                "evidence_anchoring_ms": round(self.evidence_anchoring_ms, 3),
                "evidence_anchor_attempts": self.evidence_anchor_attempts,
                "figure_review_ms": round(self.figure_review_ms, 3),
                "figure_review_calls": self.figure_review_calls,
                "evidence_recovery_ms": round(self.evidence_recovery_ms, 3),
                "recall_rescue_retrieval_ms": round(self.recall_rescue_retrieval_ms, 3),
                "recall_rescue_retrieval_prep_ms": round(self.recall_rescue_retrieval_prep_ms, 3),
                "recall_rescue_used": self.recall_rescue_used,
                "whole_document_used": self.whole_document_used,
                "recall_rescue_eligible": self.recall_rescue_decision.eligible,
                "recall_rescue_trigger_reasons": list(self.recall_rescue_decision.trigger_reasons),
                "recall_rescue_skip_reason": self.recall_rescue_decision.skip_reason,
                "whole_document_eligible": bool(self.whole_document_decision.get("eligible")),
                "whole_document_skip_reason": self.whole_document_decision.get("skip_reason"),
                "needs_more_evidence": self.needs_more,
                "figure_hits_count": len(self.figure_hits),
                "figure_review_attempted": any(bool(item.get("attempted")) for item in self.figure_attempts),
                "figure_review_succeeded": any(bool(item.get("succeeded")) for item in self.figure_attempts),
                "figure_review_failed": any(bool(item.get("attempted")) and not bool(item.get("succeeded")) for item in self.figure_attempts),
                "candidate_selection_calls": self.candidate_selection_calls,
                "candidate_selection_value_changed": self.candidate_selection_value_changed,
                "selection_diagnostics": self.selection_diagnostics,
                "provider_diagnostics": self.provider_diag_summary,
                "retrieval_diagnostics": self.retrieval_diag_summary,
                "figure_review_diagnostics": self.figure_review_diag_summary,
                "figure_planner_diagnostics": self.figure_planner_diagnostics,
            }
        )
        if proposal is not None:
            self.stats_sink["proposal_status"] = proposal.proposal_status.value
            self.stats_sink["evidence_status"] = proposal.evidence_status.value
            self.stats_sink["review_bucket"] = proposal.review_bucket.value
            self.stats_sink["reason_codes"] = list(proposal.reason_codes)
            self.stats_sink["warning_flags"] = list(proposal.warning_flags)
            self.stats_sink["figure_review_triggered"] = bool((proposal.figure_review_diagnostics or {}).get("triggered"))
            self.stats_sink["figure_review_useful"] = bool((proposal.figure_review_diagnostics or {}).get("useful"))
            self.stats_sink["figure_review_rescued"] = bool((proposal.figure_review_diagnostics or {}).get("rescued_value"))

    def _try_resolve_metadata(self) -> Optional[ProposalRecord]:
        if self.metadata_resolution is not None and self.metadata_resolution.state == "found":
            metadata_evidence_ids: list[str] = []
            evidence_rank = 1
            if self.metadata_resolution.quote_text:
                evidence_id = generate_evidence_id(self.proposal_id)
                evidence = EvidenceRecord(
                    evidence_id=evidence_id,
                    run_id=self.run_id,
                    proposal_id=self.proposal_id,
                    pdf_id=self.pdf_id,
                    source_type=(
                        EvidenceSourceType.direct_quote
                        if self.metadata_resolution.source_type == "direct_quote"
                        else EvidenceSourceType.quote_plus_page
                    ),
                    quote_text=self.metadata_resolution.quote_text,
                    page_number=self.metadata_resolution.page_number,
                    anchor_confidence=1.0 if self.metadata_resolution.source_type == "direct_quote" else 0.6,
                    evidence_rank=evidence_rank,
                    is_primary=True,
                    run_mode=self.run_mode,
                    prompt_version=self.prompt_version,
                    prompt_hash=self.prompt_hash,
                    schema_hash=self.schema_hash,
                    schema_version=self.schema_version,
                    config_hash=self.config_hash,
                    config_snapshot_path=self.config_snapshot_path,
                    parser_identity=self.parser_identity,
                    parser_version=self.parser_version,
                    text_model_id=self.text_model_id,
                    vision_model_id=self.vision_model_id,
                    created_at=datetime.now(timezone.utc).isoformat(),
                )
                persist_evidence(self.run_dir, evidence)
                metadata_evidence_ids.append(evidence_id)

            self.proposal = ProposalRecord(
                proposal_id=self.proposal_id,
                run_id=self.run_id,
                pdf_id=self.pdf_id,
                row_id=self.row_id,
                column_name=self.column_name,
                cell_id=self.cell_id,
                **_semantics_fields(ProposalStatus.value_proposed, EvidenceStatus.direct_strong, []),
                proposed_value=self.metadata_resolution.proposed_value,
                rationale=_normalize_rationale(
                    f"Resolved from parser-first {self.metadata_resolution.field_kind} metadata before retrieval/model extraction."
                ),
                primary_evidence_id=metadata_evidence_ids[0] if metadata_evidence_ids else None,
                ordered_supporting_evidence_ids=[],
                evidence_ids=metadata_evidence_ids,
                warning_flags=[],
                needs_more_evidence=False,
                is_verify_mode=self.is_verify_mode,
                existing_value=self.existing_value,
                field_type=self.field_type,
                allowed_values=self.allowed_values,
                provider_mode=self.provider_mode_str,
                run_mode=self.run_mode,
                prompt_version=self.prompt_version,
                prompt_hash=self.prompt_hash,
                schema_hash=self.schema_hash,
                schema_version=self.schema_version,
                config_hash=self.config_hash,
                config_snapshot_path=self.config_snapshot_path,
                parser_identity=self.parser_identity,
                parser_version=self.parser_version,
                text_model_id=self.text_model_id,
                vision_model_id=self.vision_model_id,
                gold_table_source_reference=self.gold_table_source_reference,
                gold_table_hash=self.gold_table_hash,
                gold_table_snapshot_path=self.gold_table_snapshot_path,
                masked_working_table_path=self.masked_working_table_path,
                masked_working_table_hash=self.masked_working_table_hash,
                provider_diagnostics=None,
                retrieval_diagnostics={
                    "metadata_front_matter": True,
                    "metadata_source": self.metadata_resolution.source,
                },
                extraction_lane=self.metadata_resolution.extraction_lane,
                failure_attribution=None,
                fallback_reasons=[],
                metadata_diagnostics=self.metadata_resolution.diagnostics,
                style_profile_mode=self.style_profile_mode,
                created_at=self.now,
            )
            persist_proposal(self.run_dir, self.proposal)
            self._finalize_stats(self.proposal)
            return self.proposal

        if self.metadata_resolution is not None and self.metadata_resolution.failure_attribution == "evidence_ambiguity":
            self.proposal = ProposalRecord(
                proposal_id=self.proposal_id,
                run_id=self.run_id,
                pdf_id=self.pdf_id,
                row_id=self.row_id,
                column_name=self.column_name,
                cell_id=self.cell_id,
                **_semantics_fields(ProposalStatus.unresolved, EvidenceStatus.no_evidence, [CONFLICTING_EVIDENCE]),
                proposed_value=None,
                rationale=_normalize_rationale(
                    "Parser-first metadata/front-matter inspection found conflicting candidates, so the cell stayed unclear."
                ),
                evidence_ids=[],
                warning_flags=["metadata_ambiguity"],
                needs_more_evidence=False,
                is_verify_mode=self.is_verify_mode,
                existing_value=self.existing_value,
                field_type=self.field_type,
                allowed_values=self.allowed_values,
                provider_mode=self.provider_mode_str,
                run_mode=self.run_mode,
                prompt_version=self.prompt_version,
                prompt_hash=self.prompt_hash,
                schema_hash=self.schema_hash,
                schema_version=self.schema_version,
                config_hash=self.config_hash,
                config_snapshot_path=self.config_snapshot_path,
                parser_identity=self.parser_identity,
                parser_version=self.parser_version,
                text_model_id=self.text_model_id,
                vision_model_id=self.vision_model_id,
                gold_table_source_reference=self.gold_table_source_reference,
                gold_table_hash=self.gold_table_hash,
                gold_table_snapshot_path=self.gold_table_snapshot_path,
                masked_working_table_path=self.masked_working_table_path,
                masked_working_table_hash=self.masked_working_table_hash,
                extraction_lane=self.metadata_resolution.extraction_lane,
                failure_attribution=self.metadata_resolution.failure_attribution,
                fallback_reasons=list(self.metadata_resolution.fallback_reasons),
                metadata_diagnostics=self.metadata_resolution.diagnostics,
                style_profile_mode=self.style_profile_mode,
                created_at=self.now,
            )
            persist_proposal(self.run_dir, self.proposal)
            self._finalize_stats(self.proposal)
            return self.proposal

        return None

    async def _run_text_and_rescue_passes(self) -> Optional[ProposalRecord]:
        # Build extraction prompt (T053, T057a)
        messages = build_text_extraction_prompt(
            column_name=self.column_name,
            column_description=self.column_description,
            row_context=self.row_context,
            retrieval=self.retrieval,
            style_profile=self.style_profile,
            field_type=self.field_type,
            allowed_values=self.allowed_values,
            is_verify_mode=self.is_verify_mode,
            existing_value=self.existing_value,
            is_long_text=self.long_text,
            answer_mode=self.answer_mode,
            rationale_mode=self.rationale_mode,
            row_scope_context=self.row_scope_context,
            prompt_bundle_name=self.prompt_bundle_name,
            prompt_bundle_path=self.prompt_bundle_path,
        )

        # T057a: long text fields get more tokens
        max_tokens = 4096 if self.long_text else 2048

        try:
            request_started = perf_counter()
            raw_result = await self.provider.chat_complete_structured(
                messages=messages,
                response_schema=self.response_schema,
                model_id=self.text_model_id,
                max_tokens=max_tokens,
            )
            self.text_model_ms += (perf_counter() - request_started) * 1000.0
            self.text_model_calls += 1
        except Exception as e:
            # Hard provider error — record error proposal
            self.provider_diag_summary = _summarize_provider_attempts(
                _get_provider_diagnostics_since(self.provider, self.provider_diag_cursor)
            )
            self.proposal = ProposalRecord(
                proposal_id=self.proposal_id,
                run_id=self.run_id,
                pdf_id=self.pdf_id,
                row_id=self.row_id,
                column_name=self.column_name,
                cell_id=self.cell_id,
                **_semantics_fields(ProposalStatus.error, EvidenceStatus.not_applicable, [PROVIDER_ERROR]),
                proposed_value=None,
                rationale=f"Provider error: {e}",
                evidence_ids=[],
                warning_flags=["provider_error"],
                provider_mode=self.provider_mode_str,
                is_verify_mode=self.is_verify_mode,
                existing_value=self.existing_value,
                run_mode=self.run_mode,
                prompt_version=self.prompt_version,
                prompt_hash=self.prompt_hash,
                schema_hash=self.schema_hash,
                schema_version=self.schema_version,
                config_hash=self.config_hash,
                config_snapshot_path=self.config_snapshot_path,
                parser_identity=self.parser_identity,
                parser_version=self.parser_version,
                text_model_id=self.text_model_id,
                vision_model_id=self.vision_model_id,
                gold_table_source_reference=self.gold_table_source_reference,
                gold_table_hash=self.gold_table_hash,
                gold_table_snapshot_path=self.gold_table_snapshot_path,
                masked_working_table_path=self.masked_working_table_path,
                masked_working_table_hash=self.masked_working_table_hash,
                provider_diagnostics=self.provider_diag_summary,
                extraction_lane=(self.metadata_resolution.extraction_lane if self.metadata_resolution is not None else "content"),
                failure_attribution="extraction_miss",
                fallback_reasons=(list(self.metadata_resolution.fallback_reasons) if self.metadata_resolution is not None else []),
                metadata_diagnostics=(self.metadata_resolution.diagnostics if self.metadata_resolution is not None else None),
                style_profile_mode=self.style_profile_mode,
                created_at=self.now,
            )
            persist_proposal(self.run_dir, self.proposal)
            self._finalize_stats(self.proposal)
            return self.proposal

        self.first_pass_result = _normalize_text_extraction_result(raw_result, self.response_schema_profile)
        self.first_pass_value = _coerce_text_value(self.first_pass_result.get("proposed_value"), joiner="; ")
        first_pass_quotes = _normalize_quotes_payload(self.first_pass_result.get("quotes"))
        first_pass_state, _ = adjudicate_state(
            str(self.first_pass_result.get("state", "unclear") or "unclear"),
            self.first_pass_value,
            first_pass_quotes,
            self.is_verify_mode,
        )
        first_pass_has_direct_quote = any(
            str(quote.get("source_type") or "direct_quote") == "direct_quote"
            and str(quote.get("text") or "").strip()
            for quote in first_pass_quotes
        )
        first_pass_has_inferred_quote = any(
            str(quote.get("source_type") or "") in {"inferred_reasoning", "calculation"}
            and str(quote.get("text") or "").strip()
            for quote in first_pass_quotes
        )
        first_pass_support = (
            "direct_evidence"
            if first_pass_state != "unclear" and first_pass_has_direct_quote
            else "inferred_from_evidence"
            if first_pass_state != "unclear" and first_pass_has_inferred_quote
            else determine_support_label(
                first_pass_state,
                [],
                proposed_value=self.first_pass_value,
                field_type=self.field_type,
            )
        )
        first_pass_needs_more = bool(self.first_pass_value and not _has_usable_quote_payload(first_pass_quotes))
        per_paper_budget_remaining: Optional[int] = None
        if (
            self.recall_rescue_max_cells_per_paper is not None
            and self.recall_rescue_counts_by_pdf is not None
        ):
            used_for_pdf = int(self.recall_rescue_counts_by_pdf.get(self.pdf_id, 0) or 0)
            per_paper_budget_remaining = max(0, self.recall_rescue_max_cells_per_paper - used_for_pdf)
        self.recall_rescue_decision = should_run_recall_rescue(
            recall_rescue_enabled=self.recall_rescue_enabled,
            rescue_already_used=self.recall_rescue_used,
            state=first_pass_state,
            support=first_pass_support,
            quotes=first_pass_quotes,
            retrieval=self.retrieval,
            needs_more_evidence=first_pass_needs_more,
            per_paper_budget_remaining=per_paper_budget_remaining,
        )
        if self.recall_rescue_decision.eligible and self.recall_rescue_decision.skip_reason is None:
            self.recall_rescue_used = True
            if self.recall_rescue_counts_by_pdf is not None:
                self.recall_rescue_counts_by_pdf[self.pdf_id] = (
                    int(self.recall_rescue_counts_by_pdf.get(self.pdf_id, 0) or 0) + 1
                )
            rescue_retrieval = self.retrieval
            if self.retrieval is not None and self.doc_dict:
                from ..retrieval import run_retrieval_for_cell

                rescue_retrieval = run_retrieval_for_cell(
                    run_id=self.run_id,
                    pdf_id=self.pdf_id,
                    column_name=self.column_name,
                    column_description=self.column_description,
                    doc_dict=self.doc_dict,
                    run_dir=self.run_dir,
                    top_k=max((self.retrieval.top_k if self.retrieval else 6) + 6, 18),
                    mode="recall_rescue",
                    rescue_reason=",".join(self.recall_rescue_decision.trigger_reasons) or "evidence_quality",
                    retrieval_cache=self.retrieval_cache,
                    cache_key=self.pdf_id,
                    row_scope_context=self.row_scope_context,
                    row_id=self.row_id,
                    field_type=self.field_type.value if hasattr(self.field_type, "value") else self.field_type,
                    answer_mode=self.answer_mode.value if hasattr(self.answer_mode, "value") else self.answer_mode,
                )
                rescue_stats = rescue_retrieval.stats if isinstance(rescue_retrieval.stats, dict) else {}
                self.recall_rescue_retrieval_ms += float(rescue_stats.get("total_ms", 0.0) or 0.0)
                self.recall_rescue_retrieval_prep_ms += float(rescue_stats.get("chunk_build_ms", 0.0) or 0.0)
                self.recall_rescue_retrieval_prep_ms += float(rescue_stats.get("idf_build_ms", 0.0) or 0.0)
            whole_document_text = None
            self.whole_document_decision = {
                "eligible": bool(self.whole_document_mode),
                "used": False,
                "skip_reason": None,
            }
            if self.whole_document_mode:
                whole_document_text = build_whole_document_context(self.doc_dict, self.whole_document_max_chars)
                self.whole_document_used = whole_document_text is not None
                self.whole_document_decision["used"] = self.whole_document_used
                if not self.whole_document_used:
                    self.whole_document_decision["skip_reason"] = "document_missing_or_exceeds_limit"
            else:
                self.whole_document_decision["skip_reason"] = "disabled"
            rescue_messages = build_text_extraction_prompt(
                column_name=self.column_name,
                column_description=self.column_description,
                row_context=self.row_context,
                retrieval=rescue_retrieval,
                style_profile=self.style_profile,
                field_type=self.field_type,
                allowed_values=self.allowed_values,
                whole_document_text=whole_document_text,
                is_verify_mode=self.is_verify_mode,
                existing_value=self.existing_value,
                is_long_text=self.long_text,
                answer_mode=self.answer_mode,
                rationale_mode=self.rationale_mode,
                row_scope_context=self.row_scope_context,
                prompt_bundle_name=self.prompt_bundle_name,
                prompt_bundle_path=self.prompt_bundle_path,
            )
            try:
                rescue_request_started = perf_counter()
                raw_result = await self.provider.chat_complete_structured(
                    messages=rescue_messages,
                    response_schema=self.response_schema,
                    model_id=self.text_model_id,
                    max_tokens=max_tokens,
                )
                self.text_model_ms += (perf_counter() - rescue_request_started) * 1000.0
                self.text_model_calls += 1
            except Exception as e:
                self.provider_diag_summary = _summarize_provider_attempts(
                    _get_provider_diagnostics_since(self.provider, self.provider_diag_cursor)
                )
                self.proposal = ProposalRecord(
                    proposal_id=self.proposal_id,
                    run_id=self.run_id,
                    pdf_id=self.pdf_id,
                    row_id=self.row_id,
                    column_name=self.column_name,
                    cell_id=self.cell_id,
                    **_semantics_fields(ProposalStatus.error, EvidenceStatus.not_applicable, [INVALID_MODEL_OUTPUT]),
                    proposed_value=None,
                    rationale=f"Provider error: {e}",
                    evidence_ids=[],
                    warning_flags=["provider_error"],
                    provider_mode=self.provider_mode_str,
                    is_verify_mode=self.is_verify_mode,
                    existing_value=self.existing_value,
                    field_type=self.field_type,
                    allowed_values=self.allowed_values,
                    recall_rescue_used=self.recall_rescue_used,
                    whole_document_used=self.whole_document_used,
                    run_mode=self.run_mode,
                    prompt_version=self.prompt_version,
                    prompt_hash=self.prompt_hash,
                    schema_hash=self.schema_hash,
                    schema_version=self.schema_version,
                    config_hash=self.config_hash,
                    config_snapshot_path=self.config_snapshot_path,
                    parser_identity=self.parser_identity,
                    parser_version=self.parser_version,
                    text_model_id=self.text_model_id,
                    vision_model_id=self.vision_model_id,
                    gold_table_source_reference=self.gold_table_source_reference,
                    gold_table_hash=self.gold_table_hash,
                    gold_table_snapshot_path=self.gold_table_snapshot_path,
                    masked_working_table_path=self.masked_working_table_path,
                    masked_working_table_hash=self.masked_working_table_hash,
                    provider_diagnostics=self.provider_diag_summary,
                    extraction_lane=(self.metadata_resolution.extraction_lane if self.metadata_resolution is not None else "content"),
                    failure_attribution="extraction_miss",
                    fallback_reasons=(list(self.metadata_resolution.fallback_reasons) if self.metadata_resolution is not None else []),
                    metadata_diagnostics=(self.metadata_resolution.diagnostics if self.metadata_resolution is not None else None),
                    style_profile_mode=self.style_profile_mode,
                    created_at=self.now,
                )
                persist_proposal(self.run_dir, self.proposal)
                self._finalize_stats(self.proposal)
                return self.proposal
        elif self.recall_rescue_decision.eligible and self.recall_rescue_decision.skip_reason == "disabled":
            self.whole_document_decision = {"eligible": bool(self.whole_document_mode), "used": False, "skip_reason": "recall_rescue_skipped"}

        # Parse and adjudicate result (T058)
        normalized_result = _normalize_text_extraction_result(raw_result, self.response_schema_profile)
        self.raw_state = str(normalized_result.get("state", "unclear") or "unclear")
        self.proposed_value = _coerce_text_value(normalized_result.get("proposed_value"), joiner="; ")
        self.rationale = _coerce_text_value(normalized_result.get("rationale"), joiner="\n")
        self.calculation = _coerce_text_value(normalized_result.get("calculation"), joiner="\n")
        self.numeric_value_form = _normalize_numeric_value_form(
            normalized_result.get("numeric_value_form"),
            self.field_type,
        )
        self.quotes = _normalize_quotes_payload(normalized_result.get("quotes"))

        return None

    async def _anchor_and_recover_evidence(self) -> None:
        # T053a: ensure rationale is compact bullets
        self.rationale = _normalize_rationale(self.rationale)

        self.state, _ = adjudicate_state(self.raw_state, self.proposed_value, self.quotes, self.is_verify_mode)

        # Build evidence records from quotes (T059)
        self.evidence_records: list[EvidenceRecord] = []

        for q in self.quotes:
            quote_text = _coerce_text_value(q.get("text"), joiner=" ") or ""
            page_num = q.get("page")
            raw_source_type = q.get("source_type", "direct_quote")

            if not quote_text:
                continue

            # For inferred_reasoning and calculation, preserve inferred/calculation source_type
            # while still computing PDF highlight regions when the quote appears verbatim (T059).
            if raw_source_type in ("inferred_reasoning", "calculation"):
                ev_source = (
                    EvidenceSourceType.inferred_reasoning
                    if raw_source_type == "inferred_reasoning"
                    else EvidenceSourceType.calculation
                )
                anchor_started = perf_counter()
                _, exact_regions, approx_regions, confidence = anchor_evidence(
                    quote_text, page_num, self.doc_dict
                )
                self.evidence_anchoring_ms += (perf_counter() - anchor_started) * 1000.0
                self.evidence_anchor_attempts += 1
                resolved_page = (
                    (exact_regions[0].get("page") if exact_regions else None)
                    or (approx_regions[0].get("page") if approx_regions else None)
                    or resolve_quote_page_number(
                        quote_text,
                        page_num,
                        self.doc_dict,
                        retrieval_chunks=(self.retrieval.chunks if self.retrieval else None),
                    )
                )
                ev_id = generate_evidence_id(self.proposal_id)
                ev = EvidenceRecord(
                    evidence_id=ev_id,
                    run_id=self.run_id,
                    proposal_id=self.proposal_id,
                    pdf_id=self.pdf_id,
                    source_type=ev_source,
                    quote_text=quote_text,
                    page_number=resolved_page,
                    exact_highlight_regions=exact_regions or None,
                    approximate_highlight_regions=approx_regions or None,
                    reasoning=self.rationale,
                    anchor_confidence=confidence,
                    evidence_rank=99,
                    is_primary=False,
                    run_mode=self.run_mode,
                    prompt_version=self.prompt_version,
                    prompt_hash=self.prompt_hash,
                    schema_hash=self.schema_hash,
                    schema_version=self.schema_version,
                    config_hash=self.config_hash,
                    config_snapshot_path=self.config_snapshot_path,
                    parser_identity=self.parser_identity,
                    parser_version=self.parser_version,
                    text_model_id=self.text_model_id,
                    vision_model_id=self.vision_model_id,
                    created_at=datetime.now(timezone.utc).isoformat(),
                )
            else:
                # Attempt anchoring (T059)
                anchor_started = perf_counter()
                anchored_type, exact_regions, approx_regions, confidence = anchor_evidence(
                    quote_text, page_num, self.doc_dict
                )
                self.evidence_anchoring_ms += (perf_counter() - anchor_started) * 1000.0
                self.evidence_anchor_attempts += 1
                resolved_page = (
                    (exact_regions[0].get("page") if exact_regions else None)
                    or (approx_regions[0].get("page") if approx_regions else None)
                    or resolve_quote_page_number(
                        quote_text,
                        page_num,
                        self.doc_dict,
                        retrieval_chunks=(self.retrieval.chunks if self.retrieval else None),
                    )
                )
                ev_id = generate_evidence_id(self.proposal_id)
                ev = EvidenceRecord(
                    evidence_id=ev_id,
                    run_id=self.run_id,
                    proposal_id=self.proposal_id,
                    pdf_id=self.pdf_id,
                    source_type=anchored_type,
                    quote_text=quote_text,
                    page_number=resolved_page,
                    exact_highlight_regions=exact_regions or None,
                    approximate_highlight_regions=approx_regions or None,
                    anchor_confidence=confidence,
                    evidence_rank=99,
                    is_primary=False,
                    run_mode=self.run_mode,
                    prompt_version=self.prompt_version,
                    prompt_hash=self.prompt_hash,
                    schema_hash=self.schema_hash,
                    schema_version=self.schema_version,
                    config_hash=self.config_hash,
                    config_snapshot_path=self.config_snapshot_path,
                    parser_identity=self.parser_identity,
                    parser_version=self.parser_version,
                    text_model_id=self.text_model_id,
                    vision_model_id=self.vision_model_id,
                    created_at=datetime.now(timezone.utc).isoformat(),
                )

            self.evidence_records.append(ev)

        # Evidence recovery pass (T060): if no usable evidence, try once
        has_usable_evidence = any(
            ev.source_type not in (EvidenceSourceType.quote_plus_page,)
            or ev.quote_text
            for ev in self.evidence_records
        )
        self.needs_more = not has_usable_evidence and self.state != "unclear"

        if self.needs_more and self.proposed_value:
            recovery_started = perf_counter()
            recovery_ev = await attempt_evidence_recovery(
                proposal_id=self.proposal_id,
                run_id=self.run_id,
                pdf_id=self.pdf_id,
                column_name=self.column_name,
                column_description=self.column_description,
                retrieval=self.retrieval,
                doc_dict=self.doc_dict,
                provider=self.provider,
                text_model_id=self.text_model_id,
                caps=self.caps,
                prompt_bundle_name=self.prompt_bundle_name,
                prompt_bundle_path=self.prompt_bundle_path,
            )
            recovery_elapsed_ms = (perf_counter() - recovery_started) * 1000.0
            self.evidence_recovery_ms += recovery_elapsed_ms
            self.text_model_ms += recovery_elapsed_ms
            self.text_model_calls += 1
            if recovery_ev:
                self.evidence_records.append(recovery_ev)
                self.needs_more = False


    async def _run_figure_review(self) -> None:
        # Proactive figure review (T062): when vision model configured
        preliminary_support = determine_support_label(
            self.state,
            self.evidence_records,
            proposed_value=self.proposed_value,
            field_type=self.field_type,
        )
        self.vision_trigger_reasons = decide_vision_trigger_reasons(
            state=self.state,
            support=preliminary_support,
            quotes=self.quotes,
            retrieval=self.retrieval,
            needs_more_evidence=self.needs_more,
            proposed_value=self.proposed_value,
            column_name=self.column_name,
            column_description=self.column_description,
            field_type=self.field_type,
            skip_when_strong_text_evidence=self.skip_figure_review_when_strong_text_evidence,
        )
        self.figure_review_suppressed_reason: Optional[str] = None
        self.figure_review_triggered = bool(self.doc_dict.get("figures") and self.vision_trigger_reasons)
        if (
            self.doc_dict.get("figures")
            and not self.vision_trigger_reasons
            and self.skip_figure_review_when_strong_text_evidence
            and self.state == "found"
            and preliminary_support == "direct_evidence"
            and self.proposed_value is not None
        ):
            self.figure_review_suppressed_reason = "strong_direct_text_evidence"
        should_run_vision = bool(self.vision_model_id and self.figure_review_triggered)
        if self.figure_review_triggered and not self.vision_model_id:
            self.figure_review_suppressed_reason = "vision_not_configured"
        if (
            should_run_vision
            and self.skip_figure_review_when_prompt_only_degraded
            and getattr(self.caps, "vision_structured_output_mode", None) == "none"
        ):
            should_run_vision = False
            self.figure_review_suppressed_reason = "prompt_only_provider_mode"

        self.shortlist_metadata: list[dict] = []
        if should_run_vision:
            shortlist_preview = build_figure_shortlist(
                figures=self.doc_dict.get("figures", []),
                column_name=self.column_name,
                column_description=self.column_description,
                retrieval=self.retrieval,
                doc_dict=self.doc_dict,
                max_figures=self.max_figures_for_review,
            )
            self.shortlist_metadata = [
                {
                    "figure_id": str(item.figure.get("figure_id", "unknown")),
                    "score": item.total_score,
                    "confidence": item.confidence,
                    "rationale": item.rationale,
                }
                for item in shortlist_preview
            ]

        if should_run_vision:
            self.figure_planner_diagnostics = {}
            try:
                figure_review_started = perf_counter()
                self.figure_hits = await run_figure_review(
                    proposal_id=self.proposal_id,
                    run_id=self.run_id,
                    pdf_id=self.pdf_id,
                    column_name=self.column_name,
                    column_description=self.column_description,
                    doc_dict=self.doc_dict,
                    run_dir=self.run_dir,
                    provider=self.provider,
                    text_model_id=self.text_model_id,
                    vision_model_id=self.vision_model_id,
                    row_context=self.row_context,
                    retrieval=self.retrieval,
                    current_proposed_value=self.proposed_value,
                    current_rationale=self.rationale,
                    field_type=self.field_type,
                    allowed_values=self.allowed_values,
                    trigger_reasons=self.vision_trigger_reasons,
                    max_figures=self.max_figures_for_review,
                    max_calls=self.max_figure_review_calls_per_cell,
                    max_retries=self.max_figure_review_retries_per_cell,
                    planner_enabled=self.figure_planner_enabled,
                    max_planner_calls=self.max_figure_planner_calls_per_cell,
                    planner_diagnostics=self.figure_planner_diagnostics,
                    prompt_bundle_name=self.prompt_bundle_name,
                    prompt_bundle_path=self.prompt_bundle_path,
                    attempt_diagnostics=self.figure_attempts,
                    vision_cache=self.figure_vision_cache,
                )
                self.figure_review_ms += (perf_counter() - figure_review_started) * 1000.0
                self.figure_review_calls += sum(1 for item in self.figure_attempts if bool(item.get("attempted")))
            except Exception as exc:
                self.figure_attempts.append(
                    {
                        "figure_id": None,
                        "attempted": False,
                        "succeeded": False,
                        "failure_reason": type(exc).__name__,
                        "failure_message": str(exc)[:240],
                    }
                )
                pass  # Figure review failure does not abort the proposal

        figure_evidence = [hit.evidence for hit in self.figure_hits]
        for ev in figure_evidence:
            ev.run_mode = self.run_mode
            ev.prompt_version = self.prompt_version
            ev.prompt_hash = self.prompt_hash
            ev.schema_hash = self.schema_hash
            ev.schema_version = self.schema_version
            ev.config_hash = self.config_hash
            ev.config_snapshot_path = self.config_snapshot_path
            ev.parser_identity = self.parser_identity
            ev.parser_version = self.parser_version
            ev.text_model_id = self.text_model_id
            ev.vision_model_id = self.vision_model_id

        all_evidence = self.evidence_records + figure_evidence

        # Rank evidence (T065)
        self.ranked_evidence = rank_evidence(all_evidence)

        # Allow figure evidence to rescue an empty text proposal (T062),
        # guarded against abstention phrases or non-concise prose leakage.
        self.proposed_value_before_figure = self.proposed_value
        if self.figure_hits and not self.proposed_value:
            best_figure_hit = self.figure_hits[0]
            guarded_fig_val, guarded_fig_state, fig_guard_flags, _ = apply_concise_value_guard(
                best_figure_hit.proposed_value,
                "inferred",
                field_type=self.field_type,
                allowed_values=self.allowed_values,
                is_long_text=self.long_text,
                enabled=self.concise_value_guard_enabled,
            )
            if guarded_fig_val and guarded_fig_state != "unclear":
                self.proposed_value = guarded_fig_val
                if self.field_type == SchemaFieldType.number and best_figure_hit.numeric_value_form is not None:
                    self.numeric_value_form = best_figure_hit.numeric_value_form
                if not self.rationale:
                    self.rationale = _normalize_rationale(best_figure_hit.rationale)
                self.state = "inferred"
                self.needs_more = False
            elif fig_guard_flags:
                self.concise_guard_flags.extend(fig_guard_flags)

        self.support = determine_support_label(
            self.state,
            self.ranked_evidence,
            proposed_value=self.proposed_value,
            field_type=self.field_type,
        )


    async def _run_candidate_selection_and_finalize(self) -> ProposalRecord:
        candidate_answers: list[CandidateAnswer] = []
        seen_candidate_keys: set[tuple[str, str]] = set()
        candidate_numeric_forms: dict[str, Optional[NumericValueForm]] = {}

        def add_candidate(
            *,
            value: Optional[str],
            candidate_state: str,
            source: str,
            evidence_ids: list[str],
            rationale_text: Optional[str],
            warning_flags_for_candidate: Optional[list[str]] = None,
            numeric_form: Optional[NumericValueForm] = None,
        ) -> None:
            candidate_value = _coerce_text_value(value, joiner="; ")
            if not candidate_value:
                return
            key = (source, _candidate_value_key(candidate_value))
            if key in seen_candidate_keys:
                return
            seen_candidate_keys.add(key)
            candidate_id = f"cand_{len(candidate_answers) + 1}"
            candidate_answers.append(
                CandidateAnswer(
                    candidate_id=candidate_id,
                    value=candidate_value,
                    candidate_status=candidate_state if candidate_state in {"found", "inferred", "unclear"} else "unclear",
                    source=source,
                    evidence_ids=list(evidence_ids),
                    confidence_rationale=_normalize_rationale(rationale_text),
                    warning_flags=list(warning_flags_for_candidate or []),
                )
            )
            candidate_numeric_forms[candidate_id] = numeric_form

        first_pass_candidate_state = str(self.first_pass_result.get("state", "unclear") or "unclear")
        add_candidate(
            value=self.first_pass_value,
            candidate_state=first_pass_candidate_state,
            source="first_pass_text",
            evidence_ids=[] if self.recall_rescue_used else [ev.evidence_id for ev in self.evidence_records],
            rationale_text=_coerce_text_value(self.first_pass_result.get("rationale"), joiner="\n"),
            warning_flags_for_candidate=["first_pass"],
            numeric_form=_normalize_numeric_value_form(self.first_pass_result.get("numeric_value_form"), self.field_type),
        )
        if self.recall_rescue_used:
            add_candidate(
                value=self.proposed_value,
                candidate_state=self.state,
                source="rescued_text",
                evidence_ids=[ev.evidence_id for ev in self.evidence_records],
                rationale_text=self.rationale,
                warning_flags_for_candidate=["recall_rescue_used"],
                numeric_form=self.numeric_value_form,
            )
        if any(ev.source_type == EvidenceSourceType.quote_plus_page for ev in self.evidence_records):
            add_candidate(
                value=self.proposed_value,
                candidate_state=self.state,
                source="evidence_recovery",
                evidence_ids=[ev.evidence_id for ev in self.evidence_records],
                rationale_text=self.rationale,
                warning_flags_for_candidate=["fallback_evidence_used"],
                numeric_form=self.numeric_value_form,
            )
        for hit in self.figure_hits:
            flags = ["figure_derived"]
            flags.extend(hit.warning_flags)
            if self.proposed_value and not _values_match(hit.proposed_value, self.proposed_value):
                flags.append("competing_evidence")
            add_candidate(
                value=hit.proposed_value,
                candidate_state=hit.state,
                source="figure_review",
                evidence_ids=[hit.evidence.evidence_id],
                rationale_text=hit.rationale,
                warning_flags_for_candidate=flags,
                numeric_form=hit.numeric_value_form,
            )

        if (
            self.candidate_selection_enabled
            and self.max_candidate_selection_calls_per_cell > 0
            and candidate_answers
            and _candidate_selection_needed(
                candidates=candidate_answers,
                support=self.support,
                needs_more_evidence=self.needs_more,
                recall_rescue_used=self.recall_rescue_used,
                state=self.state,
            )
        ):
            previous_value = self.proposed_value
            pre_selection_state = self.state
            pre_selection_rationale = self.rationale
            pre_selection_numeric_value_form = self.numeric_value_form
            pre_selection_ranked_evidence = list(self.ranked_evidence)
            try:
                selection_started = perf_counter()
                selection_result = await run_candidate_selection(
                    provider=self.provider,
                    text_model_id=self.text_model_id,
                    column_name=self.column_name,
                    column_description=self.column_description,
                    row_context=self.row_context,
                    candidates=candidate_answers,
                )
                selection_elapsed_ms = (perf_counter() - selection_started) * 1000.0
                self.text_model_ms += selection_elapsed_ms
                self.text_model_calls += 1
                self.candidate_selection_calls += 1
                selected_value = _coerce_text_value(selection_result.get("selected_value"), joiner="; ")
                selected_state_raw = str(selection_result.get("selected_state") or "unclear")
                selected_candidate_id = _coerce_text_value(selection_result.get("selected_candidate_id"), joiner=" ")
                if selected_value:
                    self.proposed_value = selected_value
                elif selected_state_raw == "unclear":
                    self.proposed_value = None
                    self.numeric_value_form = None
                if selected_state_raw in {"found", "inferred", "unclear"}:
                    self.state = str(selected_state_raw)
                selected_candidate = next(
                    (candidate for candidate in candidate_answers if candidate.candidate_id == selected_candidate_id),
                    None,
                )
                conservative_figure_override_blocked = bool(
                    selected_candidate
                    and selected_candidate.source == "figure_review"
                    and previous_value
                    and not _values_match(previous_value, selected_value)
                    and self.support == "direct_evidence"
                    and not _cell_request_looks_visual(self.column_name, self.column_description)
                )
                if selected_candidate and selected_candidate.evidence_ids:
                    selected_ids = set(selected_candidate.evidence_ids)
                    self.ranked_evidence = sorted(
                        self.ranked_evidence,
                        key=lambda ev: (0 if ev.evidence_id in selected_ids else 1, ev.evidence_rank),
                    )
                    selected_numeric_form = candidate_numeric_forms.get(selected_candidate.candidate_id)
                    if selected_numeric_form is not None:
                        self.numeric_value_form = selected_numeric_form
                if selection_result.get("rationale"):
                    self.rationale = _normalize_rationale(selection_result.get("rationale"))
                self.needs_more = bool(selection_result.get("needs_more_evidence"))
                self.candidate_selection_value_changed = _candidate_value_key(previous_value) != _candidate_value_key(self.proposed_value)
                if conservative_figure_override_blocked:
                    self.proposed_value = previous_value
                    self.state = pre_selection_state
                    self.rationale = pre_selection_rationale
                    self.numeric_value_form = pre_selection_numeric_value_form
                    self.ranked_evidence = pre_selection_ranked_evidence
                    self.needs_more = False
                    self.candidate_selection_value_changed = False
                self.selection_diagnostics = {
                    "attempted": True,
                    "succeeded": True,
                    "selected_candidate_id": selected_candidate_id,
                    "rejected_candidate_ids": list(selection_result.get("rejected_candidate_ids") or []),
                    "needs_more_evidence": self.needs_more,
                    "value_changed": self.candidate_selection_value_changed,
                    "figure_override_blocked": conservative_figure_override_blocked,
                }
            except Exception as exc:
                self.selection_diagnostics = {
                    "attempted": True,
                    "succeeded": False,
                    "failure_reason": type(exc).__name__,
                    "failure_message": str(exc)[:240],
                }
        elif candidate_answers:
            self.selection_diagnostics = {
                "attempted": False,
                "succeeded": False,
                "skip_reason": "not_needed_or_disabled",
                "candidate_count": len(candidate_answers),
            }

        self.candidate_answers_payload = [candidate.model_dump(mode="json") for candidate in candidate_answers] or None

        self.support = determine_support_label(
            self.state,
            self.ranked_evidence,
            proposed_value=self.proposed_value,
            field_type=self.field_type,
        )

        if self.support == "weak_evidence" and self.proposed_value:
            self.state = "unclear"
            self.support = "blocked"

        warning_flags = []
        guarded_value, guarded_state, guard_warnings, guard_downgrade_weak = apply_concise_value_guard(
            self.proposed_value,
            self.state,
            field_type=self.field_type,
            allowed_values=self.allowed_values,
            is_long_text=self.long_text,
            enabled=self.concise_value_guard_enabled,
        )
        self.proposed_value = guarded_value
        self.state = guarded_state
        if guarded_state == "unclear":
            self.support = "blocked"
        elif guard_downgrade_weak and self.support in {"direct_evidence", "inferred_from_evidence"}:
            self.support = "weak_evidence"

        for flag in [*self.concise_guard_flags, *(guard_warnings or [])]:
            if flag not in warning_flags:
                warning_flags.append(flag)

        if any(ev.is_figure_derived for ev in self.ranked_evidence):
            warning_flags.append("figure_derived")
        if self.needs_more:
            warning_flags.append("needs_more_evidence")
        if self.recall_rescue_used:
            warning_flags.append("recall_rescue_used")
        if self.whole_document_used:
            warning_flags.append("whole_document_used")
        if self.numeric_value_form == NumericValueForm.approximate:
            warning_flags.append("approximate_value")
        if self.numeric_value_form == NumericValueForm.range:
            warning_flags.append("range_value")

        reason_codes: list[str] = []
        if self.needs_more or self.support == "weak_evidence":
            reason_codes.append(INSUFFICIENT_EVIDENCE)
        if self.calculation:
            reason_codes.append(CALCULATION)
        if any(ev.source_type == EvidenceSourceType.quote_plus_page for ev in self.ranked_evidence):
            reason_codes.append(ANCHOR_FALLBACK)
            warning_flags.append("fallback_evidence_used")
        if any(ev.source_type == EvidenceSourceType.approximate_highlight for ev in self.ranked_evidence):
            reason_codes.append(APPROXIMATE_ANCHOR)
        retrieval_chunks = self.retrieval.chunks if self.retrieval is not None else []
        if not self.ranked_evidence and not retrieval_chunks:
            reason_codes.append(RETRIEVAL_EMPTY)

        fallback_reasons = list(self.metadata_resolution.fallback_reasons) if self.metadata_resolution is not None else []
        failure_attribution = _classify_failure_attribution(
            state=self.state,
            proposed_value=self.proposed_value,
            retrieval=self.retrieval,
            doc_dict=self.doc_dict,
            evidence_records=self.ranked_evidence,
            provider_mode_str=self.provider_mode_str,
            metadata_resolution=self.metadata_resolution,
            warning_flags=warning_flags,
        )

        self.provider_diag_summary = _summarize_provider_attempts(
            _get_provider_diagnostics_since(self.provider, self.provider_diag_cursor)
        )
        self.retrieval_diag_summary = _build_retrieval_diagnostics(
            doc_dict=self.doc_dict,
            retrieval=self.retrieval,
            state=self.state,
            support=self.support,
            proposed_value=self.proposed_value,
            quotes=self.quotes,
            evidence_records=self.ranked_evidence,
            needs_more_evidence=self.needs_more,
            recall_rescue_used=self.recall_rescue_used,
            recall_rescue_decision=self.recall_rescue_decision,
            whole_document_used=self.whole_document_used,
            whole_document_decision=self.whole_document_decision,
            warning_flags=warning_flags,
        )
        self.figure_review_diag_summary = _build_figure_review_diagnostics(
            triggered=self.figure_review_triggered,
            trigger_reasons=self.vision_trigger_reasons,
            shortlist_metadata=self.shortlist_metadata,
            figure_review_calls=self.figure_review_calls,
            figure_review_ms=self.figure_review_ms,
            figure_hits=self.figure_hits,
            attempt_diagnostics=self.figure_attempts,
            ranked_evidence=self.ranked_evidence,
            figure_rescued_value=bool(self.figure_hits and not self.proposed_value_before_figure and self.proposed_value),
            suppressed_reason=self.figure_review_suppressed_reason,
        )

        # Persist evidence records
        for ev in self.ranked_evidence:
            persist_evidence(self.run_dir, ev)

        # Build final proposal
        primary_ev_id = self.ranked_evidence[0].evidence_id if self.ranked_evidence else None
        supporting_ids = [ev.evidence_id for ev in self.ranked_evidence[1:]]
        all_ev_ids = [ev.evidence_id for ev in self.ranked_evidence]

        semantic_kwargs = _canonical_semantics_kwargs(
            state=self.state,
            support=self.support,
            proposed_value=self.proposed_value,
            evidence_records=self.ranked_evidence,
            reason_codes=reason_codes,
        )
        persisted_proposed_value = _proposal_value_for_persistence(
            proposal_status=semantic_kwargs["proposal_status"],
            proposed_value=self.proposed_value,
        )

        self.proposal = ProposalRecord(
            proposal_id=self.proposal_id,
            run_id=self.run_id,
            pdf_id=self.pdf_id,
            row_id=self.row_id,
            column_name=self.column_name,
            cell_id=self.cell_id,
            **semantic_kwargs,
            proposed_value=persisted_proposed_value,
            rationale=self.rationale,
            calculation=self.calculation,
            primary_evidence_id=primary_ev_id,
            ordered_supporting_evidence_ids=supporting_ids,
            evidence_ids=all_ev_ids,
            warning_flags=warning_flags,
            needs_more_evidence=self.needs_more,
            is_verify_mode=self.is_verify_mode,
            existing_value=self.existing_value,
            field_type=self.field_type,
            allowed_values=self.allowed_values,
            numeric_value_form=self.numeric_value_form,
            recall_rescue_used=self.recall_rescue_used,
            whole_document_used=self.whole_document_used,
            provider_mode=self.provider_mode_str,
            run_mode=self.run_mode,
            prompt_version=self.prompt_version,
            prompt_hash=self.prompt_hash,
            schema_hash=self.schema_hash,
            schema_version=self.schema_version,
            config_hash=self.config_hash,
            config_snapshot_path=self.config_snapshot_path,
            parser_identity=self.parser_identity,
            parser_version=self.parser_version,
            text_model_id=self.text_model_id,
            vision_model_id=self.vision_model_id,
            gold_table_source_reference=self.gold_table_source_reference,
            gold_table_hash=self.gold_table_hash,
            gold_table_snapshot_path=self.gold_table_snapshot_path,
            masked_working_table_path=self.masked_working_table_path,
            masked_working_table_hash=self.masked_working_table_hash,
            vision_trigger_reasons=self.vision_trigger_reasons,
            vision_shortlist=self.shortlist_metadata or None,
            provider_diagnostics=self.provider_diag_summary,
            retrieval_diagnostics=self.retrieval_diag_summary,
            figure_review_diagnostics=self.figure_review_diag_summary,
            figure_planner_diagnostics=self.figure_planner_diagnostics,
            extraction_lane=(self.metadata_resolution.extraction_lane if self.metadata_resolution is not None else "content"),
            failure_attribution=failure_attribution,
            fallback_reasons=fallback_reasons,
            metadata_diagnostics=(self.metadata_resolution.diagnostics if self.metadata_resolution is not None else None),
            style_profile_mode=self.style_profile_mode,
            candidate_answers=self.candidate_answers_payload,
            selection_diagnostics=self.selection_diagnostics,
            created_at=self.now,
        )

        persist_proposal(self.run_dir, self.proposal)
        self._finalize_stats(self.proposal)
        return self.proposal

    async def run(self) -> ProposalRecord:
        metadata_proposal = self._try_resolve_metadata()
        if metadata_proposal is not None:
            return metadata_proposal
        early_proposal = await self._run_text_and_rescue_passes()
        if early_proposal is not None:
            return early_proposal
        await self._anchor_and_recover_evidence()
        await self._run_figure_review()
        return await self._run_candidate_selection_and_finalize()


async def extract_cell(
    run_id: str,
    pdf_id: str,
    row_id: str,
    cell_id: str,
    column_name: str,
    column_description: str,
    row_context: dict,
    doc_dict: dict,
    run_dir: pathlib.Path,
    provider: ProviderAdapter,
    text_model_id: str,
    retrieval: Optional[RetrievalResult] = None,
    style_profile: Optional[StyleProfile] = None,
    field_type: Optional[SchemaFieldType] = None,
    allowed_values: Optional[list[str]] = None,
    caps=None,  # ProviderCapabilities
    vision_model_id: Optional[str] = None,
    is_verify_mode: bool = False,
    existing_value: Optional[str] = None,
    recall_rescue_enabled: bool = True,
    whole_document_mode: bool = False,
    whole_document_max_chars: int = 12000,
    provider_mode_str: str = "unknown",
    artifact_context: Optional[dict] = None,
    max_figures_for_review: int = 5,
    max_figure_review_calls_per_cell: Optional[int] = None,
    max_figure_review_retries_per_cell: int = 1,
    figure_planner_enabled: bool = True,
    max_figure_planner_calls_per_cell: int = 1,
    skip_figure_review_when_prompt_only_degraded: bool = False,
    skip_figure_review_when_strong_text_evidence: bool = True,
    candidate_selection_enabled: bool = True,
    max_candidate_selection_calls_per_cell: int = 1,
    rationale_mode: str = "all_proposals",
    row_scope_context: Optional[dict[str, str]] = None,
    answer_mode: Optional[AnswerMode | str] = None,
    concise_value_guard_enabled: bool = True,
    stats_sink: Optional[dict[str, object]] = None,
    retrieval_cache: Optional[dict[tuple[str, str, bool, bool], Any]] = None,
    recall_rescue_max_cells_per_paper: Optional[int] = None,
    recall_rescue_counts_by_pdf: Optional[dict[str, int]] = None,
    figure_vision_cache: Optional[dict[tuple[str, str, str, str, str], dict]] = None,
) -> ProposalRecord:
    """Extract one cell value and produce a proposal with evidence.

    T057: orchestrates row context, column def, style profile, retrieval, and provider.
    T058: handles all proposal states.
    T066: verify mode uses the same extraction path.
    """
    extractor = _CellExtractor(
        run_id=run_id,
        pdf_id=pdf_id,
        row_id=row_id,
        cell_id=cell_id,
        column_name=column_name,
        column_description=column_description,
        row_context=row_context,
        doc_dict=doc_dict,
        run_dir=run_dir,
        provider=provider,
        text_model_id=text_model_id,
        retrieval=retrieval,
        style_profile=style_profile,
        field_type=field_type,
        allowed_values=allowed_values,
        caps=caps,
        vision_model_id=vision_model_id,
        is_verify_mode=is_verify_mode,
        existing_value=existing_value,
        recall_rescue_enabled=recall_rescue_enabled,
        whole_document_mode=whole_document_mode,
        whole_document_max_chars=whole_document_max_chars,
        provider_mode_str=provider_mode_str,
        artifact_context=artifact_context,
        max_figures_for_review=max_figures_for_review,
        max_figure_review_calls_per_cell=max_figure_review_calls_per_cell,
        max_figure_review_retries_per_cell=max_figure_review_retries_per_cell,
        figure_planner_enabled=figure_planner_enabled,
        max_figure_planner_calls_per_cell=max_figure_planner_calls_per_cell,
        skip_figure_review_when_prompt_only_degraded=skip_figure_review_when_prompt_only_degraded,
        skip_figure_review_when_strong_text_evidence=skip_figure_review_when_strong_text_evidence,
        candidate_selection_enabled=candidate_selection_enabled,
        max_candidate_selection_calls_per_cell=max_candidate_selection_calls_per_cell,
        rationale_mode=rationale_mode,
        row_scope_context=row_scope_context,
        answer_mode=answer_mode,
        concise_value_guard_enabled=concise_value_guard_enabled,
        stats_sink=stats_sink,
        retrieval_cache=retrieval_cache,
        recall_rescue_max_cells_per_paper=recall_rescue_max_cells_per_paper,
        recall_rescue_counts_by_pdf=recall_rescue_counts_by_pdf,
        figure_vision_cache=figure_vision_cache,
    )
    return await extractor.run()
