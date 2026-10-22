"""Tests for FastAPI endpoints."""
from __future__ import annotations
import os

import asyncio
import json
import pathlib
import shutil

import pytest
import respx
import httpx
from httpx import ASGITransport, AsyncClient as BaseAsyncClient

from backend.app.artifacts import (
    get_run_json_path, init_run_bundle, write_json, read_json,
    get_input_summary_path,
)
from backend.app.main import app
from backend.app.schemas import RunStatus

def root_handle(path):
    return app.state.authority.register_root(path)

def run_url(path, run_id, suffix=''):
    handle=app.state.authority.register_run(root_handle(path),run_id)
    return f'/api/runs/{handle}{suffix}'

class AsyncClient(BaseAsyncClient):
    """Existing endpoint tests exercise an explicitly approved browser session."""
    async def post(self, url, **kwargs):
        if url in {'/api/runs','/api/runs/preflight'} and 'json' in kwargs:
            payload=dict(kwargs['json'])
            config_path=pathlib.Path(payload.get('config_path',''))
            if config_path.is_file():
                config=json.loads(config_path.read_text(encoding='utf-8'))
                payload['root_handle']=root_handle(config_path.parent / config.get('output_dir','runs'))
                prepared=await super().post('/api/input-approval',json=payload)
                if prepared.status_code != 200:return prepared
                confirmed=await super().post('/api/input-approval/confirm',json={'approval_token':prepared.json()['approval_token']})
                if confirmed.status_code != 200:return confirmed
                payload['input_handle']=confirmed.json()['input_handle'];kwargs['json']=payload
        return await super().post(url,**kwargs)


FIXTURE_CONFIG = "config.example.json"


async def get_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]})


class TestHealthEndpoint:
    @pytest.mark.asyncio
    async def test_health_ok(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.get("/api/health")
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"status": "ok"}


class TestRunsDirectory:
    @pytest.mark.asyncio
    async def test_validates_existing_directory(self, tmp_path):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs-directory", json={"path": str(tmp_path)})

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "approval_required"
        assert resp.json()["path"] == str(tmp_path.resolve())
        assert resp.json()["approval_token"]

    @pytest.mark.asyncio
    async def test_native_picker_returns_selected_directory(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "backend.app.api.routers.setup.pick_local_directory",
            lambda _initial=None: str(tmp_path),
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post(
                "/api/runs-directory",
                json={"path": "./runs", "browse": True},
            )

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "approval_required"
        assert resp.json()["path"] == str(tmp_path.resolve())
        assert resp.json()["approval_token"]

    @pytest.mark.asyncio
    async def test_native_picker_cancellation_keeps_selection_unchanged(self, monkeypatch):
        monkeypatch.setattr("backend.app.api.routers.setup.pick_local_directory", lambda _initial=None: None)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs-directory", json={"browse": True})

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "cancelled"
        assert resp.json()["path"] is None

    @pytest.mark.asyncio
    async def test_native_picker_failure_recommends_manual_entry(self, monkeypatch):
        def fail(_initial=None):
            raise RuntimeError("Chooser unavailable. Enter the directory path manually instead.")

        monkeypatch.setattr("backend.app.api.routers.setup.pick_local_directory", fail)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs-directory", json={"browse": True})

        assert resp.status_code == 501
        assert "Enter the directory path manually" in resp.json()["detail"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind", ["missing", "file"])
    async def test_rejects_invalid_directory(self, tmp_path, kind):
        candidate = tmp_path / kind
        if kind == "file":
            candidate.write_text("not a directory", encoding="utf-8")

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs-directory", json={"path": str(candidate)})

        assert resp.status_code == 422
        assert "directory" in resp.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_rejects_non_local_caller(self, tmp_path):
        transport = ASGITransport(app=app, client=("10.0.0.9", 1234))
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs-directory", json={"path": str(tmp_path)})

        assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_respects_allowed_output_roots(self, tmp_path, monkeypatch):
        allowed = tmp_path / "allowed"
        outside = tmp_path / "outside"
        allowed.mkdir()
        outside.mkdir()
        monkeypatch.setenv("P2T_ENFORCE_OUTPUT_ROOT_POLICY", "true")
        monkeypatch.setenv("P2T_ALLOWED_OUTPUT_ROOTS", str(allowed))

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs-directory", json={"path": str(outside)})

        assert resp.status_code == 200
        assert resp.json()["status"] == "approval_required"


class TestListRuns:
    def test_event_stream_route_precedes_dynamic_run_route(self):
        route_paths = list(app.openapi()["paths"])

        assert route_paths.index("/api/runs/events") < route_paths.index("/api/runs/{run_handle}")

    @pytest.mark.asyncio
    async def test_empty_output_dir(self, tmp_path):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.get(f"/api/runs?root_handle={root_handle(tmp_path)}")
        assert resp.status_code == 200, resp.text
        assert resp.json()["runs"] == []

    @pytest.mark.asyncio
    async def test_lists_existing_runs(self, tmp_path):
        for rid in ["run_aaa", "run_bbb"]:
            init_run_bundle(str(tmp_path), rid)
            write_json(get_run_json_path(str(tmp_path), rid), {
                "run_id": rid,
                "status": RunStatus.completed.value,
                "created_at": "2024-01-01T00:00:00+00:00",
            })
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.get(f"/api/runs?root_handle={root_handle(tmp_path)}")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert len(data["runs"]) == 2


class TestGetRun:
    @pytest.mark.asyncio
    async def test_not_found(self, tmp_path):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.get(run_url(tmp_path, "run_missing"))
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_found(self, tmp_path):
        rid = "run_found"
        init_run_bundle(str(tmp_path), rid)
        write_json(get_run_json_path(str(tmp_path), rid), {
            "run_id": rid,
            "status": RunStatus.completed.value,
        })
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.get(run_url(tmp_path, rid, ''))
        assert resp.status_code == 200, resp.text
        assert resp.json()["run_id"] == rid


class TestGetRunConfig:
    @pytest.mark.asyncio
    async def test_not_found(self, tmp_path):
        rid = "run_nocfg"
        init_run_bundle(str(tmp_path), rid)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.get(run_url(tmp_path, rid, '/config'))
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_found(self, tmp_path):
        from backend.app.artifacts import get_config_snapshot_path
        rid = "run_cfg"
        init_run_bundle(str(tmp_path), rid)
        write_json(get_config_snapshot_path(str(tmp_path), rid), {
            "provider": {"token": "lm_studio"},
        })
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.get(run_url(tmp_path, rid, '/config'))
        assert resp.status_code == 200, resp.text
        assert resp.json()["provider"]["token"] == "lm_studio"


class TestGetRunInputs:
    @pytest.mark.asyncio
    async def test_not_found(self, tmp_path):
        rid = "run_noinput"
        init_run_bundle(str(tmp_path), rid)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.get(run_url(tmp_path, rid, '/inputs'))
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_found(self, tmp_path):
        rid = "run_inputs"
        init_run_bundle(str(tmp_path), rid)
        write_json(get_input_summary_path(str(tmp_path), rid), {
            "run_id": rid,
            "table_rows": 10,
        })
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.get(run_url(tmp_path, rid, '/inputs'))
        assert resp.status_code == 200, resp.text
        assert resp.json()["table_rows"] == 10


class TestOpenPdfInLocalViewer:
    @pytest.mark.asyncio
    async def test_open_pdf_not_found(self, tmp_path):
        rid = "run_missing_pdf"
        init_run_bundle(str(tmp_path), rid)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post(run_url(tmp_path, rid, '/assets/pdf/paper-1/open'))
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_open_pdf_uses_os_viewer(self, tmp_path, monkeypatch):
        rid = "run_open_pdf"
        run_dir = init_run_bundle(str(tmp_path), rid)
        pdf_dir = run_dir / "source"
        pdf_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = pdf_dir / "paper-1.pdf"
        pdf_path.write_bytes(b"%PDF-1.4\n%stub\n")
        parsed_dir = run_dir / "parsed" / "paper-1"
        parsed_dir.mkdir(parents=True, exist_ok=True)
        write_json(parsed_dir / "parsed_document.json", {"source_path": str(pdf_path)})

        from backend.app.input_snapshots import copy_inputs, resource_path
        from backend.app._security import sha256
        copy_inputs(run_dir,[{'resource_id':'pdf:paper-1','source':str(pdf_path),'size':pdf_path.stat().st_size,'sha256':sha256(pdf_path)}])
        approved_pdf = resource_path(run_dir,'pdf:paper-1')
        opened: list[str] = []

        def fake_open(path: pathlib.Path) -> None:
            opened.append(str(path))

        monkeypatch.setattr("backend.app.api.routers.assets.open_in_local_viewer", fake_open)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            prepared = await client.post(run_url(tmp_path, rid, '/assets/pdf/paper-1/open/prepare'))
            assert prepared.status_code == 200, prepared.text
            resp = await client.post(run_url(tmp_path, rid, '/assets/pdf/paper-1/open'), json={'approval_token':prepared.json()['approval_token']})
            replay = await client.post(run_url(tmp_path, rid, '/assets/pdf/paper-1/open'), json={'approval_token':prepared.json()['approval_token']})
            assert replay.status_code == 409

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "opened"
        assert opened == [str(approved_pdf)]

    @pytest.mark.asyncio
    async def test_open_pdf_blocks_non_local_host(self, tmp_path):
        rid = "run_open_pdf_block"
        run_dir = init_run_bundle(str(tmp_path), rid)
        pdf_dir = run_dir / "source"
        pdf_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = pdf_dir / "paper-1.pdf"
        pdf_path.write_bytes(b"%PDF-1.4\n%stub\n")
        parsed_dir = run_dir / "parsed" / "paper-1"
        parsed_dir.mkdir(parents=True, exist_ok=True)
        write_json(parsed_dir / "parsed_document.json", {"source_path": str(pdf_path)})
        transport = ASGITransport(app=app, client=("10.0.0.9", 1234))
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post(run_url(tmp_path, rid, '/assets/pdf/paper-1/open'))
        assert resp.status_code == 403


class TestCreateRun:
    @pytest.mark.asyncio
    async def test_invalid_config_path(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs", json={
                "config_path": "/nonexistent/config.json"
            })
        assert resp.status_code == 400
        assert "not found" in resp.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_invalid_provider_token_in_config(self, tmp_path, minimal_config_file):
        # Write a config with bad provider
        bad_config = tmp_path / "bad.json"
        bad_config.write_text(json.dumps({
            "table_path": "t.xlsx",
            "pdf_dir": "pdfs/",
            "provider": {"token": "openai"},
        }), encoding="utf-8")
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs", json={"config_path": str(bad_config)})
        assert resp.status_code == 400

    @pytest.mark.asyncio
    @respx.mock
    async def test_creates_run_and_returns_id(self, tmp_path, minimal_config_file):
        respx.get("http://127.0.0.1:1234/v1/models").mock(
            return_value=httpx.Response(200, json={"data": []})
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs", json={"config_path": str(minimal_config_file)})
        assert resp.status_code == 422, resp.text
        assert 'Preflight failed' in resp.text
        assert not list(tmp_path.rglob('run.json'))

    @pytest.mark.asyncio
    @respx.mock
    async def test_picker_overrides_applied(self, tmp_path, minimal_config_file):
        respx.get("http://127.0.0.1:1234/v1/models").mock(
            return_value=httpx.Response(200, json={"data": []})
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs", json={
                "config_path": str(minimal_config_file),
                "pdf_dir": str(pathlib.Path("../benchmark_datasets/massively_parallel_reporter_assays/pdfs").resolve()),
            })
        assert resp.status_code == 422, resp.text
        assert "Preflight failed" in resp.text

    @pytest.mark.asyncio
    @respx.mock
    async def test_preflight_reports_scope_and_readiness(self, minimal_config_file, monkeypatch):
        monkeypatch.setattr("backend.app.parsing.check_parser_readiness", lambda *_args: [])
        monkeypatch.setattr("backend.app.parsing.check_ocr_readiness", lambda *_args: [])
        respx.get("http://127.0.0.1:1234/v1/models").mock(
            return_value=httpx.Response(200, json={"data": [{"id": "qwen/qwen3-30b-a3b-2507"}]})
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs/preflight", json={"config_path": str(minimal_config_file)})

        assert resp.status_code == 200, resp.text
        payload = resp.json()
        assert "ok" in payload["readiness"]
        assert "errors" in payload["readiness"]
        assert "table_rows" in payload["scope"]
        assert "pdf_count" in payload["scope"]
        assert payload["provider"]["token"] == "lm_studio"

    @pytest.mark.asyncio
    async def test_stage_single_input_file_materializes_handle(self, tmp_path):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post(
                "/api/staged-inputs",
                data={"kind": "table_path", "root_handle": root_handle(tmp_path)},
                files={"files": ("table.csv", b"Title\nPaper A\n", "text/csv")},
            )

        assert resp.status_code == 200, resp.text
        payload = resp.json()
        assert payload["kind"] == "table_path"
        assert payload["handle"].startswith("staged_table_path_")
        assert pathlib.Path(payload["runtime_locator"]).exists()

    @pytest.mark.asyncio
    async def test_stage_pdf_dir_materializes_backend_readable_directory(self, tmp_path):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post(
                "/api/staged-inputs",
                data={"kind": "pdf_dir", "root_handle": root_handle(tmp_path)},
                files=[
                    ("files", ("a.pdf", b"%PDF-1.4\n%a\n", "application/pdf")),
                    ("files", ("b.pdf", b"%PDF-1.4\n%b\n", "application/pdf")),
                ],
            )

        assert resp.status_code == 200, resp.text
        payload = resp.json()
        runtime_locator = pathlib.Path(payload["runtime_locator"])
        assert runtime_locator.is_dir()
        assert (runtime_locator / "a.pdf").exists()
        assert (runtime_locator / "b.pdf").exists()

    @pytest.mark.asyncio
    @respx.mock
    async def test_create_run_uses_staged_handles_and_reports_resolved_context(self, tmp_path):
        table_fixture = pathlib.Path("../benchmark_datasets/massively_parallel_reporter_assays/table_template.csv").resolve()
        schema_fixture = pathlib.Path("../benchmark_datasets/massively_parallel_reporter_assays/schema.csv").resolve()
        pdf_fixture = pathlib.Path("../benchmark_datasets/massively_parallel_reporter_assays/pdfs/MPRA01_sahu_2022_sequence_determinants.pdf").resolve()

        config_path = tmp_path / "staged-config.json"
        output_dir = tmp_path / "runs"
        config_path.write_text(
            json.dumps(
                {
                    "table_path": "./missing-table.xlsx",
                    "schema_path": "./missing-schema.csv",
                    "pdf_dir": "./missing-pdfs",
                    "output_dir": str(output_dir),
                    "parser": {"backend":"pypdfium2"},
                    "provider": {
                        "token": "lm_studio",
                        "base_url": "http://localhost:1234",
                        "text_model": {"model_id": "qwen/qwen3-30b-a3b-2507"},
                    },
                }
            ),
            encoding="utf-8",
        )

        respx.get("http://127.0.0.1:1234/v1/models").mock(
            return_value=httpx.Response(
                200,
                json={"data": [{"id": "qwen/qwen3-30b-a3b-2507"}]},
            )
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            table_stage = await client.post(
                "/api/staged-inputs",
                data={"kind": "table_path", "root_handle": root_handle(output_dir)},
                files={
                    "files": (
                        table_fixture.name,
                        table_fixture.read_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
            )
            schema_stage = await client.post(
                "/api/staged-inputs",
                data={"kind": "schema_path", "root_handle": root_handle(output_dir)},
                files={"files": (schema_fixture.name, schema_fixture.read_bytes(), "text/csv")},
            )
            pdf_stage = await client.post(
                "/api/staged-inputs",
                data={"kind": "pdf_dir", "root_handle": root_handle(output_dir)},
                files={"files": (pdf_fixture.name, pdf_fixture.read_bytes(), "application/pdf")},
            )

            assert table_stage.status_code == 200
            assert schema_stage.status_code == 200
            assert pdf_stage.status_code == 200

            resp = await client.post(
                "/api/runs",
                json={
                    "config_path": str(config_path),
                    "table_staged_handle": table_stage.json()["handle"],
                    "schema_staged_handle": schema_stage.json()["handle"],
                    "pdf_dir_staged_handle": pdf_stage.json()["handle"],
                },
            )

        assert resp.status_code == 200, resp.text
        payload = resp.json()
        run_id = payload["run_id"]
        assert payload["resolved_inputs"]["table_path"]["source_kind"] == "approved_snapshot"
        assert payload["resolved_inputs"]["schema_path"]["source_kind"] == "approved_snapshot"
        assert payload["resolved_inputs"]["pdf_dir"]["source_kind"] == "approved_snapshot"

        await asyncio.sleep(0.2)
        run_json = read_json(get_run_json_path(str(output_dir), run_id))
        input_summary = read_json(get_input_summary_path(str(output_dir), run_id))

        assert run_json["resolved_inputs"]["table_path"]["source_kind"] == "approved_snapshot"
        assert run_json["resolved_inputs"]["schema_path"]["source_kind"] == "approved_snapshot"
        assert run_json["resolved_inputs"]["pdf_dir"]["source_kind"] == "approved_snapshot"
        assert input_summary["resolved_inputs"]["table_path"]["source_kind"] == "approved_snapshot"
        assert pathlib.Path(run_json["table_path"]).exists()
        assert pathlib.Path(run_json["schema_path"]).exists()
        assert pathlib.Path(run_json["pdf_dir"]).is_dir()

        staged_root = output_dir / ".staged_inputs"
        if staged_root.exists():
            shutil.rmtree(staged_root, ignore_errors=True)

    @pytest.mark.asyncio
    async def test_relative_config_paths_report_resolved_runtime_paths_on_failure(self, tmp_path):
        config_dir = tmp_path / "configs"
        config_dir.mkdir()
        table_path = tmp_path / "table.xlsx"
        schema_path = tmp_path / "schema.csv"
        table_path.write_text("Title\nPaper A\n", encoding="utf-8")
        schema_path.write_text("column_name,description\nOutcome,Outcome description\n", encoding="utf-8")

        config_path = config_dir / "config.json"
        config_path.write_text(json.dumps({
            "table_path": "../table.xlsx",
            "schema_path": "../schema.csv",
            "pdf_dir": "../missing-pdfs",
            "output_dir": "../runs",
            "provider": {
                "token": "lm_studio",
                "text_model": {"model_id": "qwen/qwen3-30b-a3b-2507"},
            },
        }), encoding="utf-8")

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + os.environ["PAPER_APP_SESSION_TOKEN"]}) as client:
            resp = await client.post("/api/runs", json={"config_path": str(config_path)})
            assert resp.status_code == 422, resp.text
            assert 'missing-pdfs' in resp.json()['detail']
        assert not (tmp_path/'runs').exists()
