from __future__ import annotations
from fastapi import Depends
from ..authority import approved_root, approved_run

from fastapi import APIRouter, HTTPException, Request

from ...artifacts import get_config_snapshot_path, get_input_summary_path, get_run_dir, get_run_json_path, get_run_summary_path, list_run_ids, read_json, write_json
from ...review import compute_reviewer_summary, get_progress, get_progress_for_review, recompute_summaries
from ...run_executor import get_run_executor
from ...schemas import RunStatus
from ..common import validate_output_dir_access

router = APIRouter()
_ACTIVE_STATUSES = {RunStatus.created.value, RunStatus.validating.value, RunStatus.running.value}


async def _reconcile_stale_active_run(run_data: dict, run_json_path, run_id: str) -> dict:
    if run_data.get("status") not in _ACTIVE_STATUSES:
        return run_data
    if await get_run_executor().is_active(run_id, str(run_json_path.parent.parent)):
        return run_data
    updated = dict(run_data)
    updated["status"] = RunStatus.interrupted.value
    updated["stale_active_run"] = True
    updated["interruption_reason"] = "backend_restart_or_process_loss"
    write_json(run_json_path, updated)
    return updated


def _export_age(data, run_dir):
    last = data.get('last_export')
    if last and last.get('decision_revision'):
        from ..._security import sha256
        from ...decision_binding import content_digest
        path = run_dir / 'review/decisions.jsonl'
        last['predates_review'] = last['decision_revision'] != (sha256(path) if path.exists() else 'initial') or last.get('content_digest') != content_digest(run_dir)
    return data


@router.get('/api/runs')
async def list_runs(*, request: Request, output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    try:
        run_ids = list_run_ids(output_dir)
    except Exception:
        return {'runs': []}
    runs = []
    for run_id in run_ids:
        try:
            run_json_path = get_run_json_path(output_dir, run_id)
            run_data = read_json(run_json_path)
            if run_data.get("run_id") != run_id: continue
            runs.append(_export_age(await _reconcile_stale_active_run(run_data, run_json_path, run_id), run_json_path.parent))
        except Exception:
            pass
    runs.sort(key=lambda item: item.get('created_at', ''), reverse=True)
    registry = request.app.state.authority
    root_handle = registry.register_root(output_dir)
    for run in runs:
        run['output_dir'] = str(registry.root(root_handle))
        run['root_handle'] = root_handle
        run['run_handle'] = registry.register_run(root_handle, run['run_id'])
    return {'runs': runs, 'root_handle':root_handle}


@router.get('/api/runs/{run_handle}')
async def get_run(*, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    path = get_run_json_path(output_dir, run_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    data=await _reconcile_stale_active_run(read_json(path), path, run_id)
    _export_age(data, path.parent)
    data.update(run_id=run_id,output_dir=output_dir)
    return data


@router.get('/api/runs/{run_handle}/config')
async def get_run_config(*, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    path = get_config_snapshot_path(output_dir, run_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail='Config snapshot not found')
    return read_json(path)


@router.get('/api/runs/{run_handle}/inputs')
async def get_run_inputs(*, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    path = get_input_summary_path(output_dir, run_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail='Input summary not found')
    return read_json(path)


@router.get('/api/runs/{run_handle}/summary')
async def get_run_summary(*, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    path = get_run_summary_path(output_dir, run_id)
    if not path.exists():
        return await get_run(run_id=run_id, output_dir=output_dir)
    return read_json(path)


@router.get('/api/runs/{run_handle}/progress')
async def get_run_progress(*, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    return {'run_id': run_id, **get_progress(run_dir)}


@router.get('/api/runs/{run_handle}/progress-review')
async def get_run_review_progress(*, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    return {'run_id': run_id, **get_progress_for_review(run_dir)}


@router.post('/api/runs/{run_handle}/abort')
async def abort_run_endpoint(*, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    run_data = read_json(run_dir / 'run.json')
    if run_data.get('status') not in {RunStatus.created.value, RunStatus.validating.value, RunStatus.running.value}:
        raise HTTPException(status_code=409, detail=f'Run is not active: {run_id}')
    cancelled = await get_run_executor().abort(run_id, output_dir)
    if not cancelled:
        run_data["status"] = RunStatus.interrupted.value
        run_data["stale_active_run"] = True
        run_data["interruption_reason"] = "abort_requested_after_backend_restart"
        write_json(run_dir / "run.json", run_data)
        return {'run_id': run_id, 'status': 'interrupted', 'reason': run_data["interruption_reason"]}
    return {'run_id': run_id, 'status': 'interrupting'}


@router.get('/api/runs/{run_handle}/reviewer-summary')
async def get_reviewer_summary_endpoint(*, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    return compute_reviewer_summary(run_dir, run_id).model_dump()


@router.post('/api/runs/{run_handle}/summaries/recompute')
async def recompute_run_summaries(*, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    try:
        return recompute_summaries(run_dir, run_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post('/api/runs/{run_handle}/rerun')
async def rerun_selected(request: dict, run_id: str = Depends(approved_run), output_dir: str = Depends(approved_root)):
    from ...rerun import prepare_rerun
    from ...run_executor import get_run_executor
    from ..authority import registry_context
    try:
        child_id, config, lineage = await prepare_rerun(get_run_dir(output_dir, run_id), output_dir, request, registry_context.get().limits)
        get_run_executor().launch(child_id, config, None, output_dir)
        registry = registry_context.get()
        root = registry.register_root(output_dir)
        return {'run_id': child_id, 'status': 'created', 'root_handle': root,
            'run_handle': registry.register_run(root, child_id), 'lineage': lineage}
    except ValueError as exc:
        raise HTTPException(422, str(exc))
