from __future__ import annotations

import asyncio
import pathlib
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from ...config import apply_overrides, check_readiness, load_config
from ..._security import no_links
from ...input_snapshots import selected_inputs, copy_inputs
from ..authority import registry_context
from ...ids import generate_run_id
from ...ingest import load_schema, load_table
from ...run_executor import get_run_executor
from ...schemas import RunStatus
from ..common import (
    ensure_local_host_action_allowed,
    load_staged_input_metadata,
    materialize_staged_input_files,
    pick_local_directory,
    resolve_path_like,
    validate_runs_directory,
)
from ..models import (
    CreateRunRequest,
    CreateRunResponse,
    RunPreflightRequest,
    RunsDirectoryRequest,
    RunsDirectoryResponse,
    StagedInputResponse,
)

router = APIRouter()


@router.post('/api/runs-directory', response_model=RunsDirectoryResponse)
async def resolve_runs_directory(payload: RunsDirectoryRequest, request: Request):
    ensure_local_host_action_allowed(request.client.host if request.client else None)

    registry = request.app.state.authority
    if payload.approval_token:
        selected = no_links(registry.consume(payload.approval_token, 'root')).resolve()
        return RunsDirectoryResponse(status='selected', path=str(selected), root_handle=registry.register_root(selected))
    selected_path = payload.path
    if payload.browse:
        try:
            selected_path = await asyncio.to_thread(pick_local_directory, payload.path)
        except RuntimeError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        if not selected_path:
            return RunsDirectoryResponse(status='cancelled', path=None)
    elif not selected_path or not selected_path.strip():
        raise HTTPException(status_code=422, detail='A runs directory path is required.')

    validated = no_links(selected_path).resolve()
    if not validated.is_dir(): raise HTTPException(422, "Select an existing directory")
    token = registry.prepare('root', str(validated))
    return RunsDirectoryResponse(status='approval_required', path=str(validated), approval_token=token)


@router.post('/api/staged-inputs', response_model=StagedInputResponse)
async def stage_input_files(
    kind: str = Form(...),
    root_handle: str = Form(...),
    request: Request = None,
    files: list[UploadFile] = File(...),
):
    output_dir = str(request.app.state.authority.root(root_handle))
    metadata = await materialize_staged_input_files(kind=kind, output_dir=output_dir, files=files)
    return StagedInputResponse(
        handle=metadata['handle'],
        kind=metadata['kind'],
        logical_source=metadata['logical_source'],
        runtime_locator=metadata['runtime_locator'],
    )


def _resolve_preflight_config(request: RunPreflightRequest):
    try:
        config = load_config(request.config_path)
    except FileNotFoundError:
        raise HTTPException(status_code=400, detail=f'Config file not found: {request.config_path}')
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f'Config error: {exc}')

    config_base_dir = pathlib.Path(request.config_path).resolve().parent
    if request.output_dir:
        raise HTTPException(400, "Path-based output overrides were removed; approve a folder and use root_handle")
    registry = registry_context.get()
    config = apply_overrides(config, {'output_dir':str(registry.root(request.root_handle))}, base_dir=str(config_base_dir))
    config = config.model_copy(update={'resource_limits':registry.limits})
    resolved_inputs: dict[str, Any] = {
        'table_path': {
            'source_kind': 'config',
            'logical_source': config.table_path,
            'runtime_locator': config.table_path,
        },
        'schema_path': {
            'source_kind': 'config',
            'logical_source': config.schema_path,
            'runtime_locator': config.schema_path,
        },
        'pdf_dir': {
            'source_kind': 'config',
            'logical_source': config.pdf_dir,
            'runtime_locator': config.pdf_dir,
        },
        'output_dir': {
            'source_kind': 'path_override' if request.output_dir else 'config',
            'logical_source': request.output_dir or config.output_dir,
            'runtime_locator': config.output_dir,
        },
    }

    for key, path_value, staged_handle in (
        ('table_path', request.table_path, request.table_staged_handle),
        ('schema_path', request.schema_path, request.schema_staged_handle),
        ('pdf_dir', request.pdf_dir, request.pdf_dir_staged_handle),
    ):
        if path_value and staged_handle:
            raise HTTPException(
                status_code=422,
                detail=f"Provide either {key} or {key.replace('_path', '')}_staged_handle, not both.",
            )

    overrides = {}
    for key, path_value, staged_handle in (
        ('table_path', request.table_path, request.table_staged_handle),
        ('schema_path', request.schema_path, request.schema_staged_handle),
        ('pdf_dir', request.pdf_dir, request.pdf_dir_staged_handle),
    ):
        if staged_handle:
            meta = load_staged_input_metadata(config.output_dir, staged_handle, key)
            overrides[key] = meta['runtime_locator']
            resolved_inputs[key] = {
                'source_kind': 'staged_handle',
                'staged_handle': staged_handle,
                'logical_source': meta.get('logical_source'),
                'runtime_locator': meta['runtime_locator'],
            }
        elif path_value:
            runtime_locator = resolve_path_like(path_value, config_base_dir)
            overrides[key] = path_value
            resolved_inputs[key] = {
                'source_kind': 'path_override',
                'logical_source': path_value,
                'runtime_locator': runtime_locator,
            }

    if overrides:
        try:
            config = apply_overrides(config, overrides, base_dir=str(config_base_dir))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f'Override error: {exc}')

    return config, resolved_inputs


@router.post('/api/runs/preflight')
async def preflight_run(request: RunPreflightRequest):
    config, resolved_inputs = _resolve_preflight_config(request)
    _require_input_approval(request, config)
    readiness = await check_readiness(config)

    table_rows = schema_columns = pdf_count = None
    scope_warnings: list[str] = []
    input_errors: list[str] = []
    preview = {'rows': [], 'columns': [], 'fields': []}
    blank_count = populated_count = 0
    try:
        from ...ingest import REQUIRED_METADATA_COLS, validate_metadata_columns, validate_schema_columns
        table = load_table(config.table_path, limits=config.resource_limits)
        fields = load_schema(config.schema_path, config.table_path, limits=config.resource_limits)
        input_errors.extend(validate_metadata_columns(table))
        input_errors.extend(validate_schema_columns(fields))
        table_rows, schema_columns = len(table), len(fields)
        preview = {'rows': table.head(10).to_dict(orient='records'), 'columns': list(table.columns), 'fields': fields}
        names = [field['column_name'] for field in fields]
        if not fields or len(set(names)) != len(names):
            input_errors.append('Schema must contain distinct target fields.')
        for field in fields:
            name = field['column_name']
            if name not in table.columns:
                input_errors.append(f'Schema field {name!r} is missing from the table.')
                continue
            if name in REQUIRED_METADATA_COLS:
                continue
            kind = field.get('field_type') or 'text'
            if kind not in {'text', 'number', 'numeric', 'categorical', 'boolean'}:
                input_errors.append(f'Unknown field type for {name}: {kind}')
            if kind == 'categorical' and not field.get('allowed_values'):
                input_errors.append(f'Categorical field {name!r} needs allowed values.')
            description = str(field.get('description') or '').strip()
            if len(description.split()) < 5:
                scope_warnings.append(f'{name}: consider describing the requested information and scope more precisely.')
            for value in table[name]:
                if not str(value).strip(): blank_count += 1
                else: populated_count += 1
        pdf_count = len([path for path in pathlib.Path(config.pdf_dir).iterdir() if path.suffix.lower() == '.pdf'])
    except Exception as exc:
        input_errors.append(f'Input validation failed: {exc}')

    registry_context.get().preflights[request.input_handle] = config.model_dump_json() if readiness.ok and not input_errors else None
    return {
        'config_path': request.config_path,
        'run_mode': 'eval' if config.eval_mode else 'verify' if config.verify_mode else 'normal',
        'output_dir': config.output_dir,
        'resolved_inputs': resolved_inputs,
        'provider': {
            'token': config.provider.token,
            'locality': config.provider.locality,
            'base_url': config.provider.base_url,
            'text_model_id': config.provider.text_model.model_id,
            'vision_model_id': config.provider.vision_model.model_id if config.provider.vision_model else None,
        },
        'scope': {
            'table_rows': table_rows,
            'schema_columns': schema_columns,
            'blank_target_cells': blank_count,
            'populated_target_cells': populated_count,
            'matching_status': 'not_checked_until_parsing',
            'pdf_count': pdf_count,
        },
        'readiness': {
            'ok': readiness.ok and not input_errors,
            'errors': readiness.errors + input_errors,
            'warnings': readiness.warnings + scope_warnings,
            'provider_mode': readiness.provider_mode,
            'provider_readiness_reason': readiness.provider_readiness_reason,
            'provider_readiness_error': readiness.provider_readiness_error,
        },
        'preview': preview,
        'what_happens_next': [
            'Validate inputs and provider readiness again at run start.',
            'Parse PDFs and resolve row matching before extraction.',
            'Generate one best proposal per eligible target cell with evidence.',
            'Open the completed run in the review workspace for explicit decisions and export.',
        ],
    }


@router.post('/api/runs', response_model=CreateRunResponse)
async def create_run(request: CreateRunRequest):
    config, resolved_inputs = _resolve_preflight_config(RunPreflightRequest.model_validate(request.model_dump()))
    records = _require_input_approval(request, config)
    prior_check = registry_context.get().preflights.get(request.input_handle)
    if prior_check is not None and prior_check != config.model_dump_json():
        raise HTTPException(409, 'Configuration changed; check inputs again before starting')
    checked = await preflight_run(RunPreflightRequest.model_validate(request.model_dump()))
    if not checked['readiness']['ok']:
        raise HTTPException(422, {'message': 'Preflight failed. Resolve the blocking issues before starting the run.', **checked['readiness']})
    readiness = await check_readiness(config)
    if not readiness.ok:
        raise HTTPException(
            status_code=422,
            detail={
                'message': 'Preflight failed. Resolve the blocking issues before starting the run.',
                'errors': readiness.errors,
                'warnings': readiness.warnings,
                'provider_mode': readiness.provider_mode,
                'provider_readiness_reason': readiness.provider_readiness_reason,
                'provider_readiness_error': readiness.provider_readiness_error,
            },
        )

    run_id = generate_run_id()
    run_dir = pathlib.Path(config.output_dir) / run_id
    copied = copy_inputs(run_dir, records)
    config = apply_overrides(config, copied, base_dir=str(run_dir))
    for key,value in copied.items():
        resolved_inputs[key] = {'source_kind':'approved_snapshot','runtime_locator':value}
    get_run_executor().launch(run_id, config, request.config_path, config.output_dir, resolved_inputs=resolved_inputs)
    registry=registry_context.get()
    root_handle=registry.register_root(config.output_dir)
    return CreateRunResponse(run_id=run_id, run_handle=registry.register_run(root_handle,run_id), root_handle=root_handle, status=RunStatus.created.value, resolved_inputs=resolved_inputs)

@router.get('/api/session')
async def session_info(request: Request):
    return request.app.state.authority.info()


def _require_input_approval(payload, config):
    registry=registry_context.get()
    records=registry.inputs.get(payload.input_handle)
    if records is None: raise HTTPException(409,"Approve the selected input files before preflight or launch")
    if records != selected_inputs(config): raise HTTPException(409,"Input selection or bytes changed; approve again")
    return records

@router.post('/api/input-approval')
async def prepare_input_approval(payload: RunPreflightRequest):
    config,_ = _resolve_preflight_config(payload)
    records=selected_inputs(config, inspect_bytes=False)
    token=registry_context.get().prepare('inputs',(config,records))
    return {'approval_token':token,'inputs':records}

@router.post('/api/input-approval/confirm')
async def confirm_input_approval(payload: dict):
    registry=registry_context.get()
    config, displayed=registry.consume(payload.get('approval_token'),'inputs')
    if selected_inputs(config, inspect_bytes=False) != displayed: raise HTTPException(409,'Input selection changed; approve again')
    records=selected_inputs(config)
    import secrets
    handle=secrets.token_urlsafe(24);registry.inputs[handle]=records
    return {'input_handle':handle}
