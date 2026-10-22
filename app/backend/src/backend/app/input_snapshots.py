"""Operator-approved immutable input copies for main-app execution/review."""
from pathlib import Path
import json, shutil
from ._security import open_read, check_output_write
from ._security import ResourceLimits, check_limit, no_links, contained, sha256, atomic_json, safe_id

def selected_inputs(config, *, inspect_bytes=True):
    limits=config.resource_limits
    records=[]; total=0
    paths=[('table_path',Path(config.table_path))]
    if config.schema_path: paths.append(('schema_path',Path(config.schema_path)))
    pdf_root=no_links(config.pdf_dir)
    for p in sorted(pdf_root.iterdir()):
        if p.suffix.lower() != '.pdf': continue
        try: identifier = safe_id(p.stem)
        except ValueError:
            import hashlib
            identifier = 'pdf_' + hashlib.sha256(p.name.encode('utf-8')).hexdigest()[:24]
        paths.append(('pdf:' + identifier, p))
    if len({key for key, _ in paths}) != len(paths): raise ValueError('Duplicate input resource IDs')
    for key,path in paths:
        path=no_links(path).resolve(); size=path.stat().st_size
        check_limit(limits,'file_bytes',size);total+=size;check_limit(limits,'input_bytes',total)
        if inspect_bytes and key.startswith('pdf:'):
            with open_read(path) as stream:
                if stream.read(5)!=b'%PDF-': raise ValueError('Expected a PDF resource')
        records.append({'resource_id':key,'source':str(path),'size':size,'sha256':sha256(path) if inspect_bytes else None})
    return records

def copy_inputs(run_dir, records):
    run_dir=no_links(run_dir); resources=[]; overrides={}
    ids=[r['resource_id'] for r in records]
    if len(ids)!=len(set(ids)): raise ValueError('Duplicate input resource IDs')
    if any(key not in ('table_path','schema_path') and not key.startswith('pdf:') for key in ids): raise ValueError('Unknown input resource ID')
    pdf_dir=contained(run_dir,'inputs/resources/pdfs');pdf_dir.mkdir(parents=True,exist_ok=True)
    for record in records:
        key=record['resource_id'];source=no_links(record['source'])
        if source.stat().st_size!=record['size'] or sha256(source)!=record['sha256']: raise ValueError('Approved inputs changed; approve again')
        if key.startswith('pdf:'): relative='inputs/resources/pdfs/'+safe_id(key[4:])+'.pdf'
        else: relative='inputs/resources/'+key+source.suffix.lower()
        target=contained(run_dir,relative)
        check_output_write(target,record['size'])
        with open_read(source) as incoming, target.open('xb') as outgoing:
            copied=0
            for chunk in iter(lambda: incoming.read(1024*1024),b''):
                copied+=len(chunk)
                if copied>record['size']:raise ValueError('Approved input grew during copying')
                outgoing.write(chunk)
        if sha256(target)!=record['sha256']: raise ValueError('Input changed during copying')
        resources.append({**record,'path':relative})
        if not key.startswith('pdf:'):overrides[key]=str(target)
    atomic_json(contained(run_dir,'inputs/resources.json'),{'version':'main-resources-v1','resources':resources})
    overrides['pdf_dir']=str(pdf_dir)
    return overrides

def resource_path(run_dir, resource_id, *, manifest_data=None):
    manifest=contained(run_dir,'inputs/resources.json')
    if not manifest.is_file(): raise ValueError('Legacy run requires explicit input migration before review/export')
    package=manifest_data if manifest_data is not None else json.loads(manifest.read_text(encoding='utf-8'))
    records=package['resources'];ids=[r['resource_id'] for r in records]
    for key in ids:
        if key.startswith('pdf:'):safe_id(key[4:])
        elif key not in ('table_path','schema_path'):raise ValueError('Unknown input resource ID')
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate input resource IDs')
    record=next((r for r in records if r['resource_id']==resource_id),None)
    if record is None:raise ValueError('Unregistered input resource: '+resource_id)
    path=contained(run_dir,record['path'])
    if not record['path'].startswith('inputs/resources/'):raise ValueError('Input resource is outside snapshot')
    if path.stat().st_size!=record['size'] or sha256(path)!=record['sha256']:raise ValueError('Input snapshot changed')
    return path


def optional_resource_path(run_dir, resource_id):
    manifest=json.loads(contained(run_dir,'inputs/resources.json').read_text(encoding='utf-8'))
    if not any(r['resource_id']==resource_id for r in manifest['resources']):return None
    return str(resource_path(run_dir,resource_id))
