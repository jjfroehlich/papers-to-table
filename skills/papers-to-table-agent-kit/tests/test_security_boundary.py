import sys
import json
import shutil
import urllib.request
import urllib.error
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from path_policy import contained, publish, digest, stage_inputs, verify_resources
from build_review_package import build_review_package
from serve_review import serve
from apply_review_decisions import apply_decisions
from test_agent_kit_scripts import make_run


@pytest.mark.parametrize("value", ["../secret", "/secret", "C:/secret", "C:secret", "//server/share", "inputs/file:stream", "inputs/../secret", "inputs/NUL", "inputs/name.", "inputs\\file"])
def test_artifact_paths_rejected(tmp_path, value):
    with pytest.raises(ValueError): contained(tmp_path, value)


def test_symlink_escape_rejected(tmp_path):
    outside = tmp_path / "outside"; outside.mkdir()
    root = tmp_path / "run"; root.mkdir()
    try: (root / "link").symlink_to(outside, target_is_directory=True)
    except OSError: pytest.skip("Symlink creation unavailable on this host")
    with pytest.raises(ValueError): contained(root, "link/secret")


def test_concurrent_exports_and_exact_replacement(tmp_path):
    path = tmp_path / "table.csv"
    with ThreadPoolExecutor(max_workers=4) as pool:
        outputs = list(pool.map(lambda _: publish(path, b"new"), range(8)))
    assert len(set(outputs)) == 8
    assert all(p.read_bytes() == b"new" for p in outputs)
    with pytest.raises(ValueError): publish(path, b"bad", "0" * 64)
    publish(path, b"approved", digest(path))
    assert path.read_bytes() == b"approved"


def test_explicit_external_input_is_copied(tmp_path):
    external = tmp_path / "secret.csv"; external.write_text("private")
    root = tmp_path / "run"; root.mkdir()
    payload = {"source_table_path":str(external)}
    with pytest.raises(ValueError): stage_inputs(root, payload)
    staged = stage_inputs(root, payload, {"source_table_path":external})
    external.write_text("changed")
    assert contained(root, staged["source_table_path"]).read_text() == "private"


def built(tmp_path):
    run = make_run(tmp_path)
    build_review_package(run, with_review=True)
    return run


def request(base, path, token=None, **kwargs):
    headers = kwargs.pop("headers", {})
    if token: headers["Authorization"] = "Bearer " + token
    return urllib.request.urlopen(urllib.request.Request(base+path, headers=headers, **kwargs), timeout=5)


def test_server_ignores_artifact_code_and_snapshots_inputs(tmp_path):
    run = built(tmp_path)
    marker = '<script>window.artifactExecuted=true</script>'
    (run / "human_review/index.html").write_text(marker)
    (run / "human_review/evil.js").write_text(marker)
    server, url = serve(run, open_browser=False, quiet=True)
    base = url.split('/human_review/')[0]
    try:
        assert marker.encode() not in request(base, "/human_review/index.html").read()
        for path in ("/human_review/evil.js", "/extraction/review_input.json"):
            with pytest.raises(urllib.error.HTTPError) as error: request(base, path)
            assert error.value.code == 404
        with pytest.raises(urllib.error.HTTPError) as error: request(base, "/api/package")
        assert error.value.code == 401
        pkg = json.load(request(base, "/api/package", server.session_token))
        (run / pkg["pdfs"][0]["path"]).write_bytes(b"changed")
        assert request(base, "/api/assets/pdf/paper_a", server.session_token).read().startswith(b"%PDF-")
        with pytest.raises(urllib.error.HTTPError) as error: request(base, "/api/package", server.session_token, headers={"Origin":"null"})
        assert error.value.code == 403
    finally: server.shutdown(); server.server_close()


def test_unapproved_pdf_and_output_metadata_cannot_access_external_files(tmp_path):
    run = make_run(tmp_path)
    outside = tmp_path / "sentinel.csv"; outside.write_text("preserve")
    path = run / "extraction/review_input.json"; payload = json.loads(path.read_text())
    payload["output_table_path"] = str(outside)
    path.write_text(json.dumps(payload))
    result = build_review_package(run, with_review=True)
    assert Path(result["filled_table_path"]).parent == run / "exports"
    assert outside.read_text() == "preserve"
    package_path = run / "human_review/review_package.json"
    pkg = json.loads(package_path.read_text());pkg["pdfs"][0]["path"] = str(outside);package_path.write_text(json.dumps(pkg))
    with pytest.raises(ValueError): serve(run, open_browser=False)
    assert outside.read_text() == "preserve"


def test_decision_import_requires_matching_digest(tmp_path):
    run = built(tmp_path);path = tmp_path / "decisions.json"
    path.write_text(json.dumps({"decisions":[],"run_content_digest":"bad"}))
    with pytest.raises(ValueError, match="digest"): apply_decisions(run, decisions_path=path)


def test_migration_preserves_original_and_decisions(tmp_path):
    from migrate_run import migrate
    from apply_review_decisions import write_latest_decisions
    run = built(tmp_path)
    proposal = json.loads((run / "extraction/proposals.jsonl").read_text().splitlines()[0])
    write_latest_decisions(run, [{"proposal_id":proposal["proposal_id"], "decision":"accepted", "run_id":proposal["run_id"]}])
    before = {str(p.relative_to(run)):p.read_bytes() for p in run.rglob("*") if p.is_file()}
    destination = tmp_path / "migrated"
    migrate(run, destination, {})
    assert before == {str(p.relative_to(run)):p.read_bytes() for p in run.rglob("*") if p.is_file()}
    assert json.loads((destination / "human_review/legacy_decisions.jsonl").read_text().splitlines()[0])["decision"] == "accepted"
    package = json.loads((destination / "human_review/review_package.json").read_text())
    verify_resources(destination, package)


def test_interrupted_publish_preserves_existing(tmp_path, monkeypatch):
    import path_policy
    path = tmp_path / "table.csv"; path.write_bytes(b"original")
    def fail(*args): raise OSError("simulated interrupted flush")
    monkeypatch.setattr(path_policy.os, "fsync", fail)
    with pytest.raises(OSError): publish(path, b"replacement", digest(path))
    assert path.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [path]


def test_windows_junction_rejected(tmp_path):
    import os, subprocess
    if os.name != "nt": pytest.skip("Windows junction check")
    outside = tmp_path / "outside"; outside.mkdir()
    root = tmp_path / "run"; root.mkdir()
    link = root / "junction"
    command = "New-Item -ItemType Junction -Path '" + str(link).replace("'", "''") + "' -Target '" + str(outside).replace("'", "''") + "'"
    result = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True)
    if result.returncode: pytest.skip("Junction creation unavailable")
    try:
        with pytest.raises(ValueError): contained(root, "junction/sentinel")
    finally: link.rmdir()


def test_all_companion_routes_and_session_isolation(tmp_path):
    run = built(tmp_path)
    first, url = serve(run, open_browser=False, quiet=True)
    second, other = serve(run, open_browser=False, quiet=True)
    base = url.split('/human_review/')[0]
    routes = [('/api/package',None),('/api/decisions',None),('/api/proposals',None),('/api/proposals/id',None),('/api/review-table',None),('/api/progress-review',None),('/api/assets/pdf/paper_a',None),('/api/downloads/id',None),('/api/export-target',None),('/api/decisions',b'{}'),('/api/export',b'{}')]
    try:
        for path, body in routes:
            for token in (None, 'invalid', second.session_token):
                with pytest.raises(urllib.error.HTTPError) as error: request(base, path, token, data=body)
                assert error.value.code == 401
            for headers in ({'Host':'evil.example'}, {'Origin':'null'}, {'Origin':'https://evil.example'}, {'X-Forwarded-For':'127.0.0.1'}, {'Forwarded':'for=127.0.0.1'}):
                with pytest.raises(urllib.error.HTTPError) as error: request(base, path, first.session_token, headers=headers, data=body)
                assert error.value.code == 403
    finally:
        first.shutdown();first.server_close();second.shutdown();second.server_close()


def test_script_strings_remain_data_and_invalid_build_preserves_authoring(tmp_path):
    run = make_run(tmp_path)
    path = run / "extraction/review_input.json"
    payload = json.loads(path.read_text())
    marker = '</script><script>window.injected=true</script>'
    payload['rows'][0]['values']['Title'] = marker
    path.write_text(json.dumps(payload))
    build_review_package(run, with_review=True)
    html = (run / "human_review/index.html").read_text(encoding='utf-8')
    assert marker not in html
    assert '\\u003c/script>' in html
    payload = json.loads(path.read_text()); payload['extraction_mode'] = 'invalid'
    path.write_text(json.dumps(payload)); original = path.read_bytes()
    with pytest.raises(ValueError): build_review_package(run, with_review=True)
    assert path.read_bytes() == original


def test_companion_actual_remote_peer_rejected(tmp_path):
    from serve_review import make_handler
    from types import SimpleNamespace
    from email.message import Message
    handler = object.__new__(make_handler(tmp_path))
    handler.server = SimpleNamespace(session_host='127.0.0.1:8000', session_token='x'*43)
    handler.client_address = ('192.0.2.10',1234)
    handler.headers = Message()
    handler.headers['Host'] = '127.0.0.1:8000'
    handler.headers['Authorization'] = 'Bearer ' + 'x'*43
    statuses = []
    handler._send_text = lambda status, message: statuses.append(status)
    assert not handler._authorized()
    assert statuses == [403]


def test_equivalent_rebuild_preserves_bound_decisions(tmp_path):
    from apply_review_decisions import write_latest_decisions
    run=built(tmp_path)
    path=run/'human_review/review_package.json';before=json.loads(path.read_text())
    proposal=before['proposals'][0]
    write_latest_decisions(run,[{'proposal_id':proposal['proposal_id'],'decision':'accepted','run_id':before['run_id']}])
    saved=(run/'human_review/decisions.jsonl').read_bytes()
    build_review_package(run,with_review=True)
    after=json.loads(path.read_text())
    assert after['run_content_digest']==before['run_content_digest']
    assert (run/'human_review/decisions.jsonl').read_bytes()==saved
    assert write_latest_decisions(run,[])[0]['run_content_digest']==after['run_content_digest']


def test_unbound_decisions_remain_provenance(tmp_path):
    from apply_review_decisions import write_latest_decisions
    run=built(tmp_path);package=json.loads((run/'human_review/review_package.json').read_text())
    row={'proposal_id':package['proposals'][0]['proposal_id'],'decision':'accepted','run_id':package['run_id']}
    path=run/'human_review/decisions.jsonl';path.write_text(json.dumps(row)+'\n')
    assert write_latest_decisions(run,[])==[]
    assert 'run_content_digest' not in json.loads(path.read_text())


def test_missing_or_duplicate_manifest_entries_rejected(tmp_path):
    run=built(tmp_path);package=json.loads((run/'human_review/review_package.json').read_text())
    missing=dict(package,resources=[])
    with pytest.raises(ValueError,match='Incomplete'):verify_resources(run,missing)
    duplicate=dict(package,resources=package['resources']+[package['resources'][0]])
    with pytest.raises(ValueError,match='Duplicate'):verify_resources(run,duplicate)


def test_same_server_sessions_conflict_and_explicit_refresh(tmp_path):
    run=built(tmp_path);server,url=serve(run,open_browser=False,quiet=True)
    base=url.split('/human_review/')[0]
    try:
        response=request(base,'/api/package',server.session_token)
        revision=response.headers['X-Decision-Revision'];package=json.load(response)
        proposal=package['proposals'][0]['proposal_id']
        headers={'Content-Type':'application/json','If-Match':revision}
        payload=json.dumps({'decision':'accepted'}).encode()
        with request(base,'/api/proposals/'+proposal+'/decision',server.session_token,method='POST',data=payload,headers=headers) as saved:
            assert saved.status==200
        before=(run/'human_review/decisions.jsonl').read_bytes()
        with pytest.raises(urllib.error.HTTPError) as conflict:
            request(base,'/api/proposals/'+proposal+'/decision',server.session_token,method='POST',data=payload,headers=headers)
        assert conflict.value.code==409
        assert (run/'human_review/decisions.jsonl').read_bytes()==before
        with request(base,'/api/session/refresh',server.session_token,method='POST') as refreshed:assert refreshed.status==200
        with request(base,'/api/package',server.session_token) as current:assert current.headers['X-Decision-Revision']!=revision
    finally:server.shutdown();server.server_close()


@pytest.mark.parametrize("row_digest", [None, "0" * 64])
def test_matching_envelope_cannot_rebind_legacy_or_stale_decision(tmp_path, row_digest):
    run = built(tmp_path)
    package = json.loads((run / "human_review/review_package.json").read_text())
    proposal = json.loads((run / "extraction/proposals.jsonl").read_text().splitlines()[0])
    row = {"proposal_id": proposal["proposal_id"], "decision": "accepted"}
    if row_digest is not None:
        row["run_content_digest"] = row_digest
    path = tmp_path / "decisions.json"
    path.write_text(json.dumps({"run_content_digest": package["run_content_digest"], "decisions": [row]}))
    original = path.read_bytes()
    with pytest.raises(ValueError, match="Unbound or stale"):
        apply_decisions(run, decisions_path=path)
    assert path.read_bytes() == original
