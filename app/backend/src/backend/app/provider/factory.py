"""Provider factory and initialization entrypoint (T050 / T052a)."""

from __future__ import annotations

from typing import Any, Optional

from .lm_studio import LMStudioProvider
from .models import (
    DEFAULT_LOCK_TIMEOUT,
    DEFAULT_MODEL_LOAD_TIMEOUT,
    DEFAULT_MODEL_UNLOAD_TIMEOUT,
    DEFAULT_TIMEOUT,
    DEFAULT_VISION_TIMEOUT,
    ModelUnavailableError,
    ProviderAdapter,
    ProviderError,
    ProviderMode,
    StructuredOutputError,
)


# ---------------------------------------------------------------------------
# Provider factory (T050)
# ---------------------------------------------------------------------------

def build_provider(config: object, diagnostics_config: Optional[object] = None) -> ProviderAdapter:
    """Build the appropriate ProviderAdapter from RunConfig.provider.

    T050: one typed interface, LM Studio as default local-first path.
    T052a: no silent fallback to stub/degraded mode.
    """
    from ..config import CANONICAL_PROVIDERS

    token = config.token  # type: ignore[attr-defined]
    if token == "lm_studio":
        verbose_logging = bool(getattr(diagnostics_config, "verbose_provider_logging", False))
        preview_limit = int(getattr(diagnostics_config, "provider_preview_chars", 240) or 240)
        return LMStudioProvider(  # type: ignore[attr-defined]
            base_url=config.base_url,
            verbose_logging=verbose_logging,
            preview_limit=preview_limit,
            text_model_config=getattr(config, "text_model", None),
            vision_model_config=getattr(config, "vision_model", None),
            request_timeout_seconds=getattr(config, "request_timeout_seconds", DEFAULT_TIMEOUT),
            vision_request_timeout_seconds=getattr(config, "vision_request_timeout_seconds", DEFAULT_VISION_TIMEOUT),
            model_load_timeout_seconds=getattr(config, "model_load_timeout_seconds", DEFAULT_MODEL_LOAD_TIMEOUT),
            model_unload_timeout_seconds=getattr(config, "model_unload_timeout_seconds", DEFAULT_MODEL_UNLOAD_TIMEOUT),
            lock_enabled=getattr(config, "lm_studio_lock_enabled", True),
            lock_timeout_seconds=getattr(config, "lm_studio_lock_timeout_seconds", DEFAULT_LOCK_TIMEOUT),
            lock_path=getattr(config, "lm_studio_lock_path", None),
            prefer_lms_cli_gpu_max=getattr(config, "prefer_lms_cli_gpu_max", True),
            max_concurrent_requests=int(getattr(config, "max_concurrent_requests", 1) or 1),
        )

    # Cloud provider slot (T051a)
    # If custom registry entries are added later, map them here.
    raise ProviderError(
        f"Unknown provider token '{token}'. "
        f"Supported providers: {sorted(CANONICAL_PROVIDERS)}. "
        "For LM Studio, use 'lm_studio'."
    )


async def initialize_provider(
    config: object,  # RunConfig.provider
    text_model_id: str,
    vision_model_id: Optional[str],
    diagnostics_config: Optional[object] = None,
) -> tuple[ProviderAdapter, ProviderMode]:
    """Build provider, probe capabilities, return (adapter, mode).

    T052a: mode is recorded truthfully; never returns a degraded mode silently.
    """
    provider: Optional[ProviderAdapter] = None
    try:
        provider = build_provider(config, diagnostics_config=diagnostics_config)
        model_management: Optional[dict[str, Any]] = None
        ensure_models = getattr(provider, "ensure_model_availability", None)
        text_model_config = getattr(config, "text_model", None)
        vision_model_config = getattr(config, "vision_model", None)
        if callable(ensure_models) and (text_model_config is not None or vision_model_config is not None):
            model_management = await ensure_models(
                text_model_id=text_model_id,
                text_working_context_budget=getattr(text_model_config, "working_context_budget", None),
                text_load_context_length=getattr(text_model_config, "required_load_context_length", None),
                text_load_context_is_derived=bool(
                    getattr(text_model_config, "load_context_is_derived", False)
                ),
                vision_model_id=vision_model_id,
                vision_load_context_length=getattr(vision_model_config, "load_context_length", None),
            )
        caps = await provider.probe_capabilities(text_model_id, vision_model_id)
        if isinstance(provider, LMStudioProvider):
            provider.set_capabilities(caps)
        mode = provider.get_provider_mode(
            text_model_id=text_model_id,
            vision_model_id=vision_model_id,
            capabilities=caps,
            model_management=model_management,
            readiness_error=None,
            readiness_reason=None,
        )
        return provider, mode
    except ProviderError as e:
        # T052a: propagate reason-classified provider failures for truthful warnings.
        reason = getattr(e, "reason", None)
        if not reason:
            if isinstance(e, ModelUnavailableError):
                reason = "model_unavailable"
            elif isinstance(e, StructuredOutputError):
                reason = "no_compatible_structured_mode"
            else:
                reason = "provider_unreachable"
        details = dict(getattr(e, "details", None) or {})
        if provider is not None and not details.get("model_management"):
            get_model_management = getattr(provider, "get_model_management_report", None)
            if callable(get_model_management):
                model_management = get_model_management() or {}
                if model_management:
                    details["model_management"] = model_management
        raise ProviderError(str(e), reason=reason, details=details or None) from e
