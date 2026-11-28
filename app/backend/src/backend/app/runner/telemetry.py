"""Per-run telemetry, statistics rollups, summary persistence, and provider artifact sync."""

from __future__ import annotations

import asyncio
import json
import pathlib
from dataclasses import dataclass
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Callable

from ..artifacts import (
    EVIDENCE_RECORD_SCHEMA_VERSION,
    RUN_BUNDLE_ARTIFACT_SCHEMA_VERSION,
    get_artifact_summary_path,
    get_provider_diagnostics_path,
    get_provider_model_management_path,
    get_provider_mode_path,
    get_provider_probe_path,
    get_provider_request_counts_path,
    get_provider_trace_path,
    get_reviewer_summary_path,
    get_run_dir,
    get_run_json_path,
    get_run_stats_path,
    get_run_summary_path,
    read_json,
    write_json,
)
from ..config import RunConfig
from ..extraction import load_evidence, load_proposals
from ..lifecycle import apply_transition
from ..provider import _canonical_structured_output_reason
from ..review_lookup import persist_review_lookup
from ..run_events import publish_run_update
from ..schemas import EvidenceSourceType, EvidenceStatus, RunStatus
from .cache import _relative_run_path
from .materialization import (
    _accumulate_chunk_type_counts,
    _empty_chunk_type_counts,
    _normalized_chunk_type_counts,
)

_STAGE_TIMING_KEYS = {
    "validating": "stage_validating_ms",
    "load_inputs": "stage_load_inputs_ms",
    "provider_init": "stage_provider_init_ms",
    "parse": "stage_parsing_ms",
    "match": "stage_matching_ms",
    "style_profiles": "stage_style_profiles_ms",
    "extraction": "stage_extraction_ms",
}


class RunTelemetry:
    """Per-run stats, stage timings, and artifact-persistence coordinator."""

    def __init__(
        self,
        *,
        run_id: str,
        config: RunConfig,
        output_dir: str,
        prompt_identity: dict[str, Any],
        ) -> None:
        self.run_id = run_id
        self.config = config
        self.output_dir = output_dir
        self.prompt_identity = prompt_identity
        self.run_dir = get_run_dir(output_dir, run_id)
        self.run_json_path = get_run_json_path(output_dir, run_id)
        self.run_stats_path = get_run_stats_path(output_dir, run_id)
        stats_started_at = datetime.now(timezone.utc).isoformat()
        self.run_started_perf = perf_counter()
        self.run_stats: dict[str, object] = {
        "run_id": run_id,
        "retrieval_mode": config.retrieval.mode,
        "provider_token": config.provider.token,
        "prompt_hash": prompt_identity["prompt_hash"],
        "prompt_bundle_id": prompt_identity["prompt_bundle_id"],
        "prompt_bundle_version": prompt_identity.get("prompt_bundle_version"),
        "prompt_bundle_path": prompt_identity["prompt_bundle_path"],
        "prompt_manifest_hash": prompt_identity["prompt_manifest_hash"],
        "prompt_bundle_hash": prompt_identity["prompt_bundle_hash"],
        "prompt_keys_used": prompt_identity.get("prompt_keys_used", []),
        "prompt_files": prompt_identity.get("prompt_files", {}),
        "per_run": {
            "started_at": stats_started_at,
            "completed_at": None,
            "run_total_ms": None,
            "stage_ms": {},
            "stage_timing_ms": {},
        },
        "per_pdf": {},
        "per_cell": [],
        "retrieval_policy_summary": {
            "query_modes": [],
            "scoring_profiles": [],
            "heuristic_tags": [],
            "hint_terms": [],
            "allowed_chunk_types": [],
            "include_captions_values": [],
            "include_tables_values": [],
            "include_neighbor_window_values": [],
            "top_k_values": [],
            "rerank_profiles": [],
        },
        "counters": {
            "provider_request_counts": {},
            "parse_errors": 0,
            "parse_warnings": 0,
            "parse_cache_hit_count": 0,
            "parse_cache_miss_count": 0,
            "parse_cache_rejected_count": 0,
            "matched_pdfs": 0,
            "unmatched_pdfs": 0,
            "ambiguous_pdfs": 0,
            "duplicate_conflict_pdfs": 0,
            "eligible_cells": 0,
            "processed_cells": 0,
            "recall_rescue_cells": 0,
            "whole_document_cells": 0,
            "needs_more_evidence_cells": 0,
            "figure_review_cells": 0,
            "figure_review_triggered_cells": 0,
            "figure_review_attempted_cells": 0,
            "figure_review_succeeded_cells": 0,
            "figure_review_failed_cells": 0,
            "figure_review_suppressed_cells": 0,
            "figure_review_hit_cells": 0,
            "figure_review_useful_cells": 0,
            "figure_review_rescue_cells": 0,
            "figure_review_hits_total": 0,
            "figure_review_succeeded_without_hit_count": 0,
            "figure_planner_attempt_count": 0,
            "figure_planner_success_count": 0,
            "figure_planner_skipped_count": 0,
            "figure_planner_fallback_count": 0,
            "structured_output_repair_count": 0,
            "structured_output_retry_count": 0,
            "candidate_selection_attempt_count": 0,
            "candidate_selection_value_change_count": 0,
            "candidate_selection_figure_override_blocked_count": 0,
            "recall_rescue_eligible_count": 0,
            "recall_rescue_skipped_count": 0,
            "whole_document_eligible_count": 0,
            "whole_document_skipped_count": 0,
            "pdf_count": 0,
            "eligible_cell_count": 0,
            "processed_cell_count": 0,
            "matched_pdf_count": 0,
            "unmatched_pdf_count": 0,
            "ambiguous_pdf_count": 0,
            "duplicate_conflict_pdf_count": 0,
            "cells_per_pdf": {},
            "retrieval_calls": 0,
            "retrieval_calls_per_pdf": {},
            "chunk_count_total": 0,
            "chunk_count_by_type": _empty_chunk_type_counts(),
            "chunk_build_count_per_pdf": {},
            "idf_build_count_per_pdf": {},
            "neighbor_chunks_added_count": 0,
            "chunk_build_repeated_work_count": 0,
            "idf_build_repeated_work_count": 0,
            "retrieval_repeated_work_count": 0,
            "persistent_index_source_counts": {},
            "rerank_changed_count": 0,
            "rerank_ms_total": 0.0,
            "text_model_call_count": 0,
            "vision_model_call_count": 0,
            "evidence_item_count": 0,
            "direct_quote_count": 0,
            "approximate_highlight_count": 0,
            "quote_plus_page_count": 0,
            "figure_derived_evidence_count": 0,
            "needs_more_evidence_count": 0,
            "recall_rescue_used_count": 0,
            "whole_document_used_count": 0,
            "figure_review_triggered_count": 0,
            "figure_review_attempted_count": 0,
            "figure_review_succeeded_count": 0,
            "figure_review_failed_count": 0,
            "figure_review_suppressed_count": 0,
        },
        "consistency": {},
        "recorded_at": stats_started_at,
        }
        self.stage_state = {"current": None, "started": None}


    def save_run(self, data: dict) -> None:
        write_json(self.run_json_path, data)
        asyncio.create_task(publish_run_update(dict(data)))


    async def cleanup_provider_models(
        self,
        provider_obj: object | None,
        *,
        phase_label: str,
        keep_model_ids: list[str] | None = None,
    ) -> None:
        if provider_obj is None:
            return
        cleanup = getattr(provider_obj, "cleanup_model_residency", None)
        if not callable(cleanup):
            return
        try:
            await cleanup(keep_model_ids=keep_model_ids, phase_label=phase_label)
        finally:
            if "run_dir" in locals():
                self.sync_provider_artifacts(run_data, provider_obj, self.run_dir)
                self.save_run_stats()


    def _finalize_active_stage(self) -> None:
        current_stage = self.stage_state.get("current")
        started = self.stage_state.get("started")
        if current_stage is None or started is None:
            return
        stage_ms = (perf_counter() - started) * 1000.0
        self.run_stats["per_run"]["stage_ms"][current_stage] = round(
            self.run_stats["per_run"]["stage_ms"].get(current_stage, 0.0) + stage_ms,
            3,
        )
        self.stage_state["current"] = None
        self.stage_state["started"] = None


    def ensure_pdf_stats(self, pdf_id: str) -> dict:
        per_pdf = self.run_stats.setdefault("per_pdf", {})
        if pdf_id not in per_pdf:
            per_pdf[pdf_id] = {
                "parse_pdf_ms": 0.0,
                "retrieval_prep_ms": 0.0,
                "retrieval_query_ms": 0.0,
                "retrieval_calls": 0,
                "chunk_build_count": 0,
                "idf_build_count": 0,
                "chunk_count_total": 0,
                "chunk_count_by_type": _empty_chunk_type_counts(),
                "persistent_index_source_counts": {},
                "rerank_changed_count": 0,
                "rerank_ms_total": 0.0,
                "neighbor_chunks_added_count": 0,
                "selected_chunk_count_total": 0,
                "candidate_chunk_count_total": 0,
                "cells_processed": 0,
                "pdf_cell_count": 0,
                "text_model_call_count": 0,
                "vision_model_call_count": 0,
                "evidence_item_count": 0,
            }
        return per_pdf[pdf_id]


    @staticmethod
    def _rollup_pdf_stats(per_pdf: dict[str, dict[str, Any]]) -> dict[str, Any]:
        retrieval_calls_per_pdf: dict[str, int] = {}
        chunk_build_count_per_pdf: dict[str, int] = {}
        idf_build_count_per_pdf: dict[str, int] = {}
        cells_per_pdf: dict[str, int] = {}
        chunk_count_by_type_total = _empty_chunk_type_counts()
        chunk_count_total = 0
        retrieval_calls_total = 0
        neighbor_chunks_added_count = 0
        chunk_build_repeated_work_count = 0
        idf_build_repeated_work_count = 0
        persistent_index_source_counts: dict[str, int] = {}
        rerank_changed_count = 0
        rerank_ms_total = 0.0

        for pdf_id, pdf_stats in sorted(per_pdf.items()):
            pdf_stats["chunk_count_by_type"] = _normalized_chunk_type_counts(pdf_stats.get("chunk_count_by_type"))
            pdf_source_counts = {
                str(source): int(count or 0)
                for source, count in (pdf_stats.get("persistent_index_source_counts") or {}).items()
            }
            pdf_stats["persistent_index_source_counts"] = pdf_source_counts
            pdf_stats["pdf_cell_count"] = int(pdf_stats.get("cells_processed", 0) or 0)
            pdf_stats["parse_pdf_ms"] = round(float(pdf_stats.get("parse_pdf_ms", 0.0) or 0.0), 3)
            pdf_stats["retrieval_prep_ms"] = round(float(pdf_stats.get("retrieval_prep_ms", 0.0) or 0.0), 3)
            pdf_stats["retrieval_query_ms"] = round(float(pdf_stats.get("retrieval_query_ms", 0.0) or 0.0), 3)
            pdf_stats["rerank_ms_total"] = round(float(pdf_stats.get("rerank_ms_total", 0.0) or 0.0), 3)

            retrieval_calls = int(pdf_stats.get("retrieval_calls", 0) or 0)
            chunk_build_count = int(pdf_stats.get("chunk_build_count", 0) or 0)
            idf_build_count = int(pdf_stats.get("idf_build_count", 0) or 0)
            neighbor_count = int(pdf_stats.get("neighbor_chunks_added_count", 0) or 0)
            pdf_rerank_changed_count = int(pdf_stats.get("rerank_changed_count", 0) or 0)

            retrieval_calls_per_pdf[pdf_id] = retrieval_calls
            chunk_build_count_per_pdf[pdf_id] = chunk_build_count
            idf_build_count_per_pdf[pdf_id] = idf_build_count
            cells_per_pdf[pdf_id] = int(pdf_stats.get("pdf_cell_count", 0) or 0)

            retrieval_calls_total += retrieval_calls
            neighbor_chunks_added_count += neighbor_count
            rerank_changed_count += pdf_rerank_changed_count
            rerank_ms_total += float(pdf_stats.get("rerank_ms_total", 0.0) or 0.0)
            chunk_build_repeated_work_count += max(chunk_build_count - 1, 0)
            idf_build_repeated_work_count += max(idf_build_count - 1, 0)
            chunk_count_total += int(pdf_stats.get("chunk_count_total", 0) or 0)
            chunk_count_by_type_total = _accumulate_chunk_type_counts(
                chunk_count_by_type_total,
                pdf_stats["chunk_count_by_type"],
            )
            for source, count in pdf_source_counts.items():
                persistent_index_source_counts[source] = persistent_index_source_counts.get(source, 0) + count

        return {
            "retrieval_calls_per_pdf": retrieval_calls_per_pdf,
            "chunk_build_count_per_pdf": chunk_build_count_per_pdf,
            "idf_build_count_per_pdf": idf_build_count_per_pdf,
            "cells_per_pdf": cells_per_pdf,
            "chunk_count_by_type_total": chunk_count_by_type_total,
            "chunk_count_total": chunk_count_total,
            "retrieval_calls_total": retrieval_calls_total,
            "neighbor_chunks_added_count": neighbor_chunks_added_count,
            "chunk_build_repeated_work_count": chunk_build_repeated_work_count,
            "idf_build_repeated_work_count": idf_build_repeated_work_count,
            "persistent_index_source_counts": persistent_index_source_counts,
            "rerank_changed_count": rerank_changed_count,
            "rerank_ms_total": rerank_ms_total,
        }

    @staticmethod
    def _rollup_retrieval_policies(per_cell: list[dict[str, Any]], retrieval_policy_summary: dict[str, Any]) -> None:
        query_modes: set[str] = set()
        scoring_profiles: set[str] = set()
        heuristic_tags: set[str] = set()
        hint_terms: set[str] = set()
        allowed_chunk_types: set[str] = set()
        include_captions_values: set[bool] = set()
        include_tables_values: set[bool] = set()
        include_neighbor_window_values: set[bool] = set()
        top_k_values: set[int] = set()
        rerank_profiles: set[str] = set()

        for cell in per_cell:
            policy = cell.get("retrieval_policy")
            if not isinstance(policy, dict):
                continue
            query_mode = policy.get("query_mode")
            if isinstance(query_mode, str) and query_mode:
                query_modes.add(query_mode)
            scoring_profile = policy.get("scoring_profile")
            if isinstance(scoring_profile, str) and scoring_profile:
                scoring_profiles.add(scoring_profile)
            for tag in policy.get("heuristic_tags", []):
                if isinstance(tag, str) and tag:
                    heuristic_tags.add(tag)
            for term in policy.get("hint_terms", []):
                if isinstance(term, str) and term:
                    hint_terms.add(term)
            for chunk_type in policy.get("allowed_chunk_types", []):
                if isinstance(chunk_type, str) and chunk_type:
                    allowed_chunk_types.add(chunk_type)
            if isinstance(policy.get("include_captions"), bool):
                include_captions_values.add(bool(policy.get("include_captions")))
            if isinstance(policy.get("include_tables"), bool):
                include_tables_values.add(bool(policy.get("include_tables")))
            if isinstance(policy.get("include_neighbor_window"), bool):
                include_neighbor_window_values.add(bool(policy.get("include_neighbor_window")))
            top_k = policy.get("top_k")
            if isinstance(top_k, int):
                top_k_values.add(top_k)
            rerank_profile = policy.get("rerank_profile")
            if isinstance(rerank_profile, str) and rerank_profile:
                rerank_profiles.add(rerank_profile)

        retrieval_policy_summary.update(
            {
                "query_modes": sorted(query_modes),
                "scoring_profiles": sorted(scoring_profiles),
                "heuristic_tags": sorted(heuristic_tags),
                "hint_terms": sorted(hint_terms),
                "allowed_chunk_types": sorted(allowed_chunk_types),
                "include_captions_values": sorted(include_captions_values),
                "include_tables_values": sorted(include_tables_values),
                "include_neighbor_window_values": sorted(include_neighbor_window_values),
                "top_k_values": sorted(top_k_values),
                "rerank_profiles": sorted(rerank_profiles),
            }
        )

    def refresh_run_stats_rollups(self) -> None:
        per_run = self.run_stats.setdefault("per_run", {})
        counters = self.run_stats.setdefault("counters", {})
        per_pdf = self.run_stats.setdefault("per_pdf", {})
        per_cell = self.run_stats.setdefault("per_cell", [])
        retrieval_policy_summary = self.run_stats.setdefault("retrieval_policy_summary", {})

        stage_ms = per_run.get("stage_ms", {})
        per_run["stage_timing_ms"] = {
            timing_key: round(float(stage_ms.get(stage_name, 0.0) or 0.0), 3)
            for stage_name, timing_key in _STAGE_TIMING_KEYS.items()
        }
        per_run["stage_total_ms_recorded"] = round(
            sum(float(value or 0.0) for value in stage_ms.values()),
            3,
        )

        pdf_rollup = self._rollup_pdf_stats(per_pdf)
        retrieval_calls_per_pdf = pdf_rollup["retrieval_calls_per_pdf"]
        chunk_build_count_per_pdf = pdf_rollup["chunk_build_count_per_pdf"]
        idf_build_count_per_pdf = pdf_rollup["idf_build_count_per_pdf"]
        cells_per_pdf = pdf_rollup["cells_per_pdf"]
        chunk_count_by_type_total = pdf_rollup["chunk_count_by_type_total"]
        chunk_count_total = pdf_rollup["chunk_count_total"]
        retrieval_calls_total = pdf_rollup["retrieval_calls_total"]
        neighbor_chunks_added_count = pdf_rollup["neighbor_chunks_added_count"]
        chunk_build_repeated_work_count = pdf_rollup["chunk_build_repeated_work_count"]
        idf_build_repeated_work_count = pdf_rollup["idf_build_repeated_work_count"]
        persistent_index_source_counts = pdf_rollup["persistent_index_source_counts"]
        rerank_changed_count = pdf_rollup["rerank_changed_count"]
        rerank_ms_total = pdf_rollup["rerank_ms_total"]

        proposals = load_proposals(self.run_dir) if self.run_dir.exists() else []
        evidence_records = load_evidence(self.run_dir) if self.run_dir.exists() else []
        proposal_by_id = {proposal.proposal_id: proposal for proposal in proposals}
        evidence_by_proposal_id: dict[str, list] = {}
        for evidence in evidence_records:
            evidence_by_proposal_id.setdefault(evidence.proposal_id, []).append(evidence)

        evidence_item_count = len(evidence_records)
        direct_quote_count = 0
        approximate_highlight_count = 0
        quote_plus_page_count = 0
        figure_derived_evidence_count = 0

        for evidence in evidence_records:
            if evidence.source_type == EvidenceSourceType.direct_quote:
                direct_quote_count += 1
            elif evidence.source_type == EvidenceSourceType.approximate_highlight:
                approximate_highlight_count += 1
            elif evidence.source_type == EvidenceSourceType.quote_plus_page:
                quote_plus_page_count += 1
            if bool(evidence.is_figure_derived):
                figure_derived_evidence_count += 1

        for cell_stats in per_cell:
            cell_stats.setdefault("retrieval_query_ms", 0.0)
            cell_stats.setdefault("retrieval_prep_ms", 0.0)
            cell_stats.setdefault("text_model_ms", 0.0)
            cell_stats.setdefault("evidence_anchoring_ms", 0.0)
            cell_stats.setdefault("figure_review_ms", 0.0)
            cell_stats.setdefault("cell_total_ms", 0.0)
            cell_stats.setdefault("neighbor_chunks_added_count", 0)
            cell_stats.setdefault("rerank_profile", None)
            cell_stats.setdefault("rerank_ms", 0.0)
            cell_stats.setdefault("rerank_changed_count", 0)
            proposal_id = str(cell_stats.get("proposal_id") or "")
            proposal = proposal_by_id.get(proposal_id)
            proposal_evidence = evidence_by_proposal_id.get(proposal_id, [])
            cell_stats["evidence_item_count"] = len(proposal_evidence)
            cell_stats["direct_quote_count"] = sum(
                1 for evidence in proposal_evidence if evidence.source_type == EvidenceSourceType.direct_quote
            )
            cell_stats["approximate_highlight_count"] = sum(
                1 for evidence in proposal_evidence if evidence.source_type == EvidenceSourceType.approximate_highlight
            )
            cell_stats["quote_plus_page_count"] = sum(
                1 for evidence in proposal_evidence if evidence.source_type == EvidenceSourceType.quote_plus_page
            )
            cell_stats["figure_derived_evidence_count"] = sum(
                1 for evidence in proposal_evidence if bool(evidence.is_figure_derived)
            )
            if proposal is not None:
                cell_stats.setdefault("warning_flags", list(proposal.warning_flags))

        evidence_counts_per_pdf: dict[str, int] = {}
        for proposal_id, proposal in proposal_by_id.items():
            pdf_id = str(proposal.pdf_id or "")
            if not pdf_id:
                continue
            evidence_counts_per_pdf[pdf_id] = evidence_counts_per_pdf.get(pdf_id, 0) + len(
                evidence_by_proposal_id.get(proposal_id, [])
            )
        for pdf_id, pdf_stats in per_pdf.items():
            pdf_stats["evidence_item_count"] = int(evidence_counts_per_pdf.get(pdf_id, 0) or 0)

        text_model_call_count = sum(int(cell.get("text_model_calls", 0) or 0) for cell in per_cell)
        vision_model_call_count = sum(int(cell.get("figure_review_calls", 0) or 0) for cell in per_cell)
        needs_more_evidence_count = sum(1 for cell in per_cell if bool(cell.get("needs_more_evidence")))
        recall_rescue_used_count = sum(1 for cell in per_cell if bool(cell.get("recall_rescue_used")))
        whole_document_used_count = sum(1 for cell in per_cell if bool(cell.get("whole_document_used")))
        figure_review_triggered_count = sum(1 for cell in per_cell if bool(cell.get("figure_review_triggered")))
        figure_review_attempted_count = sum(1 for cell in per_cell if bool(cell.get("figure_review_attempted")))
        figure_review_succeeded_count = sum(1 for cell in per_cell if bool(cell.get("figure_review_succeeded")))
        figure_review_failed_count = sum(1 for cell in per_cell if bool(cell.get("figure_review_failed")))
        figure_review_suppressed_count = sum(
            1
            for cell in per_cell
            if isinstance(cell.get("figure_review_diagnostics"), dict)
            and bool(cell["figure_review_diagnostics"].get("suppressed"))
        )
        figure_review_succeeded_without_hit_count = sum(
            int(cell["figure_review_diagnostics"].get("succeeded_without_hit_count", 0) or 0)
            for cell in per_cell
            if isinstance(cell.get("figure_review_diagnostics"), dict)
        )
        candidate_selection_attempt_count = sum(int(cell.get("candidate_selection_calls", 0) or 0) for cell in per_cell)
        candidate_selection_value_change_count = sum(1 for cell in per_cell if bool(cell.get("candidate_selection_value_changed")))
        structured_output_repair_count = sum(
            int((cell.get("provider_diagnostics") or {}).get("repair_count", 0) or 0)
            for cell in per_cell
            if isinstance(cell.get("provider_diagnostics"), dict)
        )
        structured_output_retry_count = sum(
            int((cell.get("provider_diagnostics") or {}).get("retry_count", 0) or 0)
            for cell in per_cell
            if isinstance(cell.get("provider_diagnostics"), dict)
        )
        figure_planner_attempt_count = sum(
            1
            for cell in per_cell
            if isinstance(cell.get("figure_planner_diagnostics"), dict)
            and bool(cell["figure_planner_diagnostics"].get("attempted"))
        )
        figure_planner_success_count = sum(
            1
            for cell in per_cell
            if isinstance(cell.get("figure_planner_diagnostics"), dict)
            and bool(cell["figure_planner_diagnostics"].get("succeeded"))
        )
        figure_planner_skipped_count = sum(
            1
            for cell in per_cell
            if isinstance(cell.get("figure_planner_diagnostics"), dict)
            and bool(cell["figure_planner_diagnostics"].get("attempted"))
            and not bool(cell["figure_planner_diagnostics"].get("needs_vision"))
        )
        figure_planner_fallback_count = sum(
            1
            for cell in per_cell
            if isinstance(cell.get("figure_planner_diagnostics"), dict)
            and bool(cell["figure_planner_diagnostics"].get("fallback_to_heuristic_shortlist"))
        )
        candidate_selection_figure_override_blocked_count = sum(
            1
            for cell in per_cell
            if isinstance(cell.get("selection_diagnostics"), dict)
            and bool(cell["selection_diagnostics"].get("figure_override_blocked"))
        )
        recall_rescue_eligible_count = sum(1 for cell in per_cell if bool(cell.get("recall_rescue_eligible")))
        recall_rescue_skipped_count = sum(
            1
            for cell in per_cell
            if bool(cell.get("recall_rescue_eligible")) and not bool(cell.get("recall_rescue_used"))
        )
        whole_document_eligible_count = sum(1 for cell in per_cell if bool(cell.get("whole_document_eligible")))
        whole_document_skipped_count = sum(
            1
            for cell in per_cell
            if bool(cell.get("whole_document_eligible")) and not bool(cell.get("whole_document_used"))
        )
        processed_cell_count = len(per_cell)
        self._rollup_retrieval_policies(per_cell, retrieval_policy_summary)

        counters["pdf_count"] = max(int(counters.get("pdf_count", 0) or 0), len(per_pdf))
        counters["eligible_cell_count"] = int(counters.get("eligible_cells", 0) or 0)
        counters["processed_cell_count"] = processed_cell_count
        counters["matched_pdf_count"] = int(counters.get("matched_pdfs", 0) or 0)
        counters["unmatched_pdf_count"] = int(counters.get("unmatched_pdfs", 0) or 0)
        counters["ambiguous_pdf_count"] = int(counters.get("ambiguous_pdfs", 0) or 0)
        counters["duplicate_conflict_pdf_count"] = int(counters.get("duplicate_conflict_pdfs", 0) or 0)
        counters["cells_per_pdf"] = cells_per_pdf
        counters["retrieval_calls"] = retrieval_calls_total
        counters["retrieval_calls_per_pdf"] = retrieval_calls_per_pdf
        counters["chunk_count_total"] = chunk_count_total
        counters["chunk_count_by_type"] = chunk_count_by_type_total
        counters["chunk_build_count_per_pdf"] = chunk_build_count_per_pdf
        counters["idf_build_count_per_pdf"] = idf_build_count_per_pdf
        counters["neighbor_chunks_added_count"] = neighbor_chunks_added_count
        counters["chunk_build_repeated_work_count"] = chunk_build_repeated_work_count
        counters["idf_build_repeated_work_count"] = idf_build_repeated_work_count
        counters["retrieval_repeated_work_count"] = (
            chunk_build_repeated_work_count + idf_build_repeated_work_count
        )
        counters["persistent_index_source_counts"] = persistent_index_source_counts
        counters["rerank_changed_count"] = rerank_changed_count
        counters["rerank_ms_total"] = round(rerank_ms_total, 3)
        counters["text_model_call_count"] = text_model_call_count
        counters["vision_model_call_count"] = vision_model_call_count
        counters["evidence_item_count"] = evidence_item_count
        counters["direct_quote_count"] = direct_quote_count
        counters["approximate_highlight_count"] = approximate_highlight_count
        counters["quote_plus_page_count"] = quote_plus_page_count
        counters["figure_derived_evidence_count"] = figure_derived_evidence_count
        counters["needs_more_evidence_count"] = needs_more_evidence_count
        counters["recall_rescue_used_count"] = recall_rescue_used_count
        counters["whole_document_used_count"] = whole_document_used_count
        counters["figure_review_triggered_count"] = figure_review_triggered_count
        counters["figure_review_attempted_count"] = figure_review_attempted_count
        counters["figure_review_succeeded_count"] = figure_review_succeeded_count
        counters["figure_review_failed_count"] = figure_review_failed_count
        counters["figure_review_suppressed_count"] = figure_review_suppressed_count
        counters["figure_review_succeeded_without_hit_count"] = figure_review_succeeded_without_hit_count
        counters["figure_planner_attempt_count"] = figure_planner_attempt_count
        counters["figure_planner_success_count"] = figure_planner_success_count
        counters["figure_planner_skipped_count"] = figure_planner_skipped_count
        counters["figure_planner_fallback_count"] = figure_planner_fallback_count
        counters["structured_output_repair_count"] = structured_output_repair_count
        counters["structured_output_retry_count"] = structured_output_retry_count
        counters["candidate_selection_attempt_count"] = candidate_selection_attempt_count
        counters["candidate_selection_value_change_count"] = candidate_selection_value_change_count
        counters["candidate_selection_figure_override_blocked_count"] = candidate_selection_figure_override_blocked_count
        counters["recall_rescue_eligible_count"] = recall_rescue_eligible_count
        counters["recall_rescue_skipped_count"] = recall_rescue_skipped_count
        counters["whole_document_eligible_count"] = whole_document_eligible_count
        counters["whole_document_skipped_count"] = whole_document_skipped_count

        self.run_stats["consistency"] = {
            "processed_cells_match_per_cell_records": int(counters.get("processed_cells", 0) or 0) == processed_cell_count,
            "retrieval_calls_match_per_pdf_sum": retrieval_calls_total == sum(retrieval_calls_per_pdf.values()),
            "evidence_items_match_persisted_records": evidence_item_count == sum(
                len(items) for items in evidence_by_proposal_id.values()
            ),
            "per_pdf_evidence_items_match_persisted_records": evidence_item_count == sum(
                int(pdf_stats.get("evidence_item_count", 0) or 0)
                for pdf_stats in per_pdf.values()
                if isinstance(pdf_stats, dict)
            ),
            "text_model_calls_match_per_cell_sum": text_model_call_count == sum(
                int(cell.get("text_model_calls", 0) or 0) for cell in per_cell
            ),
            "vision_model_calls_match_per_cell_sum": vision_model_call_count == sum(
                int(cell.get("figure_review_calls", 0) or 0) for cell in per_cell
            ),
        }


    def _load_provider_diagnostics_snapshot(self, data: dict) -> dict[str, object]:
        relative_path = data.get("provider_diagnostics_path")
        if not isinstance(relative_path, str) or not relative_path:
            return {}
        diagnostics_path = self.run_dir / relative_path
        if not diagnostics_path.exists():
            return {}
        try:
            return read_json(diagnostics_path)
        except Exception:
            return {}


    def _build_parse_repair_summary(self, provider_diagnostics: dict[str, object]) -> dict[str, object]:
        attempts = provider_diagnostics.get("attempts") if isinstance(provider_diagnostics, dict) else None
        if not isinstance(attempts, list):
            attempts = []
        repair_signal_count = 0
        retry_count = 0
        retry_used = False
        for attempt in attempts:
            if not isinstance(attempt, dict):
                continue
            if attempt.get("phase") == "retry":
                retry_used = True
                retry_count += 1
            error_details = attempt.get("error_details")
            if not isinstance(error_details, dict):
                continue
            if any(
                bool(error_details.get(key))
                for key in (
                    "wrapper_tags_removed",
                    "code_fences_removed",
                    "balanced_object_extracted",
                    "trailing_comma_repaired",
                )
            ) or error_details.get("parsed_from") == "balanced_object":
                repair_signal_count += 1
        return {
            "used": bool(retry_used or repair_signal_count),
            "retry_used": retry_used,
            "repair_signal_count": repair_signal_count,
            "retry_count": retry_count,
        }


    def _build_retrieval_provenance(self, data: dict) -> dict[str, object]:
        counters = self.run_stats.setdefault("counters", {})
        recall_rescue_used_count = int(counters.get("recall_rescue_used_count", 0) or 0)
        whole_document_used_count = int(counters.get("whole_document_used_count", 0) or 0)
        return {
            "mode": data.get("retrieval_mode"),
            "top_k": data.get("retrieval_top_k"),
            "recall_rescue_enabled": bool(data.get("recall_rescue_enabled", False)),
            "whole_document_mode": bool(data.get("whole_document_mode", False)),
            "whole_document_max_chars": data.get("whole_document_max_chars"),
            "recall_rescue_used": recall_rescue_used_count > 0,
            "rescue_used_any": recall_rescue_used_count > 0,
            "whole_document_used": whole_document_used_count > 0,
            "recall_rescue_invocation_count": recall_rescue_used_count,
            "recall_rescue_used_count": recall_rescue_used_count,
            "whole_document_used_count": whole_document_used_count,
        }


    def _build_extraction_contract_summary(self, data: dict) -> tuple[bool, list[str]]:
        warnings: list[str] = []
        proposals_path = self.run_dir / "proposals" / "proposals.jsonl"
        if not proposals_path.exists():
            warnings.append("missing_proposals_jsonl")
        if data.get("eval_mode"):
            eval_artifacts = data.get("eval_artifacts") if isinstance(data.get("eval_artifacts"), dict) else {}
            gold_snapshot = ((eval_artifacts.get("gold_table") or {}).get("snapshot_path") if isinstance(eval_artifacts.get("gold_table"), dict) else None)
            masked_snapshot = ((eval_artifacts.get("masked_working_table") or {}).get("path") if isinstance(eval_artifacts.get("masked_working_table"), dict) else None)
            if not isinstance(gold_snapshot, str) or not gold_snapshot:
                warnings.append("missing_gold_table_snapshot")
            elif not (self.run_dir / gold_snapshot).exists():
                warnings.append("gold_table_snapshot_missing_on_disk")
            if not isinstance(masked_snapshot, str) or not masked_snapshot:
                warnings.append("missing_masked_working_table_snapshot")
            elif not (self.run_dir / masked_snapshot).exists():
                warnings.append("masked_working_table_snapshot_missing_on_disk")
        if data.get("status") == RunStatus.failed.value:
            warnings.append("run_failed")
        return (len(warnings) == 0, warnings)


    def refresh_compact_contracts(self, data: dict) -> dict:
        data = dict(data)
        provider_diagnostics = self._load_provider_diagnostics_snapshot(data)
        parse_repair_summary = self._build_parse_repair_summary(provider_diagnostics)
        retrieval_provenance = self._build_retrieval_provenance(data)
        extraction_contract_valid, extraction_contract_warnings = self._build_extraction_contract_summary(data)
        extraction_provenance = {
            "structured_output_mode": data.get("structured_output_mode"),
            "structured_output_reason": data.get("structured_output_reason"),
            "prompt_only_degraded_mode_used": data.get("structured_output_mode") == "none",
            "structured_output_fallback_used": bool(data.get("structured_output_fallback_used", False)),
            "parse_repair_used": bool(parse_repair_summary.get("used", False)),
            "parse_repair_summary": parse_repair_summary,
            "extraction_contract_valid": extraction_contract_valid,
            "extraction_contract_warnings": extraction_contract_warnings,
        }
        data["prompt_only_degraded_mode_used"] = extraction_provenance["prompt_only_degraded_mode_used"]
        data["parse_repair_used"] = extraction_provenance["parse_repair_used"]
        data["parse_repair_summary"] = parse_repair_summary
        data["retrieval_provenance"] = retrieval_provenance
        data["retrieval_top_k"] = retrieval_provenance["top_k"]
        data["recall_rescue_used"] = retrieval_provenance["recall_rescue_used"]
        data["recall_rescue_used_any"] = retrieval_provenance["rescue_used_any"]
        data["recall_rescue_invocation_count"] = retrieval_provenance["recall_rescue_invocation_count"]
        data["whole_document_max_chars"] = retrieval_provenance["whole_document_max_chars"]
        data["extraction_contract_valid"] = extraction_contract_valid
        data["extraction_contract_warnings"] = extraction_contract_warnings
        data["extraction_provenance"] = extraction_provenance
        return data


    def save_run_stats(self) -> None:
        self.refresh_run_stats_rollups()
        self.run_stats["recorded_at"] = datetime.now(timezone.utc).isoformat()
        write_json(self.run_stats_path, self.run_stats)


    def update_stage(self, data: dict, stage: str) -> dict:
        self._finalize_active_stage()
        self.stage_state["current"] = stage
        self.stage_state["started"] = perf_counter()
        data = dict(data)
        data["current_stage"] = stage
        return data


    def fail_run(self, data: dict, error_message: str) -> dict:
        self._finalize_active_stage()
        data = apply_transition(data, RunStatus.failed, error_message=error_message)
        data["current_stage"] = None
        return data


    def write_final_summaries(self, data: dict, proposals_generated: int = 0) -> None:
        self._finalize_active_stage()
        if self.run_stats["per_run"].get("completed_at") is None:
            self.run_stats["per_run"]["completed_at"] = data.get("completed_at") or datetime.now(timezone.utc).isoformat()
        if self.run_stats["per_run"].get("run_total_ms") is None:
            self.run_stats["per_run"]["run_total_ms"] = round((perf_counter() - self.run_started_perf) * 1000.0, 3)
        self.save_run_stats()
        data = self.refresh_compact_contracts(data)
        write_json(get_run_summary_path(self.output_dir, self.run_id), data)
        write_json(
            get_reviewer_summary_path(self.output_dir, self.run_id),
            {
                "run_id": self.run_id,
                "verify_mode": bool(data.get("verify_mode", False)),
                "eval_mode": bool(data.get("eval_mode", False)),
                "run_mode": data.get("run_mode", "normal"),
                "provider_token": data.get("provider_token"),
                "provider_locality": data.get("provider_locality"),
                "provider_mode": data.get("provider_mode"),
                "provider_text_model_id": data.get("provider_text_model_id"),
                "provider_text_model_quantization": data.get("provider_text_model_quantization"),
                "provider_text_model_file": data.get("provider_text_model_file"),
                "provider_text_model_params": data.get("provider_text_model_params"),
                "provider_text_model_size_bytes": data.get("provider_text_model_size_bytes"),
                "provider_text_working_context_budget": data.get("provider_text_working_context_budget"),
                "provider_text_load_context_length": data.get("provider_text_load_context_length"),
                "provider_vision_model_id": data.get("provider_vision_model_id"),
                "provider_vision_model_quantization": data.get("provider_vision_model_quantization"),
                "provider_vision_load_context_length": data.get("provider_vision_load_context_length"),
                "structured_output_mode": data.get("structured_output_mode"),
                "structured_output_reason": data.get("structured_output_reason"),
                "structured_output_fallback_used": bool(
                    data.get("structured_output_fallback_used", False)
                ),
                "prompt_only_degraded_mode_used": bool(
                    data.get("prompt_only_degraded_mode_used", False)
                ),
                "parse_repair_used": bool(data.get("parse_repair_used", False)),
                "parse_repair_summary": data.get("parse_repair_summary"),
                "vision_structured_output_mode": data.get("vision_structured_output_mode"),
                "vision_structured_output_reason": data.get("vision_structured_output_reason"),
                "provider_readiness_error": data.get("provider_readiness_error"),
                "provider_readiness_reason": data.get("provider_readiness_reason"),
                "provider_model_management_path": data.get("provider_model_management_path"),
                "retrieval_mode": data.get("retrieval_mode"),
                "retrieval_top_k": data.get("retrieval_top_k"),
                "recall_rescue_enabled": bool(data.get("recall_rescue_enabled", False)),
                "whole_document_mode": bool(data.get("whole_document_mode", False)),
                "recall_rescue_used": bool(data.get("recall_rescue_used", False)),
                "retrieval_provenance": data.get("retrieval_provenance"),
                "prompt_version": data.get("prompt_version"),
                "prompt_hash": data.get("prompt_hash"),
                "prompt_bundle_id": data.get("prompt_bundle_id"),
                "prompt_bundle_version": data.get("prompt_bundle_version"),
                "prompt_bundle_path": data.get("prompt_bundle_path"),
                "prompt_manifest_hash": data.get("prompt_manifest_hash"),
                "prompt_bundle_hash": data.get("prompt_bundle_hash"),
                "prompt_keys_used": data.get("prompt_keys_used", []),
                "prompt_files": data.get("prompt_files"),
                "config_hash": data.get("config_hash"),
                "config_snapshot_path": data.get("config_snapshot_path"),
                "run_stats_path": data.get("run_stats_path"),
                "schema_hash": data.get("schema_hash"),
                "schema_version": data.get("schema_version"),
                "parser_identity": data.get("parser_identity"),
                "parser_version": data.get("parser_version"),
                "style_profile_mode": data.get("style_profile_mode"),
                "style_profile_source": data.get("style_profile_source"),
                "style_profile_benchmark_safe": data.get("style_profile_benchmark_safe"),
                "parser_cache_enabled": data.get("parser_cache_enabled"),
                "parser_cache_dir": data.get("parser_cache_dir"),
                "parse_cache_hit_count": int(data.get("parse_cache_hit_count", 0) or 0),
                "parse_cache_miss_count": int(data.get("parse_cache_miss_count", 0) or 0),
                "parse_cache_rejected_count": int(data.get("parse_cache_rejected_count", 0) or 0),
                "eval_artifacts": data.get("eval_artifacts"),
                "extraction_contract_valid": bool(data.get("extraction_contract_valid", False)),
                "extraction_contract_warnings": data.get("extraction_contract_warnings", []),
                "extraction_provenance": data.get("extraction_provenance"),
                "total_proposals": proposals_generated,
                "reviewed": 0,
                "accepted": 0,
                "accepted_with_edit": 0,
                "confirmed_no_data": 0,
                "rejected": 0,
                "pending": proposals_generated,
                "actionable_total_proposals": proposals_generated,
                "actionable_reviewed": 0,
                "actionable_pending": proposals_generated,
                "diagnostic_only_total_proposals": 0,
                "explicitly_accepted": 0,
                "explicitly_rejected": 0,
                "confirmed_absent": 0,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        data = self.persist_artifact_summary(data, self.run_dir)
        self.save_run(data)
        write_json(get_run_summary_path(self.output_dir, self.run_id), data)


    def _count_artifact_files(self, path: pathlib.Path) -> int:
        if not path.exists():
            return 0
        return sum(1 for item in path.rglob("*") if item.is_file())


    def _proposal_metadata_coverage(self, proposals: list) -> dict:
        total = len(proposals)
        return {
            "total_proposals": total,
            "prompt_hash_present": sum(bool(p.prompt_hash) for p in proposals),
            "config_snapshot_path_present": sum(bool(p.config_snapshot_path) for p in proposals),
            "schema_hash_present": sum(bool(p.schema_hash) for p in proposals),
            "parser_identity_present": sum(bool(p.parser_identity) for p in proposals),
            "provider_diagnostics_present": sum(bool(p.provider_diagnostics) for p in proposals),
            "retrieval_diagnostics_present": sum(bool(p.retrieval_diagnostics) for p in proposals),
            "figure_review_diagnostics_present": sum(bool(p.figure_review_diagnostics) for p in proposals),
            "gold_table_snapshot_path_present": sum(bool(p.gold_table_snapshot_path) for p in proposals),
            "masked_working_table_path_present": sum(bool(p.masked_working_table_path) for p in proposals),
        }


    def persist_artifact_summary(self, data: dict, run_dir: pathlib.Path) -> dict:
        proposals = load_proposals(run_dir)
        artifact_path = get_artifact_summary_path(self.output_dir, self.run_id)
        proposal_coverage = self._proposal_metadata_coverage(proposals)
        eval_expected = bool(data.get("eval_mode", False))
        user_facing_files = {
            "config_snapshot": "config.snapshot.json",
            "input_summary": "inputs/input_summary.json",
            "provider_mode": "summaries/provider_mode.json",
            "match_summary": "matching/match_summary.json",
            "proposals_jsonl": "proposals/proposals.jsonl",
            "proposal_index": "proposals/proposal_index.json",
            "run_summary": "summaries/run_summary.json",
            "reviewer_summary": "summaries/reviewer_summary.json",
            "artifact_summary": "summaries/artifact_summary.json",
        }
        diagnostics_files = {
            "run_stats": "diagnostics/run_stats.json",
            "provider_request_counts": "diagnostics/provider_request_counts.json",
            "provider_diagnostics": "diagnostics/provider_diagnostics.json",
            "provider_probe": "diagnostics/provider_probe.json",
            "provider_model_management": "diagnostics/provider_model_management.json",
            "provider_trace": "diagnostics/provider_trace.jsonl",
        }
        files = {}
        missing_expected: list[str] = []
        for label, relative_path in {**user_facing_files, **diagnostics_files}.items():
            target = run_dir / relative_path
            present = target.exists()
            files[label] = {"path": relative_path, "present": present}
            if label not in {"proposals_jsonl", "proposal_index", "match_summary", "provider_trace"} and not present:
                missing_expected.append(relative_path)

        gold_path = run_dir / "inputs" / f"gold_table{pathlib.Path(self.config.table_path).suffix}"
        masked_path = run_dir / "inputs" / f"masked_working_table{pathlib.Path(self.config.table_path).suffix}"
        eval_parity = {
            "expected": eval_expected,
            "eval_artifacts_present": bool(data.get("eval_artifacts")),
            "gold_table_snapshot_present": gold_path.exists(),
            "masked_working_table_present": masked_path.exists(),
            "proposal_gold_metadata_complete": None if not proposals else proposal_coverage["gold_table_snapshot_path_present"] == len(proposals),
            "proposal_masked_metadata_complete": None if not proposals else proposal_coverage["masked_working_table_path_present"] == len(proposals),
        }
        if eval_expected and not eval_parity["gold_table_snapshot_present"]:
            missing_expected.append(str(gold_path.relative_to(run_dir)).replace("\\", "/"))
        if eval_expected and not eval_parity["masked_working_table_present"]:
            missing_expected.append(str(masked_path.relative_to(run_dir)).replace("\\", "/"))

        summary = {
            "run_id": self.run_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "files": files,
            "sections": {
                "user_facing": sorted(user_facing_files.values()),
                "diagnostics": sorted(diagnostics_files.values()),
            },
            "directories": {
                "parsed": {"path": "parsed", "file_count": self._count_artifact_files(run_dir / "parsed")},
                "retrieval": {"path": "retrieval", "file_count": self._count_artifact_files(run_dir / "retrieval")},
                "proposals": {"path": "proposals", "file_count": self._count_artifact_files(run_dir / "proposals")},
                "evidence": {"path": "evidence", "file_count": self._count_artifact_files(run_dir / "evidence")},
                "review": {"path": "review", "file_count": self._count_artifact_files(run_dir / "review")},
                "diagnostics": {"path": "diagnostics", "file_count": self._count_artifact_files(run_dir / "diagnostics")},
                "exports": {"path": "exports", "file_count": self._count_artifact_files(run_dir / "exports")},
            },
            "proposal_metadata_coverage": proposal_coverage,
            "eval_artifact_parity": eval_parity,
            "missing_expected_artifacts": sorted(set(missing_expected)),
            "extraction_contract_valid": not missing_expected,
            "extraction_contract_warnings": sorted(set(missing_expected)),
        }
        write_json(artifact_path, summary)
        data = dict(data)
        data["artifact_summary_path"] = _relative_run_path(run_dir, artifact_path)
        return data


    def sync_provider_artifacts(
        self,
        data: dict,
        provider_obj: object,
        run_dir: pathlib.Path,
        provider_error_details: Optional[dict[str, object]] = None,
    ) -> dict:
        """Persist provider request counters and diagnostics into run artifacts and run.json."""
        data = dict(data)
        counts: dict[str, int] = {}
        if provider_obj is not None:
            get_counts = getattr(provider_obj, "get_request_counts", None)
            if callable(get_counts):
                try:
                    counts = get_counts() or {}
                except Exception:
                    counts = {}
        try:
            data["provider_request_counts"] = counts
            self.run_stats["counters"]["provider_request_counts"] = counts
            counts_path = get_provider_request_counts_path(self.output_dir, self.run_id)
            write_json(
                counts_path,
                {
                    "run_id": self.run_id,
                    "provider_token": self.config.provider.token,
                    "counts": counts,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                },
            )
        except Exception:
            pass

        diagnostics = {
            "run_id": self.run_id,
            "provider_token": self.config.provider.token,
            "provider_mode": data.get("provider_mode"),
            "structured_output_mode": data.get("structured_output_mode"),
            "structured_output_reason": data.get("structured_output_reason"),
            "provider_readiness_reason": data.get("provider_readiness_reason"),
            "provider_readiness_error": data.get("provider_readiness_error"),
            "attempt_count": 0,
            "total_duration_ms": 0.0,
            "by_outcome": {},
            "by_request_kind": {},
            "last_error": None,
            "attempts": [],
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        if provider_obj is not None:
            get_diagnostics = getattr(provider_obj, "get_diagnostics", None)
            if callable(get_diagnostics):
                try:
                    diagnostics.update(get_diagnostics() or {})
                except Exception:
                    pass
        provider_diag_path = get_provider_diagnostics_path(self.output_dir, self.run_id)
        write_json(provider_diag_path, diagnostics)
        data["provider_diagnostics_path"] = _relative_run_path(run_dir, provider_diag_path)

        probe_report = {
            "provider": self.config.provider.token,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        if provider_obj is not None:
            get_probe_report = getattr(provider_obj, "get_probe_report", None)
            if callable(get_probe_report):
                try:
                    probe_report.update(get_probe_report() or {})
                except Exception:
                    pass
            get_request_profiles = getattr(provider_obj, "get_model_request_profile_report", None)
            if callable(get_request_profiles):
                try:
                    probe_report["model_request_profiles"] = get_request_profiles() or {}
                except Exception:
                    pass
        provider_probe_path = get_provider_probe_path(self.output_dir, self.run_id)
        write_json(provider_probe_path, probe_report)
        data["provider_probe_path"] = _relative_run_path(run_dir, provider_probe_path)

        model_management_report = {
            "provider": self.config.provider.token,
            "base_url": self.config.provider.base_url,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "text_model": None,
            "vision_model": None,
        }
        if provider_error_details and isinstance(provider_error_details.get("model_management"), dict):
            model_management_report.update(provider_error_details["model_management"])
        elif provider_obj is not None:
            get_model_management_report = getattr(provider_obj, "get_model_management_report", None)
            if callable(get_model_management_report):
                try:
                    model_management_report.update(get_model_management_report() or {})
                except Exception:
                    pass
        provider_model_management_path = get_provider_model_management_path(self.output_dir, self.run_id)
        write_json(provider_model_management_path, model_management_report)
        data["provider_model_management_path"] = _relative_run_path(
            run_dir,
            provider_model_management_path,
        )
        text_mm = model_management_report.get("text_model")
        if isinstance(text_mm, dict):
            if text_mm.get("quantization") is not None:
                data["provider_text_model_quantization"] = text_mm.get("quantization")
            if text_mm.get("model_file_basename") is not None:
                data["provider_text_model_file"] = text_mm.get("model_file_basename")
            if text_mm.get("params_string") is not None:
                data["provider_text_model_params"] = text_mm.get("params_string")
            if text_mm.get("size_bytes") is not None:
                data["provider_text_model_size_bytes"] = text_mm.get("size_bytes")
        vision_mm = model_management_report.get("vision_model")
        if isinstance(vision_mm, dict) and vision_mm.get("quantization") is not None:
            data["provider_vision_model_quantization"] = vision_mm.get("quantization")

        trace_records: list[dict] = []
        if provider_obj is not None:
            get_trace_records = getattr(provider_obj, "get_trace_records", None)
            if callable(get_trace_records):
                try:
                    trace_records = get_trace_records() or []
                except Exception:
                    trace_records = []
        trace_path = get_provider_trace_path(self.output_dir, self.run_id)
        if trace_records:
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            from .._security import _atomic_bytes
            _atomic_bytes(trace_path, "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in trace_records).encode("utf-8"))
        return data



def create_run_telemetry(
    *,
    run_id: str,
    config: RunConfig,
    output_dir: str,
    prompt_identity: dict[str, Any],
) -> RunTelemetry:
    return RunTelemetry(
        run_id=run_id,
        config=config,
        output_dir=output_dir,
        prompt_identity=prompt_identity,
    )
