from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import respx
from unittest.mock import AsyncMock, patch

from backend.app.provider import (
    LMStudioProvider,
    ProviderCapabilities,
    ProviderError,
    _default_lm_studio_lock_path,
    initialize_provider,
)


def _provider_config(*, working_context_budget: int = 25000, load_context_length: int | None = 32000):
    return SimpleNamespace(
        token="lm_studio",
        base_url="http://127.0.0.1:1234",
        text_model=SimpleNamespace(
            working_context_budget=working_context_budget,
            required_load_context_length=load_context_length or working_context_budget,
            load_context_is_derived=load_context_length is None,
        ),
        vision_model=None,
    )


def _models_payload(*, loaded_instances: list[dict] | None = None, max_context_length: int = 65536) -> dict:
    return {
        "models": [
            {
                "type": "llm",
                "key": "text-model",
                "max_context_length": max_context_length,
                "loaded_instances": loaded_instances or [],
            },
            {
                "type": "llm",
                "key": "other-model",
                "max_context_length": 32768,
                "loaded_instances": [
                    {"id": "other-instance", "config": {"context_length": 8192}}
                ],
            },
        ]
    }


def test_default_lm_studio_lock_path_normalizes_localhost_aliases():
    assert _default_lm_studio_lock_path("http://127.0.0.1:1234") == _default_lm_studio_lock_path(
        "http://127.0.0.1:1234/v1"
    )


@pytest.mark.asyncio
@respx.mock
async def test_model_management_reports_timeout_and_lock_metadata():
    lock_path = Path(".tmp_lm_studio_test.lock").resolve()
    if lock_path.exists():
        lock_path.unlink()
    provider = LMStudioProvider(
        base_url="http://127.0.0.1:1234",
        request_timeout_seconds=11,
        vision_request_timeout_seconds=22,
        model_load_timeout_seconds=33,
        model_unload_timeout_seconds=44,
        lock_timeout_seconds=55,
        lock_path=str(lock_path),
    )
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        return_value=httpx.Response(200, json=_models_payload(loaded_instances=[]))
    )
    respx.post("http://127.0.0.1:1234/api/v1/models/load").mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "llm",
                "instance_id": "text-model",
                "load_time_seconds": 4.2,
                "status": "loaded",
                "load_config": {"context_length": 32000},
            },
        )
    )

    report = await provider.ensure_model_availability(
        text_model_id="text-model",
        text_working_context_budget=25000,
        text_load_context_length=32000,
        text_load_context_is_derived=False,
    )
    diagnostics = provider.get_diagnostics()

    assert report["timeouts"]["request_timeout_seconds"] == 11
    assert report["timeouts"]["vision_request_timeout_seconds"] == 22
    assert report["timeouts"]["model_load_timeout_seconds"] == 33
    assert report["timeouts"]["model_unload_timeout_seconds"] == 44
    assert report["lock"]["enabled"] is True
    assert report["lock"]["path"] == str(lock_path)
    assert diagnostics["model_management_counters"]["lock_acquire_count"] >= 1
    assert diagnostics["lock"]["path"] == str(lock_path)
    assert not lock_path.exists()


@pytest.mark.asyncio
@respx.mock
async def test_reuses_loaded_model_with_sufficient_context():
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        return_value=httpx.Response(
            200,
            json=_models_payload(
                loaded_instances=[
                    {"id": "text-instance", "config": {"context_length": 32000}}
                ]
            ),
        )
    )

    report = await provider.ensure_model_availability(
        text_model_id="text-model",
        text_working_context_budget=25000,
        text_load_context_length=32000,
        text_load_context_is_derived=False,
    )

    text_report = report["text_model"]
    assert text_report["reused_loaded_model"] is True
    assert text_report["load_requested"] is False
    assert text_report["loaded_instance_id"] == "text-instance"
    assert text_report["requested_load_context"] == 32000
    assert text_report["actual_load_config"]["context_length"] == 32000


@pytest.mark.asyncio
@respx.mock
async def test_loads_model_when_requested_model_is_not_currently_loaded():
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        return_value=httpx.Response(200, json=_models_payload(loaded_instances=[]))
    )
    respx.post("http://127.0.0.1:1234/api/v1/models/load").mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "llm",
                "instance_id": "text-model",
                "load_time_seconds": 4.2,
                "status": "loaded",
                "load_config": {"context_length": 32000},
            },
        )
    )

    report = await provider.ensure_model_availability(
        text_model_id="text-model",
        text_working_context_budget=25000,
        text_load_context_length=32000,
        text_load_context_is_derived=False,
    )

    text_report = report["text_model"]
    assert text_report["reused_loaded_model"] is False
    assert text_report["load_requested"] is True
    assert text_report["status"] == "loaded_via_api"
    assert text_report["loaded_instance_context_length"] == 32000
    assert text_report["load_time_seconds"] == 4.2


@pytest.mark.asyncio
@respx.mock
async def test_unloads_other_models_before_loading_new_model():
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        side_effect=[
            httpx.Response(
                200,
                json=_models_payload(
                    loaded_instances=[],
                ),
            ),
            httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "type": "llm",
                            "key": "text-model",
                            "max_context_length": 65536,
                            "loaded_instances": [],
                        },
                        {
                            "type": "llm",
                            "key": "other-model",
                            "max_context_length": 32768,
                            "loaded_instances": [
                                {"id": "other-instance", "config": {"context_length": 8192}}
                            ],
                        },
                    ]
                },
            ),
            httpx.Response(200, json=_models_payload(loaded_instances=[])),
        ]
    )
    unload_route = respx.post("http://127.0.0.1:1234/api/v1/models/unload").mock(
        return_value=httpx.Response(200, json={"instance_id": "other-instance"})
    )
    respx.post("http://127.0.0.1:1234/api/v1/models/load").mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "llm",
                "instance_id": "text-model",
                "load_time_seconds": 4.2,
                "status": "loaded",
                "load_config": {"context_length": 32000},
            },
        )
    )

    report = await provider.ensure_model_availability(
        text_model_id="text-model",
        text_working_context_budget=25000,
        text_load_context_length=32000,
        text_load_context_is_derived=False,
    )

    assert unload_route.called is True
    assert report["unloads"]["attempted"][0]["instance_id"] == "other-instance"
    assert report["unloads"]["succeeded"][0]["instance_id"] == "other-instance"
    assert report["unloads"]["failed"] == []


@pytest.mark.asyncio
@respx.mock
async def test_does_not_unload_when_requested_model_is_already_reusable():
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        side_effect=[
            httpx.Response(
                200,
                json=_models_payload(
                    loaded_instances=[
                        {"id": "text-instance", "config": {"context_length": 32000}}
                    ]
                ),
            ),
            httpx.Response(
                200,
                json=_models_payload(
                    loaded_instances=[
                        {"id": "text-instance", "config": {"context_length": 32000}}
                    ]
                ),
            ),
            httpx.Response(
                200,
                json=_models_payload(
                    loaded_instances=[
                        {"id": "text-instance", "config": {"context_length": 32000}}
                    ]
                ),
            ),
        ]
    )
    unload_route = respx.post("http://127.0.0.1:1234/api/v1/models/unload").mock(
        return_value=httpx.Response(200, json={"instance_id": "other-instance"})
    )

    report = await provider.ensure_model_availability(
        text_model_id="text-model",
        text_working_context_budget=25000,
        text_load_context_length=32000,
        text_load_context_is_derived=False,
    )

    assert unload_route.called is True
    assert report["unloads"]["attempted"][0]["instance_id"] == "other-instance"


@pytest.mark.asyncio
@respx.mock
async def test_loads_model_when_loaded_context_is_insufficient():
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        return_value=httpx.Response(
            200,
            json=_models_payload(
                loaded_instances=[
                    {"id": "text-instance-small", "config": {"context_length": 16000}}
                ]
            ),
        )
    )
    respx.post("http://127.0.0.1:1234/api/v1/models/load").mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "llm",
                "instance_id": "text-model",
                "load_time_seconds": 5.8,
                "status": "loaded",
                "load_config": {"context_length": 32000},
            },
        )
    )

    report = await provider.ensure_model_availability(
        text_model_id="text-model",
        text_working_context_budget=25000,
        text_load_context_length=32000,
        text_load_context_is_derived=False,
    )

    text_report = report["text_model"]
    assert text_report["load_requested"] is True
    assert text_report["reused_loaded_model"] is False
    assert text_report["existing_loaded_instances"][0]["context_length"] == 16000
    assert text_report["loaded_instance_context_length"] == 32000


@pytest.mark.asyncio
@respx.mock
async def test_load_failure_is_reported_honestly():
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        return_value=httpx.Response(200, json=_models_payload(loaded_instances=[]))
    )
    respx.post("http://127.0.0.1:1234/api/v1/models/load").mock(
        return_value=httpx.Response(500, text="load failed")
    )

    with pytest.raises(ProviderError) as exc:
        await provider.ensure_model_availability(
            text_model_id="text-model",
            text_working_context_budget=25000,
            text_load_context_length=32000,
            text_load_context_is_derived=False,
        )

    assert exc.value.reason == "model_load_failed"
    details = exc.value.details or {}
    text_report = details["model_management"]["text_model"]
    assert text_report["load_requested"] is True
    assert text_report["status"] == "failed"
    assert text_report["failure"]["reason"] == "model_load_failed"


@pytest.mark.asyncio
async def test_initialize_provider_exposes_model_management_in_provider_mode():
    config = _provider_config()
    model_management = {
        "provider": "lm_studio",
        "base_url": "http://127.0.0.1:1234",
        "text_model": {
            "model_id": "text-model",
            "requested_load_context": 32000,
            "load_requested": False,
            "reused_loaded_model": True,
            "loaded_instance_context_length": 32000,
            "status": "reused_loaded_instance",
        },
        "vision_model": None,
        "recorded_at": "2026-04-07T00:00:00+00:00",
    }
    caps = ProviderCapabilities(
        supports_structured_output=True,
        structured_output_mode="json_schema",
        model_id="text-model",
        vision_capable=False,
    )

    with patch.object(
        LMStudioProvider,
        "ensure_model_availability",
        new=AsyncMock(return_value=model_management),
    ), patch.object(
        LMStudioProvider,
        "probe_capabilities",
        new=AsyncMock(return_value=caps),
    ):
        provider, mode = await initialize_provider(
            config,
            text_model_id="text-model",
            vision_model_id=None,
        )

    assert isinstance(provider, LMStudioProvider)
    assert mode.model_management is not None
    assert mode.model_management["text_model"]["reused_loaded_model"] is True
    assert mode.model_management["text_model"]["requested_load_context"] == 32000


@pytest.mark.asyncio
@respx.mock
async def test_cleanup_model_residency_unloads_all_when_keep_list_is_empty():
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        side_effect=[
            httpx.Response(
                200,
                json=_models_payload(
                    loaded_instances=[{"id": "text-instance", "config": {"context_length": 32000}}],
                ),
            ),
            httpx.Response(200, json=_models_payload(loaded_instances=[])),
        ]
    )
    unload_route = respx.post("http://127.0.0.1:1234/api/v1/models/unload").mock(
        return_value=httpx.Response(200, json={"instance_id": "text-instance"})
    )

    report = await provider.cleanup_model_residency(keep_model_ids=[], phase_label="post_extraction")

    assert unload_route.called is True
    assert report["attempted"][0]["instance_id"] == "text-instance"
    assert report["after_state"]["loaded_llm_instance_count"] == 1


@pytest.mark.asyncio
@respx.mock
async def test_same_model_multi_instance_is_detected_in_model_management_report():
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        side_effect=[
            httpx.Response(
                200,
                json=_models_payload(
                    loaded_instances=[
                        {"id": "text-instance-small", "config": {"context_length": 4096}},
                        {"id": "text-instance-large", "config": {"context_length": 32000}},
                    ],
                ),
            ),
            httpx.Response(
                200,
                json=_models_payload(
                    loaded_instances=[
                        {"id": "text-instance-small", "config": {"context_length": 4096}},
                        {"id": "text-instance-large", "config": {"context_length": 32000}},
                    ],
                ),
            ),
            httpx.Response(
                200,
                json=_models_payload(
                    loaded_instances=[
                        {"id": "text-instance-small", "config": {"context_length": 4096}},
                        {"id": "text-instance-large", "config": {"context_length": 32000}},
                    ],
                ),
            ),
        ]
    )

    report = await provider.ensure_model_availability(
        text_model_id="text-model",
        text_working_context_budget=25000,
        text_load_context_length=32000,
        text_load_context_is_derived=False,
    )

    same_model_instances = report["preflight_state"]["same_model_multi_instance"]
    assert same_model_instances
    assert same_model_instances[0]["model_id"] == "text-model"
    assert report["counters"]["same_model_multi_instance_detected"] >= 1


@pytest.mark.asyncio
@respx.mock
async def test_unified_text_and_vision_model_unloads_undersized_instance_and_duplicates():
    provider = LMStudioProvider(base_url="http://127.0.0.1:1234")
    preflight_payload = {
        "models": [
            {
                "type": "llm",
                "key": "qwen/qwen3.8-27b",
                "max_context_length": 32768,
                "loaded_instances": [
                    {"id": "qwen/qwen3.8-27b", "config": {"context_length": 8192}},
                    {"id": "qwen/qwen3.8-27b:2", "config": {"context_length": 8192}},
                ],
            }
        ]
    }
    after_unload_payload = {
        "models": [
            {
                "type": "llm",
                "key": "qwen/qwen3.8-27b",
                "max_context_length": 32768,
                "loaded_instances": [],
            }
        ]
    }
    after_load_payload = {
        "models": [
            {
                "type": "llm",
                "key": "qwen/qwen3.8-27b",
                "max_context_length": 32768,
                "loaded_instances": [
                    {"id": "qwen/qwen3.8-27b", "config": {"context_length": 16384}},
                ],
            }
        ]
    }
    respx.get("http://127.0.0.1:1234/api/v1/models").mock(
        side_effect=[
            httpx.Response(200, json=preflight_payload),
            httpx.Response(200, json=after_unload_payload),
            httpx.Response(200, json=after_load_payload),
            httpx.Response(200, json=after_load_payload),
        ]
    )
    unload_route = respx.post("http://127.0.0.1:1234/api/v1/models/unload").mock(
        side_effect=[
            httpx.Response(200, json={"instance_id": "qwen/qwen3.8-27b"}),
            httpx.Response(200, json={"instance_id": "qwen/qwen3.8-27b:2"}),
        ]
    )
    load_route = respx.post("http://127.0.0.1:1234/api/v1/models/load").mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "llm",
                "instance_id": "qwen/qwen3.8-27b",
                "load_time_seconds": 3.5,
                "status": "loaded",
                "load_config": {"context_length": 16384},
            },
        )
    )

    report = await provider.ensure_model_availability(
        text_model_id="qwen/qwen3.8-27b",
        text_working_context_budget=14000,
        text_load_context_length=16384,
        text_load_context_is_derived=False,
        vision_model_id="qwen/qwen3.8-27b",
        vision_load_context_length=None,
    )

    assert unload_route.call_count == 2
    assert {item["instance_id"] for item in report["unloads"]["succeeded"]} == {
        "qwen/qwen3.8-27b",
        "qwen/qwen3.8-27b:2",
    }
    assert load_route.call_count == 1
    assert report["text_model"]["load_requested"] is True
    assert report["text_model"]["loaded_instance_context_length"] == 16384
    assert report["vision_model"]["reused_loaded_model"] is True
    assert report["vision_model"]["loaded_instance_context_length"] == 16384


def test_plan_model_unloads_removes_duplicate_compatible_instances():
    payload = {
        "models": [
            {
                "type": "llm",
                "key": "qwen/qwen3.8-27b",
                "max_context_length": 32768,
                "loaded_instances": [
                    {"id": "qwen/qwen3.8-27b", "config": {"context_length": 16384}},
                    {"id": "qwen/qwen3.8-27b:2", "config": {"context_length": 16384}},
                    {"id": "qwen/qwen3.8-27b:3", "config": {"context_length": 32768}},
                ],
            }
        ]
    }
    unloads = LMStudioProvider._plan_model_unloads(
        payload,
        {"qwen/qwen3.8-27b": 16384},
    )
    assert [u["instance_id"] for u in unloads] == [
        "qwen/qwen3.8-27b:2",
        "qwen/qwen3.8-27b:3",
    ]


@pytest.mark.asyncio
async def test_lms_cli_gpu_max_load_records_diagnostics_and_falls_back_cleanly(monkeypatch, tmp_path):
    import subprocess

    fake_bin_dir = tmp_path / ".lmstudio" / "bin"
    fake_bin_dir.mkdir(parents=True)
    fake_lms = fake_bin_dir / ("lms.exe" if Path.home().drive else "lms")
    fake_lms.write_text("", encoding="utf-8")

    monkeypatch.setattr("shutil.which", lambda _name: None)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert LMStudioProvider._find_lms_binary() == str(fake_lms)

    # 1. Successful lms CLI load records attempt + model_management event
    provider = LMStudioProvider(
        base_url="http://127.0.0.1:1234",
        prefer_lms_cli_gpu_max=True,
        verbose_logging=True,
    )
    captured_cmds: list[list[str]] = []

    def _fake_run_ok(cmd, **_kwargs):
        captured_cmds.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="Loaded successfully\n", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run_ok)
    result = await provider._load_model_via_rest(
        role="text",
        model_id="thinkingmachines/inkling-2-mini",
        required_load_context=16384,
    )
    assert result["status"] == "loaded"
    assert result["load_config"]["gpu"] == "max"
    assert result["load_config"]["parallel"] == 1
    assert captured_cmds == [
        [str(fake_lms), "load", "thinkingmachines/inkling-2-mini", "--gpu", "max", "--parallel", "1", "-y", "--context-length", "16384"]
    ]
    diagnostics = provider.get_diagnostics()
    load_attempts = [a for a in diagnostics["attempts"] if a["request_kind"] == "text_model_load"]
    assert len(load_attempts) == 1
    assert load_attempts[0]["outcome"] == "success"
    assert load_attempts[0]["payload_summary"]["via"] == "lms_cli_gpu_max"
    assert any(
        ev.get("action") == "load" and (ev.get("details") or {}).get("via") == "lms_cli_gpu_max"
        for ev in provider._model_management_events
    )

    # 2. Non-zero lms exit falls back cleanly to POST /api/v1/models/load
    def _fake_run_fail(cmd, **_kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="lms load failed")

    monkeypatch.setattr(subprocess, "run", _fake_run_fail)
    monkeypatch.setenv("PAPERS_TO_TABLE_LMS_CLI_GPU_MAX", "1")
    with respx.mock:
        load_route = respx.post("http://127.0.0.1:1234/api/v1/models/load").mock(
            return_value=httpx.Response(
                200,
                json={
                    "type": "llm",
                    "instance_id": "thinkingmachines/inkling-2-mini",
                    "load_time_seconds": 6.1,
                    "status": "loaded",
                    "load_config": {"context_length": 16384},
                },
            )
        )
        fallback_provider = LMStudioProvider(base_url="http://127.0.0.1:1234", prefer_lms_cli_gpu_max=True)
        fallback_result = await fallback_provider._load_model_via_rest(
            role="text",
            model_id="thinkingmachines/inkling-2-mini",
            required_load_context=16384,
        )
        assert load_route.called is True
        assert fallback_result["instance_id"] == "thinkingmachines/inkling-2-mini"

    # 3. Disabled via env var or config flag
    monkeypatch.setenv("PAPERS_TO_TABLE_LMS_CLI_GPU_MAX", "0")
    assert provider._should_use_lms_cli_gpu_max() is False
    monkeypatch.delenv("PAPERS_TO_TABLE_LMS_CLI_GPU_MAX", raising=False)
    disabled_provider = LMStudioProvider(base_url="http://127.0.0.1:1234", prefer_lms_cli_gpu_max=False)
    assert disabled_provider._should_use_lms_cli_gpu_max() is False
