import os
import secrets
import pytest
from fastapi.testclient import TestClient
from backend.app.api.app_factory import create_app


@pytest.fixture
def secured(monkeypatch):
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("PAPER_APP_SESSION_TOKEN", token)
    monkeypatch.setenv("PAPER_APP_CORS_ORIGINS", "http://127.0.0.1:5173")
    return create_app(), token


def client(app, **kwargs):
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1234), **kwargs)


def test_startup_without_security_configuration_fails(monkeypatch):
    monkeypatch.delenv("PAPER_APP_SESSION_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="session token"): create_app()


def test_every_privileged_route_requires_session(secured):
    app, token = secured
    with client(app) as c:
        routes = app.openapi()["paths"]
        assert len(routes) > 20
        for path, operations in routes.items():
            if path == "/api/health": continue
            for method in set(operations) & {"get", "post", "put", "patch", "delete"}:
                assert c.request(method, path).status_code == 401, (method, path)
                assert c.request(method, path, headers={"Authorization":"Bearer invalid"}).status_code == 401
        assert c.get("/api/health").status_code == 200
        assert c.get("/api/health").headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("headers", [{"Origin":"null"}, {"Origin":"https://evil.example"}, {"Host":"evil.example"}, {"X-Forwarded-For":"127.0.0.1"}, {"Forwarded":"for=127.0.0.1"}])
def test_untrusted_request_context_rejected(secured, headers):
    app, token = secured
    with client(app) as c:
        assert c.get("/api/health", headers={**headers,"Authorization":"Bearer " + token}).status_code == 403


def test_actual_remote_peer_and_previous_session_rejected(secured, monkeypatch):
    app, token = secured
    with TestClient(app, base_url="http://127.0.0.1:8000", client=("192.0.2.10", 1234)) as c:
        assert c.get("/api/health", headers={"Authorization":"Bearer " + token}).status_code == 403
    monkeypatch.setenv("PAPER_APP_SESSION_TOKEN", secrets.token_urlsafe(32))
    with client(create_app()) as c:
        assert c.get("/openapi.json", headers={"Authorization":"Bearer " + token}).status_code == 401


def test_valid_session_and_preflight(secured):
    app, token = secured
    with client(app) as c:
        assert c.get("/openapi.json", headers={"Authorization":"Bearer " + token}).status_code == 200
        assert c.options("/api/runs", headers={"Origin":"http://127.0.0.1:5173", "Access-Control-Request-Method":"POST", "Access-Control-Request-Headers":"authorization,content-type"}).status_code == 200
        assert c.options("/api/runs", headers={"Origin":"null", "Access-Control-Request-Method":"POST"}).status_code == 403


def test_folder_approval_and_legacy_path_rejection(secured,tmp_path):
    app,token=secured
    external=tmp_path/'external';external.mkdir();sentinel=external/'sentinel';sentinel.write_bytes(b'unchanged')
    with client(app) as c:
        c.headers['Authorization']='Bearer '+token
        assert c.get('/api/runs',params={'output_dir':str(external)}).status_code==400
        prepared=c.post('/api/runs-directory',json={'path':str(external)}).json()
        assert prepared['status']=='approval_required' and prepared['path']==str(external)
        assert external not in app.state.authority.roots.values()
        confirmed=c.post('/api/runs-directory',json={'approval_token':prepared['approval_token']})
        assert confirmed.status_code==200
        assert c.post('/api/runs-directory',json={'approval_token':prepared['approval_token']}).status_code==409
        assert c.get('/api/runs',params={'root_handle':confirmed.json()['root_handle']}).status_code==200
        assert sentinel.read_bytes()==b'unchanged'


def test_chunked_limits_before_body_materialization(secured,monkeypatch):
    from backend.app._security import ResourceLimits
    app,token=secured;app.state.authority.limits=ResourceLimits(upload_bytes=8)
    with client(app) as c:
        response=c.post('/api/staged-inputs',content=iter([b'123456',b'789']),headers={'Authorization':'Bearer '+token,'Content-Type':'multipart/form-data; boundary=x'})
        assert response.status_code==413
        assert response.json()['detail']['code']=='resource_limit_exceeded'
        response=c.post('/api/runs-directory',content=iter([b'{}']),headers={'Authorization':'Bearer '+token})
        assert response.status_code==415


def test_identical_run_ids_and_metadata_output_redirects_are_scoped(secured,tmp_path):
    import json
    app,token=secured;registry=app.state.authority
    roots=[]
    for name in ('one','two'):
        root=tmp_path/name;run=root/'same';run.mkdir(parents=True)
        (run/'run.json').write_text(json.dumps({'run_id':'same','status':'completed','output_dir':'C:/unapproved','label':name}))
        roots.append((root,registry.register_root(root)))
    with client(app) as c:
        c.headers['Authorization']='Bearer '+token
        listings=[c.get('/api/runs',params={'root_handle':handle}).json()['runs'][0] for root,handle in roots]
        assert listings[0]['run_handle']!=listings[1]['run_handle']
        for row,(root,handle) in zip(listings,roots):
            assert row['output_dir']==str(root)
            assert c.get('/api/runs/'+row['run_handle']).json()['label']==root.name
        assert c.get('/api/runs/'+listings[0]['run_handle'],params={'root_handle':roots[1][1]}).status_code==403


def test_exception_handlers_narrow_policy_errors_and_sanitize_missing_paths(secured):
    from backend.app._security import SecurityPolicyError

    app, token = secured

    @app.get('/api/_test-policy-error')
    async def _policy_err():
        raise SecurityPolicyError('explicit policy rejection')

    @app.get('/api/_test-missing-file')
    async def _missing_file():
        raise FileNotFoundError('/secret/host/path/missing.pdf')

    with client(app) as c:
        c.headers['Authorization'] = 'Bearer ' + token
        policy_resp = c.get('/api/_test-policy-error')
        assert policy_resp.status_code == 422
        assert policy_resp.json()['detail'] == 'explicit policy rejection'

        missing_resp = c.get('/api/_test-missing-file')
        assert missing_resp.status_code == 422
        assert '/secret/host/path' not in missing_resp.text
