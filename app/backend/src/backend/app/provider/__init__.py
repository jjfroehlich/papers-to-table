"""Batch 3: Provider abstraction, LM Studio integration, and structured-output negotiation.

The canonical provider token is 'lm_studio'.
The canonical operator-visible label is 'LM Studio'.
No silent fallback from a live path to stub or degraded mode.
"""

from __future__ import annotations

from .cloud import CloudProviderAdapter
from .factory import build_provider, initialize_provider
from .json_repair import (
    _classify_lm_studio_response_error,
    _coerce_message_content,
    _fallback_modes_for,
    _parse_and_validate_response,
    _parse_and_validate_response_with_details,
    _should_retry_structured_output_error,
    _structured_message_content,
    _try_repair_json,
    _try_repair_json_with_metadata,
    _validate_against_schema,
)
from .lm_studio import LMStudioProvider
from .lm_studio_diagnostics import (
    _LMStudioFileLock,
    _default_lm_studio_lock_path,
    _env_bool,
)
from .models import (
    DEFAULT_LOCK_TIMEOUT,
    DEFAULT_MODEL_LOAD_TIMEOUT,
    DEFAULT_MODEL_UNLOAD_TIMEOUT,
    DEFAULT_RETRIES,
    DEFAULT_TIMEOUT,
    DEFAULT_VISION_TIMEOUT,
    ModelUnavailableError,
    ProviderAdapter,
    ProviderCapabilities,
    ProviderError,
    ProviderMode,
    ProviderTimeoutError,
    StructuredOutputError,
    _canonical_structured_output_reason,
    _ensure_json_keyword_in_messages,
    _has_explicit_model_id,
)

__all__ = [
    "CloudProviderAdapter",
    "DEFAULT_LOCK_TIMEOUT",
    "DEFAULT_MODEL_LOAD_TIMEOUT",
    "DEFAULT_MODEL_UNLOAD_TIMEOUT",
    "DEFAULT_RETRIES",
    "DEFAULT_TIMEOUT",
    "DEFAULT_VISION_TIMEOUT",
    "LMStudioProvider",
    "ModelUnavailableError",
    "ProviderAdapter",
    "ProviderCapabilities",
    "ProviderError",
    "ProviderMode",
    "ProviderTimeoutError",
    "StructuredOutputError",
    "build_provider",
    "initialize_provider",
]
