"""LM Studio localhost provider adapter: capability probing and completions."""

from __future__ import annotations

import json
import os
import textwrap
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Optional

import httpx

from .._security import local_endpoint
from ..model_policy import resolve_model_request_policy
from ..schemas import ProviderLocality
from .json_repair import (
    _classify_lm_studio_response_error,
    _coerce_message_content,
    _fallback_modes_for,
    _parse_and_validate_response_with_details,
    _should_retry_structured_output_error,
    _structured_message_content,
)
from .lm_studio_diagnostics import (
    _LMStudioDiagnosticsMixin,
    _default_lm_studio_lock_path,
    _env_bool,
)
from .lm_studio_models import _LMStudioModelManagementMixin
from .models import (
    DEFAULT_LOCK_TIMEOUT,
    DEFAULT_MODEL_LOAD_TIMEOUT,
    DEFAULT_MODEL_UNLOAD_TIMEOUT,
    DEFAULT_RETRIES,
    DEFAULT_TIMEOUT,
    DEFAULT_VISION_TIMEOUT,
    _MINIMAL_PNG_DATA_URL,
    _PROBE_RESPONSE_SCHEMA,
    _PROBE_TEXT,
    ModelUnavailableError,
    ProviderAdapter,
    ProviderCapabilities,
    ProviderError,
    ProviderTimeoutError,
    StructuredOutputError,
    _canonical_structured_output_reason,
    _ensure_json_keyword_in_messages,
    _has_explicit_model_id,
)


class LMStudioProvider(_LMStudioDiagnosticsMixin, _LMStudioModelManagementMixin, ProviderAdapter):
    """LM Studio localhost API integration.

    T051: implements the MVP local-first provider path.
    Uses the OpenAI-compatible /v1/chat/completions endpoint.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:1234",
        *,
        verbose_logging: bool = False,
        preview_limit: int = 240,
        text_model_config: Optional[object] = None,
        vision_model_config: Optional[object] = None,
        request_timeout_seconds: float = DEFAULT_TIMEOUT,
        vision_request_timeout_seconds: float = DEFAULT_VISION_TIMEOUT,
        model_load_timeout_seconds: float = DEFAULT_MODEL_LOAD_TIMEOUT,
        model_unload_timeout_seconds: float = DEFAULT_MODEL_UNLOAD_TIMEOUT,
        lock_enabled: bool = True,
        lock_timeout_seconds: float = DEFAULT_LOCK_TIMEOUT,
        lock_path: Optional[str] = None,
        prefer_lms_cli_gpu_max: bool = True,
        max_concurrent_requests: int = 1,
    ):
        self._base_url = local_endpoint(base_url)
        self._capabilities: Optional[ProviderCapabilities] = None
        self._verbose_logging = verbose_logging
        self._preview_limit = max(80, int(preview_limit or 240))
        self._request_timeout_seconds = float(request_timeout_seconds or DEFAULT_TIMEOUT)
        self._vision_request_timeout_seconds = float(vision_request_timeout_seconds or DEFAULT_VISION_TIMEOUT)
        self._model_load_timeout_seconds = float(model_load_timeout_seconds or DEFAULT_MODEL_LOAD_TIMEOUT)
        self._model_unload_timeout_seconds = float(model_unload_timeout_seconds or DEFAULT_MODEL_UNLOAD_TIMEOUT)
        self._lock_enabled = _env_bool("PAPER_TO_TABLE_LM_STUDIO_LOCK_ENABLED", bool(lock_enabled))
        self._lock_timeout_seconds = float(lock_timeout_seconds or DEFAULT_LOCK_TIMEOUT)
        self._lock_path = (
            os.environ.get("PAPER_TO_TABLE_LM_STUDIO_LOCK_PATH")
            or lock_path
            or _default_lm_studio_lock_path(self._base_url)
        )
        self._prefer_lms_cli_gpu_max = bool(prefer_lms_cli_gpu_max)
        self._max_concurrent_requests = max(1, int(max_concurrent_requests or 1))
        self._model_configs: dict[str, object] = {}
        for model_config in (text_model_config, vision_model_config):
            model_id = getattr(model_config, "model_id", None)
            if _has_explicit_model_id(model_id):
                self._model_configs[str(model_id)] = model_config
        self._request_counts: dict[str, int] = {
            "http_total": 0,
            "models_list": 0,
            "model_management_list": 0,
            "model_management_load": 0,
            "model_management_unload": 0,
            "completions_total": 0,
            "completions_text_raw": 0,
            "completions_text_structured": 0,
            "completions_vision_structured": 0,
            "completions_probe_structured": 0,
            "completion_retry_attempts": 0,
        }
        self._diagnostic_attempts: list[dict[str, Any]] = []
        self._probe_report: dict[str, Any] = {
            "provider": "lm_studio",
            "base_url": self._base_url,
            "logging_mode": "verbose" if self._verbose_logging else "standard",
            "text": None,
            "vision": None,
            "recorded_at": None,
        }
        self._trace_records: list[dict[str, Any]] = []
        self._pending_transport_metadata: Optional[dict[str, Any]] = None
        self._model_management_events: list[dict[str, Any]] = []
        self._model_management_counters: dict[str, int] = {
            "load_attempts": 0,
            "load_successes": 0,
            "load_failures": 0,
            "unload_attempts": 0,
            "unload_successes": 0,
            "unload_failures": 0,
            "model_switch_count": 0,
            "same_model_multi_instance_detected": 0,
            "channel_error_count": 0,
            "client_disconnected_count": 0,
            "model_load_canceled_count": 0,
            "generation_canceled_count": 0,
            "transition_conflict_count": 0,
            "lock_acquire_count": 0,
            "lock_timeout_count": 0,
            "lock_wait_ms_total": 0,
        }
        self._peak_loaded_llm_count = 0
        self._model_management_report: dict[str, Any] = {
            "provider": "lm_studio",
            "base_url": self._base_url,
            "timeouts": self._timeout_report(),
            "lock": self._lock_report(),
            "text_model": None,
            "vision_model": None,
            "recorded_at": None,
        }

    @property
    def token(self) -> str:
        return "lm_studio"

    @property
    def locality(self) -> ProviderLocality:
        return ProviderLocality.local

    # --- Capability probing (T050) ---

    async def probe_capabilities(
        self,
        text_model_id: str,
        vision_model_id: Optional[str] = None,
    ) -> ProviderCapabilities:
        """Check model availability and structured-output capability.

        Probes /v1/models to verify the model is loaded,
        then makes a minimal structured-output test request.
        T052: capability mismatch for one model must not poison other requests.
        """
        now = datetime.now(timezone.utc).isoformat()
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=10.0) as client:
                self._bump("http_total")
                self._bump("models_list")
                resp = await client.get(f"{self._base_url}/v1/models")
                if resp.status_code != 200:
                    raise ProviderError(
                        f"LM Studio at {self._base_url} returned HTTP {resp.status_code}.",
                        reason="provider_unreachable",
                    )
                models_data = resp.json()
                available_ids = {
                    m.get("id", "") for m in models_data.get("data", [])
                }
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(
                f"Cannot reach LM Studio at {self._base_url}: {e}",
                reason="provider_unreachable",
            ) from e

        if not _has_explicit_model_id(text_model_id):
            raise ProviderError(
                "provider.text_model.model_id must be set to a real LM Studio model id; "
                '"default" is not allowed.'
            )

        if text_model_id not in available_ids:
            raise ModelUnavailableError(
                f"Configured text model '{text_model_id}' is not loaded in LM Studio. "
                "Load that model or update provider.text_model.model_id."
            )

        if vision_model_id is not None and _has_explicit_model_id(vision_model_id):
            if vision_model_id not in available_ids:
                raise ModelUnavailableError(
                    f"Configured vision model '{vision_model_id}' is not loaded in LM Studio. "
                    "Load that model or update provider.vision_model.model_id."
                )

        effective_model = text_model_id
        structured_mode, structured_reason, structured_error, text_probe = await self._probe_structured_output_mode(
            effective_model,
            modality="text",
        )

        vision_structured_mode: Optional[str] = None
        vision_structured_reason: Optional[str] = None
        vision_structured_error: Optional[str] = None
        vision_probe: Optional[dict[str, Any]] = None
        if vision_model_id is not None and _has_explicit_model_id(vision_model_id):
            (
                vision_structured_mode,
                vision_structured_reason,
                vision_structured_error,
                vision_probe,
            ) = await self._probe_structured_output_mode(
                vision_model_id,
                modality="vision",
            )

        self._probe_report = {
            "provider": "lm_studio",
            "base_url": self._base_url,
            "logging_mode": "verbose" if self._verbose_logging else "standard",
            "text": text_probe,
            "vision": vision_probe,
            "recorded_at": now,
        }

        return ProviderCapabilities(
            supports_structured_output=structured_mode != "none",
            structured_output_mode=structured_mode,
            structured_output_reason=structured_reason,
            structured_output_error=structured_error,
            model_id=effective_model,
            vision_capable=vision_model_id is not None,
            vision_structured_output_mode=vision_structured_mode,
            vision_structured_output_reason=vision_structured_reason,
            vision_structured_output_error=vision_structured_error,
            probed_at=now,
        )

    def _build_probe_messages(self, modality: str) -> list[dict[str, Any]]:
        if modality == "vision":
            return [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _PROBE_TEXT},
                        {"type": "image_url", "image_url": {"url": _MINIMAL_PNG_DATA_URL}},
                    ],
                }
            ]
        return [{"role": "user", "content": _PROBE_TEXT}]

    async def _probe_structured_output_mode(
        self,
        model_id: str,
        *,
        modality: str,
    ) -> tuple[str, Optional[str], Optional[str], dict[str, Any]]:
        """Probe best supported structured mode for a text or vision request shape."""

        async def _run_probe(mode: str) -> tuple[bool, Optional[str], Optional[str], dict[str, Any]]:
            policy = resolve_model_request_policy(model_id)
            payload: dict[str, Any] = {
                "model": model_id,
                "messages": policy.apply_messages(self._build_probe_messages(modality), mode),
                **self._effective_request_settings(
                    model_id=model_id,
                    max_tokens=512,
                    temperature=None,
                ),
            }
            if mode == "json_schema":
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": f"{modality}_probe", "schema": _PROBE_RESPONSE_SCHEMA},
                }
            elif mode == "json_object":
                payload["response_format"] = {"type": "json_object"}

            payload_summary = self._summarize_payload(payload)
            started = perf_counter()
            record: dict[str, Any] = {
                "modality": modality,
                "model_id": model_id,
                "structured_mode": mode,
                "supported": False,
                "payload_summary": payload_summary if self._verbose_logging else None,
            }
            try:
                with self._lm_studio_lock(f"probe:{modality}:{model_id}:{mode}"):
                    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=self._request_timeout_seconds) as client:
                        self._bump("http_total")
                        self._bump("completions_total")
                        self._bump("completions_probe_structured")
                        resp = await client.post(
                            f"{self._base_url}/v1/chat/completions", json=payload
                        )
                duration_ms = round((perf_counter() - started) * 1000.0, 3)
                record["duration_ms"] = duration_ms
                record["http_status"] = resp.status_code
                if resp.status_code == 200:
                    content, content_source = _structured_message_content(resp.json()["choices"][0]["message"])
                    try:
                        _parsed, parse_details = _parse_and_validate_response_with_details(content, _PROBE_RESPONSE_SCHEMA)
                        record["supported"] = True
                        record["parse_details"] = parse_details
                        record["response_preview"] = self._preview_for_logging(content)
                        record["message_content_source"] = content_source
                        self._append_trace_record(
                            {
                                "phase": "probe",
                                "request_kind": f"{modality}_probe",
                                "structured_mode": mode,
                                "model_id": model_id,
                                "outcome": "success",
                                "duration_ms": duration_ms,
                                "http_status": resp.status_code,
                                "payload_summary": payload_summary,
                                "response_preview": self._preview_for_logging(content),
                                "message_content_source": content_source,
                                "parse_details": parse_details,
                            }
                        )
                        return True, None, None, record
                    except StructuredOutputError as error:
                        details = getattr(error, "details", None)
                        record["error_reason"] = getattr(error, "reason", None)
                        record["error_message"] = str(error)
                        record["parse_details"] = details
                        record["response_preview"] = self._preview_for_logging(content)
                        record["message_content_source"] = content_source
                        self._append_trace_record(
                            {
                                "phase": "probe",
                                "request_kind": f"{modality}_probe",
                                "structured_mode": mode,
                                "model_id": model_id,
                                "outcome": "structured_output_error",
                                "duration_ms": duration_ms,
                                "http_status": resp.status_code,
                                "payload_summary": payload_summary,
                                "response_preview": self._preview_for_logging(content),
                                "message_content_source": content_source,
                                "parse_details": details,
                                "error_message": str(error),
                            }
                        )
                        return False, getattr(error, "reason", None), str(error), record

                reason, message = _classify_lm_studio_response_error(resp.status_code, resp.text)
                record["error_reason"] = reason
                record["error_message"] = message or self._truncate_preview(resp.text, 300)
                record["response_preview"] = self._preview_for_logging(resp.text)
                self._append_trace_record(
                    {
                        "phase": "probe",
                        "request_kind": f"{modality}_probe",
                        "structured_mode": mode,
                        "model_id": model_id,
                        "outcome": "structured_backend_incompatible" if reason == "structured_backend_incompatible" else "provider_error",
                        "duration_ms": duration_ms,
                        "http_status": resp.status_code,
                        "payload_summary": payload_summary,
                        "response_preview": self._preview_for_logging(resp.text),
                        "error_reason": reason,
                        "error_message": message or self._truncate_preview(resp.text, 300),
                    }
                )
                return False, reason, message or self._truncate_preview(resp.text, 300), record
            except Exception as error:
                duration_ms = round((perf_counter() - started) * 1000.0, 3)
                record["duration_ms"] = duration_ms
                record["error_reason"] = "probe_exception"
                record["error_message"] = self._truncate_preview(str(error), 300)
                self._append_trace_record(
                    {
                        "phase": "probe",
                        "request_kind": f"{modality}_probe",
                        "structured_mode": mode,
                        "model_id": model_id,
                        "outcome": "provider_error",
                        "duration_ms": duration_ms,
                        "payload_summary": payload_summary,
                        "error_reason": "probe_exception",
                        "error_message": self._truncate_preview(str(error), 300),
                    }
                )
                return False, "probe_exception", self._truncate_preview(str(error), 300), record

        policy = resolve_model_request_policy(model_id)
        structured_reason: Optional[str] = None
        structured_error: Optional[str] = None
        probe_records: dict[str, dict[str, Any] | None] = {"json_schema": None, "json_object": None}
        for mode in policy.ordered_structured_modes("json_schema"):
            if mode == "none":
                continue
            ok, reason, error, record = await _run_probe(mode)
            probe_records[mode] = record
            if ok:
                report: dict[str, Any] = {
                    "modality": modality,
                    "model_id": model_id,
                    "best_mode": mode,
                    "json_schema": probe_records.get("json_schema"),
                    "json_object": probe_records.get("json_object"),
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                }
                fallback_reason = None if mode == "json_schema" else _canonical_structured_output_reason(mode, structured_reason)
                fallback_error = None if mode == "json_schema" else structured_error
                if fallback_reason == "json_schema_unsupported" and not fallback_error:
                    fallback_error = (
                        "LM Studio did not provide json_schema support for this model/runtime combination."
                    )
                return mode, fallback_reason, fallback_error, report
            if not structured_reason:
                structured_reason = reason
                structured_error = error

        report: dict[str, Any] = {
            "modality": modality,
            "model_id": model_id,
            "best_mode": None,
            "json_schema": probe_records.get("json_schema"),
            "json_object": probe_records.get("json_object"),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        report["best_mode"] = "none"
        structured_reason = _canonical_structured_output_reason("none", structured_reason)
        if structured_reason == "structured_modes_unavailable" and not structured_error:
            structured_error = (
                "LM Studio did not provide a compatible structured-output mode for this model/runtime combination."
            )
        return "none", structured_reason, structured_error, report

    # --- Text completion ---

    async def text_complete_raw(
        self,
        system: str,
        user: str,
        max_tokens: int = 512,
        model_id: str = "",
    ) -> str:
        """Simple text completion, returns assistant content as string."""
        if not _has_explicit_model_id(model_id):
            raise ProviderError(
                "LM Studio text completion requires an explicit model_id; "
                '"default" is not allowed.'
            )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        payload: dict[str, Any] = {
            "model": model_id,
            "messages": messages,
            **self._effective_request_settings(
                model_id=model_id,
                max_tokens=max_tokens,
                temperature=None,
                structured=False,
            ),
        }
        try:
            with self._lm_studio_lock(f"text_raw:{model_id}"):
                async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=self._request_timeout_seconds) as client:
                    self._bump("http_total")
                    self._bump("completions_total")
                    self._bump("completions_text_raw")
                    resp = await client.post(
                        f"{self._base_url}/v1/chat/completions", json=payload
                    )
                if resp.status_code == 200:
                    return resp.json()["choices"][0]["message"]["content"]
                raise ProviderError(
                    f"LM Studio returned HTTP {resp.status_code}: {resp.text[:200]}"
                )
        except ProviderError:
            raise
        except httpx.TimeoutException as e:
            raise ProviderTimeoutError(f"Request timed out: {e}") from e
        except Exception as e:
            raise ProviderError(f"LM Studio request failed: {e}") from e

    # --- Structured completion (T052) ---

    async def chat_complete_structured(
        self,
        messages: list[dict],
        response_schema: dict,
        model_id: str,
        max_tokens: int = 2048,
        temperature: Optional[float] = None,
    ) -> dict:
        """Structured-output chat completion with one bounded recovery ladder.

        Ladder:
        1) json_schema if supported
        2) json_object if supported
        3) prompt-only JSON mode (no response_format), still parsed and bounded-recovered
        """
        caps = self._capabilities
        structured_mode = caps.structured_output_mode if caps else "none"
        if structured_mode not in ("json_schema", "json_object", "none"):
            structured_mode = "none"

        last_error: Optional[Exception] = None
        try:
            policy = resolve_model_request_policy(model_id)
            malformed_failures = 0
            for mode in policy.ordered_structured_modes(structured_mode):
                try:
                    return await self._complete_structured_with_mode(
                        messages=messages,
                        response_schema=response_schema,
                        model_id=model_id,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        structured_mode=mode,
                        request_kind="text_structured",
                        post_method=self._post_structured_payload,
                        retry_malformed_structured_response=policy.retry_malformed_structured_response,
                    )
                except StructuredOutputError as e:
                    last_error = e
                    malformed_failures += 1
                    if getattr(e, "reason", None) == "structured_backend_incompatible":
                        self._record_structured_backend_incompatibility(e, mode)
                        continue
                    if (
                        policy.fast_abort_malformed_json_attempts is not None
                        and malformed_failures >= policy.fast_abort_malformed_json_attempts
                        and mode != "none"
                    ):
                        continue
                    raise
            if last_error is not None:
                raise last_error
            raise StructuredOutputError("Structured completion failed without a recorded error.")
        except (ProviderError, StructuredOutputError, ModelUnavailableError, ProviderTimeoutError):
            raise
        except httpx.TimeoutException as e:
            raise ProviderTimeoutError(f"Request timed out: {e}") from e
        except Exception as e:
            raise ProviderError(f"LM Studio request failed: {e}") from e

    async def _complete_structured_with_mode(
        self,
        messages: list[dict],
        response_schema: dict,
        model_id: str,
        max_tokens: int,
        temperature: Optional[float],
        structured_mode: str,
        request_kind: str,
        post_method,
        retry_malformed_structured_response: bool = True,
    ) -> dict:
        payload = self._build_payload(
            messages, model_id, max_tokens, temperature, response_schema, structured_mode
        )
        allow_degraded_normalization = structured_mode in ("json_object", "none")
        payload_summary = self._summarize_payload(payload)
        call_started = perf_counter()
        try:
            first_raw = await post_method(payload, model_id)
            metadata = self._consume_pending_transport_metadata(
                request_kind=request_kind,
                structured_mode=structured_mode,
                model_id=model_id,
                fallback_duration_ms=(perf_counter() - call_started) * 1000.0,
                raw_preview=first_raw,
                payload_summary=payload_summary,
            )
            parsed, parse_details = _parse_and_validate_response_with_details(
                first_raw,
                response_schema,
                allow_degraded_normalization=allow_degraded_normalization,
            )
            self._record_attempt(
                request_kind=request_kind,
                structured_mode=structured_mode,
                model_id=model_id,
                outcome="success",
                duration_ms=float(metadata.get("duration_ms", 0.0) or 0.0),
                http_status=metadata.get("http_status"),
                raw_preview=metadata.get("raw_preview"),
                phase="initial",
                error_details=(
                    parse_details
                    if self._verbose_logging or parse_details.get("degraded_normalization_used")
                    else None
                ),
                payload_summary=metadata.get("payload_summary"),
            )
            self._append_trace_record(
                {
                    "phase": "initial",
                    "request_kind": request_kind,
                    "structured_mode": structured_mode,
                    "model_id": model_id,
                    "outcome": "success",
                    "duration_ms": float(metadata.get("duration_ms", 0.0) or 0.0),
                    "http_status": metadata.get("http_status"),
                    "payload_summary": metadata.get("payload_summary"),
                    "response_preview": metadata.get("raw_preview"),
                    "parse_details": parse_details,
                }
            )
            return parsed
        except StructuredOutputError as first_error:
            if self._pending_transport_metadata is not None:
                metadata = self._consume_pending_transport_metadata(
                    request_kind=request_kind,
                    structured_mode=structured_mode,
                    model_id=model_id,
                    fallback_duration_ms=(perf_counter() - call_started) * 1000.0,
                    payload_summary=payload_summary,
                )
                reason = getattr(first_error, "reason", None)
                outcome = "structured_backend_incompatible" if reason == "structured_backend_incompatible" else "structured_output_error"
                self._record_attempt(
                    request_kind=request_kind,
                    structured_mode=structured_mode,
                    model_id=model_id,
                    outcome=outcome,
                    duration_ms=float(metadata.get("duration_ms", 0.0) or 0.0),
                    http_status=metadata.get("http_status"),
                    error_reason=reason,
                    error_message=str(first_error),
                    raw_preview=metadata.get("raw_preview"),
                    phase="initial",
                    error_details=getattr(first_error, "details", None),
                    payload_summary=metadata.get("payload_summary"),
                )
                self._append_trace_record(
                    {
                        "phase": "initial",
                        "request_kind": request_kind,
                        "structured_mode": structured_mode,
                        "model_id": model_id,
                        "outcome": outcome,
                        "duration_ms": float(metadata.get("duration_ms", 0.0) or 0.0),
                        "http_status": metadata.get("http_status"),
                        "payload_summary": metadata.get("payload_summary"),
                        "response_preview": metadata.get("raw_preview"),
                        "error_reason": reason,
                        "error_message": str(first_error),
                        "parse_details": getattr(first_error, "details", None),
                    }
                )
            else:
                self._record_exception_attempt(
                    request_kind=request_kind,
                    structured_mode=structured_mode,
                    model_id=model_id,
                    duration_ms=(perf_counter() - call_started) * 1000.0,
                    error=first_error,
                )
            if getattr(first_error, "reason", None) == "structured_backend_incompatible":
                raise
            if not retry_malformed_structured_response or not _should_retry_structured_output_error(first_error):
                raise
            self._bump("completion_retry_attempts")
            retry_instruction = self._build_retry_instruction(
                response_schema=response_schema,
                validation_issue=str(first_error),
                structured_mode=structured_mode,
            )
            retry_payload = self._build_payload(
                list(messages) + [
                    {
                        "role": "user",
                        "content": retry_instruction,
                    }
                ],
                model_id,
                max_tokens,
                temperature,
                response_schema,
                structured_mode,
            )
            retry_payload_summary = self._summarize_payload(retry_payload)
            retry_started = perf_counter()
            retry_raw = await post_method(retry_payload, model_id)
            metadata = self._consume_pending_transport_metadata(
                request_kind=request_kind,
                structured_mode=structured_mode,
                model_id=model_id,
                fallback_duration_ms=(perf_counter() - retry_started) * 1000.0,
                raw_preview=retry_raw,
                payload_summary=retry_payload_summary,
            )
            parsed, parse_details = _parse_and_validate_response_with_details(
                retry_raw,
                response_schema,
                allow_degraded_normalization=allow_degraded_normalization,
            )
            self._record_attempt(
                request_kind=request_kind,
                structured_mode=structured_mode,
                model_id=model_id,
                outcome="success",
                duration_ms=float(metadata.get("duration_ms", 0.0) or 0.0),
                http_status=metadata.get("http_status"),
                raw_preview=metadata.get("raw_preview"),
                phase="retry",
                error_details=(
                    parse_details
                    if self._verbose_logging or parse_details.get("degraded_normalization_used")
                    else None
                ),
                payload_summary=metadata.get("payload_summary"),
            )
            self._append_trace_record(
                {
                    "phase": "retry",
                    "request_kind": request_kind,
                    "structured_mode": structured_mode,
                    "model_id": model_id,
                    "outcome": "success",
                    "duration_ms": float(metadata.get("duration_ms", 0.0) or 0.0),
                    "http_status": metadata.get("http_status"),
                    "payload_summary": metadata.get("payload_summary"),
                    "response_preview": metadata.get("raw_preview"),
                    "parse_details": parse_details,
                }
            )
            return parsed
        except (ProviderError, ModelUnavailableError, ProviderTimeoutError) as provider_error:
            if self._pending_transport_metadata is None:
                self._record_exception_attempt(
                    request_kind=request_kind,
                    structured_mode=structured_mode,
                    model_id=model_id,
                    duration_ms=(perf_counter() - call_started) * 1000.0,
                    error=provider_error,
                )
            else:
                self._pending_transport_metadata = None
            raise

    def _build_retry_instruction(
        self,
        *,
        response_schema: dict[str, Any],
        validation_issue: str,
        structured_mode: str,
    ) -> str:
        if structured_mode == "json_schema":
            return (
                "Your previous response did not satisfy the required JSON contract. "
                "Return ONLY one JSON object with no prose, no code fences, and no wrapper text. "
                f"Schema: {json.dumps(response_schema)}. Validation issue: {validation_issue}"
            )
        example = json.dumps(self._build_schema_example(response_schema), ensure_ascii=False)
        return (
            "Your previous response did not satisfy the required JSON contract. "
            "Return ONLY one JSON object with exactly the required keys. "
            "Use null for unknown scalar fields and [] for unknown arrays. "
            "Do not add prose, code fences, comments, or wrapper text. "
            f"Use this response shape: {example}. Validation issue: {validation_issue}"
        )

    def _build_schema_example(self, schema: dict[str, Any]) -> object:
        enum_values = schema.get("enum")
        if isinstance(enum_values, list) and enum_values:
            for value in enum_values:
                if value is not None:
                    return value
            return None

        allowed_types = schema.get("type")
        type_options = allowed_types if isinstance(allowed_types, list) else [allowed_types]
        normalized_types = [str(option) for option in type_options if option is not None]

        if "object" in normalized_types:
            properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
            required = schema.get("required", [])
            return {
                field_name: self._build_schema_example(properties.get(field_name, {}))
                for field_name in required
            }
        if "array" in normalized_types:
            return []
        if "integer" in normalized_types:
            return 1
        if "number" in normalized_types:
            return 1
        if "boolean" in normalized_types:
            return False
        if "string" in normalized_types:
            return "value"
        if "null" in normalized_types:
            return None
        return None

    def _record_structured_backend_incompatibility(self, error: StructuredOutputError, attempted_mode: str) -> None:
        caps = self._capabilities
        if caps is None:
            return
        remaining_modes = _fallback_modes_for(attempted_mode)
        next_mode = remaining_modes[1] if len(remaining_modes) > 1 else "none"
        caps.structured_output_mode = next_mode
        caps.structured_output_reason = getattr(error, "reason", None) or "structured_backend_incompatible"
        caps.structured_output_error = str(error)

    async def _post_structured_payload(self, payload: dict, model_id: str) -> str:
        started = perf_counter()
        payload_summary = self._summarize_payload(payload)
        with self._lm_studio_lock(f"text_structured:{model_id}"):
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=self._request_timeout_seconds) as client:
                self._bump("http_total")
                self._bump("completions_total")
                self._bump("completions_text_structured")
                resp = await client.post(
                    f"{self._base_url}/v1/chat/completions", json=payload
                )
        duration_ms = (perf_counter() - started) * 1000.0
        structured_mode = payload.get("response_format", {}).get("type") if isinstance(payload.get("response_format"), dict) else "none"
        if resp.status_code == 404:
            self._record_attempt(
                request_kind="text_structured",
                structured_mode=structured_mode,
                model_id=model_id,
                outcome="model_unavailable",
                duration_ms=duration_ms,
                http_status=404,
                error_message=f"Model '{model_id}' not found at LM Studio. Ensure the model is loaded.",
                payload_summary=payload_summary,
            )
            raise ModelUnavailableError(
                f"Model '{model_id}' not found at LM Studio. Ensure the model is loaded."
            )
        if resp.status_code == 503:
            self._record_attempt(
                request_kind="text_structured",
                structured_mode=structured_mode,
                model_id=model_id,
                outcome="model_unavailable",
                duration_ms=duration_ms,
                http_status=503,
                error_message="LM Studio is busy or model is not loaded.",
                payload_summary=payload_summary,
            )
            raise ModelUnavailableError("LM Studio is busy or model is not loaded.")
        if resp.status_code != 200:
            reason, message = _classify_lm_studio_response_error(resp.status_code, resp.text)
            if reason:
                self._record_attempt(
                    request_kind="text_structured",
                    structured_mode=structured_mode,
                    model_id=model_id,
                    outcome="structured_backend_incompatible",
                    duration_ms=duration_ms,
                    http_status=resp.status_code,
                    error_reason=reason,
                    error_message=message or resp.text[:300],
                    raw_preview=resp.text,
                    payload_summary=payload_summary,
                )
                raise StructuredOutputError(message or resp.text[:300], reason=reason)
            self._record_attempt(
                request_kind="text_structured",
                structured_mode=structured_mode,
                model_id=model_id,
                outcome="provider_error",
                duration_ms=duration_ms,
                http_status=resp.status_code,
                error_message=f"LM Studio returned HTTP {resp.status_code}: {resp.text[:300]}",
                raw_preview=resp.text,
                payload_summary=payload_summary,
            )
            raise ProviderError(
                f"LM Studio returned HTTP {resp.status_code}: {resp.text[:300]}"
            )
        raw, content_source = _structured_message_content(resp.json()["choices"][0]["message"])
        self._set_pending_transport_metadata(
            request_kind="text_structured",
            structured_mode=structured_mode,
            model_id=model_id,
            duration_ms=duration_ms,
            http_status=resp.status_code,
            raw_preview=raw,
            payload_summary={**payload_summary, "message_content_source": content_source},
        )
        return raw

    def _build_payload(
        self,
        messages: list[dict],
        model_id: str,
        max_tokens: int,
        temperature: Optional[float],
        response_schema: dict,
        structured_mode: str,
    ) -> dict:
        """Build the request payload based on negotiated structured output mode."""
        policy = resolve_model_request_policy(model_id)
        normalized_messages = policy.apply_messages(list(messages), structured_mode)
        base: dict[str, Any] = {
            "model": model_id,
            "messages": normalized_messages,
            **self._effective_request_settings(
                model_id=model_id,
                max_tokens=max_tokens,
                temperature=temperature,
            ),
        }
        if structured_mode == "json_schema":
            base["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "extraction_response",
                    "schema": response_schema,
                    "strict": True,
                },
            }
        elif structured_mode == "json_object":
            base["response_format"] = {"type": "json_object"}
        # else: text_fallback — system prompt instructs JSON
        return base

    async def vision_complete_structured(
        self,
        messages: list[dict],
        response_schema: dict,
        model_id: str,
        image_b64: str,
        max_tokens: int = 2048,
        temperature: Optional[float] = None,
        retry_malformed_structured_response: bool = True,
    ) -> dict:
        """Vision-capable structured completion (T055).

        Sends an image + text prompt to a vision-capable model.
        """
        # Build vision message with base64 image
        vision_messages = list(messages)
        # Inject image into the last user message
        last_user = None
        for i in range(len(vision_messages) - 1, -1, -1):
            if vision_messages[i]["role"] == "user":
                last_user = i
                break

        if last_user is not None:
            old_content = vision_messages[last_user]["content"]
            vision_messages[last_user] = {
                "role": "user",
                "content": [
                    {"type": "text", "text": old_content},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image_b64}"},
                    },
                ],
            }

        caps = self._capabilities
        structured_mode = caps.vision_structured_output_mode if caps else "none"
        if structured_mode not in ("json_schema", "json_object", "none"):
            structured_mode = "none"

        last_error: Optional[Exception] = None
        try:
            for mode in _fallback_modes_for(structured_mode):
                try:
                    return await self._complete_structured_with_mode(
                        messages=vision_messages,
                        response_schema=response_schema,
                        model_id=model_id,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        structured_mode=mode,
                        request_kind="vision_structured",
                        post_method=self._post_vision_payload,
                        retry_malformed_structured_response=retry_malformed_structured_response,
                    )
                except StructuredOutputError as e:
                    last_error = e
                    if getattr(e, "reason", None) == "structured_backend_incompatible":
                        self._record_structured_backend_incompatibility(e, mode)
                        continue
                    raise
            if last_error is not None:
                raise last_error
            raise StructuredOutputError("Vision structured completion failed without a recorded error.")
        except (ProviderError, StructuredOutputError):
            raise
        except httpx.TimeoutException as e:
            raise ProviderTimeoutError(f"Vision request timed out: {e}") from e
        except Exception as e:
            raise ProviderError(f"Vision request failed: {e}") from e

    async def _post_vision_payload(self, payload: dict, model_id: str) -> str:
        started = perf_counter()
        payload_summary = self._summarize_payload(payload)
        with self._lm_studio_lock(f"vision_structured:{model_id}"):
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=self._vision_request_timeout_seconds) as client:
                self._bump("http_total")
                self._bump("completions_total")
                self._bump("completions_vision_structured")
                resp = await client.post(
                    f"{self._base_url}/v1/chat/completions", json=payload
                )
        duration_ms = (perf_counter() - started) * 1000.0
        structured_mode = payload.get("response_format", {}).get("type") if isinstance(payload.get("response_format"), dict) else "none"
        if resp.status_code == 404:
            self._record_attempt(
                request_kind="vision_structured",
                structured_mode=structured_mode,
                model_id=model_id,
                outcome="model_unavailable",
                duration_ms=duration_ms,
                http_status=404,
                error_message=f"Vision model '{model_id}' not found at LM Studio. Ensure the model is loaded.",
                payload_summary=payload_summary,
            )
            raise ModelUnavailableError(
                f"Vision model '{model_id}' not found at LM Studio. Ensure the model is loaded."
            )
        if resp.status_code == 503:
            self._record_attempt(
                request_kind="vision_structured",
                structured_mode=structured_mode,
                model_id=model_id,
                outcome="model_unavailable",
                duration_ms=duration_ms,
                http_status=503,
                error_message="LM Studio is busy or vision model is not loaded.",
                payload_summary=payload_summary,
            )
            raise ModelUnavailableError("LM Studio is busy or vision model is not loaded.")
        if resp.status_code != 200:
            reason, message = _classify_lm_studio_response_error(resp.status_code, resp.text)
            if reason:
                self._record_attempt(
                    request_kind="vision_structured",
                    structured_mode=structured_mode,
                    model_id=model_id,
                    outcome="structured_backend_incompatible",
                    duration_ms=duration_ms,
                    http_status=resp.status_code,
                    error_reason=reason,
                    error_message=message or resp.text[:200],
                    raw_preview=resp.text,
                    payload_summary=payload_summary,
                )
                raise StructuredOutputError(message or resp.text[:200], reason=reason)
            self._record_attempt(
                request_kind="vision_structured",
                structured_mode=structured_mode,
                model_id=model_id,
                outcome="provider_error",
                duration_ms=duration_ms,
                http_status=resp.status_code,
                error_message=f"Vision completion failed HTTP {resp.status_code}: {resp.text[:200]}",
                raw_preview=resp.text,
                payload_summary=payload_summary,
            )
            raise ProviderError(
                f"Vision completion failed HTTP {resp.status_code}: {resp.text[:200]}"
            )
        raw, content_source = _structured_message_content(resp.json()["choices"][0]["message"])
        self._set_pending_transport_metadata(
            request_kind="vision_structured",
            structured_mode=structured_mode,
            model_id=model_id,
            duration_ms=duration_ms,
            http_status=resp.status_code,
            raw_preview=raw,
            payload_summary={**payload_summary, "message_content_source": content_source},
        )
        return raw

    def set_capabilities(self, caps: ProviderCapabilities) -> None:
        """Set probed capabilities so they are reused across requests."""
        self._capabilities = caps

