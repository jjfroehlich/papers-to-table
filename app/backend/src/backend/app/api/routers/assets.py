from __future__ import annotations
from fastapi import Depends
from ..authority import approved_root, approved_run
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from ...artifacts import get_run_dir
from ...review import get_evidence_asset_metadata, get_figure_crop_path, get_page_image_path, get_pdf_asset_path
from ..common import ensure_local_host_action_allowed, open_in_local_viewer, validate_output_dir_access
from ..models import OpenPdfResponse

router = APIRouter()


@router.get('/api/runs/{run_handle}/assets/pdf/{pdf_id}')
async def serve_pdf(*, run_id: str = Depends(approved_run), pdf_id: str, output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    pdf_path = get_pdf_asset_path(run_dir, pdf_id)
    if pdf_path is None or not pdf_path.exists():
        raise HTTPException(status_code=404, detail=f'PDF not found for pdf_id={pdf_id}')
    return FileResponse(str(pdf_path), media_type='application/pdf')


@router.post('/api/runs/{run_handle}/assets/pdf/{pdf_id}/open/prepare')
async def prepare_pdf_open(*, run_id: str = Depends(approved_run), pdf_id: str, request: Request, output_dir: str = Depends(approved_root)):
    from ..._security import sha256
    path = get_pdf_asset_path(get_run_dir(output_dir,run_id),pdf_id)
    with path.open('rb') as stream:
        if stream.read(5)!=b'%PDF-' or path.suffix.lower()!='.pdf':raise HTTPException(422,'Native opening requires an approved PDF')
    token=request.app.state.authority.prepare('native_open',{'path':str(path),'sha256':sha256(path),'run_id':run_id,'pdf_id':pdf_id})
    return {'approval_token':token,'path':str(path)}

@router.post('/api/runs/{run_handle}/assets/pdf/{pdf_id}/open', response_model=OpenPdfResponse)
async def open_pdf_in_local_viewer(*, run_id: str = Depends(approved_run), pdf_id: str, request: Request, payload: dict, output_dir: str = Depends(approved_root)):
    from ..._security import sha256
    approved=request.app.state.authority.consume(payload.get('approval_token'),'native_open')
    path=get_pdf_asset_path(get_run_dir(output_dir,run_id),pdf_id)
    if approved != {'path':str(path),'sha256':sha256(path),'run_id':run_id,'pdf_id':pdf_id}:raise HTTPException(409,'Approved native-open target changed')
    open_in_local_viewer(path)
    from ...artifacts import append_jsonl
    from datetime import datetime, timezone
    append_jsonl(get_run_dir(output_dir,run_id)/'review/native_actions.jsonl', {
        'action':'open_pdf', 'server_session_id':request.app.state.authority.session_id,
        'resource_id':'pdf:'+pdf_id, 'sha256':approved['sha256'], 'at':datetime.now(timezone.utc).isoformat()})
    return OpenPdfResponse(run_id=run_id,pdf_id=pdf_id,status='opened',path=str(path))


@router.get('/api/runs/{run_handle}/assets/pages/{pdf_id}/{page}')
async def serve_page_image(*, run_id: str = Depends(approved_run), pdf_id: str, page: int, output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    image_path = get_page_image_path(run_dir, pdf_id, page)
    if image_path is None:
        raise HTTPException(status_code=404, detail=f'Page image not found for pdf_id={pdf_id} page={page}')
    return FileResponse(str(image_path), media_type='image/png')


@router.get('/api/runs/{run_handle}/assets/figures/{pdf_id}/{figure_id}')
async def serve_figure_crop(*, run_id: str = Depends(approved_run), pdf_id: str, figure_id: str, output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    crop_path = get_figure_crop_path(run_dir, pdf_id, figure_id)
    if crop_path is None:
        raise HTTPException(status_code=404, detail=f'Figure crop not found for pdf_id={pdf_id} figure_id={figure_id}')
    return FileResponse(str(crop_path), media_type='image/png')


@router.get('/api/runs/{run_handle}/assets/evidence/{evidence_id}')
async def get_evidence_metadata(*, run_id: str = Depends(approved_run), evidence_id: str, output_dir: str = Depends(approved_root)):
    validate_output_dir_access(output_dir)
    run_dir = get_run_dir(output_dir, run_id)
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f'Run not found: {run_id}')
    metadata = get_evidence_asset_metadata(run_dir, evidence_id)
    if metadata is None:
        raise HTTPException(status_code=404, detail=f'Evidence not found: {evidence_id}')
    return metadata
