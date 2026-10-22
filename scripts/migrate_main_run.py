"""Explicit data-only main-run migration. Originals are never modified."""
import argparse, json, shutil, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app/backend/src'))
from backend.app._security import no_links, safe_id, contained, sha256, atomic_json, ResourceLimits, check_limit
from backend.app.input_snapshots import copy_inputs

def migrate(source, destination, inputs, identifiers):
    source=no_links(source).resolve();destination=no_links(destination).resolve()
    safe_id(destination.name)
    if destination.exists():raise ValueError('Destination must be new')
    if destination.is_relative_to(source):raise ValueError('Destination must be outside the source run')
    for old,new in identifiers.items():safe_id(new)
    if len(set(identifiers.values())) != len(identifiers):raise ValueError('Replacement IDs must be unique')
    files=[];total=0;limits=ResourceLimits()
    for path in source.rglob('*'):
        no_links(path)
        if path.is_file():
            total+=path.stat().st_size;check_limit(limits,'output_bytes',total)
            files.append(path)
    original=json.loads((source/'run.json').read_text(encoding='utf-8'))
    config_path=source/'config.snapshot.json'
    config=json.loads(config_path.read_text(encoding='utf-8')) if config_path.exists() else original
    requested={key:config.get(key) or original.get(key) for key in ('table_path','schema_path')}
    # PDF references are collected as names only; imported paths do not authorize reads.
    for parsed in source.glob('parsed/*/parsed_document.json'):
        doc=json.loads(parsed.read_text(encoding='utf-8'))
        requested['pdf:'+str(doc.get('pdf_id') or parsed.parent.name)]=doc.get('source_path')
    records=[]
    for resource,reference in requested.items():
        if not reference and resource not in inputs:continue
        path=no_links(inputs[resource]).resolve() if resource in inputs else contained(source,reference)
        mapped=resource
        if resource.startswith('pdf:'):mapped='pdf:'+safe_id(identifiers.get(resource[4:],resource[4:]))
        size=path.stat().st_size;check_limit(limits,'file_bytes',size)
        records.append({'resource_id':mapped,'source':str(path),'size':size,'sha256':sha256(path)})
    check_limit(limits,'input_bytes',sum(record['size'] for record in records))
    if 'table_path' not in {row['resource_id'] for row in records}:raise ValueError('Approve table_path with --input table_path=PATH')
    def rewrite(value,key=''):
        if isinstance(value,dict):return {k:rewrite(v,k) for k,v in value.items()}
        if isinstance(value,list):return [rewrite(v,key) for v in value]
        if isinstance(value,str) and key in {'run_id','pdf_id','proposal_id','evidence_id','candidate_id','proposal_ids','evidence_ids','pdf_ids'}:
            if key=='run_id':return destination.name
            result=identifiers.get(value,value);safe_id(result);return result
        return value
    # Validate all structured IDs before writing anything.
    structured={}
    for path in files:
        if path.suffix=='.json':structured[path]=rewrite(json.loads(path.read_text(encoding='utf-8')))
        elif path.suffix=='.jsonl':structured[path]=[rewrite(json.loads(line)) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    destination.mkdir(parents=True)
    marker=destination/'.migration-incomplete'
    marker.write_text('Migration is incomplete; do not open this run.',encoding='utf-8')
    for path in files:
        relative=path.relative_to(source)
        if relative.parts[0] in {'inputs','exports'}:continue
        parts=[identifiers.get(part,identifiers.get(Path(part).stem,Path(part).stem)+Path(part).suffix) for part in relative.parts]
        target=contained(destination,'/'.join(parts));target.parent.mkdir(parents=True,exist_ok=True)
        if path in structured:
            payload=structured[path]
            with target.open('x',encoding='utf-8') as stream:
                stream.write(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in payload) if path.suffix=='.jsonl' else json.dumps(payload,ensure_ascii=False))
        else:
            with path.open('rb') as incoming,target.open('xb') as outgoing:shutil.copyfileobj(incoming,outgoing)
    overrides=copy_inputs(destination,records)
    run=structured.get(source/'run.json',{});run.update(overrides,run_id=destination.name,output_dir=str(destination.parent))
    atomic_json(destination/'run.json',run)
    config.update(overrides,output_dir=str(destination.parent));atomic_json(destination/'config.snapshot.json',config)
    atomic_json(destination/'migration.json',{'source':str(source),'identifier_map':identifiers,'original_run_id':original.get('run_id'),'legacy_decisions_require_rereview':True})
    marker.unlink()
    return destination

def pairs(values):
    result={}
    for value in values:
        key,sep,path=value.partition('=')
        if not sep or not key or key in result:raise ValueError('Mappings must be unique KEY=VALUE pairs')
        result[key]=path
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True);parser.add_argument('--destination',type=Path,required=True)
    parser.add_argument('--input',action='append',default=[]);parser.add_argument('--id',action='append',default=[])
    args=parser.parse_args()
    print(migrate(args.run,args.destination,pairs(args.input),pairs(args.id)))
