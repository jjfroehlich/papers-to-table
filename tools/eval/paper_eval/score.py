from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from paper_eval.compare_structured import (
    compare_boolean,
    compare_categorical,
    compare_multi_value,
    compare_numeric,
)
from paper_eval.contracts import (
    GoldDataset,
    JudgeConfig,
    JudgeResponse,
    LoadedRun,
    NumericTolerance,
    ResolvedFieldConfig,
    ScoredCell,
    ScoreRunResult,
    STRUCTURED_FIELD_TYPES,
    EvaluatorSchema,
    canonicalize_field_type,
    supported_field_type_message,
)
from paper_eval.evidence import validate_evidence_anchors
from paper_eval.errors import ContractError, EvaluationError
from paper_eval.judge import (
    CHECKLIST_PROMPT_VERSION,
    ChecklistJudge,
    ChecklistRequest,
    TextJudge,
    build_judge_request,
    compute_checklist_score,
    judge_record_from_result,
)
from paper_eval.normalize import (
    boolean_format_diagnostics,
    canonicalize_category_text,
    is_abstained_proposal,
    is_clear_boolean_value,
    is_not_found_sentinel,
    normalize_boolean,
    normalize_categorical,
    normalize_deterministic_text,
    normalize_numeric,
    normalize_text_for_match,
    numeric_format_diagnostics,
    text_overlap_diagnostics,
)
from paper_eval.structured_support import evaluate_structured_support_proxy


@dataclass
class _PendingJudgeCell:
    sequence: int
    loaded_run: LoadedRun
    gold_cell: Any
    proposal: Any
    field_config: ResolvedFieldConfig
    evidence_result: Any
    normalized_gold: str | None
    normalized_proposed: str | None
    text_diagnostics: dict[str, Any]
    ordered_labels: list[str]


def score_run(
    loaded_run: LoadedRun,
    gold_dataset: GoldDataset,
    schema: EvaluatorSchema,
    *,
    text_judge: TextJudge | None = None,
    judge_config: JudgeConfig | None = None,
    text_judges: dict[str, TextJudge] | None = None,
    judge_configs: dict[str, JudgeConfig] | None = None,
    checklist_judge: ChecklistJudge | None = None,
    enable_text_exact_match_fast_path: bool = False,
) -> ScoreRunResult:
    normalized_judges, normalized_configs = _normalize_judge_runtime(
        text_judge=text_judge,
        judge_config=judge_config,
        text_judges=text_judges,
        judge_configs=judge_configs,
    )
    proposals_by_key: dict[tuple[str, str], list[Any]] = defaultdict(list)
    for proposal in loaded_run.proposals:
        proposals_by_key[proposal.join_key].append(proposal)

    gold_keys = {cell.join_key for cell in gold_dataset.cells}
    allowed_row_ids = {cell.row_id for cell in gold_dataset.cells if cell.row_id is not None}
    scoped_row_ids = allowed_row_ids if loaded_run.matched_row_indices is not None else None
    scored_entries: list[ScoredCell | _PendingJudgeCell] = []
    pending_judge_cells: list[_PendingJudgeCell] = []

    for gold_cell in gold_dataset.cells:
        proposals = proposals_by_key.get(gold_cell.join_key, [])
        proposal_count = len(proposals)

        if not gold_cell.is_present:
            field_type, extra_flags, extra_diagnostics = _diagnostic_field_type_for_record(
                proposals[0].field_type,
                column_name=proposals[0].column_name,
                source="proposal",
            ) if proposal_count == 1 else (None, [], {})
            scored_entries.append(
                ScoredCell(
                    record_kind="gold_cell",
                    run_id=loaded_run.metadata.run_id,
                    row_id=gold_cell.row_id,
                    column_name=gold_cell.column_name,
                    cell_id=gold_cell.cell_id,
                    gold_value=gold_cell.raw_value,
                    proposed_value=proposals[0].proposed_value if proposal_count == 1 else None,
                    field_type=field_type,
                    scoring_policy=proposals[0].scoring_policy if proposal_count == 1 else None,
                    is_gold_present=False,
                    is_gold_empty=True,
                    was_scored=False,
                    is_correct=None,
                    join_status="gold_empty_diagnostic",
                    comparison_kind="not_scored",
                    evidence_outcome="not_evaluated",
                    proposal_count=proposal_count,
                    row_index=gold_cell.row_index,
                    judge_provider=None,
                    judge_configured_model_id=None,
                    judge_resolved_model_id=None,
                    judge_verdict=None,
                    judge_model_id=None,
                    judge_prompt_version=None,
                    judge_prompt_hash=None,
                    judge_temperature=None,
                    judge_input_hash=None,
                    diagnostic_flags=["gold_empty_unscored"] + (["filled_on_gold_empty"] if proposal_count else []) + extra_flags,
                    diagnostics=extra_diagnostics,
                    )
                )
            continue

        if proposal_count == 0:
            scored_entries.append(
                ScoredCell(
                    record_kind="gold_cell",
                    run_id=loaded_run.metadata.run_id,
                    row_id=gold_cell.row_id,
                    column_name=gold_cell.column_name,
                    cell_id=gold_cell.cell_id,
                    gold_value=gold_cell.raw_value,
                    proposed_value=None,
                    field_type=None,
                    scoring_policy=None,
                    is_gold_present=True,
                    is_gold_empty=False,
                    was_scored=False,
                    is_correct=None,
                    join_status="missing_proposal",
                    comparison_kind="not_scored",
                    evidence_outcome="not_evaluated",
                    proposal_count=0,
                    row_index=gold_cell.row_index,
                    judge_provider=None,
                    judge_configured_model_id=None,
                    judge_resolved_model_id=None,
                    judge_verdict=None,
                    judge_model_id=None,
                    judge_prompt_version=None,
                    judge_prompt_hash=None,
                    judge_temperature=None,
                    judge_input_hash=None,
                    diagnostic_flags=["missing_proposal_for_gold_present"],
                    diagnostics={},
                    )
                )
            continue

        if proposal_count > 1:
            scored_entries.append(
                ScoredCell(
                    record_kind="gold_cell",
                    run_id=loaded_run.metadata.run_id,
                    row_id=gold_cell.row_id,
                    column_name=gold_cell.column_name,
                    cell_id=gold_cell.cell_id,
                    gold_value=gold_cell.raw_value,
                    proposed_value=None,
                    field_type=None,
                    scoring_policy=None,
                    is_gold_present=True,
                    is_gold_empty=False,
                    was_scored=False,
                    is_correct=None,
                    join_status="duplicate_proposals",
                    comparison_kind="not_scored",
                    evidence_outcome="not_evaluated",
                    proposal_count=proposal_count,
                    row_index=gold_cell.row_index,
                    judge_provider=None,
                    judge_configured_model_id=None,
                    judge_resolved_model_id=None,
                    judge_verdict=None,
                    judge_model_id=None,
                    judge_prompt_version=None,
                    judge_prompt_hash=None,
                    judge_temperature=None,
                    judge_input_hash=None,
                    diagnostic_flags=["duplicate_proposals_for_join_key"],
                    diagnostics={"proposal_cell_ids": [proposal.cell_id for proposal in proposals]},
                    )
                )
            continue

        proposal = proposals[0]
        if gold_cell.cell_id and proposal.cell_id != gold_cell.cell_id:
            scored_entries.append(
                ScoredCell(
                    record_kind="gold_cell",
                    run_id=loaded_run.metadata.run_id,
                    row_id=gold_cell.row_id,
                    column_name=gold_cell.column_name,
                    cell_id=gold_cell.cell_id,
                    gold_value=gold_cell.raw_value,
                    proposed_value=proposal.proposed_value,
                    field_type=_canonical_field_type_for_record(
                        proposal.field_type,
                        column_name=proposal.column_name,
                        source="proposal",
                    ),
                    scoring_policy=proposal.scoring_policy,
                    is_gold_present=True,
                    is_gold_empty=False,
                    was_scored=False,
                    is_correct=None,
                    join_status="cell_id_mismatch",
                    comparison_kind="not_scored",
                    evidence_outcome="not_evaluated",
                    proposal_count=1,
                    anchor_valid=False,
                    evidence_present_but_unvalidated=False,
                    row_index=gold_cell.row_index,
                    judge_provider=None,
                    judge_configured_model_id=None,
                    judge_resolved_model_id=None,
                    judge_verdict=None,
                    judge_model_id=None,
                    judge_prompt_version=None,
                    judge_prompt_hash=None,
                    judge_temperature=None,
                    judge_input_hash=None,
                    diagnostic_flags=["proposal_cell_id_mismatch"],
                    diagnostics={"gold_cell_id": gold_cell.cell_id, "proposal_cell_id": proposal.cell_id},
                    selected_proposal_status=proposal.proposal_status,
                )
            )
            continue

        evidence_result = validate_evidence_anchors(
            proposal.evidence_items,
            page_text_by_page=loaded_run.page_text_by_page,
            page_text_by_pdf=loaded_run.page_text_by_pdf,
            page_count=loaded_run.metadata.page_count,
            run_dir=loaded_run.run_dir,
        )
        field_config = resolve_field_config(
            column_name=gold_cell.column_name,
            gold_value=gold_cell.raw_value,
            proposal=proposal,
            schema=schema,
        )
        proposed_abstained = is_abstained_proposal(
            proposal.proposed_value, proposal.proposal_status
        ) and not _is_allowed_categorical_member(proposal.proposed_value, field_config, proposal.proposal_status)
        if is_not_found_sentinel(gold_cell.raw_value) and not _is_allowed_categorical_member(
            gold_cell.raw_value, field_config
        ):
            alias_matched_not_found = False
            if not proposed_abstained and proposal.proposed_value is not None and field_config.aliases:
                cat_norm = normalize_categorical(
                    proposal.proposed_value,
                    aliases=field_config.aliases,
                    allowed_values=field_config.allowed_values,
                )
                alias_matched_not_found = cat_norm is not None and is_not_found_sentinel(cat_norm)
            effective_abstained = proposed_abstained or alias_matched_not_found
            scored_entries.append(
                ScoredCell(
                    record_kind="gold_cell",
                    run_id=loaded_run.metadata.run_id,
                    row_id=gold_cell.row_id,
                    column_name=gold_cell.column_name,
                    cell_id=proposal.cell_id,
                    gold_value=gold_cell.raw_value,
                    proposed_value=proposal.proposed_value,
                    field_type=field_config.field_type,
                    scoring_policy="deterministic",
                    is_gold_present=True,
                    is_gold_empty=False,
                    was_scored=True,
                    is_correct=effective_abstained,
                    join_status="matched",
                    comparison_kind="not_found_abstention",
                    evidence_outcome=evidence_result.outcome,
                    proposal_count=1,
                    anchor_valid=evidence_result.anchor_valid,
                    evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
                    row_index=gold_cell.row_index,
                    normalized_gold="NOT_FOUND",
                    normalized_proposed="NOT_FOUND" if effective_abstained else proposal.proposed_value,
                    diagnostic_flags=[] if effective_abstained else ["false_answer_on_not_found"],
                    diagnostics={
                        "not_found_abstention": {
                            "gold_not_found": True,
                            "proposed_abstained": effective_abstained,
                            "alias_matched_not_found": alias_matched_not_found,
                        },
                        "metadata_diagnostics": proposal.metadata_diagnostics,
                        "evidence": evidence_result.diagnostics,
                    },
                    selected_proposal_status=proposal.proposal_status,
                    extraction_lane=proposal.extraction_lane,
                    failure_attribution=proposal.failure_attribution,
                    complexity_tier=field_config.complexity_tier,
                    grading_mode=field_config.grading_mode,
                    is_gold_not_found=True,
                    is_proposed_abstained=effective_abstained,
                )
            )
            continue

        if field_config.grading_mode == "atomic_checklist":
            scored_entries.append(
                _score_atomic_checklist_cell(
                    loaded_run=loaded_run,
                    gold_cell=gold_cell,
                    proposal=proposal,
                    field_config=field_config,
                    evidence_result=evidence_result,
                    checklist_judge=checklist_judge,
                    is_proposed_abstained=proposed_abstained,
                )
            )
            continue

        if field_config.field_type not in STRUCTURED_FIELD_TYPES:
            scored_cell_or_pending = _prepare_text_cell(
                loaded_run=loaded_run,
                gold_cell=gold_cell,
                proposal=proposal,
                field_config=field_config,
                evidence_result=evidence_result,
                judge_configs=normalized_configs,
                sequence=len(scored_entries),
                enable_text_exact_match_fast_path=enable_text_exact_match_fast_path,
                is_proposed_abstained=proposed_abstained,
            )
            scored_entries.append(scored_cell_or_pending)
            if isinstance(scored_cell_or_pending, _PendingJudgeCell):
                pending_judge_cells.append(scored_cell_or_pending)
            continue

        comparison = _compare_structured(
            field_type=field_config.field_type,
            gold_value=gold_cell.raw_value,
            proposed_value=proposal.proposed_value,
            aliases=field_config.aliases,
            allowed_values=field_config.allowed_values,
            numeric_tolerance=field_config.numeric_tolerance,
            multi_value=field_config.multi_value,
            unit=field_config.unit,
        )
        failure_kind, adjudication_eligible = _classify_structured_failure(
            field_type=field_config.field_type,
            comparison=comparison,
            gold_value=gold_cell.raw_value,
            proposed_value=proposal.proposed_value,
            allowed_values=field_config.allowed_values,
            numeric_tolerance=field_config.numeric_tolerance,
            unit=field_config.unit,
        )
        support_proxy = evaluate_structured_support_proxy(
            field_type=field_config.field_type,
            proposed_value=proposal.proposed_value,
            normalized_proposed=comparison.normalized_proposed,
            evidence_items=proposal.evidence_items,
            page_text_by_page=loaded_run.page_text_by_page,
        )

        scored_entries.append(
            ScoredCell(
                record_kind="gold_cell",
                run_id=loaded_run.metadata.run_id,
                row_id=gold_cell.row_id,
                column_name=gold_cell.column_name,
                cell_id=proposal.cell_id,
                gold_value=gold_cell.raw_value,
                proposed_value=proposal.proposed_value,
                field_type=field_config.field_type,
                scoring_policy=field_config.scoring_policy,
                is_gold_present=True,
                is_gold_empty=False,
                was_scored=True,
                is_correct=comparison.is_correct,
                join_status="matched",
                comparison_kind=field_config.field_type,
                evidence_outcome=evidence_result.outcome,
                proposal_count=1,
                anchor_valid=evidence_result.anchor_valid,
                evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
                row_index=gold_cell.row_index,
                normalized_gold=comparison.normalized_gold,
                normalized_proposed=comparison.normalized_proposed,
                judge_provider=None,
                judge_configured_model_id=None,
                judge_resolved_model_id=None,
                judge_verdict=None,
                judge_model_id=None,
                judge_prompt_version=None,
                judge_prompt_hash=None,
                judge_temperature=None,
                judge_input_hash=None,
                diagnostics={
                    **comparison.diagnostics,
                    "deterministic_failure_kind": failure_kind,
                    "adjudication_eligible": adjudication_eligible,
                    "metadata_diagnostics": proposal.metadata_diagnostics,
                    "evidence": evidence_result.diagnostics,
                    "structured_support_proxy": {
                        "status": support_proxy.status,
                        "matched_evidence_ids": support_proxy.matched_evidence_ids,
                        **support_proxy.diagnostics,
                    },
                },
                selected_proposal_status=proposal.proposal_status,
                extraction_lane=proposal.extraction_lane,
                failure_attribution=proposal.failure_attribution,
                deterministic_failure_kind=failure_kind,
                adjudication_eligible=adjudication_eligible,
                complexity_tier=field_config.complexity_tier,
                grading_mode=field_config.grading_mode,
                is_proposed_abstained=proposed_abstained,
            )
        )

    for join_key, proposals in proposals_by_key.items():
        if join_key in gold_keys:
            continue
        for proposal in proposals:
            if scoped_row_ids and proposal.row_id not in scoped_row_ids:
                continue
            excluded_proposal = not schema.should_score_column(proposal.column_name)
            field_type, extra_flags, extra_diagnostics = _diagnostic_field_type_for_record(
                proposal.field_type,
                column_name=proposal.column_name,
                source="proposal",
            )
            if excluded_proposal:
                join_status = "excluded_proposal"
                diagnostic_flags = ["proposal_for_excluded_column"] + extra_flags
                diagnostic_details = {
                    **extra_diagnostics,
                    "excluded_column": True,
                    "excluded_column_reason": _excluded_column_reason(schema, proposal.column_name),
                }
            else:
                join_status = "unmatched_proposal"
                diagnostic_flags = ["proposal_without_matching_gold_cell"] + extra_flags
                diagnostic_details = extra_diagnostics
            scored_entries.append(
                ScoredCell(
                    record_kind="proposal_diagnostic",
                    run_id=loaded_run.metadata.run_id,
                    row_id=proposal.row_id,
                    column_name=proposal.column_name,
                    cell_id=proposal.cell_id,
                    gold_value=None,
                    proposed_value=proposal.proposed_value,
                    field_type=field_type,
                    scoring_policy=proposal.scoring_policy,
                    is_gold_present=False,
                    is_gold_empty=False,
                    was_scored=False,
                    is_correct=None,
                    join_status=join_status,
                    comparison_kind="not_scored",
                    evidence_outcome="not_evaluated",
                    proposal_count=1,
                    row_index=proposal.row_index,
                    judge_provider=None,
                    judge_configured_model_id=None,
                    judge_resolved_model_id=None,
                    judge_verdict=None,
                    judge_model_id=None,
                    judge_prompt_version=None,
                    judge_prompt_hash=None,
                    judge_temperature=None,
                    judge_input_hash=None,
                    diagnostic_flags=diagnostic_flags,
                    diagnostics=diagnostic_details,
                    selected_proposal_status=proposal.proposal_status,
                )
            )

    judged_cells, judge_records, judge_execution_summary = _execute_pending_judge_cells(
        pending_judge_cells,
        text_judges=normalized_judges,
        judge_configs=normalized_configs,
    )
    scored_cells: list[ScoredCell] = [
        judged_cells[entry.sequence] if isinstance(entry, _PendingJudgeCell) else entry
        for entry in scored_entries
    ]
    return ScoreRunResult(
        scored_cells=scored_cells,
        judge_records=judge_records,
        judge_execution_summary=judge_execution_summary,
    )


def _excluded_column_reason(schema: EvaluatorSchema, column_name: str) -> str:
    if schema.scored_columns and column_name not in set(schema.scored_columns):
        return "not_in_scored_columns"
    if column_name in set(schema.excluded_columns):
        return "excluded_columns"
    return "not_scored_by_schema"


def resolve_field_config(
    *,
    column_name: str,
    gold_value: Any,
    proposal: Any,
    schema: EvaluatorSchema,
) -> ResolvedFieldConfig:
    column_schema = schema.column(column_name)
    field_type = _resolve_field_type(
        column_name=column_name,
        proposal_field_type=proposal.field_type,
        schema_field_type=column_schema.field_type if column_schema else None,
        gold_value=gold_value,
        proposed_value=proposal.proposed_value,
        allowed_values=proposal.allowed_values,
        column_schema=column_schema,
    )
    grading_mode = column_schema.grading_mode if column_schema else None
    scoring_policy = (
        proposal.scoring_policy
        or (column_schema.scoring_policy if column_schema and column_schema.scoring_policy else None)
        or (grading_mode if grading_mode in {"deterministic", "atomic_checklist", "judge"} else None)
        or ("judge" if field_type == "text" else "deterministic")
    )
    allowed_values = proposal.allowed_values or (column_schema.allowed_values if column_schema else [])
    aliases = proposal.aliases or (column_schema.aliases if column_schema else {})
    numeric_tolerance = (
        column_schema.numeric_tolerance if column_schema and column_schema.numeric_tolerance else schema.global_numeric_tolerance
    )
    return ResolvedFieldConfig(
        column_name=column_name,
        field_type=field_type,
        scoring_policy=scoring_policy,
        description=column_schema.description if column_schema else None,
        allowed_values=list(allowed_values),
        aliases=dict(aliases),
        numeric_tolerance=numeric_tolerance,
        complexity_tier=column_schema.complexity_tier if column_schema else None,
        grading_mode=grading_mode,
        checklist_items=column_schema.checklist_items if column_schema else (),
        multi_value=bool(column_schema.multi_value) if column_schema else False,
        cell_checklists=dict(column_schema.cell_checklists) if column_schema else {},
        unit=column_schema.unit if column_schema else None,
    )


def _resolve_field_type(
    *,
    column_name: str,
    proposal_field_type: Any,
    schema_field_type: Any,
    gold_value: Any,
    proposed_value: Any,
    allowed_values: list[str],
    column_schema: Any,
) -> str:
    if proposal_field_type is not None and str(proposal_field_type).strip():
        canonical = canonicalize_field_type(proposal_field_type)
        if canonical is None:
            raise ContractError(
                f"Unsupported field_type '{proposal_field_type}' in proposal for column '{column_name}' "
                f"({supported_field_type_message()})."
            )
        return canonical
    if schema_field_type is not None and str(schema_field_type).strip():
        canonical = canonicalize_field_type(schema_field_type)
        if canonical is None:
            raise ContractError(
                f"Unsupported field_type '{schema_field_type}' in schema for column '{column_name}' "
                f"({supported_field_type_message()})."
            )
        return canonical
    return _infer_field_type(gold_value, proposed_value, allowed_values, column_schema)


def _canonical_field_type_for_record(value: Any, *, column_name: str | None, source: str) -> str | None:
    canonical = canonicalize_field_type(value)
    if value is not None and str(value).strip() and canonical is None:
        column_detail = f" for column '{column_name}'" if column_name else ""
        raise ContractError(
            f"Unsupported field_type '{value}' in {source}{column_detail} ({supported_field_type_message()})."
        )
    return canonical


def _diagnostic_field_type_for_record(
    value: Any,
    *,
    column_name: str | None,
    source: str,
) -> tuple[str | None, list[str], dict[str, Any]]:
    canonical = canonicalize_field_type(value)
    if value is None or not str(value).strip() or canonical is not None:
        return canonical, [], {}
    column_detail = f" for column '{column_name}'" if column_name else ""
    return None, ["unsupported_field_type_ignored"], {
        "unsupported_field_type": {
            "value": value,
            "source": source,
            "column_name": column_name,
            "message": (
                f"Unsupported field_type '{value}' in {source}{column_detail}; "
                "ignoring it because this record is diagnostic-only."
            ),
            "supported_field_types": supported_field_type_message(),
        }
    }


def _infer_field_type(
    gold_value: Any,
    proposed_value: Any,
    allowed_values: list[str],
    column_schema: Any,
) -> str:
    if allowed_values or (column_schema and column_schema.allowed_values):
        return "categorical"
    if normalize_numeric(gold_value) is not None and normalize_numeric(proposed_value) is not None:
        return "numeric"
    if (
        normalize_boolean(gold_value) is not None
        and normalize_boolean(proposed_value) is not None
        and (is_clear_boolean_value(gold_value) or is_clear_boolean_value(proposed_value))
    ):
        return "boolean"
    return "text"


def _compare_structured(
    *,
    field_type: str,
    gold_value: Any,
    proposed_value: Any,
    aliases: dict[str, str],
    allowed_values: list[str],
    numeric_tolerance: NumericTolerance,
    multi_value: bool = False,
    unit: str | None = None,
):
    if multi_value:
        return compare_multi_value(
            gold_value,
            proposed_value,
            field_type=field_type,
            aliases=aliases,
            allowed_values=allowed_values,
            tolerance=numeric_tolerance,
            unit=unit,
        )
    if field_type == "boolean":
        return compare_boolean(gold_value, proposed_value)
    if field_type == "categorical":
        return compare_categorical(
            gold_value,
            proposed_value,
            aliases=aliases,
            allowed_values=allowed_values,
        )
    if aliases and proposed_value is not None:
        prop_norm = normalize_deterministic_text(proposed_value)
        for alias_key, canonical_val in aliases.items():
            if normalize_deterministic_text(alias_key) == prop_norm:
                proposed_value = canonical_val
                break
    return compare_numeric(gold_value, proposed_value, tolerance=numeric_tolerance, unit=unit)


def _classify_structured_failure(
    *,
    field_type: str,
    comparison: Any,
    gold_value: Any,
    proposed_value: Any,
    allowed_values: list[str],
    numeric_tolerance: NumericTolerance,
    unit: str | None = None,
) -> tuple[str | None, bool]:
    if comparison.is_correct:
        return None, False
    if field_type == "numeric":
        return _classify_numeric_failure(comparison, gold_value, proposed_value, numeric_tolerance, unit=unit)
    if field_type == "boolean":
        return _classify_boolean_failure(comparison, gold_value, proposed_value)
    if field_type == "categorical":
        return _classify_categorical_failure(comparison, allowed_values)
    return "structured_unknown_failure", False


def _classify_numeric_failure(
    comparison: Any,
    gold_value: Any,
    proposed_value: Any,
    numeric_tolerance: NumericTolerance,
    *,
    unit: str | None = None,
) -> tuple[str, bool]:
    diagnostics = comparison.diagnostics
    gold_number = normalize_numeric(gold_value, unit=unit)
    proposed_number = normalize_numeric(proposed_value, unit=unit)
    if gold_number is None or proposed_number is None:
        gold_format = numeric_format_diagnostics(gold_value, unit=unit)
        proposed_format = numeric_format_diagnostics(proposed_value, unit=unit)
        format_values = [gold_format, proposed_format]
        has_numeric_cue = any(item["has_numeric_token"] for item in format_values)
        if any(item["has_plus_minus"] for item in format_values):
            return "numeric_plus_minus_format", has_numeric_cue
        if any(item["has_inequality"] for item in format_values):
            return "numeric_inequality_format", has_numeric_cue
        if any(item["has_percent"] or item["has_unit"] for item in format_values):
            return "numeric_unit_or_percent_format", has_numeric_cue
        if any(item["range_like"] for item in format_values):
            return "numeric_range_format", has_numeric_cue
        if any(item["list_like"] for item in format_values):
            return "numeric_list_format", has_numeric_cue
        return "numeric_parse_failure", has_numeric_cue

    if "absolute_error" in diagnostics:
        allowed_error = float(diagnostics.get("allowed_error") or 0.0)
        absolute_error = float(diagnostics.get("absolute_error") or 0.0)
        if absolute_error <= _near_numeric_window(gold_number.center, allowed_error, numeric_tolerance):
            return "numeric_near_miss", True
        return "numeric_hard_mismatch", False

    gap = float(diagnostics.get("gap") or 0.0)
    allowed_gap = float(diagnostics.get("allowed_gap") or 0.0)
    if gap <= _near_numeric_window(gold_number.center, allowed_gap, numeric_tolerance):
        return "numeric_near_miss", True
    return "numeric_hard_mismatch", False


def _near_numeric_window(reference_value: float, allowed_error: float, tolerance: NumericTolerance) -> float:
    configured_window = max(allowed_error * 2.0, tolerance.abs_tol * 2.0)
    relative_window = abs(reference_value) * max(tolerance.rel_tol * 2.0, 0.05)
    return max(configured_window, relative_window, 1e-12)


def _classify_boolean_failure(comparison: Any, gold_value: Any, proposed_value: Any) -> tuple[str, bool]:
    normalized_gold = comparison.normalized_gold
    normalized_proposed = comparison.normalized_proposed
    if normalized_gold is not None and normalized_proposed is not None and normalized_gold != normalized_proposed:
        return "boolean_contradiction", False
    gold_diagnostics = boolean_format_diagnostics(gold_value)
    proposed_diagnostics = boolean_format_diagnostics(proposed_value)
    if gold_diagnostics["boolean_like_cue"] or proposed_diagnostics["boolean_like_cue"]:
        return "boolean_unknown_vocabulary", True
    return "boolean_parse_failure", False


def _classify_categorical_failure(comparison: Any, allowed_values: list[str]) -> tuple[str, bool]:
    diagnostics = comparison.diagnostics
    gold_diag = diagnostics.get("gold_categorical", {})
    proposed_diag = diagnostics.get("proposed_categorical", {})
    if bool(gold_diag.get("list_like") or proposed_diag.get("list_like")):
        return "categorical_list_format_mismatch", True
    if allowed_values and gold_diag.get("allowed_value_match") and proposed_diag.get("allowed_value_match"):
        return "categorical_allowed_value_mismatch", False
    if allowed_values and (not gold_diag.get("allowed_value_match") or not proposed_diag.get("allowed_value_match")):
        return "categorical_alias_gap", True
    return "categorical_alias_gap", True


def _is_allowed_categorical_member(
    value: Any,
    field_config: ResolvedFieldConfig,
    proposal_status: str | None = None,
) -> bool:
    if value is None or field_config.field_type != "categorical" or not field_config.allowed_values:
        return False
    if proposal_status is not None and str(proposal_status).strip().casefold() in {"unresolved", "abstained"}:
        return False
    val_norm = canonicalize_category_text(value)
    if not val_norm:
        return False
    allowed_norms = {canonicalize_category_text(item) for item in field_config.allowed_values}
    return val_norm in allowed_norms


def _score_atomic_checklist_cell(
    *,
    loaded_run: LoadedRun,
    gold_cell: Any,
    proposal: Any,
    field_config: ResolvedFieldConfig,
    evidence_result: Any,
    checklist_judge: ChecklistJudge | None,
    is_proposed_abstained: bool,
) -> ScoredCell:
    items = (
        field_config.cell_checklists.get(str(gold_cell.row_id or ""))
        or field_config.checklist_items
    )
    normalized_gold = normalize_text_for_match(gold_cell.raw_value)
    normalized_proposed = normalize_text_for_match(proposal.proposed_value)
    if is_proposed_abstained:
        return ScoredCell(
            record_kind="gold_cell",
            run_id=loaded_run.metadata.run_id,
            row_id=gold_cell.row_id,
            column_name=gold_cell.column_name,
            cell_id=proposal.cell_id,
            gold_value=gold_cell.raw_value,
            proposed_value=proposal.proposed_value,
            field_type=field_config.field_type,
            scoring_policy="atomic_checklist",
            is_gold_present=True,
            is_gold_empty=False,
            was_scored=True,
            is_correct=False,
            join_status="matched",
            comparison_kind="atomic_checklist",
            evidence_outcome=evidence_result.outcome,
            proposal_count=1,
            anchor_valid=evidence_result.anchor_valid,
            evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
            row_index=gold_cell.row_index,
            normalized_gold=normalized_gold,
            normalized_proposed=normalized_proposed,
            diagnostic_flags=["abstained_on_present_checklist_cell"],
            diagnostics={
                "checklist_items": list(items),
                "abstained_fast_path": True,
                "evidence": evidence_result.diagnostics,
            },
            selected_proposal_status=proposal.proposal_status,
            extraction_lane=proposal.extraction_lane,
            failure_attribution=proposal.failure_attribution,
            complexity_tier=field_config.complexity_tier,
            grading_mode=field_config.grading_mode,
            is_proposed_abstained=True,
            checklist_score=0.0,
            cell_score=0.0,
        )
    if normalized_gold is not None and normalized_gold == normalized_proposed:
        return ScoredCell(
            record_kind="gold_cell",
            run_id=loaded_run.metadata.run_id,
            row_id=gold_cell.row_id,
            column_name=gold_cell.column_name,
            cell_id=proposal.cell_id,
            gold_value=gold_cell.raw_value,
            proposed_value=proposal.proposed_value,
            field_type=field_config.field_type,
            scoring_policy="atomic_checklist",
            is_gold_present=True,
            is_gold_empty=False,
            was_scored=True,
            is_correct=True,
            join_status="matched",
            comparison_kind="atomic_checklist",
            evidence_outcome=evidence_result.outcome,
            proposal_count=1,
            anchor_valid=evidence_result.anchor_valid,
            evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
            row_index=gold_cell.row_index,
            normalized_gold=normalized_gold,
            normalized_proposed=normalized_proposed,
            diagnostics={
                "checklist_items": list(items),
                "exact_match_fast_path": True,
                "evidence": evidence_result.diagnostics,
            },
            selected_proposal_status=proposal.proposal_status,
            extraction_lane=proposal.extraction_lane,
            failure_attribution=proposal.failure_attribution,
            complexity_tier=field_config.complexity_tier,
            grading_mode=field_config.grading_mode,
            is_proposed_abstained=False,
            checklist_score=1.0,
            cell_score=1.0,
        )
    if checklist_judge is None:
        return ScoredCell(
            record_kind="gold_cell",
            run_id=loaded_run.metadata.run_id,
            row_id=gold_cell.row_id,
            column_name=gold_cell.column_name,
            cell_id=proposal.cell_id,
            gold_value=gold_cell.raw_value,
            proposed_value=proposal.proposed_value,
            field_type=field_config.field_type,
            scoring_policy="atomic_checklist",
            is_gold_present=True,
            is_gold_empty=False,
            was_scored=False,
            is_correct=None,
            join_status="matched",
            comparison_kind="atomic_checklist",
            evidence_outcome=evidence_result.outcome,
            proposal_count=1,
            anchor_valid=evidence_result.anchor_valid,
            evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
            row_index=gold_cell.row_index,
            normalized_gold=normalized_gold,
            normalized_proposed=normalized_proposed,
            diagnostic_flags=["checklist_judge_not_configured"],
            diagnostics={
                "checklist_items": list(items),
                "evidence": evidence_result.diagnostics,
            },
            selected_proposal_status=proposal.proposal_status,
            extraction_lane=proposal.extraction_lane,
            failure_attribution=proposal.failure_attribution,
            complexity_tier=field_config.complexity_tier,
            grading_mode=field_config.grading_mode,
            is_proposed_abstained=is_proposed_abstained,
        )

    request = ChecklistRequest(
        run_id=loaded_run.metadata.run_id,
        row_id=gold_cell.row_id,
        column_name=gold_cell.column_name,
        cell_id=proposal.cell_id,
        field_description=field_config.description,
        gold_value="" if gold_cell.raw_value is None else str(gold_cell.raw_value),
        proposed_value="" if proposal.proposed_value is None else str(proposal.proposed_value),
        checklist_items=items,
        evidence_excerpt=_all_evidence_excerpts(proposal),
    )
    try:
        evaluation = checklist_judge.evaluate_checklist(request)
    except EvaluationError as exc:
        return ScoredCell(
            record_kind="gold_cell",
            run_id=loaded_run.metadata.run_id,
            row_id=gold_cell.row_id,
            column_name=gold_cell.column_name,
            cell_id=proposal.cell_id,
            gold_value=gold_cell.raw_value,
            proposed_value=proposal.proposed_value,
            field_type=field_config.field_type,
            scoring_policy="atomic_checklist",
            is_gold_present=True,
            is_gold_empty=False,
            was_scored=False,
            is_correct=None,
            join_status="matched",
            comparison_kind="atomic_checklist",
            evidence_outcome=evidence_result.outcome,
            proposal_count=1,
            anchor_valid=evidence_result.anchor_valid,
            evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
            row_index=gold_cell.row_index,
            normalized_gold=normalized_gold,
            normalized_proposed=normalized_proposed,
            diagnostic_flags=["checklist_judge_failed"],
            diagnostics={
                "error_message": str(exc),
                "checklist_items": list(items),
                "evidence": evidence_result.diagnostics,
            },
            selected_proposal_status=proposal.proposal_status,
            extraction_lane=proposal.extraction_lane,
            failure_attribution="judge_failure",
            complexity_tier=field_config.complexity_tier,
            grading_mode=field_config.grading_mode,
            is_proposed_abstained=is_proposed_abstained,
        )

    if evaluation.error_message:
        return ScoredCell(
            record_kind="gold_cell",
            run_id=loaded_run.metadata.run_id,
            row_id=gold_cell.row_id,
            column_name=gold_cell.column_name,
            cell_id=proposal.cell_id,
            gold_value=gold_cell.raw_value,
            proposed_value=proposal.proposed_value,
            field_type=field_config.field_type,
            scoring_policy="atomic_checklist",
            is_gold_present=True,
            is_gold_empty=False,
            was_scored=False,
            is_correct=None,
            join_status="matched",
            comparison_kind="atomic_checklist",
            evidence_outcome=evidence_result.outcome,
            proposal_count=1,
            anchor_valid=evidence_result.anchor_valid,
            evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
            row_index=gold_cell.row_index,
            normalized_gold=normalized_gold,
            normalized_proposed=normalized_proposed,
            judge_model_id=evaluation.model_id,
            diagnostic_flags=["checklist_judge_failed"],
            diagnostics={
                "error_message": evaluation.error_message,
                "checklist_items": list(items),
                "evidence": evidence_result.diagnostics,
            },
            selected_proposal_status=proposal.proposal_status,
            extraction_lane=proposal.extraction_lane,
            failure_attribution="judge_failure",
            complexity_tier=field_config.complexity_tier,
            grading_mode=field_config.grading_mode,
            is_proposed_abstained=is_proposed_abstained,
        )

    threshold = 1.0 if len(items) <= 2 else (2.0 / 3.0 - 1e-6)
    faithfulness_flag = str(getattr(evaluation, "faithfulness_flag", "CLEAN") or "CLEAN").strip().upper()
    faithfulness_reason = str(getattr(evaluation, "faithfulness_reason", "") or "").strip()
    raw_recall = (
        float(evaluation.raw_recall)
        if getattr(evaluation, "raw_recall", None) is not None
        else float(evaluation.score)
    )
    raw_judge_results = getattr(evaluation, "judge_results_by_label", None) or {}
    per_judge_results: dict[str, dict[str, Any]] = {}
    for label, info in raw_judge_results.items():
        j_flag = str(info.get("faithfulness_flag") or "CLEAN").strip().upper()
        j_raw_recall = (
            float(info["raw_recall"])
            if info.get("raw_recall") is not None
            else float(info.get("score", 0.0))
        )
        j_score = (
            float(info["score"])
            if info.get("score") is not None
            else compute_checklist_score(j_raw_recall, j_flag)
        )
        j_verdict = "correct" if (j_score >= threshold and j_flag == "CLEAN") else "incorrect"
        per_judge_results[label] = {
            **info,
            "verdict": j_verdict,
            "score": j_score,
            "raw_recall": j_raw_recall,
            "faithfulness_flag": j_flag,
        }

    is_multi_judge = len(per_judge_results) >= 2
    diagnostic_flags: list[str] = []
    if faithfulness_flag == "CONTRADICTION_OR_FABRICATION":
        score_value = float(evaluation.score) if is_multi_judge else 0.0
        is_correct = False
        diagnostic_flags.append("checklist_faithfulness_contradiction")
    elif faithfulness_flag == "SCOPE_INFLATION_OR_PRIOR_WORK":
        score_value = float(evaluation.score) if is_multi_judge else min(raw_recall * 0.5, 0.5)
        is_correct = False
        diagnostic_flags.append("checklist_scope_or_attribution_penalty")
    else:
        score_value = float(evaluation.score)
        is_correct = score_value >= threshold

    if len(str(proposal.proposed_value or "").split()) > 120:
        diagnostic_flags.append("checklist_excessive_verbosity")

    if per_judge_results:
        judge_scores = [float(info["score"]) for info in per_judge_results.values()]
        judge_score_mean = sum(judge_scores) / len(judge_scores)
        if is_multi_judge:
            cell_level_disagreement = len({info["verdict"] for info in per_judge_results.values()}) > 1
            faithfulness_disagreement = (
                len({info["faithfulness_flag"] for info in per_judge_results.values()}) > 1
            )
            if faithfulness_disagreement:
                diagnostic_flags.append("checklist_faithfulness_disagreement")
            item_disagreement = (
                int(getattr(evaluation, "item_disagreement_count", 0) or 0) > 0
                or any(int(info.get("item_disagreement_count") or 0) > 0 for info in per_judge_results.values())
            )
            if not item_disagreement:
                verdict_lists = [info.get("verdicts") or [] for info in per_judge_results.values()]
                if verdict_lists and all(isinstance(vl, list) for vl in verdict_lists):
                    max_items = max((len(vl) for vl in verdict_lists), default=0)
                    for idx in range(max_items):
                        item_vals = {
                            bool(vl[idx].get("satisfied"))
                            for vl in verdict_lists
                            if idx < len(vl) and isinstance(vl[idx], dict)
                        }
                        if len(item_vals) > 1:
                            item_disagreement = True
                            break
            judge_disagreement = bool(
                cell_level_disagreement or item_disagreement or faithfulness_disagreement
            )
        else:
            judge_disagreement = False
    else:
        judge_score_mean = score_value
        judge_disagreement = False

    if judge_disagreement:
        diagnostic_flags.append("judge_disagreement")

    return ScoredCell(
        record_kind="gold_cell",
        run_id=loaded_run.metadata.run_id,
        row_id=gold_cell.row_id,
        column_name=gold_cell.column_name,
        cell_id=proposal.cell_id,
        gold_value=gold_cell.raw_value,
        proposed_value=proposal.proposed_value,
        field_type=field_config.field_type,
        scoring_policy="atomic_checklist",
        is_gold_present=True,
        is_gold_empty=False,
        was_scored=True,
        is_correct=is_correct,
        join_status="matched",
        comparison_kind="atomic_checklist",
        evidence_outcome=evidence_result.outcome,
        proposal_count=1,
        anchor_valid=evidence_result.anchor_valid,
        evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
        row_index=gold_cell.row_index,
        normalized_gold=normalized_gold,
        normalized_proposed=normalized_proposed,
        judge_model_id=evaluation.model_id,
        judge_prompt_version=CHECKLIST_PROMPT_VERSION,
        judge_results=per_judge_results,
        judge_score_mean=judge_score_mean,
        judge_disagreement=judge_disagreement,
        diagnostic_flags=diagnostic_flags,
        diagnostics={
            "checklist_threshold": threshold,
            "checklist_prompt_version": CHECKLIST_PROMPT_VERSION,
            "faithfulness_flag": faithfulness_flag,
            "faithfulness_reason": faithfulness_reason,
            "raw_recall": raw_recall,
            "checklist_judges": per_judge_results,
            "item_disagreement_count": int(getattr(evaluation, "item_disagreement_count", 0) or 0),
            "item_disagreement_rate": float(getattr(evaluation, "item_disagreement_rate", 0.0) or 0.0),
            "evidence": evidence_result.diagnostics,
        },
        selected_proposal_status=proposal.proposal_status,
        extraction_lane=proposal.extraction_lane,
        failure_attribution=proposal.failure_attribution,
        complexity_tier=field_config.complexity_tier,
        grading_mode=field_config.grading_mode,
        is_proposed_abstained=is_proposed_abstained,
        checklist_score=score_value,
        checklist_results=[verdict.to_dict() for verdict in evaluation.verdicts],
        cell_score=score_value,
    )


def _prepare_text_cell(
    *,
    loaded_run: LoadedRun,
    gold_cell: Any,
    proposal: Any,
    field_config: ResolvedFieldConfig,
    evidence_result: Any,
    judge_configs: dict[str, JudgeConfig],
    sequence: int,
    enable_text_exact_match_fast_path: bool,
    is_proposed_abstained: bool = False,
) -> ScoredCell | _PendingJudgeCell:
    normalized_gold = normalize_text_for_match(gold_cell.raw_value)
    normalized_proposed = normalize_text_for_match(proposal.proposed_value)
    text_diagnostics = {
        **text_overlap_diagnostics(gold_cell.raw_value, proposal.proposed_value),
        "normalized_gold_text": normalized_gold,
        "normalized_proposed_text": normalized_proposed,
    }
    if (
        enable_text_exact_match_fast_path
        and normalized_gold is not None
        and normalized_gold == normalized_proposed
    ):
        return ScoredCell(
            record_kind="gold_cell",
            run_id=loaded_run.metadata.run_id,
            row_id=gold_cell.row_id,
            column_name=gold_cell.column_name,
            cell_id=proposal.cell_id,
            gold_value=gold_cell.raw_value,
            proposed_value=proposal.proposed_value,
            field_type=field_config.field_type,
            scoring_policy="deterministic",
            is_gold_present=True,
            is_gold_empty=False,
            was_scored=True,
            is_correct=True,
            join_status="matched",
            comparison_kind="text",
            evidence_outcome=evidence_result.outcome,
            proposal_count=1,
            anchor_valid=evidence_result.anchor_valid,
            evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
            row_index=gold_cell.row_index,
            normalized_gold=normalized_gold,
            normalized_proposed=normalized_proposed,
            diagnostic_flags=["text_exact_match_fast_path"],
            diagnostics={
                "text": text_diagnostics,
                "evidence": evidence_result.diagnostics,
            },
            selected_proposal_status=proposal.proposal_status,
            extraction_lane=proposal.extraction_lane,
            failure_attribution=proposal.failure_attribution,
            complexity_tier=field_config.complexity_tier,
            grading_mode=field_config.grading_mode,
            is_proposed_abstained=is_proposed_abstained,
        )
    if field_config.scoring_policy == "deterministic" or field_config.grading_mode == "deterministic":
        if field_config.multi_value:
            mv = compare_multi_value(
                gold_cell.raw_value,
                proposal.proposed_value,
                field_type="text",
                aliases=field_config.aliases,
                allowed_values=field_config.allowed_values,
            )
            is_correct = mv.is_correct
            det_gold = str(mv.normalized_gold)
            det_prop = str(mv.normalized_proposed)
            text_diagnostics["multi_value"] = mv.diagnostics
        else:
            det_gold = normalize_deterministic_text(gold_cell.raw_value, aliases=field_config.aliases)
            det_prop = normalize_deterministic_text(proposal.proposed_value, aliases=field_config.aliases)
            is_correct = det_gold is not None and det_gold == det_prop
        return ScoredCell(
            record_kind="gold_cell",
            run_id=loaded_run.metadata.run_id,
            row_id=gold_cell.row_id,
            column_name=gold_cell.column_name,
            cell_id=proposal.cell_id,
            gold_value=gold_cell.raw_value,
            proposed_value=proposal.proposed_value,
            field_type=field_config.field_type,
            scoring_policy="deterministic",
            is_gold_present=True,
            is_gold_empty=False,
            was_scored=True,
            is_correct=is_correct,
            join_status="matched",
            comparison_kind="text_deterministic" if field_config.grading_mode == "deterministic" else "text",
            evidence_outcome=evidence_result.outcome,
            proposal_count=1,
            anchor_valid=evidence_result.anchor_valid,
            evidence_present_but_unvalidated=evidence_result.evidence_present_but_unvalidated,
            row_index=gold_cell.row_index,
            normalized_gold=det_gold,
            normalized_proposed=det_prop,
            diagnostics={
                "text": text_diagnostics,
                "evidence": evidence_result.diagnostics,
            },
            selected_proposal_status=proposal.proposal_status,
            extraction_lane=proposal.extraction_lane,
            failure_attribution=proposal.failure_attribution,
            complexity_tier=field_config.complexity_tier,
            grading_mode=field_config.grading_mode,
            is_proposed_abstained=is_proposed_abstained,
        )
    if field_config.scoring_policy != "judge":
        raise ContractError(
            f"Unsupported text scoring policy '{field_config.scoring_policy}' for column '{gold_cell.column_name}'."
        )
    if not judge_configs:
        raise ContractError(
            "Judge-scored text fields require --judge-model or a deterministic text scoring override in schema/proposals."
        )
    ordered_labels = [label for label in ["judge_a", "judge_b"] if label in judge_configs] + [
        label for label in judge_configs if label not in {"judge_a", "judge_b"}
    ]
    return _PendingJudgeCell(
        sequence=sequence,
        loaded_run=loaded_run,
        gold_cell=gold_cell,
        proposal=proposal,
        field_config=field_config,
        evidence_result=evidence_result,
        normalized_gold=normalized_gold,
        normalized_proposed=normalized_proposed,
        text_diagnostics=text_diagnostics,
        ordered_labels=ordered_labels,
    )


def _execute_pending_judge_cells(
    pending_cells: list[_PendingJudgeCell],
    *,
    text_judges: dict[str, TextJudge],
    judge_configs: dict[str, JudgeConfig],
) -> tuple[dict[int, ScoredCell], list[Any], dict[str, Any]]:
    if not pending_cells:
        return {}, [], {
            "batched": True,
            "eligible_cell_count": 0,
            "batch_count": 0,
            "batches": [],
            "runtime_seconds_by_judge": {},
            "execution_order": [],
        }
    if not text_judges:
        raise ContractError(
            "Judge-scored text fields require --judge-model or a deterministic text scoring override in schema/proposals."
        )

    labels = [label for label in ["judge_a", "judge_b"] if label in judge_configs] + [
        label for label in judge_configs if label not in {"judge_a", "judge_b"}
    ]
    judge_results_by_sequence: dict[int, dict[str, dict[str, Any]]] = {
        pending.sequence: {} for pending in pending_cells
    }
    judge_records_by_sequence: dict[int, list[Any]] = {pending.sequence: [] for pending in pending_cells}
    all_records: list[Any] = []
    batches: list[dict[str, Any]] = []
    runtime_seconds_by_judge: dict[str, float] = {}
    execution_order: list[str] = []
    cleanup_failures: list[dict[str, Any]] = []

    for label in labels:
        judge_config = judge_configs[label]
        text_judge = text_judges.get(label)
        if text_judge is None:
            continue
        label_cells = [pending for pending in pending_cells if label in pending.ordered_labels]
        grouped: dict[tuple[str, str, float], list[_PendingJudgeCell]] = defaultdict(list)
        for pending in label_cells:
            grouped[(judge_config.provider, judge_config.model_id, judge_config.temperature)].append(pending)
        for (provider, model_id, temperature), group in grouped.items():
            batch_started = perf_counter()
            batch_failed = 0
            for pending in group:
                judge_request = build_judge_request(
                    judge_config=judge_config,
                    run_id=pending.loaded_run.metadata.run_id,
                    row_id=pending.gold_cell.row_id,
                    column_name=pending.gold_cell.column_name,
                    cell_id=pending.proposal.cell_id,
                    gold_value=pending.gold_cell.raw_value,
                    proposed_value=pending.proposal.proposed_value,
                    field_description=pending.field_config.description,
                    evidence_excerpt=_first_evidence_excerpt(pending.proposal),
                )
                judge_failure_message = None
                try:
                    judge_response = text_judge.judge(judge_request)
                except EvaluationError as exc:
                    batch_failed += 1
                    judge_failure_message = str(exc)
                    judge_response = JudgeResponse(
                        verdict="unclear",
                        rationale_label="judge_error",
                        metadata={
                            "provider": judge_config.provider,
                            "configured_model_id": judge_config.model_id,
                            "resolved_model_id": None,
                            "error_message": judge_failure_message,
                        },
                    )
                if judge_response.verdict not in {"correct", "incorrect", "unclear"}:
                    raise EvaluationError(f"Unsupported judge verdict '{judge_response.verdict}'.")
                judge_record = judge_record_from_result(
                    judge_config=judge_config,
                    judge_request=judge_request,
                    judge_response=judge_response,
                )
                all_records.append(judge_record)
                judge_records_by_sequence[pending.sequence].append(judge_record)
                judge_results_by_sequence[pending.sequence][label] = {
                    "verdict": judge_response.verdict,
                    "configured_model_id": judge_config.model_id,
                    "resolved_model_id": judge_record.judge_resolved_model_id,
                    "judge_quantization": judge_record.judge_quantization,
                    "response_mode": judge_record.judge_response_mode,
                    "prompt_version": judge_request.prompt_version,
                    "prompt_hash": judge_request.prompt_hash,
                    "input_hash": judge_request.input_hash,
                    "provider": judge_config.provider,
                    "temperature": judge_config.temperature,
                    "rationale_label": judge_response.rationale_label,
                    "error_message": judge_failure_message,
                }
            runtime_seconds = perf_counter() - batch_started
            runtime_seconds_by_judge[label] = runtime_seconds_by_judge.get(label, 0.0) + runtime_seconds
            execution_order.append(label)
            batches.append(
                {
                    "judge_label": label,
                    "provider": provider,
                    "model_id": model_id,
                    "temperature": temperature,
                    "eligible_cell_count": len(group),
                    "request_failed_count": batch_failed,
                    "runtime_seconds": runtime_seconds,
                }
            )
            cleanup = getattr(text_judge, "cleanup_model_residency", None)
            if callable(cleanup):
                try:
                    cleanup()
                except Exception as exc:
                    cleanup_failures.append(
                        {
                            "judge_label": label,
                            "provider": provider,
                            "model_id": model_id,
                            "message": str(exc),
                        }
                    )

    judged_cells = {
        pending.sequence: _merge_judged_text_cell(
            pending,
            judge_results=judge_results_by_sequence[pending.sequence],
            judge_records=judge_records_by_sequence[pending.sequence],
        )
        for pending in pending_cells
    }
    summary = {
        "batched": True,
        "execution_policy": "judge_major_grouped_by_provider_model_settings",
        "eligible_cell_count": len(pending_cells),
        "configured_labels": labels,
        "batch_count": len(batches),
        "batches": batches,
        "batch_counts_by_judge": {label: sum(1 for batch in batches if batch["judge_label"] == label) for label in labels},
        "eligible_cell_counts_by_judge": {
            label: sum(int(batch["eligible_cell_count"]) for batch in batches if batch["judge_label"] == label)
            for label in labels
        },
        "runtime_seconds_by_judge": runtime_seconds_by_judge,
        "execution_order": execution_order,
        "model_switch_count": _count_model_switches(batches),
        "cleanup_failures": cleanup_failures,
    }
    return judged_cells, all_records, summary


def _merge_judged_text_cell(
    pending: _PendingJudgeCell,
    *,
    judge_results: dict[str, dict[str, Any]],
    judge_records: list[Any],
) -> ScoredCell:
    judge_scores: list[float] = []
    for result in judge_results.values():
        if result.get("verdict") == "correct":
            judge_scores.append(1.0)
        elif result.get("verdict") == "incorrect":
            judge_scores.append(0.0)

    primary_label = pending.ordered_labels[0] if pending.ordered_labels else None
    primary_result = judge_results.get(primary_label or "", {})
    from .consensus import consensus_verdict
    primary_verdict = consensus_verdict(judge_results, truncated=any(record.input_was_truncated for record in judge_records))
    was_scored = primary_verdict in {"correct", "incorrect"}
    is_correct = (primary_verdict == "correct") if was_scored else None
    judge_score_mean = (sum(judge_scores) / len(judge_scores)) if judge_scores else None
    deterministic_verdicts = [
        str(result.get("verdict"))
        for result in judge_results.values()
        if result.get("verdict") in {"correct", "incorrect"}
    ]
    judge_disagreement = len(set(deterministic_verdicts)) > 1 if len(deterministic_verdicts) >= 2 else False
    diagnostic_flags = []
    if any(record.input_was_truncated for record in judge_records):
        diagnostic_flags.append("judge_input_truncated")
    if any(result.get("verdict") == "unclear" for result in judge_results.values()):
        diagnostic_flags.append("judge_verdict_unclear")
    if any(result.get("error_message") for result in judge_results.values()):
        diagnostic_flags.append("judge_request_failed")
    if judge_disagreement:
        diagnostic_flags.append("judge_disagreement")

    return ScoredCell(
        record_kind="gold_cell",
        run_id=pending.loaded_run.metadata.run_id,
        row_id=pending.gold_cell.row_id,
        column_name=pending.gold_cell.column_name,
        cell_id=pending.proposal.cell_id,
        gold_value=pending.gold_cell.raw_value,
        proposed_value=pending.proposal.proposed_value,
        field_type=pending.field_config.field_type,
        scoring_policy=pending.field_config.scoring_policy,
        is_gold_present=True,
        is_gold_empty=False,
        was_scored=was_scored,
        is_correct=is_correct,
        join_status="matched",
        comparison_kind="text",
        evidence_outcome=pending.evidence_result.outcome,
        proposal_count=1,
        anchor_valid=pending.evidence_result.anchor_valid,
        evidence_present_but_unvalidated=pending.evidence_result.evidence_present_but_unvalidated,
        row_index=pending.gold_cell.row_index,
        normalized_gold=pending.normalized_gold,
        normalized_proposed=pending.normalized_proposed,
        judge_provider=primary_result.get("provider"),
        judge_configured_model_id=primary_result.get("configured_model_id"),
        judge_resolved_model_id=primary_result.get("resolved_model_id"),
        judge_verdict=primary_verdict,
        judge_response_mode=primary_result.get("response_mode"),
        judge_model_id=primary_result.get("configured_model_id"),
        judge_prompt_version=primary_result.get("prompt_version"),
        judge_prompt_hash=primary_result.get("prompt_hash"),
        judge_temperature=primary_result.get("temperature"),
        judge_input_hash=primary_result.get("input_hash"),
        judge_results=judge_results,
        judge_score_mean=judge_score_mean,
        judge_disagreement=judge_disagreement,
        diagnostic_flags=diagnostic_flags,
        diagnostics={
            "text": pending.text_diagnostics,
            "metadata_diagnostics": pending.proposal.metadata_diagnostics,
            "judge": {
                "provider": primary_result.get("provider"),
                "configured_model_id": primary_result.get("configured_model_id"),
                "resolved_model_id": primary_result.get("resolved_model_id"),
                "verdict": primary_verdict,
                "response_mode": primary_result.get("response_mode"),
                "rationale_label": primary_result.get("rationale_label"),
                "input_was_truncated": any(record.input_was_truncated for record in judge_records),
                "error_message": primary_result.get("error_message"),
            },
            "judges": {
                label: {
                    **result,
                    "score": _score_for_verdict(str(result.get("verdict"))) if result.get("verdict") is not None else None,
                }
                for label, result in judge_results.items()
            },
            "evidence": pending.evidence_result.diagnostics,
        },
        selected_proposal_status=pending.proposal.proposal_status,
        extraction_lane=pending.proposal.extraction_lane,
        failure_attribution=(
            "judge_failure"
            if any(result.get("error_message") for result in judge_results.values())
            else ("judge_unclear" if primary_verdict == "unclear" else pending.proposal.failure_attribution)
        ),
        complexity_tier=pending.field_config.complexity_tier,
        grading_mode=pending.field_config.grading_mode,
        is_proposed_abstained=is_abstained_proposal(
            pending.proposal.proposed_value,
            pending.proposal.proposal_status,
        ),
    )


def _count_model_switches(batches: list[dict[str, Any]]) -> int:
    switches = 0
    previous: tuple[str, str] | None = None
    for batch in batches:
        current = (str(batch.get("provider")), str(batch.get("model_id")))
        if previous is not None and current != previous:
            switches += 1
        previous = current
    return switches


def _first_evidence_excerpt(proposal: Any) -> str | None:
    for evidence_item in proposal.evidence_items:
        if evidence_item.quote_text:
            return evidence_item.quote_text
    return None


def _all_evidence_excerpts(proposal: Any, *, max_chars: int = 2000) -> str | None:
    excerpts = [
        str(evidence_item.quote_text).strip()
        for evidence_item in proposal.evidence_items
        if evidence_item.quote_text and str(evidence_item.quote_text).strip()
    ]
    if not excerpts:
        return None
    joined = "\n---\n".join(excerpts)
    if len(joined) > max_chars:
        return joined[:max_chars]
    return joined


def _is_correct_for_judge_verdict(verdict: str) -> bool | None:
    if verdict == "correct":
        return True
    if verdict == "incorrect":
        return False
    return None


def _score_for_verdict(verdict: str) -> float | None:
    if verdict == "correct":
        return 1.0
    if verdict == "incorrect":
        return 0.0
    return None


def _normalize_judge_runtime(
    *,
    text_judge: TextJudge | None,
    judge_config: JudgeConfig | None,
    text_judges: dict[str, TextJudge] | None,
    judge_configs: dict[str, JudgeConfig] | None,
) -> tuple[dict[str, TextJudge], dict[str, JudgeConfig]]:
    normalized_judges = dict(text_judges or {})
    normalized_configs = dict(judge_configs or {})
    if text_judge is not None and judge_config is not None and "judge_a" not in normalized_judges:
        normalized_judges["judge_a"] = text_judge
        normalized_configs["judge_a"] = JudgeConfig(**{**judge_config.__dict__, "label": "judge_a"})
    return normalized_judges, normalized_configs
