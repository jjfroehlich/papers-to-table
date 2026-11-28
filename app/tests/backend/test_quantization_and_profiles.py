from __future__ import annotations

import asyncio

from backend.app.model_policy import resolve_model_request_policy
from backend.app.provider.lm_studio import LMStudioProvider


def test_inkling_and_ministral_reasoning_profiles() -> None:
    inkling = resolve_model_request_policy("thinkingmachines/inkling-2-mini")
    assert inkling.family == "inkling_non_thinking_schema"
    assert inkling.preferred_structured_mode == "json_schema"
    assert inkling.request_defaults == {"temperature": 0.0, "reasoning_effort": "none"}
    assert inkling.chat_template_kwargs_defaults == {"enable_thinking": False}
    assert inkling.disable_thinking_reminder is True

    ministral = resolve_model_request_policy("mistralai/ministral-3-14b-reasoning")
    assert ministral.family == "ministral_reasoning"
    assert ministral.preferred_structured_mode == "json_schema"
    assert ministral.request_defaults == {"temperature": 0.0, "reasoning_effort": "none"}


def test_lm_studio_quantization_and_safe_basename_capture() -> None:
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")

    # Normalization edge cases
    assert provider._normalize_quantization({"name": "Q4_K_M", "bits": 4}) == "Q4_K_M"
    assert provider._normalize_quantization("MXFP4") == "MXFP4"
    assert provider._normalize_quantization(None) is None
    assert provider._normalize_quantization({}) is None

    # Safe basename extraction never leaks machine-local directories
    assert (
        provider._extract_model_file_basename(
            {"path": r"C:\Users\alice\.lmstudio\models\lmstudio-community\Qwen3.8-27B-Q4_K_M.gguf"}
        )
        == "Qwen3.8-27B-Q4_K_M.gguf"
    )
    assert (
        provider._extract_model_file_basename(
            {"selectedVariant": "/home/bob/.cache/lm-studio/models/gemma-4-26b-a4b-Q4_0.gguf"}
        )
        == "gemma-4-26b-a4b-Q4_0.gguf"
    )
    assert provider._extract_model_file_basename({"selected_variant": "inkling-2-mini@q4_k_m"}) == "inkling-2-mini@q4_k_m"
    assert provider._extract_model_file_basename({"path": "C:\\"}) is None

    # End-to-end _ensure_role_model_ready with mocked /api/v1/models
    mock_models = {
        "models": [
            {
                "key": "qwen/qwen3.8-27b",
                "quantization": {"name": "Q4_K_M", "bits": 4},
                "selected_variant": r"C:\Users\secret\models\Qwen3.8-27B-Q4_K_M.gguf",
                "params_string": "27B",
                "size_bytes": 17_500_000_000,
                "architecture": "qwen3",
                "max_context_length": 32768,
                "loaded_instances": [
                    {"id": "qwen/qwen3.8-27b", "config": {"context_length": 16384}},
                ],
            },
            {
                "key": "google/gemma-4-26b-a4b",
                "quantization": "Q4_0",
                "path": "/Users/secret/.lmstudio/models/gemma-4-26b-a4b-Q4_0.gguf",
                "paramsString": "26B-A4B",
                "sizeBytes": 16_000_000_000,
                "architecture": "gemma4",
                "max_context_length": 32768,
                "loaded_instances": [
                    {"id": "google/gemma-4-26b-a4b", "config": {"context_length": 16384}},
                ],
            },
        ]
    }

    async def _fake_list_rest_models():
        return mock_models

    provider._list_rest_models = _fake_list_rest_models  # type: ignore[method-assign]

    text_report = asyncio.run(
        provider._ensure_role_model_ready(
            role="text",
            model_id="qwen/qwen3.8-27b",
            required_load_context=16384,
        )
    )
    assert text_report["quantization"] == "Q4_K_M"
    assert text_report["model_file_basename"] == "Qwen3.8-27B-Q4_K_M.gguf"
    assert "secret" not in (text_report["model_file_basename"] or "")
    assert text_report["params_string"] == "27B"
    assert text_report["size_bytes"] == 17_500_000_000
    assert text_report["architecture"] == "qwen3"

    vision_report = asyncio.run(
        provider._ensure_role_model_ready(
            role="vision",
            model_id="google/gemma-4-26b-a4b",
            required_load_context=16384,
        )
    )
    assert vision_report["quantization"] == "Q4_0"
    assert vision_report["model_file_basename"] == "gemma-4-26b-a4b-Q4_0.gguf"
    assert vision_report["params_string"] == "26B-A4B"
    assert vision_report["size_bytes"] == 16_000_000_000
    assert vision_report["architecture"] == "gemma4"
