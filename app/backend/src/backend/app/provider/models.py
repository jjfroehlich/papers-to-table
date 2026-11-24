"""Provider contracts, capability/mode models, exceptions, and shared constants."""

from __future__ import annotations

import abc
import re
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel

from ..schemas import ProviderLocality


def _has_explicit_model_id(model_id: Optional[str]) -> bool:
    if model_id is None:
        return False
    normalized = model_id.strip()
    return bool(normalized) and normalized != "default"


def _messages_contain_json_keyword(messages: list[dict[str, Any]]) -> bool:
    for message in messages:
        content = message.get("content")
        if isinstance(content, str) and re.search(r"json", content, flags=re.IGNORECASE):
            return True
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                text = part.get("text")
                if isinstance(text, str) and re.search(r"json", text, flags=re.IGNORECASE):
                    return True
    return False


def _ensure_json_keyword_in_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if _messages_contain_json_keyword(messages):
        return messages
    return [
        {
            "role": "system",
            "content": "Return JSON only. Output exactly one JSON object and no prose.",
        },
        *messages,
    ]


# ---------------------------------------------------------------------------
# Provider capability contract (T050)
# ---------------------------------------------------------------------------

class ProviderCapabilities(BaseModel):
    """Detected capabilities of a provider/model pair."""
    supports_structured_output: bool = False
    structured_output_mode: str = "none"
    """One of: 'json_schema', 'json_object', or 'none'."""
    structured_output_reason: Optional[str] = None
    structured_output_error: Optional[str] = None
    model_id: Optional[str] = None
    vision_capable: bool = False
    vision_structured_output_mode: Optional[str] = None
    vision_structured_output_reason: Optional[str] = None
    vision_structured_output_error: Optional[str] = None
    probed_at: Optional[str] = None


def _canonical_structured_output_reason(
    structured_output_mode: Optional[str],
    structured_output_reason: Optional[str],
) -> Optional[str]:
    if structured_output_mode == "json_schema":
        return None
    if structured_output_reason == "structured_backend_incompatible":
        return structured_output_reason
    if structured_output_mode == "json_object":
        return "json_schema_unsupported"
    if structured_output_mode == "none":
        return "structured_modes_unavailable"
    return structured_output_reason


class ProviderMode(BaseModel):
    """Runtime provider mode — persisted in run artifacts (T052a)."""
    token: str
    locality: str   # 'local' | 'cloud'
    mode: str
    """One of: 'live_local', 'live_cloud', 'unavailable', 'disabled', 'stub'."""
    text_model_id: Optional[str] = None
    vision_model_id: Optional[str] = None
    capabilities: Optional[ProviderCapabilities] = None
    structured_output_mode: Optional[str] = None
    structured_output_reason: Optional[str] = None
    structured_output_fallback_used: bool = False
    vision_structured_output_mode: Optional[str] = None
    vision_structured_output_reason: Optional[str] = None
    model_management: Optional[dict[str, Any]] = None
    readiness_error: Optional[str] = None
    readiness_reason: Optional[str] = None
    recorded_at: str = ""

    def is_live(self) -> bool:
        return self.mode in ("live_local", "live_cloud")

    def display_label(self) -> str:
        from ..config import PROVIDER_DISPLAY_NAMES
        base = PROVIDER_DISPLAY_NAMES.get(self.token, self.token)
        suffix = {
            "live_local": "(live local)",
            "live_cloud": "(live cloud)",
            "unavailable": "(unavailable)",
            "disabled": "(disabled)",
            "stub": "(stub/demo)",
        }.get(self.mode, "")
        return f"{base} {suffix}".strip()


# ---------------------------------------------------------------------------
# Abstract provider interface (T050)
# ---------------------------------------------------------------------------

class ProviderAdapter(abc.ABC):
    """Abstract base class for all provider adapters.

    T050: one typed interface for LM Studio (default) and optional cloud providers.
    """

    @property
    @abc.abstractmethod
    def token(self) -> str:
        """Canonical provider token (e.g. 'lm_studio')."""
        ...

    @property
    @abc.abstractmethod
    def locality(self) -> ProviderLocality:
        ...

    @abc.abstractmethod
    async def probe_capabilities(
        self,
        text_model_id: str,
        vision_model_id: Optional[str] = None,
    ) -> ProviderCapabilities:
        """Check model availability and structured-output support."""
        ...

    @abc.abstractmethod
    async def text_complete_raw(
        self,
        system: str,
        user: str,
        max_tokens: int = 512,
    ) -> str:
        """Raw text completion, returns the assistant message content as a string."""
        ...

    @abc.abstractmethod
    async def chat_complete_structured(
        self,
        messages: list[dict],
        response_schema: dict,
        model_id: str,
        max_tokens: int = 2048,
        temperature: Optional[float] = None,
    ) -> dict:
        """Structured-output completion. Returns parsed dict.

        Negotiates structured output mode based on probed capabilities.
        Raises ProviderError on hard failure after bounded recovery.
        """
        ...

    @abc.abstractmethod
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
        """Vision-capable structured completion. Returns parsed dict."""
        ...

    def get_provider_mode(
        self,
        text_model_id: Optional[str],
        vision_model_id: Optional[str],
        capabilities: Optional[ProviderCapabilities] = None,
        model_management: Optional[dict[str, Any]] = None,
        readiness_error: Optional[str] = None,
        readiness_reason: Optional[str] = None,
    ) -> ProviderMode:
        if readiness_error:
            mode = "unavailable"
        elif self.locality == ProviderLocality.cloud:
            mode = "live_cloud"
        else:
            mode = "live_local"
        structured_output_mode = capabilities.structured_output_mode if capabilities else None
        structured_output_reason = _canonical_structured_output_reason(
            structured_output_mode,
            capabilities.structured_output_reason if capabilities else None,
        )
        fallback_used = structured_output_mode in ("json_object", "none")
        return ProviderMode(
            token=self.token,
            locality=self.locality.value,
            mode=mode,
            text_model_id=text_model_id,
            vision_model_id=vision_model_id,
            capabilities=capabilities,
            structured_output_mode=structured_output_mode,
            structured_output_reason=structured_output_reason,
            structured_output_fallback_used=fallback_used,
            vision_structured_output_mode=(
                capabilities.vision_structured_output_mode if capabilities else None
            ),
            vision_structured_output_reason=(
                _canonical_structured_output_reason(
                    capabilities.vision_structured_output_mode if capabilities else None,
                    capabilities.vision_structured_output_reason if capabilities else None,
                )
                if capabilities
                else None
            ),
            model_management=model_management,
            readiness_error=readiness_error,
            readiness_reason=readiness_reason,
            recorded_at=datetime.now(timezone.utc).isoformat(),
        )

    def get_request_counts(self) -> dict[str, int]:
        """Return provider request counters for run artifacts."""
        return {}

    def get_diagnostics(self) -> dict[str, Any]:
        """Return provider attempt diagnostics for run artifacts."""
        return {}

    def get_diagnostics_cursor(self) -> int:
        """Return an opaque cursor for later incremental diagnostic reads."""
        return 0

    def get_diagnostics_since(self, cursor: int) -> list[dict[str, Any]]:
        """Return provider attempt diagnostics recorded after the given cursor."""
        return []

    def get_probe_report(self) -> dict[str, Any]:
        """Return capability-probe details suitable for diagnostics artifacts."""
        return {}

    def get_model_request_profile_report(self) -> dict[str, Any]:
        """Return effective model request settings suitable for run artifacts."""
        return {}

    def get_model_management_report(self) -> dict[str, Any]:
        """Return model-management details suitable for diagnostics artifacts."""
        return {}

    def get_trace_records(self) -> list[dict[str, Any]]:
        """Return verbose provider trace records when enabled."""
        return []


# ---------------------------------------------------------------------------
# Provider errors (T052)
# ---------------------------------------------------------------------------

class ProviderError(Exception):
    """Hard provider error that should record an error proposal outcome."""
    def __init__(
        self,
        message: str,
        recoverable: bool = False,
        reason: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.recoverable = recoverable
        self.reason = reason
        self.details = details


class StructuredOutputError(ProviderError):
    """Structured output contract failure."""
    pass


class ModelUnavailableError(ProviderError):
    """Model is not loaded or available."""

    def __init__(
        self,
        message: str,
        recoverable: bool = False,
        reason: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
    ):
        super().__init__(
            message,
            recoverable=recoverable,
            reason=reason or "model_unavailable",
            details=details,
        )


class ProviderTimeoutError(ProviderError):
    """Request timed out."""

    def __init__(
        self,
        message: str,
        recoverable: bool = False,
        reason: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
    ):
        super().__init__(
            message,
            recoverable=recoverable,
            reason=reason or "provider_unreachable",
            details=details,
        )



_PROBE_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "proposed_value": {"type": ["string", "null"]},
        "state": {"type": "string", "enum": ["found", "unclear"]},
        "numeric_value_form": {"type": ["string", "null"], "enum": ["exact", "range", "approximate", None]},
        "primary_quote": {"type": ["string", "null"]},
        "primary_quote_page": {"type": ["integer", "null"]},
        "evidence_kind": {"type": "string", "enum": ["direct_quote", "inferred_reasoning", "calculation", "none"]},
    },
    "required": [
        "proposed_value",
        "state",
        "numeric_value_form",
        "primary_quote",
        "primary_quote_page",
        "evidence_kind",
    ],
}

_PROBE_TEXT = (
    "Return ONLY one JSON object with keys proposed_value, state, numeric_value_form, "
    "primary_quote, primary_quote_page, and evidence_kind. "
    "Use state='found', proposed_value='ok', numeric_value_form=null, primary_quote='ok', "
    "primary_quote_page=1, evidence_kind='direct_quote'."
)

_MINIMAL_PNG_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9sWcN4sAAAAASUVORK5CYII="
)


# ---------------------------------------------------------------------------
# LM Studio provider (T051)
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT = 300.0
DEFAULT_VISION_TIMEOUT = 420.0
DEFAULT_MODEL_LOAD_TIMEOUT = 600.0
DEFAULT_MODEL_UNLOAD_TIMEOUT = 180.0
DEFAULT_LOCK_TIMEOUT = 900.0
DEFAULT_RETRIES = 1  # bounded: one retry
