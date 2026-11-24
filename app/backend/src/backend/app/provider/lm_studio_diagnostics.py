"""LM Studio file-lock serialization and diagnostics/tracing helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Optional

from ..model_policy import resolve_model_request_policy
from .models import (
    DEFAULT_LOCK_TIMEOUT,
    ModelUnavailableError,
    ProviderTimeoutError,
    StructuredOutputError,
    _has_explicit_model_id,
)


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def _default_lm_studio_lock_path(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    if normalized.endswith("/v1"):
        normalized = normalized[: -len("/v1")]
    normalized = normalized.replace("://localhost", "://127.0.0.1")
    key = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
    return str(os.path.join(tempfile.gettempdir(), f"papers_to_table_lm_studio_{key}.lock"))


class _LMStudioFileLock:
    def __init__(
        self,
        *,
        path: str,
        timeout_seconds: float,
        enabled: bool,
        owner: str,
        record_event: Any,
    ) -> None:
        self.path = path
        self.timeout_seconds = max(1.0, float(timeout_seconds or DEFAULT_LOCK_TIMEOUT))
        self.enabled = enabled
        self.owner = owner
        self.record_event = record_event
        self.acquired = False
        self.wait_ms = 0.0

    def __enter__(self) -> "_LMStudioFileLock":
        if not self.enabled:
            self.record_event("skipped", 0.0, None)
            return self

        start = perf_counter()
        deadline = time.monotonic() + self.timeout_seconds
        stale_seconds = max(self.timeout_seconds * 4.0, 3600.0)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        last_error: Optional[Exception] = None
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    payload = {
                        "owner": self.owner,
                        "pid": os.getpid(),
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    }
                    json.dump(payload, handle, sort_keys=True)
                self.acquired = True
                self.wait_ms = round((perf_counter() - start) * 1000.0, 3)
                self.record_event("acquired", self.wait_ms, None)
                return self
            except FileExistsError as exc:
                last_error = exc
                try:
                    age = time.time() - os.path.getmtime(self.path)
                    if age > stale_seconds:
                        os.remove(self.path)
                        continue
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    self.wait_ms = round((perf_counter() - start) * 1000.0, 3)
                    self.record_event("timeout", self.wait_ms, str(last_error))
                    raise ProviderTimeoutError(
                        f"Timed out waiting {self.timeout_seconds:.1f}s for LM Studio lock {self.path}",
                        reason="lm_studio_lock_timeout",
                        details={"lock_path": self.path, "owner": self.owner, "wait_ms": self.wait_ms},
                    ) from last_error
                time.sleep(0.2)

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self.acquired:
            try:
                os.remove(self.path)
                self.record_event("released", self.wait_ms, None)
            except OSError as error:
                self.record_event("release_failed", self.wait_ms, str(error))



class _LMStudioDiagnosticsMixin:
    """Diagnostics, tracing, lock, and request-policy helpers for LMStudioProvider."""

    def _bump(self, key: str, amount: int = 1) -> None:
        self._request_counts[key] = self._request_counts.get(key, 0) + amount

    def get_request_counts(self) -> dict[str, int]:
        return dict(self._request_counts)

    def _timeout_report(self) -> dict[str, float]:
        return {
            "request_timeout_seconds": self._request_timeout_seconds,
            "vision_request_timeout_seconds": self._vision_request_timeout_seconds,
            "model_load_timeout_seconds": self._model_load_timeout_seconds,
            "model_unload_timeout_seconds": self._model_unload_timeout_seconds,
            "lm_studio_lock_timeout_seconds": self._lock_timeout_seconds,
        }

    def _lock_report(self) -> dict[str, Any]:
        return {
            "enabled": self._lock_enabled,
            "path": self._lock_path,
            "env_override_path": bool(os.environ.get("PAPER_TO_TABLE_LM_STUDIO_LOCK_PATH")),
        }

    def _record_lock_event(self, *, owner: str, status: str, wait_ms: float, error: Optional[str]) -> None:
        if status == "acquired":
            self._model_management_counters["lock_acquire_count"] += 1
            self._model_management_counters["lock_wait_ms_total"] += int(round(wait_ms))
        elif status == "timeout":
            self._model_management_counters["lock_timeout_count"] += 1
            self._model_management_counters["transition_conflict_count"] += 1
        self._record_model_management_event(
            phase="lm_studio_lock",
            action=owner,
            status=status,
            details={"lock_path": self._lock_path, "wait_ms": wait_ms, "error": error},
        )

    def _lm_studio_lock(self, owner: str) -> _LMStudioFileLock:
        return _LMStudioFileLock(
            path=self._lock_path,
            timeout_seconds=self._lock_timeout_seconds,
            enabled=self._lock_enabled,
            owner=owner,
            record_event=lambda status, wait_ms, error: self._record_lock_event(
                owner=owner,
                status=status,
                wait_ms=wait_ms,
                error=error,
            ),
        )

    def get_diagnostics(self) -> dict[str, Any]:
        attempts = list(self._diagnostic_attempts)
        by_outcome: dict[str, int] = {}
        by_request_kind: dict[str, int] = {}
        total_duration_ms = 0.0
        last_error: Optional[dict[str, Any]] = None
        for attempt in attempts:
            outcome = str(attempt.get("outcome") or "unknown")
            request_kind = str(attempt.get("request_kind") or "unknown")
            by_outcome[outcome] = by_outcome.get(outcome, 0) + 1
            by_request_kind[request_kind] = by_request_kind.get(request_kind, 0) + 1
            total_duration_ms += float(attempt.get("duration_ms", 0.0) or 0.0)
            if outcome != "success":
                last_error = {
                    "request_kind": request_kind,
                    "structured_mode": attempt.get("structured_mode"),
                    "error_reason": attempt.get("error_reason"),
                    "error_message": attempt.get("error_message"),
                    "http_status": attempt.get("http_status"),
                    "recorded_at": attempt.get("recorded_at"),
                }
        return {
            "logging_mode": "verbose" if self._verbose_logging else "standard",
            "attempt_count": len(attempts),
            "total_duration_ms": round(total_duration_ms, 3),
            "by_outcome": by_outcome,
            "by_request_kind": by_request_kind,
            "last_error": last_error,
            "attempts": attempts,
            "timeouts": self._timeout_report(),
            "lock": self._lock_report(),
            "model_management_counters": dict(self._model_management_counters),
        }

    def get_diagnostics_cursor(self) -> int:
        return len(self._diagnostic_attempts)

    def get_diagnostics_since(self, cursor: int) -> list[dict[str, Any]]:
        safe_cursor = max(0, int(cursor or 0))
        return [dict(item) for item in self._diagnostic_attempts[safe_cursor:]]

    def get_probe_report(self) -> dict[str, Any]:
        return dict(self._probe_report)

    def get_model_request_profile_report(self) -> dict[str, Any]:
        profiles: dict[str, Any] = {}
        for model_id in sorted(self._model_configs):
            policy = resolve_model_request_policy(model_id)
            profiles[model_id] = {
                "family": policy.family,
                "preferred_structured_mode": policy.preferred_structured_mode,
                "require_json_keyword": policy.require_json_keyword,
                "disable_thinking_reminder": policy.disable_thinking_reminder,
                "omit_max_tokens_for_structured": policy.omit_max_tokens_for_structured,
                "fast_abort_malformed_json_attempts": policy.fast_abort_malformed_json_attempts,
                "retry_malformed_structured_response": policy.retry_malformed_structured_response,
                "request_settings": self._effective_request_settings(
                    model_id=model_id,
                    max_tokens=None,
                    temperature=None,
                ),
            }
        return {
            "provider": "lm_studio",
            "base_url": self._base_url,
            "models": profiles,
        }

    def get_trace_records(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._trace_records]

    def get_model_management_report(self) -> dict[str, Any]:
        return dict(self._model_management_report)

    def _classify_operational_error(self, error_message: Optional[str]) -> Optional[str]:
        text = str(error_message or "").lower()
        if not text:
            return None
        if "channel error" in text:
            return "channel_error"
        if "client disconnected" in text:
            return "client_disconnected"
        if "operation canceled" in text and "load" in text:
            return "model_load_canceled"
        if "operation canceled" in text or "generation canceled" in text or "stopping generation" in text:
            return "generation_canceled"
        return None

    def _record_model_management_event(
        self,
        *,
        phase: str,
        action: str,
        status: str,
        model_id: Optional[str] = None,
        instance_id: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        event = {
            "sequence": len(self._model_management_events) + 1,
            "phase": phase,
            "action": action,
            "status": status,
            "model_id": model_id,
            "instance_id": instance_id,
            "details": details or {},
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        self._model_management_events.append(event)

    def _update_loaded_model_observability(self, models_payload: dict[str, Any]) -> dict[str, Any]:
        llm_loaded_count = 0
        same_model_multi_instance: list[dict[str, Any]] = []
        for model_entry in models_payload.get("models") or []:
            if not isinstance(model_entry, dict):
                continue
            loaded_instances = self._loaded_instance_summaries(model_entry)
            if str(model_entry.get("type") or "").lower() == "llm":
                llm_loaded_count += len(loaded_instances)
            if len(loaded_instances) > 1:
                same_model_multi_instance.append(
                    {
                        "model_id": str(model_entry.get("key") or ""),
                        "loaded_instances": loaded_instances,
                    }
                )
        self._peak_loaded_llm_count = max(self._peak_loaded_llm_count, llm_loaded_count)
        if same_model_multi_instance:
            self._model_management_counters["same_model_multi_instance_detected"] += len(same_model_multi_instance)
        return {
            "loaded_llm_instance_count": llm_loaded_count,
            "peak_loaded_llm_instance_count": self._peak_loaded_llm_count,
            "same_model_multi_instance": same_model_multi_instance,
        }

    def _truncate_preview(self, value: Optional[str], limit: int = 240) -> Optional[str]:
        if value is None:
            return None
        collapsed = re.sub(r"\s+", " ", value).strip()
        if not collapsed:
            return None
        effective_limit = max(40, int(limit or self._preview_limit))
        if len(collapsed) <= effective_limit:
            return collapsed
        return collapsed[: effective_limit - 3] + "..."

    def _preview_for_logging(self, value: Optional[str]) -> Optional[str]:
        if not self._verbose_logging:
            return None
        return self._truncate_preview(value, self._preview_limit)

    def _summarize_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        response_format = payload.get("response_format")
        messages = payload.get("messages") or []
        sampling_keys = [
            "temperature",
            "top_p",
            "top_k",
            "min_p",
            "presence_penalty",
            "repetition_penalty",
            "reasoning_effort",
        ]
        request_settings = {
            key: payload.get(key)
            for key in ["max_tokens", *sampling_keys]
            if key in payload
        }
        if isinstance(payload.get("chat_template_kwargs"), dict):
            request_settings["chat_template_kwargs"] = dict(payload["chat_template_kwargs"])
        passthrough_keys = sorted(
            key
            for key in payload
            if key
            not in {
                "model",
                "messages",
                "max_tokens",
                "response_format",
                *sampling_keys,
                "chat_template_kwargs",
            }
        )
        summary: dict[str, Any] = {
            "model": payload.get("model"),
            "max_tokens": payload.get("max_tokens"),
            "temperature": payload.get("temperature"),
            "request_settings": request_settings,
            "extra_body_keys": passthrough_keys,
            "response_format_type": response_format.get("type") if isinstance(response_format, dict) else None,
            "message_count": len(messages),
            "message_roles": [msg.get("role") for msg in messages if isinstance(msg, dict)],
        }
        if not self._verbose_logging:
            return summary
        message_summaries: list[dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if isinstance(content, str):
                message_summaries.append(
                    {
                        "role": msg.get("role"),
                        "content_type": "text",
                        "char_count": len(content),
                        "preview": self._preview_for_logging(content),
                    }
                )
            elif isinstance(content, list):
                text_parts = [
                    item.get("text", "")
                    for item in content
                    if isinstance(item, dict) and item.get("type") == "text"
                ]
                image_count = sum(
                    1
                    for item in content
                    if isinstance(item, dict) and item.get("type") == "image_url"
                )
                joined_text = "\n".join(part for part in text_parts if part)
                message_summaries.append(
                    {
                        "role": msg.get("role"),
                        "content_type": "multimodal",
                        "text_char_count": len(joined_text),
                        "text_preview": self._preview_for_logging(joined_text),
                        "image_count": image_count,
                    }
                )
        if message_summaries:
            summary["messages"] = message_summaries
        if isinstance(response_format, dict):
            response_summary = {"type": response_format.get("type")}
            if response_format.get("type") == "json_schema":
                json_schema = response_format.get("json_schema") or {}
                schema = json_schema.get("schema") or {}
                response_summary["schema_name"] = json_schema.get("name")
                response_summary["strict"] = json_schema.get("strict")
                response_summary["schema_required"] = schema.get("required", [])
                response_summary["schema_property_count"] = len(schema.get("properties", {}))
            summary["response_format"] = response_summary
        return summary

    def _config_field_was_set(self, model_config: Optional[object], field_name: str) -> bool:
        if model_config is None:
            return False
        fields_set = getattr(model_config, "model_fields_set", set())
        return field_name in fields_set

    def _dict_from_model_config(self, model_config: Optional[object], field_name: str) -> dict[str, Any]:
        value = getattr(model_config, field_name, None) if model_config is not None else None
        return dict(value) if isinstance(value, dict) else {}

    def _effective_request_settings(
        self,
        *,
        model_id: str,
        max_tokens: Optional[int],
        temperature: Optional[float],
        structured: bool = True,
    ) -> dict[str, Any]:
        policy = resolve_model_request_policy(model_id)
        model_config = self._model_configs.get(model_id)
        payload: dict[str, Any] = dict(policy.request_defaults or {})

        for field_name in [
            "temperature",
            "top_p",
            "top_k",
            "min_p",
            "presence_penalty",
            "repetition_penalty",
            "reasoning_effort",
        ]:
            value = getattr(model_config, field_name, None) if model_config is not None else None
            if value is not None and (field_name != "temperature" or self._config_field_was_set(model_config, field_name)):
                payload[field_name] = value

        if temperature is not None:
            payload["temperature"] = temperature
        if "temperature" not in payload:
            payload["temperature"] = 0.0

        if max_tokens is not None and (not structured or not policy.omit_max_tokens_for_structured):
            payload["max_tokens"] = max_tokens

        chat_template_kwargs = {
            **dict(policy.chat_template_kwargs_defaults or {}),
            **self._dict_from_model_config(model_config, "chat_template_kwargs"),
        }
        extra_body = {
            **dict(policy.extra_body_defaults or {}),
            **self._dict_from_model_config(model_config, "extra_body"),
        }
        if chat_template_kwargs:
            payload["chat_template_kwargs"] = chat_template_kwargs
        payload.update(extra_body)
        return payload

    def _append_trace_record(self, record: dict[str, Any]) -> None:
        if not self._verbose_logging:
            return
        enriched = dict(record)
        enriched["sequence"] = len(self._trace_records) + 1
        enriched["recorded_at"] = datetime.now(timezone.utc).isoformat()
        self._trace_records.append(enriched)

    def _set_pending_transport_metadata(
        self,
        *,
        request_kind: str,
        structured_mode: Optional[str],
        model_id: str,
        duration_ms: float,
        http_status: Optional[int],
        raw_preview: Optional[str] = None,
        payload_summary: Optional[dict[str, Any]] = None,
    ) -> None:
        self._pending_transport_metadata = {
            "request_kind": request_kind,
            "structured_mode": structured_mode,
            "model_id": model_id,
            "duration_ms": round(duration_ms, 3),
            "http_status": http_status,
            "raw_preview": self._preview_for_logging(raw_preview),
            "payload_summary": payload_summary,
        }

    def _consume_pending_transport_metadata(
        self,
        *,
        request_kind: str,
        structured_mode: Optional[str],
        model_id: str,
        fallback_duration_ms: float,
        raw_preview: Optional[str] = None,
        payload_summary: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        pending = self._pending_transport_metadata or {
            "request_kind": request_kind,
            "structured_mode": structured_mode,
            "model_id": model_id,
            "duration_ms": round(fallback_duration_ms, 3),
            "http_status": None,
            "raw_preview": self._preview_for_logging(raw_preview),
            "payload_summary": payload_summary,
        }
        self._pending_transport_metadata = None
        if raw_preview and not pending.get("raw_preview"):
            pending["raw_preview"] = self._preview_for_logging(raw_preview)
        if payload_summary and not pending.get("payload_summary"):
            pending["payload_summary"] = payload_summary
        return pending

    def _record_attempt(
        self,
        *,
        request_kind: str,
        structured_mode: Optional[str],
        model_id: str,
        outcome: str,
        duration_ms: float,
        http_status: Optional[int] = None,
        error_reason: Optional[str] = None,
        error_message: Optional[str] = None,
        raw_preview: Optional[str] = None,
        phase: str = "request",
        error_details: Optional[dict[str, Any]] = None,
        payload_summary: Optional[dict[str, Any]] = None,
    ) -> None:
        self._diagnostic_attempts.append(
            {
                "sequence": len(self._diagnostic_attempts) + 1,
                "phase": phase,
                "request_kind": request_kind,
                "structured_mode": structured_mode,
                "model_id": model_id,
                "outcome": outcome,
                "duration_ms": round(duration_ms, 3),
                "http_status": http_status,
                "error_reason": error_reason,
                "error_message": self._truncate_preview(error_message),
                "error_details": error_details,
                "raw_preview": self._preview_for_logging(raw_preview),
                "payload_summary": payload_summary if self._verbose_logging else None,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    def _record_exception_attempt(
        self,
        *,
        request_kind: str,
        structured_mode: Optional[str],
        model_id: str,
        duration_ms: float,
        error: Exception,
    ) -> None:
        if isinstance(error, ModelUnavailableError):
            outcome = "model_unavailable"
        elif getattr(error, "reason", None) == "model_load_failed":
            outcome = "model_load_failed"
        elif isinstance(error, ProviderTimeoutError):
            outcome = "timeout"
        elif isinstance(error, StructuredOutputError):
            reason = getattr(error, "reason", None)
            outcome = "structured_backend_incompatible" if reason == "structured_backend_incompatible" else "structured_output_error"
        else:
            outcome = "provider_error"
        error_classification = self._classify_operational_error(str(error))
        if error_classification == "channel_error":
            self._model_management_counters["channel_error_count"] += 1
        elif error_classification == "client_disconnected":
            self._model_management_counters["client_disconnected_count"] += 1
        elif error_classification == "model_load_canceled":
            self._model_management_counters["model_load_canceled_count"] += 1
        elif error_classification == "generation_canceled":
            self._model_management_counters["generation_canceled_count"] += 1
        self._record_attempt(
            request_kind=request_kind,
            structured_mode=structured_mode,
            model_id=model_id,
            outcome=outcome,
            duration_ms=duration_ms,
            error_reason=getattr(error, "reason", None),
            error_message=str(error),
            error_details={
                **(getattr(error, "details", None) or {}),
                "operational_error_classification": error_classification,
            },
        )
