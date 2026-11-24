"""New, scoped extraction runs derived from a frozen reviewed baseline."""
from pathlib import Path
import io
import csv
from .artifacts import read_json, write_json, get_run_dir
from .config import load_config, apply_overrides, check_readiness
from .input_snapshots import resource_path, optional_resource_path, copy_inputs
from .review import list_proposals, get_export_candidates, build_review_table
from .review_lookup import build_review_lookup_from_dataframe
from .matching import load_match_results
from .ids import generate_run_id
from .decision_binding import content_digest
from ._security import no_links, contained, sha256, _atomic_bytes


async def prepare_rerun(parent: Path, output_dir: str, request: dict, limits=None):
    data = read_json(parent / 'run.json')
    if data.get('status') not in {'completed', 'completed_with_warnings'}:
        raise ValueError('Only completed reviewable runs can create a linked rerun')
    ids = list(dict.fromkeys(request.get('proposal_ids', [])))
    if not ids: raise ValueError('Select at least one pending or rejected proposal')
    proposals = {p['proposal_id']: p for p in list_proposals(parent)}
    selected = []
    for pid in ids:
        p = proposals.get(pid)
        if not p or p['review_bucket'] == 'diagnostic' or (p.get('latest_decision') or {}).get('decision') not in {None, 'rejected'}:
            raise ValueError('Rerun selection must contain only pending or rejected reviewable proposals')
        selected.append(p)
    table_path = resource_path(parent, 'table_path')
    schema_path = optional_resource_path(parent, 'schema_path')
    from .ingest import load_table, load_schema
    frame = load_table(str(table_path), **({"limits": limits} if limits else {}))
    parent_fields = load_schema(schema_path, str(table_path), **({"limits": limits} if limits else {}))
    parent_matches = load_match_results(parent)
    for match in sorted(parent_matches, key=lambda m: m.get('matched_row_index') if m.get('matched_row_index') is not None else -1):
        index = match.get('matched_row_index')
        if isinstance(index, int) and index >= len(frame):
            if index != len(frame): raise ValueError('Parent row mapping contains a gap')
            metadata = match.get('extracted_metadata') or {}
            row = {name: '' for name in frame.columns}
            row['Title'] = str(metadata.get('title') or match.get('matched_row_title') or match['pdf_id'])
            authors = metadata.get('authors') or ''
            row['Authors'] = '; '.join(authors) if isinstance(authors, list) else str(authors)
            row['Publication Year'] = str(metadata.get('year') or '')
            if 'DOI' in row: row['DOI'] = str(metadata.get('doi') or '')
            frame.loc[index] = row
    lookup = build_review_lookup_from_dataframe(run_id=parent.name, table_path=str(table_path), schema_path=schema_path,
        dataframe=frame, schema=parent_fields, match_results=parent_matches, run_dir=parent)
    table = build_review_table(parent, lookup)
    accepted = get_export_candidates(parent)
    baseline = {row['row_id']: dict(row['values']) for row in table['rows']}
    for item in accepted:
        if item['row_id'] not in baseline: raise ValueError('Accepted row is missing from the baseline')
        baseline[item['row_id']][item['column_name']] = item['export_value']
    pdf_ids = {p['pdf_id'] for p in selected}
    matches = [m for m in load_match_results(parent) if m['pdf_id'] in pdf_ids]
    if len(matches) != len(pdf_ids) or any(m.get('blocked') or m.get('matched_row_index') is None for m in matches):
        raise ValueError('Selected cells require established, unambiguous PDF mappings')
    for p in selected:
        row = next((r for r in table['rows'] if r['row_id'] == p['row_id']), None)
        match = next(m for m in matches if m['pdf_id'] == p['pdf_id'])
        allowed_indices = match.get('matched_row_indices') or ([match['matched_row_index']] if match.get('matched_row_index') is not None else [])
        if row is None or row['row_index'] not in allowed_indices:
            raise ValueError('Selected row/PDF identity does not match the frozen mapping')
    config_path = request.get('config_path') or str(parent / 'config.snapshot.json')
    config = load_config(str(no_links(config_path)))
    if request.get('config_path'):
        override_fields = {f['column_name']: f for f in load_schema(config.schema_path, config.table_path, **({'limits': limits} if limits else {}))}
        original_fields = {f['column_name']: f for f in parent_fields}
        for proposal in selected:
            name = proposal['column_name']
            if name not in override_fields or any(override_fields[name].get(key) != original_fields[name].get(key) for key in ('field_type', 'allowed_values')):
                raise ValueError('Override configuration has incompatible target schema fields: ' + name)

    config = apply_overrides(config, {'table_path': str(table_path), 'schema_path': schema_path,
        'pdf_dir': str(resource_path(parent, 'pdf:' + sorted(pdf_ids)[0]).parent), 'output_dir': output_dir}, base_dir=str(parent))
    if limits is not None: config = config.model_copy(update={"resource_limits": limits})
    config.selective_rerun = None
    config.eval_mode = False
    from .ingest import load_schema
    fields = {f['column_name'] for f in parent_fields}
    if any(p['column_name'] not in fields for p in selected): raise ValueError('Selected schema fields no longer resolve')
    ready = await check_readiness(config)
    if not ready.ok: raise ValueError('Rerun readiness failed: ' + '; '.join(ready.errors))
    lineage = {'version': 'selective-rerun-v1', 'parent_run_id': parent.name,
        'parent_content_digest': content_digest(parent),
        'parent_decision_revision': sha256(parent / 'review/decisions.jsonl') if (parent / 'review/decisions.jsonl').exists() else 'initial',
        'targets': [{'row_id': p['row_id'], 'column_name': p['column_name'], 'pdf_id': p['pdf_id']} for p in selected],
        'row_ids': {str(row['row_index']): row['row_id'] for row in table['rows']},
        'matches': matches, 'inherited_accepted_count': len(accepted), 'accepted_decisions': accepted}
    child_id = generate_run_id()
    child = get_run_dir(output_dir, child_id)
    records = []
    for key in ['pdf:' + pid for pid in sorted(pdf_ids)]:
        if key == 'schema_path' and not schema_path: continue
        source = resource_path(parent, key)
        records.append({'resource_id': key, 'source': str(source), 'size': source.stat().st_size, 'sha256': sha256(source)})
    copied = copy_inputs(child, records)
    buffer = io.StringIO(newline='')
    columns = [c['name'] for c in table['columns']]
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction='ignore'); writer.writeheader()
    for row in sorted(table['rows'], key=lambda r: r['row_index']): writer.writerow(baseline[row['row_id']])
    target = contained(child, 'inputs/resources/table_path.csv')
    _atomic_bytes(target, buffer.getvalue().encode('utf-8'))
    manifest = read_json(child / 'inputs/resources.json')
    manifest['resources'].append({'resource_id': 'table_path', 'path': 'inputs/resources/table_path.csv',
        'size': target.stat().st_size, 'sha256': sha256(target), 'source': 'reviewed-parent-baseline'})
    import json
    schema_buffer = io.StringIO(newline='')
    schema_writer = csv.DictWriter(
        schema_buffer,
        fieldnames=['column_name', 'description', 'field_type', 'allowed_values', 'is_row_scope', 'answer_mode'],
        extrasaction='ignore',
    )
    schema_writer.writeheader()
    for field in parent_fields:
        schema_writer.writerow({
            **field,
            'allowed_values': json.dumps(field['allowed_values']) if field.get('allowed_values') else '',
            'is_row_scope': 'true' if field.get('is_row_scope') else '',
            'answer_mode': field.get('answer_mode') or '',
        })
    schema_target = contained(child, 'inputs/resources/schema_path.csv')
    _atomic_bytes(schema_target, schema_buffer.getvalue().encode('utf-8'))
    manifest['resources'].append({'resource_id': 'schema_path', 'path': 'inputs/resources/schema_path.csv',
        'size': schema_target.stat().st_size, 'sha256': sha256(schema_target), 'source': 'parent-schema'})
    copied['schema_path'] = str(schema_target)
    write_json(child / 'inputs/resources.json', manifest)
    write_json(child / 'lineage.json', lineage)
    copied['table_path'] = str(target)
    config = apply_overrides(config, copied, base_dir=str(child))
    config.selective_rerun = lineage
    return child_id, config, lineage
