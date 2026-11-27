import json
from pathlib import Path
import pytest
from backend.app._security import safe_id, contained, literal_csv, local_endpoint, spreadsheet_csv, ResourceLimits, check_table_file, ResourceLimitExceeded
from backend.app.api.authority import Registry

@pytest.mark.parametrize('value',['../x','/x','C:x','a:b','a.b','a/b','a\\b','CON','a'*129,'é','-x',''])
def test_unsafe_identifier(value):
    with pytest.raises(ValueError): safe_id(value)

@pytest.mark.parametrize('value',['../x','/x','C:x','C:/x','//server/share','a:b','a/../b','a.','CON.txt','a\\b'])
def test_containment_rejects_windows_and_posix_variants(tmp_path,value):
    with pytest.raises(ValueError): contained(tmp_path,value)

@pytest.mark.parametrize('value',['=1+1','+CMD','-CMD','@SUM(A1)',' \t=1','\x00@cmd','\r=1'])
def test_csv_literal(value): assert literal_csv(value) == "'"+value

@pytest.mark.parametrize('value',[-1,-1.2,1e-12,True,None,'science','1e-9'])
def test_literal_types_preserved(value): assert literal_csv(value) == value

def test_lossless_companion():
    rows=[{'=header':'=formula','number':-2}]
    data,raw=spreadsheet_csv(rows,['=header','number'])
    assert raw['rows']==rows and raw['escaped_headers']==[0]
    assert b"'=header" in data and b"'=formula,-2" in data

@pytest.mark.parametrize('url',['http://remote:1234','http://127.1:1234','http://2130706433','http://user@127.0.0.1','http://127.0.0.1/?x','http://127.0.0.1/#x','http://[::1%eth0]'])
def test_rejected_endpoints(url):
    with pytest.raises(ValueError):local_endpoint(url)

@pytest.mark.parametrize('url,expected',[('http://localhost:1234/v1/','http://127.0.0.1:1234/v1'),('http://[::1]:1234','http://[::1]:1234')])
def test_local_endpoint(url,expected): assert local_endpoint(url)==expected

def test_scoped_capabilities_and_one_use(tmp_path):
    from fastapi import HTTPException
    a=tmp_path/'a';b=tmp_path/'b';a.mkdir();b.mkdir()
    registry=Registry([a,b]); roots=list(registry.roots)
    handles=[registry.register_run(root,'same') for root in roots]
    assert handles[0]!=handles[1]
    assert registry.run(handles[0])[0]==a
    token=registry.prepare('root',str(b));assert registry.consume(token,'root')==str(b)
    with pytest.raises(HTTPException): registry.consume(token,'root')
    with pytest.raises(HTTPException): Registry([a]).run(handles[0])

def test_small_table_limits(tmp_path):
    path=tmp_path/'table.csv';path.write_text('a,b\n1,2\n3,4\n',encoding='utf-8')
    with pytest.raises(ResourceLimitExceeded):check_table_file(path,ResourceLimits(table_rows=1))

def test_security_packaging_no_drift():
    root=Path(__file__).resolve().parents[3]
    source=(root/'shared/security.py').read_bytes()
    for relative in ['app/backend/src/backend/app/_security.py','tools/eval/paper_eval/_security.py','tools/optimizer/paper_optimizer/_security.py','skills/papers-to-table-agent-kit/scripts/_security.py']:
        assert (root/relative).read_bytes()==source

def test_native_parser_supervised_windows_or_posix(tmp_path):
    import pypdfium2 as pdfium
    from backend.app.parsing import parse_pdf
    pdf=pdfium.PdfDocument.new();page=pdf.new_page(100,100)
    source=tmp_path/'input.pdf';pdf.save(str(source));page.close();pdf.close()
    doc, diagnostics, pages = parse_pdf(str(source),'input','pypdfium2',False,False,'eng',tmp_path/'run',generate_pages=False)
    assert doc.pdf_id=='input'
    assert (tmp_path/'run'/'parsed').is_dir()
    with pytest.raises(ResourceLimitExceeded):
        parse_pdf(str(source),'input','pypdfium2',False,False,'eng',tmp_path/'rejected',resource_limits=ResourceLimits(render_pixels=1))


def test_main_digest_changes_only_with_substantive_content(tmp_path):
    from backend.app.input_snapshots import copy_inputs
    from backend.app._security import sha256
    from backend.app.decision_binding import content_digest
    table=tmp_path/'source.csv';table.write_text('id,value\nrow,1\n')
    run=tmp_path/'run'
    copy_inputs(run,[{'resource_id':'table_path','source':str(table),'size':table.stat().st_size,'sha256':sha256(table)}])
    proposals=run/'proposals';proposals.mkdir()
    path=proposals/'proposals.jsonl'
    path.write_text(json.dumps({'proposal_id':'p1','proposed_value':'A','created_at':'old'})+'\n')
    first=content_digest(run)
    path.write_text(json.dumps({'proposal_id':'p1','proposed_value':'A','created_at':'new'})+'\n')
    assert content_digest(run)==first
    path.write_text(json.dumps({'proposal_id':'p1','proposed_value':'B','created_at':'new'})+'\n')
    assert content_digest(run)!=first


def test_xlsx_strings_never_become_formulas(tmp_path):
    from openpyxl import Workbook,load_workbook
    from backend.app._security import literal_worksheet
    wb=Workbook();ws=wb.active
    ws.append(['=header','number','bool']);ws.append([' \t=HYPERLINK("file:///sentinel")',-2.3,True])
    ws.append(['=1+1','-3e2',False])
    raw=literal_worksheet(ws);path=tmp_path/'literal.xlsx';wb.save(path)
    loaded=load_workbook(path,data_only=False)
    assert all(c.data_type!='f' for row in loaded.active for c in row)
    assert loaded.active['B2'].value==-2.3 and loaded.active['C2'].value is True
    assert loaded.active['B3'].value=='-3e2'
    assert raw['rows'][2][0]=='=1+1' and 'A1' in raw['escaped_headers']
    loaded.close()


def test_archive_limits_and_rich_text(tmp_path):
    import zipfile
    path=tmp_path/'input.xlsx'
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('xl/sharedStrings.xml','<sst><si><r><t>abcd</t></r><r><t>efgh</t></r></si></sst>')
    with pytest.raises(ResourceLimitExceeded) as exc:check_table_file(path,ResourceLimits(cell_text=5))
    assert exc.value.detail['limit']=='cell_text'
    with pytest.raises(ResourceLimitExceeded):check_table_file(path,ResourceLimits(archive_bytes=1))


def test_expired_challenge_cannot_be_reused(tmp_path,monkeypatch):
    registry=Registry([tmp_path]);token=registry.prepare('root',str(tmp_path))
    monkeypatch.setattr('backend.app.api.authority.time.monotonic',lambda:float('inf'))
    from fastapi import HTTPException
    with pytest.raises(HTTPException):registry.consume(token,'root')
    assert token not in registry.challenges


def test_concurrent_numbered_exports_preserve_all_bytes(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from backend.app._security import publish,sha256
    path=tmp_path/'output.csv'
    with ThreadPoolExecutor(max_workers=4) as pool:
        paths=list(pool.map(lambda n:publish(path,str(n).encode()),range(8)))
    assert len(set(paths))==8
    assert {p.read_bytes() for p in paths}=={str(n).encode() for n in range(8)}
    before=path.read_bytes()
    with pytest.raises(ValueError):publish(path,b'replacement',replace_hash='bad')
    assert path.read_bytes()==before
    publish(path,b'replacement',replace_hash=sha256(path))
    assert path.read_bytes()==b'replacement'


def test_windows_junction_blocks_external_sentinel(tmp_path):
    import os,subprocess
    if os.name!='nt':pytest.skip('Windows junction test')
    external=tmp_path/'external';external.mkdir();sentinel=external/'sentinel';sentinel.write_bytes(b'unchanged')
    root=tmp_path/'root';root.mkdir();link=root/'linked'
    result=subprocess.run(['cmd','/c','mklink','/J',str(link),str(external)],capture_output=True)
    assert result.returncode==0,result.stderr
    try:
        with pytest.raises(ValueError):contained(root,'linked/sentinel')
        assert sentinel.read_bytes()==b'unchanged'
    finally:os.rmdir(link)


def test_main_migration_requires_explicit_inputs_and_preserves_original(tmp_path):
    import importlib.util
    script=Path(__file__).resolve().parents[3]/'scripts/migrate_main_run.py'
    spec=importlib.util.spec_from_file_location('test_migration',script);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    source=tmp_path/'old';source.mkdir();table=tmp_path/'outside.csv';table.write_text('id,value\na,1\n')
    payload={'run_id':'old.id','table_path':str(table),'provider':{'model_id':'vendor/model'}}
    (source/'run.json').write_text(json.dumps(payload))
    before=(source/'run.json').read_bytes();destination=tmp_path/'new_run'
    with pytest.raises(ValueError):module.migrate(source,destination,{}, {})
    assert not destination.exists()
    module.migrate(source,destination,{'table_path':str(table)}, {})
    assert (source/'run.json').read_bytes()==before
    assert not (destination/'.migration-incomplete').exists()
    assert json.loads((destination/'run.json').read_text())['provider']['model_id']=='vendor/model'


def test_output_budget_preserves_previous_artifact(tmp_path):
    from backend.app._security import output_budget,atomic_json
    target=tmp_path/'previous.json';target.write_text('{}')
    token=output_budget.set((tmp_path,ResourceLimits(output_bytes=8)))
    try:
        with pytest.raises(ResourceLimitExceeded):atomic_json(target,{'large':'123456789'})
        assert target.read_text()=='{}'
    finally:output_budget.reset(token)


def test_rejected_endpoint_cannot_construct_network_client(monkeypatch):
    from urllib import request
    from backend.app._security import local_urlopen
    def forbidden(*args,**kwargs):raise AssertionError('network client constructed')
    monkeypatch.setattr(request,'build_opener',forbidden)
    with pytest.raises(ValueError):local_urlopen(request.Request('http://192.0.2.1/v1/models'),timeout=1)


def test_stalled_parser_is_terminated_without_publishing(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from backend.app import parser_worker
    class Process:
        killed=False
        def start(self):pass
        def is_alive(self):return not self.killed
        def kill(self):self.killed=True
        def join(self,timeout):pass
    process=Process()
    connection=SimpleNamespace(poll=lambda timeout:False,close=lambda:None)
    context=SimpleNamespace(Pipe=lambda duplex:(connection,connection),Process=lambda **kwargs:process)
    monkeypatch.setattr(parser_worker.multiprocessing,'get_context',lambda method:context)
    clock=iter([0,2,2]);monkeypatch.setattr(parser_worker.time,'monotonic',lambda:next(clock))
    monkeypatch.setattr(parser_worker,'os',SimpleNamespace(name='nt'))
    run=tmp_path/'run';run.mkdir();sentinel=run/'previous';sentinel.write_bytes(b'previous')
    with pytest.raises(ResourceLimitExceeded):parser_worker.run_parser({'run_dir':run,'pdf_id':'pdf'},ResourceLimits(worker_seconds=1))
    assert process.killed and sentinel.read_bytes()==b'previous'
    assert not list(run.glob('.parser-*'))


def test_imported_figure_path_cannot_read_external_sentinel(tmp_path):
    from backend.app.extraction import _resolve_artifact_path
    run=tmp_path/'run';run.mkdir();sentinel=tmp_path/'secret';sentinel.write_bytes(b'private')
    with pytest.raises(ValueError):_resolve_artifact_path(run,str(sentinel))
    assert sentinel.read_bytes()==b'private'


def test_native_image_worker_enforces_pixels(tmp_path):
    from PIL import Image
    from backend.app.parser_worker import run_image_check
    path=tmp_path/'small.png';Image.new('RGB',(10,10),'white').save(path)
    assert run_image_check(path,ResourceLimits())==(False,'too_small')
    with pytest.raises(ResourceLimitExceeded):run_image_check(path,ResourceLimits(render_pixels=1))


def test_interrupted_csv_publication_preserves_original_pair(tmp_path,monkeypatch):
    import backend.app._security as policy
    path=tmp_path/'table.csv';policy.write_spreadsheet_csv(path,[{'x':'old'}],['x'])
    companion=path.with_suffix('.csv.raw.json');before=(path.read_bytes(),companion.read_bytes())
    original=policy._atomic_bytes
    def interrupted(target,data):
        if Path(target)==path:raise OSError('interrupted replacement')
        return original(target,data)
    monkeypatch.setattr(policy,'_atomic_bytes',interrupted)
    with pytest.raises(OSError):policy.write_spreadsheet_csv(path,[{'x':'new'}],['x'])
    assert (path.read_bytes(),companion.read_bytes())==before
    assert not list(tmp_path.glob('*.export-lock'))


def test_torn_spreadsheet_pair_is_never_scored(tmp_path):
    from backend.app._security import write_spreadsheet_csv, read_export_companion
    path=tmp_path/'table.csv'
    write_spreadsheet_csv(path,[{'x':'old'}],['x'])
    assert read_export_companion(path)['rows']==[{'x':'old'}]
    path.write_bytes(b'x\nchanged\n')
    with pytest.raises(ValueError,match='Incomplete or changed'):
        read_export_companion(path)


def test_direct_snapshot_writer_obeys_output_budget(tmp_path):
    import pandas as pd
    from backend.app._security import output_budget
    from backend.app.ingest import persist_eval_table_snapshot
    token=output_budget.set((tmp_path,ResourceLimits(output_bytes=10)))
    try:
        with pytest.raises(ResourceLimitExceeded):
            persist_eval_table_snapshot(str(tmp_path/'data.csv'),pd.DataFrame({'x':['a'*30]}))
        assert not (tmp_path/'data.csv').exists()
    finally:output_budget.reset(token)


def test_publication_rechecks_destination_substitution(tmp_path,monkeypatch):
    import backend.app._security as policy
    target=tmp_path/'table';sentinel=tmp_path/'sentinel';sentinel.write_bytes(b'private')
    original=policy.no_links; calls=0
    def substitute(path):
        nonlocal calls
        if Path(path)==target:
            calls+=1
            if calls==3:
                try:target.symlink_to(sentinel)
                except OSError:pytest.skip('Symlink creation unavailable; live junction test covers Windows')
        return original(path)
    monkeypatch.setattr(policy,'no_links',substitute)
    with pytest.raises(ValueError):policy._atomic_bytes(target,b'changed')
    assert sentinel.read_bytes()==b'private'


def test_cache_copy_rejects_links_and_preserves_existing(tmp_path):
    from backend.app.runner import _copy_parse_tree
    source=tmp_path/'source';source.mkdir();(source/'doc').write_text('new')
    target=tmp_path/'target';target.mkdir();(target/'doc').write_text('old')
    with pytest.raises(ValueError,match='preserved'):_copy_parse_tree(source,target)
    assert (target/'doc').read_text()=='old'


def test_cache_file_copy_reads_bounded_chunks(tmp_path,monkeypatch):
    from contextlib import contextmanager
    import backend.app._security as policy
    source=tmp_path/'source';source.write_bytes(b'x'*100)
    actual_open=policy.open_read
    @contextmanager
    def checked_open(path):
        with actual_open(path) as stream:
            class Bounded:
                def read(self,size):
                    assert 0<size<=1024*1024
                    return stream.read(size)
            yield Bounded()
    monkeypatch.setattr(policy,'open_read',checked_open)
    target=tmp_path/'target';policy.copy_file(source,target)
    assert target.read_bytes()==source.read_bytes()


def test_windows_parent_pin_prevents_directory_substitution(tmp_path):
    import os
    from backend.app._security import parent_anchor
    if os.name!='nt':pytest.skip('Windows delete-sharing protection')
    parent=tmp_path/'approved';parent.mkdir();target=parent/'file'
    with parent_anchor(target):
        with pytest.raises(PermissionError):parent.rename(tmp_path/'moved')
    assert parent.is_dir()


def test_posix_leaf_substitution_never_follows_external_file(tmp_path,monkeypatch):
    import os
    import backend.app._security as policy
    if os.name!='posix':pytest.skip('POSIX no-follow descriptors')
    sentinel=tmp_path/'external';sentinel.write_bytes(b'private')
    folder=tmp_path/'approved';folder.mkdir();target=folder/'input';target.write_bytes(b'approved')
    actual=os.open
    def substituted(path,flags,*args,**kwargs):
        if path==target.name:
            target.unlink();target.symlink_to(sentinel)
        return actual(path,flags,*args,**kwargs)
    monkeypatch.setattr(policy.os,'open',substituted)
    with pytest.raises(OSError):
        with policy.open_read(target) as stream:stream.read()
    assert sentinel.read_bytes()==b'private'


def test_copy_file_checks_output_budget_with_single_tree_scan(tmp_path, monkeypatch):
    import backend.app._security as policy

    source = tmp_path / 'large_source.bin'
    source.write_bytes(b'a' * (2 * 1024 * 1024 + 128))
    run_root = tmp_path / 'run'
    run_root.mkdir()
    target = run_root / 'copied.bin'

    rglob_calls = 0
    original_rglob = Path.rglob

    def counting_rglob(self, pattern):
        nonlocal rglob_calls
        if self == run_root:
            rglob_calls += 1
        return original_rglob(self, pattern)

    monkeypatch.setattr(Path, 'rglob', counting_rglob)
    token = policy.output_budget.set((run_root, ResourceLimits(output_bytes=3 * 1024 * 1024)))
    try:
        policy.copy_file(source, target)
    finally:
        policy.output_budget.reset(token)

    assert target.read_bytes() == source.read_bytes()
    assert rglob_calls == 1


def test_table_and_companion_readers_use_open_read(tmp_path, monkeypatch):
    import zipfile
    import backend.app._security as policy

    opened = []
    original_open_read = policy.open_read

    def tracking_open_read(path):
        opened.append(Path(path).name)
        return original_open_read(path)

    monkeypatch.setattr(policy, 'open_read', tracking_open_read)

    csv_path = tmp_path / 'table.csv'
    policy.write_spreadsheet_csv(csv_path, [{'col': 'val'}], ['col'])
    opened.clear()
    policy.check_table_file(csv_path)
    assert 'table.csv' in opened

    opened.clear()
    payload = policy.read_export_companion(csv_path)
    assert payload['rows'] == [{'col': 'val'}]
    assert 'table.csv.raw.json' in opened

    xlsx_path = tmp_path / 'book.xlsx'
    with zipfile.ZipFile(xlsx_path, 'w') as zf:
        zf.writestr('xl/worksheets/sheet1.xml', '<worksheet><sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>')
    opened.clear()
    policy.check_table_file(xlsx_path)
    assert 'book.xlsx' in opened


def test_security_policy_error_subclasses_value_error():
    from backend.app._security import SecurityPolicyError

    assert issubclass(SecurityPolicyError, ValueError)
    with pytest.raises(SecurityPolicyError):
        safe_id('../bad')


def test_output_budget_baseline_handles_windows_extended_prefix(tmp_path):
    import os
    from backend.app._security import _output_budget_baseline, native_path, output_budget

    run_root = tmp_path / 'run'
    run_root.mkdir()
    target = run_root / 'parsed' / 'doc.json'
    target.parent.mkdir()
    target.write_text('{}', encoding='utf-8')

    limits = ResourceLimits(output_bytes=1024 * 1024)
    if os.name == 'nt':
        extended_target = Path('\\\\?\\' + str(target.resolve()))
        extended_root = Path('\\\\?\\' + str(run_root.resolve()))
        # Plain root with \\?\ target
        token = output_budget.set((run_root, limits))
        try:
            baseline = _output_budget_baseline(extended_target)
            assert baseline is not None and baseline[0] == 0
        finally:
            output_budget.reset(token)
        # \\?\ root with plain target
        token = output_budget.set((extended_root, limits))
        try:
            baseline = _output_budget_baseline(target)
            assert baseline is not None and baseline[0] == 0
        finally:
            output_budget.reset(token)
    else:
        token = output_budget.set((run_root, limits))
        try:
            baseline = _output_budget_baseline(Path(native_path(target)))
            assert baseline is not None and baseline[0] == 0
        finally:
            output_budget.reset(token)
