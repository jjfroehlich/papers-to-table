"""Staged pipeline orchestrator and run launch/abort entrypoints."""

from __future__ import annotations

import asyncio
import os
import pathlib
import sys
from datetime import datetime, timezone
from time import perf_counter
from typing import Optional

from ..artifacts import (
    get_config_snapshot_path,
    get_input_summary_path,
    get_provider_mode_path,
    get_reviewer_summary_path,
    get_run_dir,
    get_run_summary_path,
    hash_file,
    hash_json_data,
    init_run_bundle,
    write_json,
)
from ..config import RunConfig
from ..extraction import get_prompt_identity, load_proposals
from ..ids import generate_cell_id, row_id_for_run
from ..ingest import (
    build_eval_snapshot_dataframe,
    create_masked_working_dataframe,
    detect_multi_row_scope_columns,
    extract_row_scope_context,
    get_target_columns,
    infer_candidate_scope_columns,
    persist_eval_table_snapshot,
    resolve_row_scope_columns,
)
from ..lifecycle import apply_transition
from ..matching import MatchResult
from ..parsing import ParsedDocument, ParserDiagnostics, get_parsed_dir
from ..provider import ProviderError, _canonical_structured_output_reason
from ..review_lookup import persist_review_lookup
from ..run_executor import get_run_executor
from ..schemas import EvidenceStatus, MatchOutcome, RunStatus, WarningCategory, WarningCategory as WC
from .cache import (
    _default_parse_cache_dir,
    _load_cached_parse_bundle,
    _parse_cache_key,
    _relative_run_path,
    _store_parse_bundle_in_cache,
)
from .materialization import (
    _accumulate_chunk_type_counts,
    _materialize_unmatched_pdf_rows,
    _normalized_chunk_type_counts,
)
from .state import _bounded_pipeline, get_initial_run_data
from .telemetry import create_run_telemetry


class _PipelineRun:
    """Staged execution coordinator for a single run_pipeline() invocation."""

    def __init__(
        self,
        *,
        run_id: str,
        config: RunConfig,
        config_path: Optional[str],
        output_dir: str,
        resolved_inputs: Optional[dict[str, object]] = None,
    ) -> None:
        self.run_id = run_id
        self.config = config
        self.config_path = config_path
        self.output_dir = output_dir
        self.resolved_inputs = resolved_inputs
        self.facade = sys.modules["backend.app.runner"]
        prompt_identity = get_prompt_identity(
            prompt_bundle_name=config.prompt.bundle,
            prompt_bundle_path=config.prompt.bundle_path,
        )
        self.telemetry = create_run_telemetry(
            run_id=run_id,
            config=config,
            output_dir=output_dir,
            prompt_identity=prompt_identity,
        )
        self.run_stats = self.telemetry.run_stats
        self.run_stats_path = self.telemetry.run_stats_path
        self.run_started_perf = self.telemetry.run_started_perf
        self.run_data = get_initial_run_data(run_id, config, config_path, resolved_inputs=resolved_inputs)
        self.snapshot_run = get_run_dir(output_dir, run_id)
        self.original_table_path = config.table_path
        self.run_dir: Optional[pathlib.Path] = None
        self.provider: object | None = None
        self.provider_mode: object | None = None
        self.proposals_generated = 0

    async def _stage_validate(self) -> bool:
        from ..config import apply_overrides
        from ..input_snapshots import copy_inputs, selected_inputs
        from ..schemas import WarningCategory as WC

        # Stage: validating
        self.run_data = apply_transition(self.run_data, RunStatus.validating)
        self.run_data = self.telemetry.update_stage(self.run_data, "validating")
        self.telemetry.save_run(self.run_data)

        self.run_dir = get_run_dir(self.output_dir, self.run_id)
        config_snap_path = get_config_snapshot_path(self.output_dir, self.run_id)
        config_snapshot = self.config.model_dump()
        write_json(config_snap_path, config_snapshot)
        self.run_data["config_hash"] = hash_json_data(config_snapshot)
        self.run_data["config_snapshot_path"] = _relative_run_path(self.run_dir, config_snap_path)
        self.run_data["run_stats_path"] = _relative_run_path(self.run_dir, self.run_stats_path)
        self.telemetry.save_run(self.run_data)
        self.telemetry.save_run_stats()

        self.input_summary_path = get_input_summary_path(self.output_dir, self.run_id)
        now = datetime.now(timezone.utc).isoformat()
        self.early_input_summary = {
            "run_id": self.run_id,
            "table_path": self.config.table_path,
            "schema_path": self.config.schema_path,
            "pdf_dir": self.config.pdf_dir,
            "resolved_inputs": self.run_data.get("resolved_inputs"),
            "output_dir": self.output_dir,
            "verify_mode": self.config.verify_mode,
            "eval_mode": self.config.eval_mode,
            "run_mode": self.run_data["run_mode"],
            "retrieval_mode": self.run_data["retrieval_mode"],
            "retrieval_top_k": self.run_data["retrieval_top_k"],
            "recall_rescue_enabled": self.run_data["recall_rescue_enabled"],
            "whole_document_mode": self.run_data["whole_document_mode"],
            "prompt_version": self.run_data["prompt_version"],
            "prompt_hash": self.run_data["prompt_hash"],
            "prompt_bundle_id": self.run_data.get("prompt_bundle_id"),
            "prompt_bundle_version": self.run_data.get("prompt_bundle_version"),
            "prompt_bundle_path": self.run_data.get("prompt_bundle_path"),
            "prompt_manifest_hash": self.run_data.get("prompt_manifest_hash"),
            "prompt_bundle_hash": self.run_data.get("prompt_bundle_hash"),
            "prompt_keys_used": self.run_data.get("prompt_keys_used", []),
            "prompt_files": self.run_data.get("prompt_files", {}),
            "config_hash": self.run_data["config_hash"],
            "config_snapshot_path": self.run_data["config_snapshot_path"],
            "run_stats_path": self.run_data.get("run_stats_path"),
            "schema_hash": None,
            "schema_version": None,
            "parser_identity": self.config.parser.backend,
            "parser_version": None,
            "eval_artifacts": None,
            "table_rows": None,
            "schema_columns": None,
            "pdf_count": None,
            "recorded_at": now,
        }
        write_json(self.input_summary_path, self.early_input_summary)

        if not (self.snapshot_run / 'inputs/resources.json').exists():
            self.config = apply_overrides(self.config, copy_inputs(self.snapshot_run, selected_inputs(self.config)), base_dir=str(self.snapshot_run))
            self.run_data.update(table_path=self.config.table_path, schema_path=self.config.schema_path, pdf_dir=self.config.pdf_dir)
            config_snapshot=self.config.model_dump()
            write_json(config_snap_path,config_snapshot)
            self.run_data['config_hash']=hash_json_data(config_snapshot)
            self.early_input_summary['config_hash']=self.run_data['config_hash']
            write_json(self.input_summary_path,self.early_input_summary)

        self.text_model_id = self.config.provider.text_model.model_id
        self.vision_model_id = (
            self.config.provider.vision_model.model_id
            if self.config.provider.vision_model
            else None
        )

        readiness = await self.facade.check_readiness(self.config)
        if not readiness.ok:
            if readiness.provider_mode:
                self.run_data["provider_mode"] = readiness.provider_mode
            if readiness.provider_readiness_error:
                self.run_data["provider_readiness_error"] = readiness.provider_readiness_error
            if readiness.provider_readiness_reason:
                self.run_data["provider_readiness_reason"] = readiness.provider_readiness_reason
            if readiness.structured_output_mode is not None:
                self.run_data["structured_output_mode"] = readiness.structured_output_mode
                self.run_data["structured_output_fallback_used"] = bool(
                    readiness.structured_output_fallback_used
                )
                write_json(
                    get_provider_mode_path(self.output_dir, self.run_id),
                    {
                        "token": self.config.provider.token,
                        "locality": self.config.provider.locality,
                        "mode": readiness.provider_mode or "unknown",
                        "text_model_id": self.text_model_id,
                        "vision_model_id": self.vision_model_id,
                        "structured_output_mode": readiness.structured_output_mode,
                        "structured_output_reason": None,
                        "structured_output_fallback_used": bool(readiness.structured_output_fallback_used),
                        "vision_structured_output_mode": None,
                        "vision_structured_output_reason": None,
                        "readiness_reason": readiness.provider_readiness_reason,
                        "readiness_error": readiness.provider_readiness_error,
                        "recorded_at": datetime.now(timezone.utc).isoformat(),
                    },
                )
            self.run_data = self.telemetry.sync_provider_artifacts(self.run_data, None, self.run_dir)
            self.run_data = self.telemetry.fail_run(self.run_data, "; ".join(readiness.errors))
            self.telemetry.save_run(self.run_data)
            self.telemetry.write_final_summaries(self.run_data)
            return False

        return True

    def _stage_load_inputs(self) -> bool:
        # Stage: load_inputs
        self.run_data = apply_transition(self.run_data, RunStatus.running)
        self.run_data = self.telemetry.update_stage(self.run_data, "load_inputs")
        self.telemetry.save_run(self.run_data)

        self.df = self.facade.load_table(self.config.table_path, limits=self.config.resource_limits)

        meta_errors = self.facade.validate_metadata_columns(self.df)
        if meta_errors:
            self.run_data = self.telemetry.fail_run(self.run_data, "; ".join(meta_errors))
            self.telemetry.save_run(self.run_data)
            self.telemetry.write_final_summaries(self.run_data)
            return False

        self.schema = self.facade.load_schema(self.config.schema_path, self.config.table_path, limits=self.config.resource_limits)
        schema_errors = self.facade.validate_schema_columns(self.schema)
        if schema_errors:
            self.run_data = self.telemetry.fail_run(self.run_data, "; ".join(schema_errors))
            self.telemetry.save_run(self.run_data)
            self.telemetry.write_final_summaries(self.run_data)
            return False

        self.explicit_row_scope_columns, scope_errors = resolve_row_scope_columns(
            self.df,
            self.schema,
            self.config.matching.row_scope_columns,
        )
        if scope_errors:
            self.run_data = self.telemetry.fail_run(self.run_data, "; ".join(scope_errors))
            self.telemetry.save_run(self.run_data)
            self.telemetry.write_final_summaries(self.run_data)
            return False
        self.matching_scope_columns = infer_candidate_scope_columns(
            self.df,
            self.schema,
            self.explicit_row_scope_columns,
        )
        self.target_columns = set(
            get_target_columns(
                self.df,
                self.schema,
                include_required_metadata=True,
                row_scope_columns=self.explicit_row_scope_columns,
            )
        )

        schema_hash = hash_json_data(self.schema)
        self.run_data["schema_hash"] = schema_hash
        self.early_input_summary["schema_hash"] = schema_hash
        input_summary_base = {
            **self.early_input_summary,
            "schema_hash": schema_hash,
        }

        eligible_kwargs = {
            "verify_mode": self.config.verify_mode or bool(self.config.selective_rerun),
            "eval_mode": self.config.eval_mode,
        }
        if self.explicit_row_scope_columns:
            eligible_kwargs["row_scope_columns"] = self.explicit_row_scope_columns
        self.eligible = self.facade.get_eligible_cells(
            self.df,
            self.schema,
            **eligible_kwargs,
        )
        if self.config.selective_rerun:
            for cell in self.eligible: cell['row_id'] = row_id_for_run(self.run_dir, cell['row_index'])
            selected = {(item['row_id'], item['column_name']) for item in self.config.selective_rerun['targets']}
            self.eligible = [cell for cell in self.eligible if (cell['row_id'], cell['column_name']) in selected]
            if len(self.eligible) != len(selected):
                raise ValueError('Selected rerun cells no longer resolve in the baseline and schema')
            self.run_data['lineage'] = self.config.selective_rerun
        self.extraction_df = self.df
        self.style_profile_df = self.df

        if self.config.eval_mode:
            gold_snapshot_path = self.run_dir / "inputs" / f"gold_table{pathlib.Path(self.config.table_path).suffix}"
            masked_path = self.run_dir / "inputs" / f"masked_working_table{pathlib.Path(self.config.table_path).suffix}"
            gold_snapshot_df = build_eval_snapshot_dataframe(self.df)
            persist_eval_table_snapshot(str(gold_snapshot_path), gold_snapshot_df)
            masked_df, masking_summary = create_masked_working_dataframe(
                self.df,
                self.schema,
                row_scope_columns=self.explicit_row_scope_columns,
            )
            masked_snapshot_df = build_eval_snapshot_dataframe(masked_df)
            persist_eval_table_snapshot(str(masked_path), masked_snapshot_df)
            self.extraction_df = masked_df
            self.style_profile_df = masked_df
            self.run_data["eval_artifacts"] = {
                "gold_table": {
                    "source_reference": self.original_table_path,
                    "content_hash": hash_file(self.config.table_path),
                    "snapshot_path": _relative_run_path(self.run_dir, gold_snapshot_path),
                },
                "masked_working_table": {
                    "path": _relative_run_path(self.run_dir, masked_path),
                    "content_hash": hash_file(masked_path),
                },
                **masking_summary,
            }
            input_summary_base["eval_artifacts"] = self.run_data["eval_artifacts"]
        else:
            input_summary_base["eval_artifacts"] = None

        self.pdf_files = [f for f in os.listdir(self.config.pdf_dir) if f.lower().endswith(".pdf")]
        self.run_stats["counters"]["pdf_count"] = len(self.pdf_files)

        input_summary = {
            **input_summary_base,
            "table_rows": len(self.df),
            "schema_columns": len(self.schema),
            "pdf_count": len(self.pdf_files),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        write_json(self.input_summary_path, input_summary)

        self.run_data["total_rows"] = len(self.df)
        self.run_data["eligible_cells"] = len(self.eligible)
        self.run_stats["counters"]["eligible_cells"] = len(self.eligible)
        self.run_stats["counters"]["eligible_cell_count"] = len(self.eligible)
        self.telemetry.save_run(self.run_data)

        return True

    async def _stage_initialize_provider(self) -> bool:
        from ..schemas import WarningCategory as WC

        # Stage: initialize provider (T050, T052a)
        self.run_data = self.telemetry.update_stage(self.run_data, "provider_init")
        self.telemetry.save_run(self.run_data)

        self.provider = None
        self.provider_mode = None
        provider_init_error: Optional[str] = None
        provider_init_details: Optional[dict[str, object]] = None

        try:
            self.provider, self.provider_mode = await self.facade.initialize_provider(
                self.config.provider,
                text_model_id=self.text_model_id,
                vision_model_id=self.vision_model_id,
                diagnostics_config=self.config.diagnostics,
            )
        except ProviderError as e:
            provider_init_error = str(e)
            provider_init_reason = getattr(e, "reason", None) or "provider_unreachable"
            provider_init_details = getattr(e, "details", None)

            warning_category = {
                "provider_unreachable": WC.provider_unreachable.value,
                "model_unavailable": WC.model_unavailable.value,
                "model_load_failed": WC.model_unavailable.value,
                "no_compatible_structured_mode": WC.structured_mode_capability_mismatch.value,
                "structured_backend_incompatible": WC.structured_mode_capability_mismatch.value,
            }.get(provider_init_reason, WC.provider_unreachable.value)

            warning_prefix = {
                "provider_unreachable": "Provider unreachable",
                "model_unavailable": "Model unavailable",
                "model_load_failed": "Model load failed",
                "no_compatible_structured_mode": "No compatible structured-output mode",
                "structured_backend_incompatible": "Structured-output backend incompatibility",
            }.get(provider_init_reason, "Provider unavailable")

            capability_details = (
                provider_init_details.get("capabilities")
                if isinstance(provider_init_details, dict)
                else None
            ) or {}

            self.run_data["provider_mode"] = "unavailable"
            self.run_data["provider_readiness_error"] = provider_init_error
            self.run_data["provider_readiness_reason"] = provider_init_reason
            self.run_data["structured_output_mode"] = capability_details.get("structured_output_mode", "none")
            self.run_data["structured_output_reason"] = capability_details.get("structured_output_reason")
            self.run_data["structured_output_fallback_used"] = False
            self.run_data["vision_structured_output_mode"] = capability_details.get("vision_structured_output_mode")
            self.run_data["vision_structured_output_reason"] = capability_details.get("vision_structured_output_reason")
            write_json(
                get_provider_mode_path(self.output_dir, self.run_id),
                {
                    "token": self.config.provider.token,
                    "locality": self.config.provider.locality,
                    "mode": "unavailable",
                    "text_model_id": self.text_model_id,
                    "vision_model_id": self.vision_model_id,
                    "structured_output_mode": capability_details.get("structured_output_mode", "none"),
                    "structured_output_reason": capability_details.get("structured_output_reason"),
                    "structured_output_fallback_used": False,
                    "vision_structured_output_mode": capability_details.get("vision_structured_output_mode"),
                    "vision_structured_output_reason": capability_details.get("vision_structured_output_reason"),
                    "capabilities": capability_details or None,
                        "model_management": (
                            provider_init_details.get("model_management")
                            if isinstance(provider_init_details, dict)
                            else None
                        ),
                    "readiness_reason": provider_init_reason,
                    "readiness_error": provider_init_error,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            self.run_data.setdefault("warnings", []).append({
                "category": warning_category,
                "message": f"{warning_prefix}: {provider_init_error}",
                "context": {
                    "provider": self.config.provider.token,
                    "readiness_reason": provider_init_reason,
                },
            })
            self.telemetry.save_run(self.run_data)

        if self.provider is None:
            self.run_data = self.telemetry.sync_provider_artifacts(
                self.run_data,
                None,
                self.run_dir,
                provider_error_details=provider_init_details,
            )
            self.run_data = self.telemetry.fail_run(
                self.run_data,
                provider_init_error or "Provider unavailable during initialization",
            )
            self.telemetry.save_run(self.run_data)
            self.telemetry.write_final_summaries(self.run_data)
            return False

        # Persist provider mode in run artifacts (T052a)
        if self.provider_mode:
            self.run_data["provider_mode"] = self.provider_mode.mode
            self.run_data["provider_locality"] = self.provider_mode.locality
            self.run_data["provider_readiness_error"] = self.provider_mode.readiness_error
            self.run_data["provider_readiness_reason"] = self.provider_mode.readiness_reason
            self.run_data["structured_output_mode"] = self.provider_mode.structured_output_mode
            self.run_data["structured_output_reason"] = self.provider_mode.structured_output_reason
            self.run_data["structured_output_fallback_used"] = self.provider_mode.structured_output_fallback_used
            self.run_data["vision_structured_output_mode"] = self.provider_mode.vision_structured_output_mode
            self.run_data["vision_structured_output_reason"] = self.provider_mode.vision_structured_output_reason
            mm = self.provider_mode.model_management if isinstance(self.provider_mode.model_management, dict) else {}
            text_mm = mm.get("text_model") if isinstance(mm.get("text_model"), dict) else {}
            vision_mm = mm.get("vision_model") if isinstance(mm.get("vision_model"), dict) else {}
            if text_mm:
                self.run_data["provider_text_model_quantization"] = text_mm.get("quantization")
                self.run_data["provider_text_model_file"] = text_mm.get("model_file_basename")
                self.run_data["provider_text_model_params"] = text_mm.get("params_string")
                self.run_data["provider_text_model_size_bytes"] = text_mm.get("size_bytes")
            if vision_mm:
                self.run_data["provider_vision_model_quantization"] = vision_mm.get("quantization")
            write_json(get_provider_mode_path(self.output_dir, self.run_id), self.provider_mode.model_dump())
            caps = self.provider_mode.capabilities
            if caps and getattr(caps, "structured_output_mode", None) == "json_object":
                self.run_data.setdefault("warnings", []).append({
                    "category": WC.provider_degraded.value,
                    "message": (
                        "Provider is running in degraded structured-output mode (json_object fallback); "
                        + (
                            "LM Studio rejected structured-output grammar/regex constraints for this request shape."
                            if getattr(caps, "structured_output_reason", None) == "structured_backend_incompatible"
                            else "json_schema is unavailable for this model/runtime combination."
                        )
                    ),
                    "context": {
                        "provider": self.config.provider.token,
                        "structured_output_mode": "json_object",
                        "structured_output_reason": getattr(caps, "structured_output_reason", None),
                        "structured_output_error": getattr(caps, "structured_output_error", None),
                    },
                })
            elif caps and getattr(caps, "structured_output_mode", None) == "none":
                self.run_data.setdefault("warnings", []).append({
                    "category": WC.provider_degraded.value,
                    "message": (
                        "Provider is running in degraded prompt-only JSON mode; "
                        + (
                            "LM Studio rejected structured-output grammar/regex constraints for this request shape."
                            if getattr(caps, "structured_output_reason", None) == "structured_backend_incompatible"
                            else "json_schema/json_object are unavailable for this model/runtime combination."
                        )
                    ),
                    "context": {
                        "provider": self.config.provider.token,
                        "structured_output_mode": "none",
                        "structured_output_reason": getattr(caps, "structured_output_reason", None),
                        "structured_output_error": getattr(caps, "structured_output_error", None),
                    },
                })
            if (
                caps
                and self.config.figure_review.enabled
                and self.config.figure_review.skip_when_prompt_only_degraded
                and getattr(caps, "vision_structured_output_mode", None) == "none"
            ):
                self.run_data.setdefault("warnings", []).append({
                    "category": WC.provider_degraded.value,
                    "message": (
                        "Figure review will be suppressed for this run because the configured vision path only supports "
                        "prompt-only JSON mode."
                    ),
                    "context": {
                        "provider": self.config.provider.token,
                        "vision_structured_output_mode": "none",
                        "vision_structured_output_reason": getattr(caps, "vision_structured_output_reason", None),
                        "vision_structured_output_error": getattr(caps, "vision_structured_output_error", None),
                    },
                })
            self.run_data = self.telemetry.sync_provider_artifacts(self.run_data, self.provider, self.run_dir)
            self.telemetry.save_run(self.run_data)

        return True

    async def _stage_parse_pdfs(self) -> None:
        from ..schemas import WarningCategory as WC

        # Stage: parse
        self.run_data = self.telemetry.update_stage(self.run_data, "parse")
        self.telemetry.save_run(self.run_data)

        self.parsed_docs: list[dict] = []
        parse_errors: list[str] = []
        parse_warning_messages: set[tuple[str, str]] = set()
        parse_cache_root = _default_parse_cache_dir(self.config) if self.config.parser.cache_enabled else None
        if parse_cache_root is not None:
            parse_cache_root.mkdir(parents=True, exist_ok=True)

        for pdf_file in self.pdf_files:
            pdf_path = os.path.join(self.config.pdf_dir, pdf_file)
            pdf_id = pathlib.Path(pdf_file).stem
            pdf_stats = self.telemetry.ensure_pdf_stats(pdf_id)
            await asyncio.sleep(0)  # yield to event loop between PDFs
            try:
                parse_started = perf_counter()
                cached_bundle = None
                cache_key = None
                if parse_cache_root is not None:
                    cache_key = _parse_cache_key(self.config, pdf_path)
                    cached_bundle = _load_cached_parse_bundle(
                        cache_root=parse_cache_root,
                        cache_key=cache_key,
                        run_dir=self.run_dir,
                        pdf_id=pdf_id,
                    )
                cache_rejection_reason = None
                if cached_bundle is not None:
                    doc_payload, diagnostics_payload, _page_paths, cache_rejection_reason = cached_bundle
                    if cache_rejection_reason is not None:
                        cached_bundle = None
                        self.run_data["parse_cache_rejected_count"] = int(self.run_data.get("parse_cache_rejected_count", 0) or 0) + 1
                        self.run_stats["counters"]["parse_cache_rejected_count"] = int(self.run_stats["counters"].get("parse_cache_rejected_count", 0) or 0) + 1
                        pdf_stats["parse_cache_rejected"] = True
                        pdf_stats["parse_cache_rejection_reason"] = cache_rejection_reason
                if cached_bundle is not None:
                    doc_payload, diagnostics_payload, _page_paths, _cache_rejection_reason = cached_bundle
                    doc = ParsedDocument.model_validate(doc_payload)
                    diagnostics = ParserDiagnostics.model_validate(diagnostics_payload)
                    self.run_data["parse_cache_hit_count"] = int(self.run_data.get("parse_cache_hit_count", 0) or 0) + 1
                    self.run_stats["counters"]["parse_cache_hit_count"] = int(self.run_stats["counters"].get("parse_cache_hit_count", 0) or 0) + 1
                    pdf_stats["parse_cache_hit"] = True
                else:
                    doc, diagnostics, _page_paths = self.facade.parse_pdf(
                        pdf_path=pdf_path,
                        pdf_id=pdf_id,
                        configured_parser=self.config.parser.backend,
                        allow_basic_fallback=self.config.parser.allow_basic_fallback,
                        ocr_enabled=self.config.parser.ocr_enabled,
                        ocr_language=self.config.parser.ocr_language,
                        run_dir=self.run_dir,
                        generate_pages=not self.config.parser.lazy_page_rendering,
                        resource_limits=self.config.resource_limits,
                    )
                    self.run_data["parse_cache_miss_count"] = int(self.run_data.get("parse_cache_miss_count", 0) or 0) + 1
                    self.run_stats["counters"]["parse_cache_miss_count"] = int(self.run_stats["counters"].get("parse_cache_miss_count", 0) or 0) + 1
                    pdf_stats["parse_cache_hit"] = False
                    pdf_stats.setdefault("parse_cache_rejected", False)
                    if parse_cache_root is not None and cache_key is not None:
                        _store_parse_bundle_in_cache(
                            cache_root=parse_cache_root,
                            cache_key=cache_key,
                            run_dir=self.run_dir,
                            pdf_id=pdf_id,
                        )
                pdf_stats["parse_pdf_ms"] = round((perf_counter() - parse_started) * 1000.0, 3)
                from .._security import check_limit
                check_limit(self.config.resource_limits, 'run_pages', sum(len(d.get('pages',[])) for d in self.parsed_docs)+len(doc.pages))
                check_limit(self.config.resource_limits, 'output_bytes', sum(p.stat().st_size for p in self.run_dir.rglob('*') if p.is_file()))
                self.parsed_docs.append(doc.model_dump())

                if diagnostics.fallback_used:
                    key = (pdf_id, "fallback")
                    if key not in parse_warning_messages:
                        self.run_stats["counters"]["parse_warnings"] += 1
                        self.run_data.setdefault("warnings", []).append({
                            "category": WC.partial_extraction.value,
                            "message": (
                                f"Parser fallback used for {pdf_id}: "
                                f"{diagnostics.actual_parser_used} replaced {diagnostics.configured_parser}."
                            ),
                            "context": {
                                "pdf_id": pdf_id,
                                "configured_parser": diagnostics.configured_parser,
                                "actual_parser_used": diagnostics.actual_parser_used,
                            },
                        })
                        parse_warning_messages.add(key)

                if diagnostics.ocr_used:
                    key = (pdf_id, "ocr")
                    if key not in parse_warning_messages:
                        self.run_stats["counters"]["parse_warnings"] += 1
                        self.run_data.setdefault("warnings", []).append({
                            "category": WC.partial_extraction.value,
                            "message": f"OCR fallback used for {pdf_id}.",
                            "context": {
                                "pdf_id": pdf_id,
                                "ocr_reason": diagnostics.ocr_reason,
                            },
                        })
                        parse_warning_messages.add(key)

                for warning in diagnostics.parse_warnings:
                    key = (pdf_id, warning)
                    if key in parse_warning_messages:
                        continue
                    self.run_stats["counters"]["parse_warnings"] += 1
                    self.run_data.setdefault("warnings", []).append({
                        "category": WC.partial_extraction.value,
                        "message": f"{pdf_id}: {warning}",
                        "context": {"pdf_id": pdf_id},
                    })
                    parse_warning_messages.add(key)

                for gap in diagnostics.major_extraction_gaps:
                    key = (pdf_id, gap)
                    if key in parse_warning_messages:
                        continue
                    self.run_stats["counters"]["parse_warnings"] += 1
                    self.run_data.setdefault("warnings", []).append({
                        "category": WC.partial_extraction.value,
                        "message": f"{pdf_id}: {gap}",
                        "context": {"pdf_id": pdf_id},
                    })
                    parse_warning_messages.add(key)
            except Exception as e:
                if getattr(e, 'detail', {}).get('code') == 'resource_limit_exceeded':
                    self.run_data.setdefault('resource_limit_errors', []).append(e.detail)
                self.run_stats["counters"]["parse_errors"] += 1
                parse_errors.append(f"{pdf_file}: {e}")

        if parse_errors:
            for err in parse_errors:
                self.run_data.setdefault("warnings", []).append({
                    "category": WarningCategory.partial_extraction.value,
                    "message": f"Parse error: {err}",
                    "context": None,
                })
            self.telemetry.save_run(self.run_data)


    def _stage_match_and_materialize(self) -> None:
        # Stage: match
        self.run_data = self.telemetry.update_stage(self.run_data, "match")
        self.telemetry.save_run(self.run_data)

        if self.config.selective_rerun:
            self.match_results = [MatchResult.model_validate(item) for item in self.config.selective_rerun['matches']]
            parsed_ids = {doc.pdf_id if hasattr(doc, 'pdf_id') else doc['pdf_id'] for doc in self.parsed_docs}
            if any(item.pdf_id not in parsed_ids for item in self.match_results):
                raise ValueError('A selected rerun PDF could not be parsed; no rematching is permitted')
            for item in self.match_results:
                item.pdf_path = str(pathlib.Path(self.config.pdf_dir) / (item.pdf_id + '.pdf'))
            added_pdf_ids, added_rows = set(), []
        else:
            matching_kwargs: dict[str, object] = {
                "pdf_docs": self.parsed_docs,
                "df": self.df,
                "ambiguity_threshold": self.config.matching.ambiguity_threshold,
            }
            if self.matching_scope_columns:
                matching_kwargs["scope_columns"] = self.matching_scope_columns
            self.match_results = self.facade.run_matching(**matching_kwargs)
            self.df, self.eligible, self.match_results, added_pdf_ids, added_rows = _materialize_unmatched_pdf_rows(
                self.df,
                self.eligible,
                self.match_results,
                self.schema,
            )
        if added_rows:
            for new_index, row in added_rows:
                self.extraction_df.loc[new_index] = row
                self.style_profile_df.loc[new_index] = row
        self.facade.persist_match_artifacts(self.run_dir, self.run_id, self.match_results)
        persist_review_lookup(
            run_id=self.run_id,
            output_dir=self.output_dir,
            table_path=self.config.table_path,
            schema_path=self.config.schema_path,
            dataframe=self.df,
            schema=self.schema,
        )

        for mr in self.match_results:
            if mr.pdf_id in added_pdf_ids:
                self.run_stats["counters"]["matched_pdfs"] += 1
                self.run_data.setdefault("warnings", []).append({
                    "category": WC.unmatched_pdf.value,
                    "message": f"PDF was not matched to an existing row; a new row was staged for review: {mr.pdf_id}",
                    "context": {"pdf_id": mr.pdf_id, "row_index": mr.matched_row_index},
                })
            elif mr.outcome == MatchOutcome.unmatched:
                self.run_stats["counters"]["unmatched_pdfs"] += 1
                self.run_data.setdefault("warnings", []).append({
                    "category": WC.unmatched_pdf.value,
                    "message": f"PDF not matched to any table row: {mr.pdf_id}",
                    "context": {"pdf_id": mr.pdf_id},
                })
            elif mr.outcome == MatchOutcome.ambiguous:
                self.run_stats["counters"]["ambiguous_pdfs"] += 1
                self.run_data.setdefault("warnings", []).append({
                    "category": WC.ambiguous_match.value,
                    "message": f"PDF match ambiguous: {mr.pdf_id}",
                    "context": {"pdf_id": mr.pdf_id},
                })
            elif mr.outcome == MatchOutcome.duplicate_row_conflict:
                self.run_stats["counters"]["duplicate_conflict_pdfs"] += 1
                self.run_data.setdefault("warnings", []).append({
                    "category": WC.duplicate_row_conflict.value,
                    "message": f"Duplicate row conflict: {mr.pdf_id}",
                    "context": {
                        "pdf_id": mr.pdf_id,
                        "row_index": mr.matched_row_index,
                        "conflict_pdf_ids": mr.conflict_pdf_ids,
                    },
                })
            elif mr.outcome == MatchOutcome.matched:
                self.run_stats["counters"]["matched_pdfs"] += 1
        self.telemetry.save_run(self.run_data)

        self.effective_row_scope_columns = detect_multi_row_scope_columns(
            self.extraction_df,
            self.match_results,
            existing_scope_columns=self.explicit_row_scope_columns,
        )
        self.style_profile_mode, style_profile_source, style_profile_benchmark_safe = self.config.style_profiles.resolve_behavior(
            self.run_data["run_mode"]
        )
        self.run_data["style_profile_mode"] = self.style_profile_mode
        self.run_data["style_profile_source"] = style_profile_source
        self.run_data["style_profile_benchmark_safe"] = style_profile_benchmark_safe


    async def _stage_style_profiles(self) -> None:
        # Stage: style profiles (T041-T044)
        self.run_data = self.telemetry.update_stage(self.run_data, "style_profiles")
        self.telemetry.save_run(self.run_data)

        if self.style_profile_mode == "disabled":
            self.style_profiles = {}
        else:
            self.style_profiles = await self.facade.run_style_profiles_stage(
                run_dir=self.run_dir,
                df=self.style_profile_df,
                schema=self.schema,
                provider=None,
                model_id=None,
                prompt_bundle_name=self.config.prompt.bundle,
                prompt_bundle_path=self.run_data.get("prompt_bundle_path") or self.config.prompt.bundle_path,
            )


    async def _extract_single_cell(
        self,
        cell: dict,
        *,
        matched: dict[int, MatchResult],
        doc_by_pdf_id: dict[str, dict],
        schema_by_column: dict[str, dict],
        missing_doc_warnings: set[str],
        retrieval_cache: dict[tuple[str, str, bool, bool], object],
        recall_rescue_counts_by_pdf: Optional[dict[str, int]] = None,
        figure_vision_cache: Optional[dict[tuple[str, str, str, str, str], dict]] = None,
    ) -> None:
        from ..schemas import WarningCategory as WC

        row_idx = cell.get("row_index", 0)
        col_name = cell["column_name"]
        col_def = schema_by_column.get(col_name, {})
        col_desc = col_def.get("description", "")

        match_result = matched.get(row_idx)
        if not match_result or match_result.blocked:
            return

        pdf_id = match_result.pdf_id
        doc_dict = doc_by_pdf_id.get(pdf_id)
        if doc_dict is None:
            if pdf_id not in missing_doc_warnings:
                self.run_data.setdefault("warnings", []).append({
                    "category": WC.partial_extraction.value,
                    "message": f"Parsed document not found for matched PDF: {pdf_id}",
                    "context": {"pdf_id": pdf_id},
                })
                missing_doc_warnings.add(pdf_id)
                self.telemetry.save_run(self.run_data)
            return

        if row_idx >= len(self.extraction_df):
            self.run_data.setdefault("warnings", []).append({
                "category": WC.partial_extraction.value,
                "message": (
                    f"Eligible cell row index {row_idx} is outside the staged extraction table."
                ),
                "context": {"row_index": row_idx, "column_name": col_name},
            })
            self.telemetry.save_run(self.run_data)
            return

        row_dict = self.extraction_df.iloc[row_idx].to_dict()
        row_id = row_id_for_run(self.run_dir, row_idx, str(row_dict.get("Title", "")))
        cell_id = generate_cell_id(row_id, col_name)
        existing_value = cell.get("current_value")
        artifact_context = {
            "run_mode": self.run_data["run_mode"],
            "retrieval_mode": self.run_data["retrieval_mode"],
            "prompt_bundle_name": self.config.prompt.bundle,
            "prompt_bundle_path": self.run_data.get("prompt_bundle_path") or self.config.prompt.bundle_path,
            "prompt_version": self.run_data["prompt_version"],
            "prompt_hash": self.run_data["prompt_hash"],
            "schema_hash": self.run_data["schema_hash"],
            "schema_version": self.run_data.get("schema_version"),
            "config_hash": self.run_data["config_hash"],
            "config_snapshot_path": self.run_data["config_snapshot_path"],
            "parser_identity": doc_dict.get("parser_used") or self.run_data.get("parser_identity"),
            "parser_version": None,
            "style_profile_mode": self.run_data.get("style_profile_mode"),
            "gold_table_source_reference": (
                self.run_data.get("eval_artifacts", {})
                .get("gold_table", {})
                .get("source_reference")
                if self.run_data.get("eval_artifacts")
                else None
            ),
            "gold_table_hash": (
                self.run_data.get("eval_artifacts", {})
                .get("gold_table", {})
                .get("content_hash")
                if self.run_data.get("eval_artifacts")
                else None
            ),
            "gold_table_snapshot_path": (
                self.run_data.get("eval_artifacts", {})
                .get("gold_table", {})
                .get("snapshot_path")
                if self.run_data.get("eval_artifacts")
                else None
            ),
            "masked_working_table_path": (
                self.run_data.get("eval_artifacts", {})
                .get("masked_working_table", {})
                .get("path")
                if self.run_data.get("eval_artifacts")
                else None
            ),
            "masked_working_table_hash": (
                self.run_data.get("eval_artifacts", {})
                .get("masked_working_table", {})
                .get("content_hash")
                if self.run_data.get("eval_artifacts")
                else None
            ),
        }

        row_scope_context = extract_row_scope_context(
            row_dict,
            explicit_scope_columns=getattr(self, "effective_row_scope_columns", self.explicit_row_scope_columns),
            target_columns=self.target_columns,
            current_column=col_name,
        )

        retrieval_kwargs: dict[str, object] = {
            "run_id": self.run_id,
            "pdf_id": pdf_id,
            "column_name": col_name,
            "column_description": col_desc,
            "doc_dict": doc_dict,
            "run_dir": self.run_dir,
            "top_k": self.config.retrieval.top_k,
            "max_neighbor_chunks": self.config.retrieval.max_neighbor_chunks,
            "retrieval_mode": self.config.retrieval.mode,
            "retrieval_cache": retrieval_cache,
            "cache_key": pdf_id,
        }
        raw_field_type = col_def.get("field_type")
        col_field_type = raw_field_type.value if hasattr(raw_field_type, "value") else (str(raw_field_type) if raw_field_type else None)
        if col_field_type:
            retrieval_kwargs["field_type"] = col_field_type
        if row_scope_context:
            retrieval_kwargs["row_scope_context"] = row_scope_context
            retrieval_kwargs["row_id"] = row_id
        retrieval = self.facade.run_retrieval_for_cell(**retrieval_kwargs)

        retrieval_stats = {}
        pdf_stats = self.telemetry.ensure_pdf_stats(pdf_id)
        retrieval_mode = self.config.retrieval.mode
        retrieval_request_mode = "baseline"
        retrieval_policy: dict[str, object] = {}
        if retrieval is not None:
            retrieval_mode = getattr(retrieval, "mode", retrieval_mode)
            retrieval_request_mode = getattr(retrieval, "request_mode", retrieval_request_mode)
            retrieval_policy = dict(getattr(retrieval, "policy", {}) or {})
            retrieval_stats = getattr(retrieval, "stats", {}) if isinstance(getattr(retrieval, "stats", {}), dict) else {}
            pdf_stats["retrieval_calls"] += 1
            pdf_stats["retrieval_prep_ms"] = round(
                pdf_stats["retrieval_prep_ms"]
                + float(retrieval_stats.get("chunk_build_ms", 0.0) or 0.0)
                + float(retrieval_stats.get("idf_build_ms", 0.0) or 0.0),
                3,
            )
            pdf_stats["retrieval_query_ms"] = round(
                pdf_stats["retrieval_query_ms"] + float(retrieval_stats.get("total_ms", 0.0) or 0.0),
                3,
            )
            pdf_stats["chunk_build_count"] += int(retrieval_stats.get("chunk_build_count", 0) or 0)
            pdf_stats["idf_build_count"] += int(retrieval_stats.get("idf_build_count", 0) or 0)
            pdf_stats["neighbor_chunks_added_count"] += int(
                retrieval_stats.get("neighbor_chunk_count", 0) or 0
            )
            pdf_stats["selected_chunk_count_total"] += int(
                retrieval_stats.get("selected_chunk_count", 0) or 0
            )
            pdf_stats["candidate_chunk_count_total"] += int(
                retrieval_stats.get("candidate_chunk_count", 0) or 0
            )
            pdf_stats["rerank_changed_count"] += int(
                retrieval_stats.get("rerank_changed_count", 0) or 0
            )
            pdf_stats["rerank_ms_total"] = round(
                float(pdf_stats.get("rerank_ms_total", 0.0) or 0.0)
                + float(retrieval_stats.get("rerank_ms", 0.0) or 0.0),
                3,
            )
            index_source = retrieval_stats.get("persistent_index_source")
            if isinstance(index_source, str) and index_source:
                source_counts = pdf_stats.setdefault("persistent_index_source_counts", {})
                source_counts[index_source] = int(source_counts.get(index_source, 0) or 0) + 1
            if not pdf_stats.get("chunk_count_total"):
                pdf_stats["chunk_count_total"] = int(retrieval_stats.get("chunk_count_total", 0) or 0)
                pdf_stats["chunk_count_by_type"] = _normalized_chunk_type_counts(
                    dict(retrieval_stats.get("chunk_count_by_type", {}) or {})
                )

        style_profile = self.style_profiles.get(col_name)
        cell_stats: dict[str, object] = {
            "cell_id": cell_id,
            "pdf_id": pdf_id,
            "row_index": row_idx,
            "column_name": col_name,
            "retrieval_mode": retrieval_mode,
            "retrieval_request_mode": retrieval_request_mode,
            "retrieval_policy": retrieval_policy,
            "retrieval_query_ms": float(retrieval_stats.get("total_ms", 0.0) or 0.0),
            "retrieval_prep_ms": round(
                float(retrieval_stats.get("chunk_build_ms", 0.0) or 0.0)
                + float(retrieval_stats.get("idf_build_ms", 0.0) or 0.0),
                3,
            ),
            "candidate_chunk_count": int(retrieval_stats.get("candidate_chunk_count", 0) or 0),
            "selected_chunk_count": int(retrieval_stats.get("selected_chunk_count", 0) or 0),
            "neighbor_chunks_added_count": int(retrieval_stats.get("neighbor_chunk_count", 0) or 0),
            "chunk_count_total": int(retrieval_stats.get("chunk_count_total", 0) or 0),
            "chunk_count_by_type": _normalized_chunk_type_counts(
                dict(retrieval_stats.get("chunk_count_by_type", {}) or {})
            ),
            "persistent_index_source": retrieval_stats.get("persistent_index_source"),
            "persistent_index_path": retrieval_stats.get("persistent_index_path"),
            "persistent_index_schema_version": retrieval_stats.get("persistent_index_schema_version"),
            "persistent_index_build_ms": float(retrieval_stats.get("persistent_index_build_ms", 0.0) or 0.0),
            "persistent_index_load_ms": float(retrieval_stats.get("persistent_index_load_ms", 0.0) or 0.0),
            "persistent_index_load_error": retrieval_stats.get("persistent_index_load_error"),
            "rerank_profile": retrieval_stats.get("rerank_profile"),
            "rerank_ms": float(retrieval_stats.get("rerank_ms", 0.0) or 0.0),
            "rerank_changed_count": int(retrieval_stats.get("rerank_changed_count", 0) or 0),
        }

        await asyncio.sleep(0)  # yield between cells

        proposal = await self.facade.extract_cell(
            run_id=self.run_id,
            pdf_id=pdf_id,
            row_id=row_id,
            cell_id=cell_id,
            column_name=col_name,
            column_description=col_desc,
            row_context=row_dict,
            doc_dict=doc_dict,
            run_dir=self.run_dir,
            provider=self.provider,
            text_model_id=self.text_model_id,
            retrieval=retrieval,
            style_profile=style_profile,
            field_type=col_def.get("field_type"),
            allowed_values=col_def.get("allowed_values"),
            caps=self.provider_mode.capabilities if self.provider_mode else None,
            vision_model_id=self.vision_model_id if self.config.figure_review.enabled else None,
            is_verify_mode=self.config.verify_mode,
            existing_value=existing_value if self.config.verify_mode else None,
            recall_rescue_enabled=self.config.retrieval.recall_rescue_enabled,
            whole_document_mode=self.config.retrieval.whole_document_mode,
            whole_document_max_chars=self.config.retrieval.whole_document_max_chars,
            provider_mode_str=self.provider_mode.mode if self.provider_mode else "unknown",
            artifact_context=artifact_context,
            max_figures_for_review=max(
                1,
                min(self.config.figure_review.max_figures_per_paper, self.config.figure_review.max_figures_per_cell),
            ),
            max_figure_review_calls_per_cell=max(1, self.config.figure_review.max_calls_per_cell),
            max_figure_review_retries_per_cell=self.config.figure_review.max_retries_per_cell,
            figure_planner_enabled=self.config.figure_review.planner_enabled,
            max_figure_planner_calls_per_cell=self.config.figure_review.max_planner_calls_per_cell,
            skip_figure_review_when_prompt_only_degraded=(
                self.config.figure_review.skip_when_prompt_only_degraded
            ),
            skip_figure_review_when_strong_text_evidence=(
                self.config.figure_review.skip_when_strong_text_evidence
            ),
            candidate_selection_enabled=self.config.extraction.candidate_selection_enabled,
            max_candidate_selection_calls_per_cell=self.config.extraction.max_candidate_selection_calls_per_cell,
            rationale_mode=self.config.extraction.rationale_mode,
            row_scope_context=row_scope_context or None,
            concise_value_guard_enabled=self.config.extraction.concise_value_guard_enabled,
            stats_sink=cell_stats,
            retrieval_cache=retrieval_cache,
            recall_rescue_max_cells_per_paper=self.config.retrieval.recall_rescue_max_cells_per_paper,
            recall_rescue_counts_by_pdf=recall_rescue_counts_by_pdf,
            figure_vision_cache=figure_vision_cache,
        )

        self.proposals_generated += 1
        self.run_stats["counters"]["processed_cells"] += 1
        if cell_stats.get("recall_rescue_used"):
            self.run_stats["counters"]["recall_rescue_cells"] += 1
        if cell_stats.get("whole_document_used"):
            self.run_stats["counters"]["whole_document_cells"] += 1
        if cell_stats.get("needs_more_evidence"):
            self.run_stats["counters"]["needs_more_evidence_cells"] += 1
        if cell_stats.get("figure_review_triggered"):
            self.run_stats["counters"]["figure_review_triggered_cells"] += 1
        if cell_stats.get("figure_review_attempted"):
            self.run_stats["counters"]["figure_review_attempted_cells"] += 1
        if cell_stats.get("figure_review_succeeded"):
            self.run_stats["counters"]["figure_review_succeeded_cells"] += 1
        if cell_stats.get("figure_review_failed"):
            self.run_stats["counters"]["figure_review_failed_cells"] += 1
        if isinstance(cell_stats.get("figure_review_diagnostics"), dict) and cell_stats["figure_review_diagnostics"].get("suppressed"):
            self.run_stats["counters"]["figure_review_suppressed_cells"] += 1
        if cell_stats.get("figure_review_calls"):
            self.run_stats["counters"]["figure_review_cells"] += 1
        if cell_stats.get("figure_hits_count"):
            self.run_stats["counters"]["figure_review_hit_cells"] += 1
            self.run_stats["counters"]["figure_review_hits_total"] += int(cell_stats.get("figure_hits_count", 0) or 0)
        if cell_stats.get("figure_review_useful"):
            self.run_stats["counters"]["figure_review_useful_cells"] += 1
        if cell_stats.get("figure_review_rescued"):
            self.run_stats["counters"]["figure_review_rescue_cells"] += 1
        planner_diag = cell_stats.get("figure_planner_diagnostics")
        if isinstance(planner_diag, dict):
            if planner_diag.get("attempted"):
                self.run_stats["counters"]["figure_planner_attempt_count"] += 1
            if planner_diag.get("succeeded"):
                self.run_stats["counters"]["figure_planner_success_count"] += 1
            if planner_diag.get("attempted") and not planner_diag.get("needs_vision"):
                self.run_stats["counters"]["figure_planner_skipped_count"] += 1
            if planner_diag.get("fallback_to_heuristic_shortlist"):
                self.run_stats["counters"]["figure_planner_fallback_count"] += 1
        selection_diag = cell_stats.get("selection_diagnostics")
        if isinstance(selection_diag, dict) and selection_diag.get("figure_override_blocked"):
            self.run_stats["counters"]["candidate_selection_figure_override_blocked_count"] += 1
        provider_diag = cell_stats.get("provider_diagnostics")
        if isinstance(provider_diag, dict):
            self.run_stats["counters"]["structured_output_repair_count"] += int(provider_diag.get("repair_count", 0) or 0)
            self.run_stats["counters"]["structured_output_retry_count"] += int(provider_diag.get("retry_count", 0) or 0)
        pdf_stats["cells_processed"] += 1
        pdf_stats["pdf_cell_count"] = pdf_stats["cells_processed"]
        pdf_stats["text_model_call_count"] += int(cell_stats.get("text_model_calls", 0) or 0)
        pdf_stats["vision_model_call_count"] += int(cell_stats.get("figure_review_calls", 0) or 0)
        cell_stats["proposal_id"] = proposal.proposal_id
        self.run_stats["per_cell"].append(cell_stats)


    async def _stage_extract_cells(self) -> None:
        from ..schemas import WarningCategory as WC

        # Stage: extraction (T057)
        self.run_data = self.telemetry.update_stage(self.run_data, "extraction")
        self.telemetry.save_run(self.run_data)

        # Build a lookup: matched_row_index → match_result (supporting multi-row scoped matches)
        matched: dict[int, MatchResult] = {}
        for mr in self.match_results:
            if mr.outcome == MatchOutcome.matched and not mr.blocked:
                row_indices = mr.matched_row_indices or (
                    [mr.matched_row_index] if mr.matched_row_index is not None else []
                )
                for idx in row_indices:
                    matched[idx] = mr

        self.proposals_generated = 0
        retrieval_cache: dict[tuple[str, str, bool, bool], object] = {}
        recall_rescue_counts_by_pdf: dict[str, int] = {}
        figure_vision_cache: dict[tuple[str, str, str, str, str], dict] = {}

        # Build doc dict lookup: pdf_id → parsed_doc dict
        doc_by_pdf_id: dict[str, dict] = {}
        for doc in self.parsed_docs:
            doc_by_pdf_id[doc["pdf_id"]] = doc

        # Build column description lookup
        schema_by_column = {c["column_name"]: c for c in self.schema}
        missing_doc_warnings: set[str] = set()

        # Process eligible cells only for rows with a usable PDF match.
        for cell in self.eligible:
            await self._extract_single_cell(
                cell,
                matched=matched,
                doc_by_pdf_id=doc_by_pdf_id,
                schema_by_column=schema_by_column,
                missing_doc_warnings=missing_doc_warnings,
                retrieval_cache=retrieval_cache,
                recall_rescue_counts_by_pdf=recall_rescue_counts_by_pdf,
                figure_vision_cache=figure_vision_cache,
            )
        runtime_caps = getattr(self.provider, "_capabilities", None)
        if self.provider_mode and runtime_caps is not None:
            self.provider_mode.capabilities = runtime_caps
            self.provider_mode.structured_output_mode = runtime_caps.structured_output_mode
            self.provider_mode.structured_output_reason = _canonical_structured_output_reason(
                runtime_caps.structured_output_mode,
                getattr(runtime_caps, "structured_output_reason", None),
            )
            self.provider_mode.structured_output_fallback_used = runtime_caps.structured_output_mode in ("json_object", "none")
            self.provider_mode.vision_structured_output_mode = runtime_caps.vision_structured_output_mode
            self.provider_mode.vision_structured_output_reason = _canonical_structured_output_reason(
                runtime_caps.vision_structured_output_mode,
                getattr(runtime_caps, "vision_structured_output_reason", None),
            )
            self.run_data["structured_output_mode"] = runtime_caps.structured_output_mode
            self.run_data["structured_output_reason"] = self.provider_mode.structured_output_reason
            self.run_data["structured_output_fallback_used"] = runtime_caps.structured_output_mode in ("json_object", "none")
            self.run_data["vision_structured_output_mode"] = self.provider_mode.vision_structured_output_mode
            self.run_data["vision_structured_output_reason"] = self.provider_mode.vision_structured_output_reason
            mm = self.provider_mode.model_management if isinstance(self.provider_mode.model_management, dict) else {}
            text_mm = mm.get("text_model") if isinstance(mm.get("text_model"), dict) else {}
            vision_mm = mm.get("vision_model") if isinstance(mm.get("vision_model"), dict) else {}
            if text_mm:
                self.run_data["provider_text_model_quantization"] = text_mm.get("quantization")
                self.run_data["provider_text_model_file"] = text_mm.get("model_file_basename")
                self.run_data["provider_text_model_params"] = text_mm.get("params_string")
                self.run_data["provider_text_model_size_bytes"] = text_mm.get("size_bytes")
            if vision_mm:
                self.run_data["provider_vision_model_quantization"] = vision_mm.get("quantization")
            write_json(get_provider_mode_path(self.output_dir, self.run_id), self.provider_mode.model_dump())

        self.run_data["proposals_generated"] = self.proposals_generated
        self.run_stats["counters"]["proposals_generated"] = self.proposals_generated
        figure_review_total_ms = round(
            sum(float(cell.get("figure_review_ms", 0.0) or 0.0) for cell in self.run_stats["per_cell"]),
            3,
        )
        triggered_cells = int(self.run_stats["counters"].get("figure_review_triggered_cells", 0) or 0)
        image_source_counts: dict[str, int] = {}
        fallback_reason_counts: dict[str, int] = {}
        failure_reason_counts: dict[str, int] = {}
        trigger_reason_counts: dict[str, int] = {}
        attempt_dropped_reason_counts: dict[str, int] = {}
        attempt_result_state_counts: dict[str, int] = {}
        planner_skip_reason_counts: dict[str, int] = {}
        planner_confidence_counts: dict[str, int] = {}
        planner_needs_vision_count = 0
        planner_target_figure_count = 0
        planner_rejected_figure_count = 0
        accepted_hit_count = 0
        value_present_count = 0
        succeeded_without_hit_count = 0
        for cell in self.run_stats["per_cell"]:
            diag = cell.get("figure_review_diagnostics")
            if isinstance(diag, dict):
                for reason in diag.get("trigger_reasons", []) or []:
                    if isinstance(reason, str):
                        trigger_reason_counts[reason] = trigger_reason_counts.get(reason, 0) + 1
                succeeded_without_hit_count += int(diag.get("succeeded_without_hit_count", 0) or 0)
                accepted_hit_count += int(diag.get("accepted_hit_count", 0) or 0)
                value_present_count += int(diag.get("value_present_count", 0) or 0)
                for reason, count in (diag.get("dropped_reason_counts") or {}).items():
                    key = str(reason)
                    attempt_dropped_reason_counts[key] = attempt_dropped_reason_counts.get(key, 0) + int(count or 0)
                for state, count in (diag.get("result_state_counts") or {}).items():
                    key = str(state)
                    attempt_result_state_counts[key] = attempt_result_state_counts.get(key, 0) + int(count or 0)
                for attempt in diag.get("attempts", []) or []:
                    if not isinstance(attempt, dict):
                        continue
                    source = str(attempt.get("image_source") or "none")
                    image_source_counts[source] = image_source_counts.get(source, 0) + 1
                    fallback = attempt.get("fallback_reason")
                    if fallback:
                        fallback_reason_counts[str(fallback)] = fallback_reason_counts.get(str(fallback), 0) + 1
                    failure = attempt.get("failure_reason")
                    if failure:
                        failure_reason_counts[str(failure)] = failure_reason_counts.get(str(failure), 0) + 1
            planner_diag = cell.get("figure_planner_diagnostics")
            if isinstance(planner_diag, dict) and planner_diag.get("attempted"):
                if planner_diag.get("needs_vision"):
                    planner_needs_vision_count += 1
                else:
                    reason = str(planner_diag.get("skip_reason") or "needs_vision_false")
                    planner_skip_reason_counts[reason] = planner_skip_reason_counts.get(reason, 0) + 1
                confidence = planner_diag.get("planner_confidence")
                if confidence:
                    key = str(confidence)
                    planner_confidence_counts[key] = planner_confidence_counts.get(key, 0) + 1
                planner_target_figure_count += len(planner_diag.get("target_figures") or [])
                planner_rejected_figure_count += len(planner_diag.get("rejected_figures") or [])
        self.run_stats["per_run"]["figure_review_roi"] = {
            "triggered_cells": triggered_cells,
            "reviewed_cells": int(self.run_stats["counters"].get("figure_review_cells", 0) or 0),
            "hit_cells": int(self.run_stats["counters"].get("figure_review_hit_cells", 0) or 0),
            "useful_cells": int(self.run_stats["counters"].get("figure_review_useful_cells", 0) or 0),
            "rescue_cells": int(self.run_stats["counters"].get("figure_review_rescue_cells", 0) or 0),
            "hits_total": int(self.run_stats["counters"].get("figure_review_hits_total", 0) or 0),
            "succeeded_without_hit_count": succeeded_without_hit_count,
            "total_ms": figure_review_total_ms,
            "avg_ms_per_triggered_cell": round(figure_review_total_ms / triggered_cells, 3) if triggered_cells else 0.0,
            "image_source_counts": image_source_counts,
            "fallback_reason_counts": fallback_reason_counts,
            "failure_reason_counts": failure_reason_counts,
            "trigger_reason_counts": trigger_reason_counts,
            "attempt_dropped_reason_counts": attempt_dropped_reason_counts,
            "attempt_result_state_counts": attempt_result_state_counts,
            "accepted_hit_count": accepted_hit_count,
            "value_present_count": value_present_count,
            "planner_needs_vision_count": planner_needs_vision_count,
            "planner_skip_reason_counts": planner_skip_reason_counts,
            "planner_confidence_counts": planner_confidence_counts,
            "planner_target_figure_count": planner_target_figure_count,
            "planner_rejected_figure_count": planner_rejected_figure_count,
        }
        proposals = load_proposals(self.run_dir)
        fallback_count = sum("fallback_evidence_used" in proposal.warning_flags for proposal in proposals)
        weak_count = sum(proposal.evidence_status in {EvidenceStatus.direct_weak, EvidenceStatus.inferred_weak} for proposal in proposals)
        if fallback_count:
            self.run_data.setdefault("warnings", []).append({
                "category": WC.fallback_evidence_used.value,
                "message": f"{fallback_count} proposal(s) require evidence fallback review.",
                "context": {"count": fallback_count},
            })
        if weak_count:
            self.run_data.setdefault("warnings", []).append({
                "category": WC.weak_evidence.value,
                "message": f"{weak_count} proposal(s) have weak evidence.",
                "context": {"count": weak_count},
            })
        await self.telemetry.cleanup_provider_models(self.provider, phase_label="post_extraction", keep_model_ids=[])
        self.run_data = self.telemetry.sync_provider_artifacts(self.run_data, self.provider, self.run_dir)
        self.run_data = self.telemetry.refresh_compact_contracts(self.run_data)
        self.telemetry.save_run(self.run_data)

    async def _stage_finalize_completed(self) -> None:
        warnings = self.run_data.get("warnings", [])
        final_status = (
            RunStatus.completed_with_warnings if warnings else RunStatus.completed
        )
        self.telemetry._finalize_active_stage()
        self.run_data = apply_transition(self.run_data, final_status)
        self.run_data["current_stage"] = None
        self.run_stats["per_run"]["completed_at"] = self.run_data.get("completed_at")
        self.run_stats["per_run"]["run_total_ms"] = round((perf_counter() - self.run_started_perf) * 1000.0, 3)
        self.run_data = self.telemetry.sync_provider_artifacts(self.run_data, self.provider, self.run_dir)
        self.run_data = self.telemetry.refresh_compact_contracts(self.run_data)
        self.telemetry.save_run(self.run_data)
        self.telemetry.save_run_stats()

        run_summary_path = get_run_summary_path(self.output_dir, self.run_id)
        write_json(run_summary_path, self.run_data)

        reviewer_summary_path = get_reviewer_summary_path(self.output_dir, self.run_id)
        write_json(
            reviewer_summary_path,
            {
                "run_id": self.run_id,
                "verify_mode": bool(self.run_data.get("verify_mode", False)),
                "eval_mode": bool(self.run_data.get("eval_mode", False)),
                "run_mode": self.run_data.get("run_mode", "normal"),
                "provider_token": self.run_data.get("provider_token"),
                "provider_locality": self.run_data.get("provider_locality"),
                "provider_mode": self.run_data.get("provider_mode"),
                "provider_text_model_id": self.run_data.get("provider_text_model_id"),
                "provider_text_model_quantization": self.run_data.get("provider_text_model_quantization"),
                "provider_text_model_file": self.run_data.get("provider_text_model_file"),
                "provider_text_model_params": self.run_data.get("provider_text_model_params"),
                "provider_text_model_size_bytes": self.run_data.get("provider_text_model_size_bytes"),
                "provider_vision_model_id": self.run_data.get("provider_vision_model_id"),
                "provider_vision_model_quantization": self.run_data.get("provider_vision_model_quantization"),
                "structured_output_mode": self.run_data.get("structured_output_mode"),
                "structured_output_reason": self.run_data.get("structured_output_reason"),
                "structured_output_fallback_used": bool(
                    self.run_data.get("structured_output_fallback_used", False)
                ),
                "prompt_only_degraded_mode_used": bool(
                    self.run_data.get("prompt_only_degraded_mode_used", False)
                ),
                "parse_repair_used": bool(self.run_data.get("parse_repair_used", False)),
                "parse_repair_summary": self.run_data.get("parse_repair_summary"),
                "vision_structured_output_mode": self.run_data.get("vision_structured_output_mode"),
                "vision_structured_output_reason": self.run_data.get("vision_structured_output_reason"),
                "provider_readiness_error": self.run_data.get("provider_readiness_error"),
                "provider_readiness_reason": self.run_data.get("provider_readiness_reason"),
                "retrieval_mode": self.run_data.get("retrieval_mode"),
                "retrieval_top_k": self.run_data.get("retrieval_top_k"),
                "recall_rescue_enabled": bool(self.run_data.get("recall_rescue_enabled", False)),
                "whole_document_mode": bool(self.run_data.get("whole_document_mode", False)),
                "recall_rescue_used": bool(self.run_data.get("recall_rescue_used", False)),
                "retrieval_provenance": self.run_data.get("retrieval_provenance"),
                "prompt_version": self.run_data.get("prompt_version"),
                "prompt_hash": self.run_data.get("prompt_hash"),
                "prompt_bundle_id": self.run_data.get("prompt_bundle_id"),
                "prompt_bundle_version": self.run_data.get("prompt_bundle_version"),
                "prompt_bundle_path": self.run_data.get("prompt_bundle_path"),
                "prompt_manifest_hash": self.run_data.get("prompt_manifest_hash"),
                "prompt_bundle_hash": self.run_data.get("prompt_bundle_hash"),
                "prompt_keys_used": self.run_data.get("prompt_keys_used", []),
                "prompt_files": self.run_data.get("prompt_files"),
                "config_hash": self.run_data.get("config_hash"),
                "config_snapshot_path": self.run_data.get("config_snapshot_path"),
                "run_stats_path": self.run_data.get("run_stats_path"),
                "schema_hash": self.run_data.get("schema_hash"),
                "schema_version": self.run_data.get("schema_version"),
                "parser_identity": self.run_data.get("parser_identity"),
                "parser_version": self.run_data.get("parser_version"),
                "style_profile_mode": self.run_data.get("style_profile_mode"),
                "style_profile_source": self.run_data.get("style_profile_source"),
                "style_profile_benchmark_safe": self.run_data.get("style_profile_benchmark_safe"),
                "parser_cache_enabled": self.run_data.get("parser_cache_enabled"),
                "parser_cache_dir": self.run_data.get("parser_cache_dir"),
                "parse_cache_hit_count": int(self.run_data.get("parse_cache_hit_count", 0) or 0),
                "parse_cache_miss_count": int(self.run_data.get("parse_cache_miss_count", 0) or 0),
                "parse_cache_rejected_count": int(self.run_data.get("parse_cache_rejected_count", 0) or 0),
                "eval_artifacts": self.run_data.get("eval_artifacts"),
                "extraction_contract_valid": bool(self.run_data.get("extraction_contract_valid", False)),
                "extraction_contract_warnings": self.run_data.get("extraction_contract_warnings", []),
                "extraction_provenance": self.run_data.get("extraction_provenance"),
                "total_proposals": self.proposals_generated,
                "reviewed": 0,
                "accepted": 0,
                "accepted_with_edit": 0,
                "confirmed_no_data": 0,
                "rejected": 0,
                "pending": self.proposals_generated,
                "actionable_total_proposals": self.proposals_generated,
                "actionable_reviewed": 0,
                "actionable_pending": self.proposals_generated,
                "diagnostic_only_total_proposals": 0,
                "explicitly_accepted": 0,
                "explicitly_rejected": 0,
                "confirmed_absent": 0,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        self.run_data = self.telemetry.persist_artifact_summary(self.run_data, self.run_dir)
        self.telemetry.save_run(self.run_data)
        write_json(run_summary_path, self.run_data)


    async def execute(self) -> None:
        init_run_bundle(self.output_dir, self.run_id)
        self.telemetry.save_run(self.run_data)
        try:
            if not await self._stage_validate():
                return
            if not self._stage_load_inputs():
                return
            if not await self._stage_initialize_provider():
                return
            await self._stage_parse_pdfs()
            self._stage_match_and_materialize()
            await self._stage_style_profiles()
            await self._stage_extract_cells()
            await self._stage_finalize_completed()
        except asyncio.CancelledError:
            self.telemetry._finalize_active_stage()
            self.run_data = dict(self.run_data)
            self.run_data["status"] = RunStatus.interrupted.value
            self.run_data["completed_at"] = datetime.now(timezone.utc).isoformat()
            self.run_data["current_stage"] = None
            self.run_stats["per_run"]["completed_at"] = self.run_data["completed_at"]
            self.run_stats["per_run"]["run_total_ms"] = round((perf_counter() - self.run_started_perf) * 1000.0, 3)
            if self.run_dir is not None:
                await self.telemetry.cleanup_provider_models(self.provider, phase_label="run_cancelled", keep_model_ids=[])
                self.run_data = self.telemetry.sync_provider_artifacts(self.run_data, self.provider, self.run_dir)
            self.telemetry.save_run(self.run_data)
            self.telemetry.save_run_stats()
            raise
        except Exception as e:
            self.telemetry._finalize_active_stage()
            from .._security import ResourceLimitExceeded
            if isinstance(e, ResourceLimitExceeded):
                self.run_data.setdefault("resource_limit_errors", []).append(e.detail)
            try:
                self.run_data = apply_transition(
                    self.run_data, RunStatus.failed, error_message=str(e)
                )
            except Exception:
                self.run_data = dict(self.run_data)
                self.run_data["status"] = RunStatus.failed.value
                self.run_data["error_message"] = str(e)
            self.run_data["current_stage"] = None
            self.run_stats["per_run"]["completed_at"] = self.run_data.get("completed_at") or datetime.now(timezone.utc).isoformat()
            self.run_stats["per_run"]["run_total_ms"] = round((perf_counter() - self.run_started_perf) * 1000.0, 3)
            if self.run_dir is not None:
                await self.telemetry.cleanup_provider_models(self.provider, phase_label="run_failed", keep_model_ids=[])
                self.run_data = self.telemetry.sync_provider_artifacts(self.run_data, self.provider, self.run_dir)
            self.telemetry.save_run(self.run_data)
            self.telemetry.write_final_summaries(self.run_data, self.run_data.get("proposals_generated", 0))


@_bounded_pipeline
async def run_pipeline(
    run_id: str,
    config: RunConfig,
    config_path: Optional[str],
    output_dir: str,
    resolved_inputs: Optional[dict[str, object]] = None,
) -> None:
    """Main staged runner - runs as asyncio task."""
    runner = _PipelineRun(
        run_id=run_id,
        config=config,
        config_path=config_path,
        output_dir=output_dir,
        resolved_inputs=resolved_inputs,
    )
    await runner.execute()




def launch_run(
    run_id: str,
    config: RunConfig,
    config_path: Optional[str],
    output_dir: str,
    resolved_inputs: Optional[dict[str, object]] = None,
) -> None:
    get_run_executor().launch(
        run_id,
        config,
        config_path,
        output_dir,
        resolved_inputs=resolved_inputs,
    )


async def abort_run(run_id: str) -> bool:
    return await get_run_executor().abort(run_id)
