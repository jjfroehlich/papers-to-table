"""Action atomicity, undo and scoped rerun regression tests."""
from pathlib import Path
import pytest
from .test_batch4 import _make_run, _make_proposal
from backend.app.review import (record_review_decision, bulk_accept_proposals, bulk_decide_proposals,
    undo_review_action, get_latest_decision, get_export_candidates, load_all_decisions)
from backend.app.schemas import ReviewDecision


def fixture_run(tmp_path):
    run, rid = _make_run(tmp_path)
    proposals = [_make_proposal(run, rid, 'paper', 'row', name) for name in ['A', 'B']]
    return run, rid, proposals


def test_bulk_undo_restores_pending_and_preserves_audit(tmp_path):
    run, rid, proposals = fixture_run(tmp_path)
    saved = bulk_accept_proposals(run, rid, [p.proposal_id for p in proposals])
    assert len({r.action_id for r in saved}) == 1
    undo_review_action(run, saved[0].action_id)
    assert all(get_latest_decision(run, p.proposal_id) is None for p in proposals)
    assert get_export_candidates(run) == []
    assert len(load_all_decisions(run)) == 4
    assert all(r.undo_of == saved[0].action_id for r in load_all_decisions(run)[2:])


def test_undo_restores_previous_edit(tmp_path):
    run, rid, proposals = fixture_run(tmp_path)
    p = proposals[0]
    record_review_decision(run, proposal_id=p.proposal_id, cell_id=p.cell_id, run_id=rid,
        decision=ReviewDecision.accepted_with_edit, edited_value='corrected')
    saved, skipped = bulk_decide_proposals(run, rid, [p.proposal_id], ReviewDecision.rejected, replace_existing=True)
    undo_review_action(run, saved[0].action_id)
    assert get_latest_decision(run, p.proposal_id).edited_value == 'corrected'
    assert get_export_candidates(run)[0]['export_value'] == 'corrected'


def test_stale_undo_changes_nothing(tmp_path):
    run, rid, proposals = fixture_run(tmp_path)
    first = bulk_accept_proposals(run, rid, [proposals[0].proposal_id])
    bulk_accept_proposals(run, rid, [proposals[1].proposal_id])
    before = (run / 'review/decisions.jsonl').read_bytes()
    with pytest.raises(ValueError, match='latest action'):
        undo_review_action(run, first[0].action_id)
    assert (run / 'review/decisions.jsonl').read_bytes() == before


def test_failed_batch_publication_is_atomic(tmp_path, monkeypatch):
    run, rid, proposals = fixture_run(tmp_path)
    from backend.app import _security
    original = _security._atomic_bytes
    def fail(path, payload):
        if str(path).endswith('decisions.jsonl'): raise OSError('simulated interrupted publication')
        return original(path, payload)
    monkeypatch.setattr(_security, '_atomic_bytes', fail)
    with pytest.raises(OSError): bulk_accept_proposals(run, rid, [p.proposal_id for p in proposals])
    assert all(get_latest_decision(run, p.proposal_id) is None for p in proposals)
    assert not (run / 'review/.decision-lock').exists()


@pytest.mark.asyncio
async def test_rerun_preserves_parent_and_limits_targets(tmp_path, monkeypatch):
    from ..e2e.demo_stack import prepare_demo_runtime
    from backend.app import rerun
    from backend.app.config.readiness import ReadinessResult
    from backend.app.input_snapshots import resource_path
    from backend.app.ingest import load_table, get_eligible_cells, load_schema
    from backend.app.artifacts import read_json
    from backend.app.review import list_proposals
    from backend.app._security import sha256
    runtime = prepare_demo_runtime(tmp_path, Path(__file__).resolve().parents[2])
    parent = runtime.runs_dir / runtime.run_ids.review
    proposals = list_proposals(parent)
    first, second = proposals[:2]
    record_review_decision(parent, proposal_id=first['proposal_id'], cell_id=first['cell_id'], run_id=parent.name,
        decision=ReviewDecision.accepted_with_edit, edited_value='reviewed value')
    before = {p.relative_to(parent).as_posix(): sha256(p) for p in parent.rglob('*') if p.is_file()}
    async def ready(config): return ReadinessResult()
    monkeypatch.setattr(rerun, 'check_readiness', ready)
    child_id, config, lineage = await rerun.prepare_rerun(parent, str(runtime.runs_dir), {'proposal_ids': [second['proposal_id']]})
    child = runtime.runs_dir / child_id
    assert config.selective_rerun['targets'] == [{'row_id': second['row_id'], 'column_name': second['column_name'], 'pdf_id': second['pdf_id']}]
    assert lineage['inherited_accepted_count'] == 1
    table = load_table(str(resource_path(child, 'table_path')))
    assert 'reviewed value' in table[first['column_name']].tolist()
    assert len(table) == len(load_table(str(resource_path(parent, 'table_path'))))
    assert {p.relative_to(parent).as_posix(): sha256(p) for p in parent.rglob('*') if p.is_file()} == before
    assert read_json(child / 'lineage.json')['parent_run_id'] == parent.name
    with pytest.raises(ValueError, match='pending or rejected'):
        await rerun.prepare_rerun(parent, str(runtime.runs_dir), {'proposal_ids': [first['proposal_id']]})
    import json
    override_schema = tmp_path / 'incompatible-schema.csv'
    override_schema.write_text('column_name,description,field_type\nUnrelated,An unrelated target field,text\n', encoding='utf-8')
    override = read_json(parent / 'config.snapshot.json')
    override['schema_path'] = str(override_schema)
    override_path = tmp_path / 'override.json'
    override_path.write_text(json.dumps(override), encoding='utf-8')
    with pytest.raises(ValueError, match='incompatible target'):
        await rerun.prepare_rerun(parent, str(runtime.runs_dir), {'proposal_ids': [second['proposal_id']], 'config_path': str(override_path)})
    source = resource_path(parent, 'pdf:' + second['pdf_id'])
    source.write_bytes(source.read_bytes() + b'changed')
    with pytest.raises(ValueError, match='snapshot changed'):
        await rerun.prepare_rerun(parent, str(runtime.runs_dir), {'proposal_ids': [second['proposal_id']]})



def test_linked_row_identity_survives_title_edit(tmp_path):
    from backend.app.artifacts import write_json
    from backend.app.ids import row_id_for_run
    from backend.app.review_lookup import build_review_lookup_from_dataframe
    import pandas as pd
    write_json(tmp_path / 'lineage.json', {'row_ids': {'0': 'row_parent'}})
    frame = pd.DataFrame([{'Title': 'Corrected title', 'Authors': 'Author', 'Publication Year': '2026', 'Species': ''}])
    lookup = build_review_lookup_from_dataframe(run_id='child', table_path='baseline.csv', schema_path=None,
        dataframe=frame, schema=[], match_results=[], run_dir=tmp_path)
    assert lookup['rows_by_index']['0'] == 'row_parent'
    assert row_id_for_run(tmp_path, 0, 'Corrected title') == 'row_parent'
    with pytest.raises(ValueError, match='identity'):
        row_id_for_run(tmp_path, 1, 'Unselected row')


def test_unknown_decision_fails_clearly(tmp_path):
    import json
    run, _, _ = fixture_run(tmp_path)
    path = run / 'review/decisions.jsonl'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({'decision': 'future_unsupported'}) + '\n', encoding='utf-8')
    with pytest.raises(ValueError, match='Unsupported review decision'):
        load_all_decisions(run)


@pytest.mark.asyncio
async def test_preview_export_undo_revision_and_immutable_workbook(tmp_path):
    from ..e2e.demo_stack import prepare_demo_runtime
    from .test_api import get_client, run_url
    from backend.app.review import list_proposals
    from backend.app.artifacts import read_json
    runtime = prepare_demo_runtime(tmp_path, Path(__file__).resolve().parents[2])
    parent = runtime.runs_dir / runtime.run_ids.review
    proposal = list_proposals(parent)[0]
    url = run_url(runtime.runs_dir, parent.name)
    async with await get_client() as client:
        initial = await client.get(url + '/export-preview')
        assert initial.status_code == 200, initial.text
        saved = await client.post(url + '/proposals/' + proposal['proposal_id'] + '/decision',
            json={'decision': 'accepted'}, headers={'If-Match': initial.headers['x-decision-revision']})
        assert saved.status_code == 200, saved.text
        stale = await client.post(url + '/export', headers={'If-Match': initial.headers['x-decision-revision']})
        assert stale.status_code == 409
        preview = await client.get(url + '/export-preview')
        assert len(preview.json()['changes']) == 1
        exported = await client.post(url + '/export', headers={'If-Match': preview.headers['x-decision-revision']})
        assert exported.status_code == 200, exported.text
        workbook = Path(exported.json()['workbook_path'])
        original = workbook.read_bytes()
        audit = read_json(Path(exported.json()['audit_log_path']))
        assert len(audit['entries']) == len(preview.json()['changes'])
        undone = await client.post(url + '/proposals/undo', json={'action_id': saved.json()['action_id']},
            headers={'If-Match': exported.headers['x-decision-revision']})
        assert undone.status_code == 200, undone.text
        assert workbook.read_bytes() == original
        assert (await client.get(url + '/export-preview')).json()['changes'] == []
        assert (await client.get(url)).json()['last_export']['predates_review'] is True
