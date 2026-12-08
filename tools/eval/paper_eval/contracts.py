from __future__ import annotations
from ._security import local_endpoint

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


STRUCTURED_FIELD_TYPES = {"boolean", "categorical", "numeric"}
FIELD_TYPES = {*STRUCTURED_FIELD_TYPES, "text"}
COMPLEXITY_TIERS = ("L1", "L2", "L3", "L4a", "L4b")
COMPLEXITY_TIER_LABELS: dict[str, str] = {
    "L1": "(a) Direct lookup",
    "L2": "(b) Normalized value",
    "L3": "(c) Derived or scoped",
    "L4a": "(d) Study-wide verdict",
    "L4b": "(e) Claim synthesis",
}
COMPLEXITY_TIER_ALIASES: dict[str, str] = {
    "a": "L1",
    "b": "L2",
    "c": "L3",
    "d": "L4a",
    "e": "L4b",
    "l1": "L1",
    "l2": "L2",
    "l3": "L3",
    "l4a": "L4a",
    "l4b": "L4b",
}
GRADING_MODES = ("deterministic", "atomic_checklist", "judge")
FIELD_TYPE_ALIASES = {
    "bool": "boolean",
    "category": "categorical",
    "enum": "categorical",
    "float": "numeric",
    "free_text": "text",
    "int": "numeric",
    "integer": "numeric",
    "number": "numeric",
    "string": "text",
}
DEFAULT_JUDGE_PROVIDER = "lm_studio"
DEFAULT_JUDGE_MODEL_ID = "google/gemma-4-26b-a4b"
DEFAULT_LM_STUDIO_API_BASE = "http://127.0.0.1:1234/v1"


def canonicalize_field_type(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    key = text.casefold().replace("-", "_").replace(" ", "_")
    canonical = FIELD_TYPE_ALIASES.get(key, key)
    if canonical in FIELD_TYPES:
        return canonical
    return None


def supported_field_type_message() -> str:
    aliases = ", ".join(f"{alias}->{target}" for alias, target in sorted(FIELD_TYPE_ALIASES.items()))
    return f"supported field types: {', '.join(sorted(FIELD_TYPES))}; aliases: {aliases}"


@dataclass(frozen=True)
class NumericTolerance:
    abs_tol: float = 0.0
    rel_tol: float = 0.0

    def to_dict(self) -> dict[str, float]:
        return {"abs_tol": self.abs_tol, "rel_tol": self.rel_tol}


@dataclass
class ColumnSchema:
    name: str
    field_type: str | None = None
    description: str | None = None
    allowed_values: list[str] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)
    scoring_policy: str | None = None
    numeric_tolerance: NumericTolerance | None = None
    complexity_tier: str | None = None
    grading_mode: str | None = None
    checklist_items: tuple[str, ...] = ()
    multi_value: bool = False
    cell_checklists: dict[str, tuple[str, ...]] = field(default_factory=dict)
    unit: str | None = None


@dataclass
class EvaluatorSchema:
    columns: dict[str, ColumnSchema] = field(default_factory=dict)
    global_numeric_tolerance: NumericTolerance = field(default_factory=NumericTolerance)
    scored_columns: list[str] = field(default_factory=list)
    excluded_columns: list[str] = field(default_factory=list)

    def column(self, column_name: str) -> ColumnSchema | None:
        return self.columns.get(column_name)

    def should_score_column(self, column_name: str) -> bool:
        if self.scored_columns:
            return column_name in self.scored_columns
        return column_name not in set(self.excluded_columns)


@dataclass
class EvidenceItem:
    page: int | None = None
    quote_text: str | None = None
    evidence_id: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class RunMetadata:
    run_id: str
    run_dir: Path
    artifact_schema_version: str | None = None
    run_mode: str | None = None
    provider_token: str | None = None
    text_model_id: str | None = None
    text_model_quantization: str | None = None
    text_model_file: str | None = None
    text_model_params: str | None = None
    text_model_size_bytes: int | None = None
    vision_model_id: str | None = None
    vision_model_quantization: str | None = None
    parser_identity: str | None = None
    parser_version: str | None = None
    prompt_version: str | None = None
    prompt_hash: str | None = None
    schema_hash: str | None = None
    schema_version: str | None = None
    config_hash: str | None = None
    page_count: int | None = None
    gold_source_ref: str | None = None
    gold_table_hash: str | None = None
    gold_table_snapshot_path: str | None = None
    masked_table_hash: str | None = None
    masked_table_snapshot_path: str | None = None
    structured_output_mode: str | None = None
    structured_output_reason: str | None = None
    structured_output_fallback_used: bool | None = None
    prompt_only_degraded_mode_used: bool | None = None
    parse_repair_used: bool | None = None
    extraction_contract_valid: bool | None = None
    extraction_contract_warnings: list[str] = field(default_factory=list)
    retrieval_mode: str | None = None
    retrieval_top_k: int | None = None
    recall_rescue_enabled: bool | None = None
    whole_document_mode: bool | None = None
    recall_rescue_used: bool | None = None
    whole_document_used: bool | None = None
    style_profile_mode: str | None = None
    style_profile_source: str | None = None
    style_profile_benchmark_safe: bool | None = None
    parser_cache_enabled: bool | None = None
    parse_cache_hit_count: int | None = None
    parse_cache_miss_count: int | None = None
    run_duration_seconds: float | None = None
    extras: dict[str, Any] = field(default_factory=dict)

    def flat_metadata(self) -> dict[str, Any]:
        row = {
            "run_id": self.run_id,
            "run_dir": str(self.run_dir),
            "artifact_schema_version": self.artifact_schema_version,
            "mode": self.run_mode,
            "run_mode": self.run_mode,
            "provider_token": self.provider_token,
            "model_id": self.text_model_id,
            "text_model_id": self.text_model_id,
            "text_model_quantization": self.text_model_quantization,
            "text_model_file": self.text_model_file,
            "text_model_params": self.text_model_params,
            "text_model_size_bytes": self.text_model_size_bytes,
            "vision_model_id": self.vision_model_id,
            "vision_model_quantization": self.vision_model_quantization,
            "parser_identity": self.parser_identity,
            "parser_version": self.parser_version,
            "parser_identity_version": _join_identity_and_version(self.parser_identity, self.parser_version),
            "prompt_identity": self.prompt_version or self.prompt_hash,
            "prompt_version": self.prompt_version,
            "prompt_hash": self.prompt_hash,
            "schema_identity": self.schema_version or self.schema_hash,
            "schema_hash": self.schema_hash,
            "schema_version": self.schema_version,
            "config_hash": self.config_hash,
            "page_count": self.page_count,
            "gold_source_ref": self.gold_source_ref,
            "gold_table_hash": self.gold_table_hash,
            "gold_table_snapshot_path": self.gold_table_snapshot_path,
            "masked_table_hash": self.masked_table_hash,
            "masked_table_snapshot_path": self.masked_table_snapshot_path,
            "structured_output_mode": self.structured_output_mode,
            "structured_output_reason": self.structured_output_reason,
            "structured_output_fallback_used": self.structured_output_fallback_used,
            "prompt_only_degraded_mode_used": self.prompt_only_degraded_mode_used,
            "parse_repair_used": self.parse_repair_used,
            "extraction_contract_valid": self.extraction_contract_valid,
            "extraction_contract_warnings": "|".join(self.extraction_contract_warnings),
            "retrieval_mode": self.retrieval_mode,
            "retrieval_top_k": self.retrieval_top_k,
            "recall_rescue_enabled": self.recall_rescue_enabled,
            "whole_document_mode": self.whole_document_mode,
            "recall_rescue_used": self.recall_rescue_used,
            "whole_document_used": self.whole_document_used,
            "style_profile_mode": self.style_profile_mode,
            "style_profile_source": self.style_profile_source,
            "style_profile_benchmark_safe": self.style_profile_benchmark_safe,
            "parser_cache_enabled": self.parser_cache_enabled,
            "parse_cache_hit_count": self.parse_cache_hit_count,
            "parse_cache_miss_count": self.parse_cache_miss_count,
            "run_duration_seconds": self.run_duration_seconds,
        }
        row.update(_flatten_scalar_mapping(self.extras))
        return row


@dataclass
class ProposalRecord:
    run_id: str
    row_id: str
    column_name: str
    cell_id: str
    proposed_value: Any
    proposal_status: str
    evidence_status: str
    review_bucket: str
    pdf_id: str | None = None
    reason_codes: list[str] = field(default_factory=list)
    field_type: str | None = None
    allowed_values: list[str] = field(default_factory=list)
    numeric_value_form: str | None = None
    scoring_policy: str | None = None
    aliases: dict[str, str] = field(default_factory=dict)
    evidence_items: list[EvidenceItem] = field(default_factory=list)
    row_index: int | None = None
    extraction_lane: str | None = None
    failure_attribution: str | None = None
    fallback_reasons: list[str] = field(default_factory=list)
    metadata_diagnostics: dict[str, Any] = field(default_factory=dict)
    style_profile_mode: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def join_key(self) -> tuple[str, str]:
        return (self.row_id, self.column_name)


@dataclass
class LoadedRun:
    run_dir: Path
    metadata: RunMetadata
    proposals: list[ProposalRecord]
    matched_row_indices: set[int] | None = None
    page_text_by_page: dict[int, str] = field(default_factory=dict)
    page_text_by_pdf: dict[str, dict[int, str]] = field(default_factory=dict)
    contract_warnings: list[str] = field(default_factory=list)


@dataclass
class GoldCell:
    row_id: str
    column_name: str
    raw_value: Any
    is_present: bool
    sheet_name: str | None = None
    cell_id: str | None = None
    row_index: int | None = None

    @property
    def join_key(self) -> tuple[str, str]:
        return (self.row_id, self.column_name)


@dataclass
class GoldDataset:
    source_path: Path
    sheet_name: str | None
    cells: list[GoldCell]
    contract_warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedNumber:
    kind: str
    lower: float
    upper: float
    approx: bool = False
    raw_text: str | None = None

    @property
    def is_scalar(self) -> bool:
        return self.lower == self.upper

    @property
    def center(self) -> float:
        return (self.lower + self.upper) / 2.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "lower": self.lower,
            "upper": self.upper,
            "approx": self.approx,
            "raw_text": self.raw_text,
        }


@dataclass
class ResolvedFieldConfig:
    column_name: str
    field_type: str
    scoring_policy: str
    description: str | None = None
    allowed_values: list[str] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)
    numeric_tolerance: NumericTolerance = field(default_factory=NumericTolerance)
    complexity_tier: str | None = None
    grading_mode: str | None = None
    checklist_items: tuple[str, ...] = ()
    multi_value: bool = False
    cell_checklists: dict[str, tuple[str, ...]] = field(default_factory=dict)
    unit: str | None = None


@dataclass
class ComparisonResult:
    is_correct: bool
    normalized_gold: Any
    normalized_proposed: Any
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass
class ScoredCell:
    record_kind: str
    run_id: str
    row_id: str | None
    column_name: str | None
    cell_id: str | None
    gold_value: Any
    proposed_value: Any
    field_type: str | None
    scoring_policy: str | None
    is_gold_present: bool
    is_gold_empty: bool
    was_scored: bool
    is_correct: bool | None
    join_status: str
    comparison_kind: str
    evidence_outcome: str
    proposal_count: int
    anchor_valid: bool = False
    evidence_present_but_unvalidated: bool = False
    row_index: int | None = None
    normalized_gold: Any = None
    normalized_proposed: Any = None
    judge_provider: str | None = None
    judge_configured_model_id: str | None = None
    judge_resolved_model_id: str | None = None
    judge_verdict: str | None = None
    judge_response_mode: str | None = None
    judge_model_id: str | None = None
    judge_prompt_version: str | None = None
    judge_prompt_hash: str | None = None
    judge_temperature: float | None = None
    judge_input_hash: str | None = None
    judge_results: dict[str, dict[str, Any]] = field(default_factory=dict)
    judge_score_mean: float | None = None
    judge_disagreement: bool | None = None
    diagnostic_flags: list[str] = field(default_factory=list)
    diagnostics: dict[str, Any] = field(default_factory=dict)
    selected_proposal_status: str | None = None
    extraction_lane: str | None = None
    failure_attribution: str | None = None
    deterministic_failure_kind: str | None = None
    adjudication_eligible: bool = False
    complexity_tier: str | None = None
    grading_mode: str | None = None
    is_gold_not_found: bool = False
    is_proposed_abstained: bool = False
    checklist_score: float | None = None
    checklist_results: list[dict[str, Any]] = field(default_factory=list)
    cell_score: float | None = None

    def __post_init__(self) -> None:
        if self.cell_score is None and self.was_scored and self.is_correct is not None:
            self.cell_score = 1.0 if self.is_correct else 0.0


@dataclass
class RunSummary:
    run_id: str
    run_dir: Path
    gold_source: Path
    gold_sheet: str | None
    metrics: dict[str, Any]
    metadata: dict[str, Any]
    scored: bool = False
    unscored_reason: str | None = None
    unscored_reason_detail: str | None = None
    contract_warnings: list[str] = field(default_factory=list)
    join_diagnostics: list[str] = field(default_factory=list)
    excluded_proposal_diagnostics: list[str] = field(default_factory=list)


@dataclass
class EvidenceValidationResult:
    outcome: str
    anchor_valid: bool
    evidence_present_but_unvalidated: bool
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class JudgeConfig:
    model_id: str
    label: str = "judge_a"
    provider: str = DEFAULT_JUDGE_PROVIDER
    api_base: str | None = None
    api_key: str | None = None
    prompt_version: str = "untrusted-data-consensus-v2"
    temperature: float = 0.0
    max_field_name_chars: int = 80
    max_field_description_chars: int = 240
    max_value_chars: int = 600
    max_evidence_chars: int = 240
    max_output_tokens: int = 120
    structured_output_mode: str = "json_schema"

    def __post_init__(self):
        if self.provider == 'lm_studio':
            object.__setattr__(self,'api_base',local_endpoint(self.api_base or DEFAULT_LM_STUDIO_API_BASE))


@dataclass(frozen=True)
class JudgeRequest:
    run_id: str
    row_id: str | None
    column_name: str
    cell_id: str | None
    field_description: str | None
    gold_value: str
    proposed_value: str
    normalized_gold: str
    normalized_proposed: str
    evidence_excerpt: str | None
    prompt_version: str
    prompt_hash: str
    input_hash: str
    was_truncated: bool


@dataclass(frozen=True)
class JudgeResponse:
    verdict: str
    rationale_label: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class JudgeRecord:
    run_id: str
    row_id: str | None
    column_name: str
    cell_id: str | None
    judge_label: str
    judge_provider: str
    judge_configured_model_id: str
    judge_resolved_model_id: str | None
    judge_model_id: str
    judge_response_mode: str | None
    judge_prompt_version: str
    judge_prompt_hash: str
    judge_temperature: float
    judge_verdict: str
    judge_input_hash: str
    judge_quantization: str | None = None
    rationale_label: str | None = None
    request_tokens: int | None = None
    response_tokens: int | None = None
    total_tokens: int | None = None
    input_was_truncated: bool = False
    normalized_gold: str | None = None
    normalized_proposed: str | None = None
    evidence_excerpt: str | None = None


@dataclass
class ScoreRunResult:
    scored_cells: list[ScoredCell]
    judge_records: list[JudgeRecord] = field(default_factory=list)
    judge_execution_summary: dict[str, Any] = field(default_factory=dict)


def _join_identity_and_version(identity: str | None, version: str | None) -> str | None:
    if identity and version:
        return f"{identity}@{version}"
    return identity or version


def _flatten_scalar_mapping(payload: dict[str, Any], *, prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in payload.items():
        flattened_key = f"{prefix}{key}" if not prefix else f"{prefix}__{key}"
        if isinstance(value, dict):
            flat.update(_flatten_scalar_mapping(value, prefix=flattened_key))
        elif isinstance(value, list):
            if all(not isinstance(item, (dict, list)) for item in value):
                flat[flattened_key] = "|".join("" if item is None else str(item) for item in value)
        elif value is None or isinstance(value, (str, int, float, bool)):
            flat[flattened_key] = value
    return flat
