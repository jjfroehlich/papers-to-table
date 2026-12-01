"""LM Studio REST model discovery, loading, unloading, and residency cleanup."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Optional
import asyncio
import os
import shutil
import subprocess
import sys

import httpx

from .models import (
    ModelUnavailableError,
    ProviderError,
    ProviderTimeoutError,
    _has_explicit_model_id,
)


class _LMStudioModelManagementMixin:
    """Model availability, loading, unloading, and residency helpers for LMStudioProvider."""

    def _rest_url(self, path: str) -> str:
        return f"{self._base_url}{path}"

    @staticmethod
    def _coerce_positive_int(value: Any) -> Optional[int]:
        if value is None:
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    @staticmethod
    def _normalize_optional_str(value: Any) -> Optional[str]:
        if not isinstance(value, str):
            return None
        cleaned = value.strip()
        return cleaned or None

    @classmethod
    def _normalize_quantization(cls, value: Any) -> Optional[str]:
        if isinstance(value, dict):
            return cls._normalize_optional_str(value.get("name"))
        return cls._normalize_optional_str(value)

    @staticmethod
    def _safe_basename(value: Any) -> Optional[str]:
        if not isinstance(value, str):
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        parts = [part for part in cleaned.replace("\\", "/").split("/") if part]
        if not parts:
            return None
        base = parts[-1].strip()
        if not base or base in {".", ".."} or base.endswith(":"):
            return None
        return base

    @classmethod
    def _extract_model_file_basename(cls, model_entry: dict[str, Any]) -> Optional[str]:
        for key in ("selected_variant", "selectedVariant", "path"):
            base = cls._safe_basename(model_entry.get(key))
            if base:
                return base
        return None

    @classmethod
    def _loaded_instance_context_length(cls, instance: dict[str, Any]) -> Optional[int]:
        config = instance.get("config") or {}
        return cls._coerce_positive_int(config.get("context_length"))

    @staticmethod
    def _model_matches_requested_id(model_entry: dict[str, Any], model_id: str) -> bool:
        if str(model_entry.get("key") or "") == model_id:
            return True
        loaded_instances = model_entry.get("loaded_instances") or []
        return any(str(instance.get("id") or "") == model_id for instance in loaded_instances)

    @classmethod
    def _find_requested_model(cls, models_payload: dict[str, Any], model_id: str) -> Optional[dict[str, Any]]:
        models = models_payload.get("models") or []
        for model_entry in models:
            if isinstance(model_entry, dict) and cls._model_matches_requested_id(model_entry, model_id):
                return model_entry
        return None

    @classmethod
    def _find_compatible_loaded_instance(
        cls,
        model_entry: dict[str, Any],
        required_load_context: Optional[int],
    ) -> Optional[dict[str, Any]]:
        loaded_instances = model_entry.get("loaded_instances") or []
        compatible: list[tuple[int, dict[str, Any]]] = []
        for instance in loaded_instances:
            if not isinstance(instance, dict):
                continue
            context_length = cls._loaded_instance_context_length(instance)
            if required_load_context is None:
                compatible.append((context_length or 0, instance))
                continue
            if context_length is not None and context_length >= required_load_context:
                compatible.append((context_length, instance))
        if not compatible:
            return None
        compatible.sort(key=lambda item: item[0])
        return compatible[0][1]

    @classmethod
    def _loaded_instance_summaries(cls, model_entry: dict[str, Any]) -> list[dict[str, Any]]:
        loaded_instances = model_entry.get("loaded_instances") or []
        summaries: list[dict[str, Any]] = []
        for instance in loaded_instances:
            if not isinstance(instance, dict):
                continue
            summaries.append(
                {
                    "instance_id": instance.get("id"),
                    "context_length": cls._loaded_instance_context_length(instance),
                    "config": instance.get("config") or {},
                }
            )
        return summaries

    @classmethod
    def _loaded_instances_for_model_ids(
        cls,
        models_payload: dict[str, Any],
        requested_model_ids: dict[str, Optional[int]],
    ) -> set[str]:
        keep_instance_ids: set[str] = set()
        for model_id, required_load_context in requested_model_ids.items():
            if not _has_explicit_model_id(model_id):
                continue
            model_entry = cls._find_requested_model(models_payload, model_id)
            if model_entry is None:
                continue
            compatible = cls._find_compatible_loaded_instance(model_entry, required_load_context)
            if compatible is None:
                continue
            instance_id = str(compatible.get("id") or "")
            if instance_id:
                keep_instance_ids.add(instance_id)
        return keep_instance_ids

    @staticmethod
    def _merge_requested_context(existing: Optional[int], incoming: Optional[int]) -> Optional[int]:
        if existing is None:
            return incoming
        if incoming is None:
            return existing
        return max(existing, incoming)

    @staticmethod
    def _find_lms_binary() -> Optional[str]:
        found = shutil.which("lms")
        if found:
            return found
        candidate = Path.home() / ".lmstudio" / "bin" / ("lms.exe" if os.name == "nt" else "lms")
        if candidate.is_file():
            return str(candidate)
        return None

    def _has_mocked_http_transport(self) -> bool:
        if getattr(self, "_http_transport", None) is not None:
            return True
        respx_mocks = sys.modules.get("respx.mocks")
        if respx_mocks is not None:
            mocker = getattr(respx_mocks, "HTTPCoreMocker", None)
            if mocker is not None and bool(getattr(mocker, "routers", None)):
                return True
        return False

    def _should_use_lms_cli_gpu_max(self) -> bool:
        env_override = os.environ.get("PAPERS_TO_TABLE_LMS_CLI_GPU_MAX", "").strip()
        if env_override == "0":
            return False
        if not bool(getattr(self, "_prefer_lms_cli_gpu_max", True)):
            return False
        if int(getattr(self, "_max_concurrent_requests", 1) or 1) != 1:
            return False
        if env_override == "1":
            return True
        if self._has_mocked_http_transport():
            return False
        return True

    @classmethod
    def _plan_model_unloads(
        cls,
        models_payload: dict[str, Any],
        requested_model_ids: dict[str, Optional[int]],
    ) -> list[dict[str, Any]]:
        keep_instance_ids = cls._loaded_instances_for_model_ids(models_payload, requested_model_ids)
        kept_once: set[str] = set()
        unloads: list[dict[str, Any]] = []
        for model_entry in models_payload.get("models") or []:
            if not isinstance(model_entry, dict):
                continue
            model_key = str(model_entry.get("key") or "")
            for instance in model_entry.get("loaded_instances") or []:
                if not isinstance(instance, dict):
                    continue
                instance_id = str(instance.get("id") or "")
                if not instance_id:
                    continue
                if instance_id in keep_instance_ids and instance_id not in kept_once:
                    kept_once.add(instance_id)
                    continue
                unloads.append(
                    {
                        "instance_id": instance_id,
                        "model_id": model_key,
                        "context_length": cls._loaded_instance_context_length(instance),
                    }
                )
        return unloads

    async def _list_rest_models(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=10.0) as client:
                self._bump("http_total")
                self._bump("model_management_list")
                resp = await client.get(self._rest_url("/api/v1/models"))
            if resp.status_code != 200:
                raise ProviderError(
                    f"LM Studio model-management API at {self._rest_url('/api/v1/models')} returned HTTP {resp.status_code}.",
                    reason="provider_unreachable",
                )
            return resp.json()
        except ProviderError:
            raise
        except Exception as error:
            raise ProviderError(
                f"Cannot reach LM Studio model-management API at {self._rest_url('/api/v1/models')}: {error}",
                reason="provider_unreachable",
            ) from error

    async def _load_model_via_rest(
        self,
        *,
        role: str,
        model_id: str,
        required_load_context: Optional[int],
    ) -> dict[str, Any]:
        if self._should_use_lms_cli_gpu_max():
            lms_bin = self._find_lms_binary()
            if lms_bin:
                cmd = [lms_bin, "load", model_id, "--gpu", "max", "--parallel", "1", "-y"]
                if required_load_context is not None:
                    cmd.extend(["--context-length", str(required_load_context)])
                load_started = perf_counter()
                proc: Optional[subprocess.CompletedProcess[str]] = None
                try:
                    with self._lm_studio_lock(f"load:{role}:{model_id}"):
                        proc = await asyncio.to_thread(
                            subprocess.run,
                            cmd,
                            capture_output=True,
                            text=True,
                            timeout=self._model_load_timeout_seconds,
                        )
                except (OSError, subprocess.SubprocessError):
                    proc = None
                if proc is not None and proc.returncode == 0:
                    duration_ms = (perf_counter() - load_started) * 1000.0
                    self._model_management_counters["load_attempts"] += 1
                    self._model_management_counters["load_successes"] += 1
                    cli_payload_summary = {
                        "via": "lms_cli_gpu_max",
                        "model": model_id,
                        "context_length": required_load_context,
                        "parallel": 1,
                        "gpu": "max",
                    }
                    self._record_attempt(
                        request_kind=f"{role}_model_load",
                        structured_mode=None,
                        model_id=model_id,
                        outcome="success",
                        duration_ms=duration_ms,
                        http_status=None,
                        raw_preview=(proc.stdout or proc.stderr or ""),
                        phase="model_management",
                        payload_summary=cli_payload_summary,
                    )
                    self._record_model_management_event(
                        phase="model_management",
                        action="load",
                        status="success",
                        model_id=model_id,
                        instance_id=model_id,
                        details={"role": role, "required_load_context": required_load_context, "via": "lms_cli_gpu_max"},
                    )
                    return {
                        "instance_id": model_id,
                        "load_time_seconds": round(duration_ms / 1000.0, 3),
                        "load_config": {
                            "context_length": required_load_context,
                            "parallel": 1,
                            "gpu": "max",
                        },
                        "status": "loaded",
                    }

        payload: dict[str, Any] = {
            "model": model_id,
            "echo_load_config": True,
        }
        if required_load_context is not None:
            payload["context_length"] = required_load_context

        load_started = perf_counter()
        try:
            self._model_management_counters["load_attempts"] += 1
            with self._lm_studio_lock(f"load:{role}:{model_id}"):
                async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=self._model_load_timeout_seconds) as client:
                    self._bump("http_total")
                    self._bump("model_management_load")
                    resp = await client.post(self._rest_url("/api/v1/models/load"), json=payload)
            duration_ms = (perf_counter() - load_started) * 1000.0
            if resp.status_code != 200:
                message = (
                    f"LM Studio failed to load {role} model '{model_id}' via /api/v1/models/load "
                    f"(HTTP {resp.status_code}): {resp.text[:300]}"
                )
                error = ProviderError(message, reason="model_load_failed")
                self._record_exception_attempt(
                    request_kind=f"{role}_model_load",
                    structured_mode=None,
                    model_id=model_id,
                    duration_ms=duration_ms,
                    error=error,
                )
                raise error

            response_data = resp.json()
            self._record_attempt(
                request_kind=f"{role}_model_load",
                structured_mode=None,
                model_id=model_id,
                outcome="success",
                duration_ms=duration_ms,
                http_status=resp.status_code,
                raw_preview=resp.text,
                phase="model_management",
                payload_summary=self._summarize_payload(payload),
            )
            self._model_management_counters["load_successes"] += 1
            self._record_model_management_event(
                phase="model_management",
                action="load",
                status="success",
                model_id=model_id,
                instance_id=response_data.get("instance_id"),
                details={"role": role, "required_load_context": required_load_context},
            )
            return response_data
        except ProviderError:
            self._model_management_counters["load_failures"] += 1
            raise
        except Exception as error:
            duration_ms = (perf_counter() - load_started) * 1000.0
            wrapped = ProviderError(
                f"LM Studio model load request failed for {role} model '{model_id}': {error}",
                reason="model_load_failed",
            )
            self._record_exception_attempt(
                request_kind=f"{role}_model_load",
                structured_mode=None,
                model_id=model_id,
                duration_ms=duration_ms,
                error=wrapped,
            )
            self._model_management_counters["load_failures"] += 1
            self._record_model_management_event(
                phase="model_management",
                action="load",
                status="failed",
                model_id=model_id,
                details={"role": role, "required_load_context": required_load_context},
            )
            raise wrapped from error

    async def _unload_model_via_rest(self, *, instance_id: str) -> dict[str, Any]:
        payload = {"instance_id": instance_id}
        load_started = perf_counter()
        try:
            self._model_management_counters["unload_attempts"] += 1
            with self._lm_studio_lock(f"unload:{instance_id}"):
                async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=self._model_unload_timeout_seconds) as client:
                    self._bump("http_total")
                    self._bump("model_management_unload")
                    resp = await client.post(self._rest_url("/api/v1/models/unload"), json=payload)
            duration_ms = (perf_counter() - load_started) * 1000.0
            if resp.status_code != 200:
                message = (
                    f"LM Studio failed to unload model instance '{instance_id}' via /api/v1/models/unload "
                    f"(HTTP {resp.status_code}): {resp.text[:300]}"
                )
                error = ProviderError(message, reason="model_unload_failed")
                self._record_exception_attempt(
                    request_kind="model_unload",
                    structured_mode=None,
                    model_id=instance_id,
                    duration_ms=duration_ms,
                    error=error,
                )
                raise error
            response_data = resp.json()
            self._record_attempt(
                request_kind="model_unload",
                structured_mode=None,
                model_id=instance_id,
                outcome="success",
                duration_ms=duration_ms,
                http_status=resp.status_code,
                raw_preview=resp.text,
                phase="model_management",
                payload_summary=self._summarize_payload(payload),
            )
            self._model_management_counters["unload_successes"] += 1
            self._record_model_management_event(
                phase="model_management",
                action="unload",
                status="success",
                instance_id=instance_id,
            )
            return response_data
        except ProviderError:
            self._model_management_counters["unload_failures"] += 1
            raise
        except Exception as error:
            duration_ms = (perf_counter() - load_started) * 1000.0
            wrapped = ProviderError(
                f"LM Studio model unload request failed for instance '{instance_id}': {error}",
                reason="model_unload_failed",
            )
            self._record_exception_attempt(
                request_kind="model_unload",
                structured_mode=None,
                model_id=instance_id,
                duration_ms=duration_ms,
                error=wrapped,
            )
            self._model_management_counters["unload_failures"] += 1
            self._record_model_management_event(
                phase="model_management",
                action="unload",
                status="failed",
                instance_id=instance_id,
            )
            raise wrapped from error

    async def _ensure_role_model_ready(
        self,
        *,
        role: str,
        model_id: str,
        required_load_context: Optional[int],
        working_context_budget: Optional[int] = None,
        load_context_is_derived: Optional[bool] = None,
    ) -> dict[str, Any]:
        report: dict[str, Any] = {
            "model_id": model_id,
            "working_context_budget": working_context_budget,
            "configured_load_context": None if load_context_is_derived else required_load_context,
            "requested_load_context": required_load_context,
            "load_context_is_derived": bool(load_context_is_derived),
            "load_requested": False,
            "reused_loaded_model": False,
            "loaded_instance_id": None,
            "loaded_instance_context_length": None,
            "existing_loaded_instances": [],
            "max_context_length": None,
            "quantization": None,
            "model_file_basename": None,
            "params_string": None,
            "size_bytes": None,
            "architecture": None,
            "actual_load_config": None,
            "load_time_seconds": None,
            "status": "pending",
            "failure": None,
        }

        models_payload = await self._list_rest_models()
        model_entry = self._find_requested_model(models_payload, model_id)
        if model_entry is None:
            message = (
                f"Configured {role} model '{model_id}' is not available in LM Studio. "
                "Download it in LM Studio or update the configured model id."
            )
            report["status"] = "failed"
            report["failure"] = {"reason": "model_unavailable", "message": message}
            raise ModelUnavailableError(
                message,
                details={"model_management": report},
            )

        report["existing_loaded_instances"] = self._loaded_instance_summaries(model_entry)
        report["max_context_length"] = self._coerce_positive_int(model_entry.get("max_context_length"))
        report["quantization"] = self._normalize_quantization(model_entry.get("quantization"))
        report["model_file_basename"] = self._extract_model_file_basename(model_entry)
        report["params_string"] = self._normalize_optional_str(
            model_entry.get("params_string")
            if model_entry.get("params_string") is not None
            else model_entry.get("paramsString")
        )
        report["size_bytes"] = self._coerce_positive_int(
            model_entry.get("size_bytes")
            if model_entry.get("size_bytes") is not None
            else model_entry.get("sizeBytes")
        )
        report["architecture"] = self._normalize_optional_str(model_entry.get("architecture"))

        if (
            required_load_context is not None
            and report["max_context_length"] is not None
            and required_load_context > report["max_context_length"]
        ):
            message = (
                f"Configured {role} model '{model_id}' cannot satisfy requested load context "
                f"{required_load_context}; LM Studio reports max_context_length={report['max_context_length']}."
            )
            report["status"] = "failed"
            report["failure"] = {"reason": "model_load_failed", "message": message}
            raise ProviderError(
                message,
                reason="model_load_failed",
                details={"model_management": report},
            )

        compatible_instance = self._find_compatible_loaded_instance(model_entry, required_load_context)
        if compatible_instance is not None:
            report["reused_loaded_model"] = True
            report["loaded_instance_id"] = compatible_instance.get("id")
            report["loaded_instance_context_length"] = self._loaded_instance_context_length(compatible_instance)
            report["actual_load_config"] = compatible_instance.get("config") or {}
            report["status"] = "reused_loaded_instance"
            return report

        try:
            load_result = await self._load_model_via_rest(
                role=role,
                model_id=model_id,
                required_load_context=required_load_context,
            )
        except ProviderError as error:
            report["status"] = "failed"
            report["load_requested"] = True
            report["failure"] = {
                "reason": getattr(error, "reason", None) or "model_load_failed",
                "message": str(error),
            }
            raise ProviderError(
                str(error),
                recoverable=getattr(error, "recoverable", False),
                reason=getattr(error, "reason", None) or "model_load_failed",
                details={"model_management": report},
            ) from error
        report["load_requested"] = True
        report["loaded_instance_id"] = load_result.get("instance_id")
        report["load_time_seconds"] = load_result.get("load_time_seconds")
        report["actual_load_config"] = load_result.get("load_config")
        report["loaded_instance_context_length"] = self._coerce_positive_int(
            (load_result.get("load_config") or {}).get("context_length")
        )
        report["status"] = "loaded_via_api"
        return report

    async def ensure_model_availability(
        self,
        *,
        text_model_id: str,
        text_working_context_budget: Optional[int] = None,
        text_load_context_length: Optional[int] = None,
        text_load_context_is_derived: bool = False,
        vision_model_id: Optional[str] = None,
        vision_load_context_length: Optional[int] = None,
    ) -> dict[str, Any]:
        report: dict[str, Any] = {
            "provider": "lm_studio",
            "base_url": self._base_url,
            "timeouts": self._timeout_report(),
            "lock": self._lock_report(),
            "text_model": None,
            "vision_model": None,
            "unloads": {
                "attempted": [],
                "succeeded": [],
                "failed": [],
            },
            "residency_policy": {
                "target_loaded_llm_instances": 1,
                "max_loaded_llm_instances": 2,
            },
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            requested_model_ids: dict[str, Optional[int]] = {}
            if _has_explicit_model_id(text_model_id):
                requested_model_ids[text_model_id] = text_load_context_length
            if vision_model_id is not None and _has_explicit_model_id(vision_model_id):
                requested_model_ids[vision_model_id] = self._merge_requested_context(
                    requested_model_ids.get(vision_model_id),
                    vision_load_context_length,
                )

            preflight_models = await self._list_rest_models()
            report["preflight_state"] = self._update_loaded_model_observability(preflight_models)
            keep_instance_ids = self._loaded_instances_for_model_ids(preflight_models, requested_model_ids)
            unload_plan = self._plan_model_unloads(preflight_models, requested_model_ids)
            if unload_plan:
                report["unloads"]["attempted"] = unload_plan
                for unload_item in unload_plan:
                    try:
                        response = await self._unload_model_via_rest(instance_id=unload_item["instance_id"])
                        report["unloads"]["succeeded"].append(
                            {
                                **unload_item,
                                "response_instance_id": response.get("instance_id"),
                            }
                        )
                    except ProviderError as error:
                        report["unloads"]["failed"].append(
                            {
                                **unload_item,
                                "reason": getattr(error, "reason", None),
                                "message": str(error),
                            }
                        )

            text_report = await self._ensure_role_model_ready(
                role="text",
                model_id=text_model_id,
                required_load_context=text_load_context_length,
                working_context_budget=text_working_context_budget,
                load_context_is_derived=text_load_context_is_derived,
            )
            report["text_model"] = text_report

            if vision_model_id is not None and _has_explicit_model_id(vision_model_id):
                vision_report = await self._ensure_role_model_ready(
                    role="vision",
                    model_id=vision_model_id,
                    required_load_context=requested_model_ids.get(vision_model_id),
                )
                report["vision_model"] = vision_report
            postflight_models = await self._list_rest_models()
            report["postflight_state"] = self._update_loaded_model_observability(postflight_models)
            report["timeline"] = list(self._model_management_events)
            report["counters"] = dict(self._model_management_counters)
            report["switch_required"] = bool(report["unloads"]["attempted"] or (text_report or {}).get("load_requested"))
            if report["switch_required"]:
                self._model_management_counters["model_switch_count"] += 1
                report["counters"] = dict(self._model_management_counters)
            self._model_management_report = report
            return report
        except ProviderError as error:
            details = dict(getattr(error, "details", None) or {})
            role_report = details.get("model_management")
            if isinstance(role_report, dict):
                failed_model_id = role_report.get("model_id")
                if failed_model_id == vision_model_id:
                    report["vision_model"] = role_report
                else:
                    report["text_model"] = role_report
            self._model_management_report = report
            raise ProviderError(
                str(error),
                recoverable=getattr(error, "recoverable", False),
                reason=getattr(error, "reason", None),
                details={"model_management": report},
            ) from error

    async def cleanup_model_residency(
        self,
        *,
        keep_model_ids: list[str] | None = None,
        phase_label: str = "phase_cleanup",
    ) -> dict[str, Any]:
        keep_requested = {
            model_id: None
            for model_id in (keep_model_ids or [])
            if _has_explicit_model_id(model_id)
        }
        before = await self._list_rest_models()
        before_state = self._update_loaded_model_observability(before)
        unload_plan = self._plan_model_unloads(before, keep_requested)
        report = {
            "phase_label": phase_label,
            "keep_model_ids": sorted(keep_requested.keys()),
            "before_state": before_state,
            "attempted": list(unload_plan),
            "succeeded": [],
            "failed": [],
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        self._record_model_management_event(
            phase=phase_label,
            action="cleanup_begin",
            status="started",
            details={"keep_model_ids": report["keep_model_ids"]},
        )
        for unload_item in unload_plan:
            try:
                response = await self._unload_model_via_rest(instance_id=unload_item["instance_id"])
                report["succeeded"].append(
                    {**unload_item, "response_instance_id": response.get("instance_id")}
                )
            except ProviderError as error:
                report["failed"].append(
                    {
                        **unload_item,
                        "reason": getattr(error, "reason", None),
                        "message": str(error),
                    }
                )
        after = await self._list_rest_models()
        report["after_state"] = self._update_loaded_model_observability(after)
        self._record_model_management_event(
            phase=phase_label,
            action="cleanup_end",
            status="completed" if not report["failed"] else "completed_with_failures",
            details={
                "attempted": len(report["attempted"]),
                "succeeded": len(report["succeeded"]),
                "failed": len(report["failed"]),
            },
        )
        self._model_management_report = {
            **dict(self._model_management_report),
            "last_cleanup": report,
            "timeouts": self._timeout_report(),
            "lock": self._lock_report(),
            "timeline": list(self._model_management_events),
            "counters": dict(self._model_management_counters),
        }
        return report
