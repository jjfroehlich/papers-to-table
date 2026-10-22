"""Content binding is derived from validated input bytes and normalized review data."""
import hashlib, json
from ._security import contained, sha256
from .input_snapshots import resource_path

def content_digest(run_dir):
    manifest = json.loads(contained(run_dir, 'inputs/resources.json').read_text(encoding='utf-8'))
    resources = []
    for row in manifest['resources']:
        path = resource_path(run_dir, row['resource_id'], manifest_data=manifest)
        resources.append({'id':row['resource_id'], 'sha256':row['sha256']})
    excluded = {'created_at','generated_at','updated_at','decided_at'}
    def normalize(value):
        if isinstance(value, dict): return {k:normalize(v) for k,v in value.items() if k not in excluded}
        if isinstance(value, list): return [normalize(v) for v in value]
        return value
    data = {}
    for name in ('proposals/proposals.jsonl', 'evidence/evidence.jsonl'):
        path = contained(run_dir, name)
        data[name] = [normalize(json.loads(line)) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()] if path.exists() else []
    lineage=contained(run_dir,'lineage.json')
    if lineage.exists(): data['lineage.json'] = normalize(json.loads(lineage.read_text(encoding='utf-8')))
    ids={row['resource_id'] for row in manifest['resources']}
    if 'table_path' not in ids: raise ValueError('Missing source-table resource')
    for row in data['proposals/proposals.jsonl'] + data['evidence/evidence.jsonl']:
        if row.get('pdf_id') and 'pdf:'+row['pdf_id'] not in ids: raise ValueError('Incomplete PDF resource manifest')
    config=contained(run_dir,'config.snapshot.json')
    if config.exists() and json.loads(config.read_text(encoding='utf-8')).get('schema_path') and 'schema_path' not in ids:
        raise ValueError('Incomplete schema resource manifest; migrate approved inputs')
    value = {'version':'main-content-v2','resources':sorted(resources,key=lambda x:x['id']),'data':data}
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

from contextvars import ContextVar
held_review_lock = ContextVar('held_review_lock', default=None)
