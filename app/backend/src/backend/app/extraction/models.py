"""Extraction data models and evidence source-type display mapping."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Optional

from pydantic import BaseModel, Field, model_validator

from ..artifacts import EVIDENCE_RECORD_SCHEMA_VERSION
from ..proposal_semantics import validate_proposal_semantics
from ..schemas import (
    EvidenceSourceType,
    EvidenceStatus,
    NumericValueForm,
    ProposalStatus,
    ReviewBucket,
    SchemaFieldType,
)


def _coerce_text_value(value: Any, joiner: str = "\n") -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        text = value
    elif isinstance(value, list):
        parts = [part for item in value if (part := _coerce_text_value(item, joiner=joiner))]
        text = joiner.join(parts)
    elif isinstance(value, dict):
        if "text" in value:
            return _coerce_text_value(value.get("text"), joiner=joiner)
        text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    else:
        text = str(value)
    stripped = text.strip()
    return stripped or None


# ---------------------------------------------------------------------------
# Evidence record (extended contract for Batch 3)
# ---------------------------------------------------------------------------

class EvidenceRecord(BaseModel):
    evidence_schema_version: str = EVIDENCE_RECORD_SCHEMA_VERSION
    evidence_id: str
    run_id: str
    proposal_id: str
    pdf_id: str
    source_type: EvidenceSourceType
    quote_text: Optional[str] = None
    page_number: Optional[int] = None
    exact_highlight_regions: Optional[list[dict]] = None   # [{x0,y0,x1,y1,page}]
    approximate_highlight_regions: Optional[list[dict]] = None
    figure_ref: Optional[str] = None
    caption_text: Optional[str] = None
    crop_path: Optional[str] = None
    full_page_path: Optional[str] = None
    anchor_confidence: float = 0.0
    evidence_rank: int = 1   # 1 = primary, higher = supporting
    reasoning: Optional[str] = None
    is_primary: bool = False
    is_figure_derived: bool = False
    run_mode: str = "normal"
    prompt_version: Optional[str] = None
    prompt_hash: Optional[str] = None
    schema_hash: Optional[str] = None
    schema_version: Optional[str] = None
    config_hash: Optional[str] = None
    config_snapshot_path: Optional[str] = None
    parser_identity: Optional[str] = None
    parser_version: Optional[str] = None
    text_model_id: Optional[str] = None
    vision_model_id: Optional[str] = None
    vision_context_bundle: Optional[dict] = None
    vision_trigger_reasons: Optional[list[str]] = None
    shortlist_metadata: Optional[dict] = None
    created_at: str


# ---------------------------------------------------------------------------
# Proposal record (extended contract for Batch 3)
# ---------------------------------------------------------------------------

class ProposalRecord(BaseModel):
    proposal_id: str
    run_id: str
    pdf_id: str
    row_id: str
    column_name: str
    cell_id: str
    proposal_status: ProposalStatus
    evidence_status: EvidenceStatus
    review_bucket: ReviewBucket
    reason_codes: list[str] = []
    proposed_value: Optional[str] = None
    rationale: Optional[str] = None
    calculation: Optional[str] = None
    primary_evidence_id: Optional[str] = None
    ordered_supporting_evidence_ids: list[str] = []
    evidence_ids: list[str] = []
    warning_flags: list[str] = []
    needs_more_evidence: bool = False
    is_verify_mode: bool = False
    existing_value: Optional[str] = None   # for verify mode comparison
    field_type: Optional[SchemaFieldType] = None
    allowed_values: Optional[list[str]] = None
    numeric_value_form: Optional[NumericValueForm] = None
    recall_rescue_used: bool = False
    whole_document_used: bool = False
    provider_mode: str = "unknown"
    run_mode: str = "normal"
    prompt_version: Optional[str] = None
    prompt_hash: Optional[str] = None
    schema_hash: Optional[str] = None
    schema_version: Optional[str] = None
    config_hash: Optional[str] = None
    config_snapshot_path: Optional[str] = None
    parser_identity: Optional[str] = None
    parser_version: Optional[str] = None
    text_model_id: Optional[str] = None
    vision_model_id: Optional[str] = None
    gold_table_source_reference: Optional[str] = None
    gold_table_hash: Optional[str] = None
    gold_table_snapshot_path: Optional[str] = None
    masked_working_table_path: Optional[str] = None
    masked_working_table_hash: Optional[str] = None
    vision_trigger_reasons: list[str] = []
    vision_shortlist: Optional[list[dict]] = None
    provider_diagnostics: Optional[dict] = None
    retrieval_diagnostics: Optional[dict] = None
    figure_review_diagnostics: Optional[dict] = None
    figure_planner_diagnostics: Optional[dict] = None
    extraction_lane: str = "content"
    failure_attribution: Optional[str] = None
    fallback_reasons: list[str] = []
    metadata_diagnostics: Optional[dict] = None
    style_profile_mode: Optional[str] = None
    candidate_answers: Optional[list[dict]] = None
    selection_diagnostics: Optional[dict] = None
    created_at: str

    @model_validator(mode="after")
    def _validate_semantics(self) -> "ProposalRecord":
        semantics = validate_proposal_semantics(
            self.proposal_status,
            self.evidence_status,
            self.review_bucket,
            self.reason_codes,
        )
        self.reason_codes = semantics.reason_codes
        return self


class CandidateAnswer(BaseModel):
    candidate_id: str
    value: Optional[str] = None
    candidate_status: str = "unclear"
    source: str
    evidence_ids: list[str] = Field(default_factory=list)
    confidence_rationale: Optional[str] = None
    warning_flags: list[str] = Field(default_factory=list)


class RecallRescueDecision(BaseModel):
    eligible: bool
    trigger_reasons: list[str] = Field(default_factory=list)
    skip_reason: Optional[str] = None


class FigureReviewHit(BaseModel):
    proposed_value: str
    state: str = "inferred"
    rationale: Optional[str] = None
    numeric_value_form: Optional[NumericValueForm] = None
    evidence: EvidenceRecord
    warning_flags: list[str] = Field(default_factory=list)


class FigurePlannerTarget(BaseModel):
    figure_ref: str
    preferred_image: str = "crop"
    reason: Optional[str] = None


class FigurePlannerDecision(BaseModel):
    attempted: bool = False
    succeeded: bool = False
    needs_vision: bool = False
    target_figures: list[FigurePlannerTarget] = Field(default_factory=list)
    rejected_figures: list[dict] = Field(default_factory=list)
    vision_question: Optional[str] = None
    planner_confidence: Optional[str] = None
    skip_reason: Optional[str] = None
    fallback_to_heuristic_shortlist: bool = False
    failure_reason: Optional[str] = None


@dataclass
class FigureImageSelection:
    image_b64: Optional[str]
    image_source: Optional[str]
    image_path: Optional[str]
    failure_reason: Optional[str]
    crop_quality: Optional[str]
    fallback_reason: Optional[str]


@dataclass
class FigureReference:
    reference_text: str
    figure_numbers: list[int]
    panel_hint: Optional[str]
    context_snippet: str


@dataclass
class FigureShortlistCandidate:
    figure: dict
    total_score: float
    caption_score: float
    reference_score: float
    nearby_context_score: float
    confidence: str
    matched_reference_snippets: list[str]
    retrieved_context_snippets: list[str]
    nearby_context_excerpt: Optional[str]
    section_context: Optional[str]
    rationale: list[str]


# ---------------------------------------------------------------------------
EVIDENCE_TYPE_DISPLAY = {
    EvidenceSourceType.direct_quote: "Direct quote",
    EvidenceSourceType.inferred_reasoning: "Inferred reasoning",
    EvidenceSourceType.calculation: "Calculation",
    EvidenceSourceType.approximate_highlight: "Approximate highlight",
    EvidenceSourceType.quote_plus_page: "Quote + page (fallback)",
    EvidenceSourceType.caption_grounded_figure_evidence: "Caption-grounded figure evidence",
    EvidenceSourceType.visual_interpretation_figure_evidence: "Visual-interpretation figure evidence",
}


def evidence_type_display(source_type: EvidenceSourceType) -> str:
    return EVIDENCE_TYPE_DISPLAY.get(source_type, source_type.value)


