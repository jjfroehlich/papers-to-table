"""Initial run-state construction and output-budget pipeline wrapper."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from ..artifacts import (
    EVIDENCE_RECORD_SCHEMA_VERSION,
    RUN_BUNDLE_ARTIFACT_SCHEMA_VERSION,
    get_run_dir,
)
from ..config import RunConfig, get_run_mode
from ..extraction import get_prompt_identity
from ..schemas import RunStatus
from .cache import _default_parse_cache_dir


def get_initial_run_data(
    run_id: str,
    config: RunConfig,
    config_path: Optional[str],
    resolved_inputs: Optional[dict[str, object]] = None,
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    run_mode = get_run_mode(config)
    prompt_identity = get_prompt_identity(
        prompt_bundle_name=config.prompt.bundle,
        prompt_bundle_path=config.prompt.bundle_path,
    )
    style_profile_mode, style_profile_source, style_profile_benchmark_safe = config.style_profiles.resolve_behavior(run_mode)
    return {
        "run_id": run_id,
        "status": RunStatus.created.value,
        "config_path": config_path,
        "table_path": config.table_path,
        "schema_path": config.schema_path,
        "pdf_dir": config.pdf_dir,
        "resolved_inputs": resolved_inputs or {
            "table_path": {
                "source_kind": "config",
                "logical_source": config.table_path,
                "runtime_locator": config.table_path,
            },
            "schema_path": {
                "source_kind": "config",
                "logical_source": config.schema_path,
                "runtime_locator": config.schema_path,
            },
            "pdf_dir": {
                "source_kind": "config",
                "logical_source": config.pdf_dir,
                "runtime_locator": config.pdf_dir,
            },
        },
        "output_dir": config.output_dir,
        "verify_mode": config.verify_mode,
        "eval_mode": config.eval_mode,
        "run_mode": run_mode,
        "provider_token": config.provider.token,
        "provider_locality": config.provider.locality,
        "provider_mode": "unknown",
        "provider_text_model_id": config.provider.text_model.model_id,
        "provider_text_model_quantization": None,
        "provider_text_model_file": None,
        "provider_text_model_params": None,
        "provider_text_model_size_bytes": None,
        "provider_text_working_context_budget": config.provider.text_model.working_context_budget,
        "provider_text_load_context_length": config.provider.text_model.required_load_context_length,
        "provider_vision_model_id": (
            config.provider.vision_model.model_id if config.provider.vision_model else None
        ),
        "provider_vision_model_quantization": None,
        "provider_vision_load_context_length": (
            config.provider.vision_model.load_context_length if config.provider.vision_model else None
        ),
        "structured_output_mode": None,
        "structured_output_reason": None,
        "structured_output_fallback_used": False,
        "prompt_only_degraded_mode_used": False,
        "parse_repair_used": False,
        "parse_repair_summary": {
            "used": False,
            "retry_used": False,
            "repair_signal_count": 0,
            "retry_count": 0,
        },
        "vision_structured_output_mode": None,
        "vision_structured_output_reason": None,
        "provider_readiness_reason": None,
        "provider_request_counts": {},
        "retrieval_mode": config.retrieval.mode,
        "retrieval_top_k": config.retrieval.top_k,
        "recall_rescue_enabled": config.retrieval.recall_rescue_enabled,
        "whole_document_mode": config.retrieval.whole_document_mode,
        "whole_document_max_chars": config.retrieval.whole_document_max_chars,
        "recall_rescue_used": False,
        "recall_rescue_used_any": False,
        "recall_rescue_invocation_count": 0,
        "retrieval_provenance": {
            "mode": config.retrieval.mode,
            "top_k": config.retrieval.top_k,
            "recall_rescue_enabled": config.retrieval.recall_rescue_enabled,
            "whole_document_mode": config.retrieval.whole_document_mode,
            "whole_document_max_chars": config.retrieval.whole_document_max_chars,
            "recall_rescue_used": False,
            "rescue_used_any": False,
            "whole_document_used": False,
            "recall_rescue_invocation_count": 0,
            "recall_rescue_used_count": 0,
            "whole_document_used_count": 0,
        },
        "extraction_contract_valid": False,
        "extraction_contract_warnings": [],
        "extraction_provenance": {
            "structured_output_mode": None,
            "structured_output_reason": None,
            "prompt_only_degraded_mode_used": False,
            "structured_output_fallback_used": False,
            "parse_repair_used": False,
            "parse_repair_summary": {
                "used": False,
                "retry_used": False,
                "repair_signal_count": 0,
                "retry_count": 0,
            },
            "extraction_contract_valid": False,
            "extraction_contract_warnings": [],
        },
        "prompt_bundle_name": config.prompt.bundle,
        "prompt_bundle_config_path": config.prompt.bundle_path,
        "prompt_version": prompt_identity["prompt_version"],
        "prompt_hash": prompt_identity["prompt_hash"],
        "prompt_bundle_id": prompt_identity["prompt_bundle_id"],
        "prompt_bundle_version": prompt_identity.get("prompt_bundle_version"),
        "prompt_bundle_path": prompt_identity["prompt_bundle_path"],
        "prompt_manifest_hash": prompt_identity["prompt_manifest_hash"],
        "prompt_bundle_hash": prompt_identity["prompt_bundle_hash"],
        "prompt_keys_used": prompt_identity.get("prompt_keys_used", []),
        "prompt_files": prompt_identity.get("prompt_files", {}),
        "artifact_schema_version": RUN_BUNDLE_ARTIFACT_SCHEMA_VERSION,
        "evidence_schema_version": EVIDENCE_RECORD_SCHEMA_VERSION,
        "config_hash": None,
        "config_snapshot_path": None,
        "run_stats_path": None,
        "provider_diagnostics_path": None,
        "provider_probe_path": None,
        "provider_model_management_path": None,
        "artifact_summary_path": None,
        "schema_hash": None,
        "schema_version": None,
        "parser_identity": config.parser.backend,
        "parser_version": None,
        "style_profile_mode": style_profile_mode,
        "style_profile_source": style_profile_source,
        "style_profile_benchmark_safe": style_profile_benchmark_safe,
        "parser_cache_enabled": bool(config.parser.cache_enabled),
        "parser_cache_dir": (
            str(_default_parse_cache_dir(config)) if config.parser.cache_enabled else None
        ),
        "parse_cache_hit_count": 0,
        "parse_cache_miss_count": 0,
        "parse_cache_rejected_count": 0,
        "eval_artifacts": None,
        "provider_readiness_error": None,
        "started_at": None,
        "completed_at": None,
        "current_stage": None,
        "total_rows": 0,
        "eligible_cells": 0,
        "proposals_generated": 0,
        "proposals_reviewed": 0,
        "warnings": [],
        "error_message": None,
        "created_at": now,
    }


def _bounded_pipeline(function):
    from functools import wraps
    @wraps(function)
    async def wrapped(run_id,config,config_path,output_dir,resolved_inputs=None):
        from .._security import output_budget
        token=output_budget.set((get_run_dir(output_dir,run_id),config.resource_limits))
        try:return await function(run_id,config,config_path,output_dir,resolved_inputs=resolved_inputs)
        finally:output_budget.reset(token)
    return wrapped
