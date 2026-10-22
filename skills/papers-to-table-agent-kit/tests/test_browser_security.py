from pathlib import Path
import sys,shutil,json,urllib.request
import pytest
pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(root/'skills/papers-to-table-agent-kit/scripts'),str(root/'skills/papers-to-table-agent-kit/tests')]
from test_agent_kit_scripts import make_run
from build_review_package import build_review_package
from serve_review import serve
from apply_review_decisions import apply_decisions
def test_served_and_offline_review(tmp_path):
 work=tmp_path
 run=make_run(work)
 for name in ('paper_a.pdf','paper_b.pdf'):
  shutil.copy2(root/'benchmark_datasets/massively_parallel_reporter_assays/pdfs/MPRA01_sahu_2022_sequence_determinants.pdf',run/'inputs/pdfs'/name)
 build_review_package(run,with_review=True)
 server,url=serve(run,open_browser=False,quiet=True)
 pixel_check='''() => {const c=document.querySelector('canvas');if(!c||c.width<400)return false;const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let dark=0,light=0;for(let i=0;i<d.length;i+=16){if(d[i+3]&&d[i]<100)dark++;if(d[i+3]&&d[i]>240)light++;}return dark>100&&light>1000;}'''
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(channel='chrome',headless=True)
   for mode,target in [('served',url),('offline',(run/'human_review/index.html').as_uri())]:
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];requests=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('request',lambda req:requests.append(req.url))
    page.goto(target)
    try:page.wait_for_function(pixel_check,timeout=30000)
    except Exception:
     print(mode,errors,page.locator('body').inner_text()[:1200]);raise
    page.screenshot(path=str(work/f'{mode}.png'))
    assert not errors,errors
    if mode=='served':
     assert '#session=' not in page.url
     page.get_by_role('button',name='Accept',exact=True).click()
     page.get_by_role('button',name='Export reviewed table',exact=True).click()
     page.get_by_role('button',name='Confirm export',exact=True).click()
     try:page.get_by_role('button',name='Download reviewed table',exact=True).wait_for(timeout=5000)
     except Exception:
      print(page.locator('body').inner_text());raise
     with page.expect_download() as download:
      page.get_by_role('button',name='Download reviewed table',exact=True).click()
     assert download.value.suggested_filename.endswith('.csv')
     download.value.save_as(work/'download.csv')
     page.once('dialog', lambda dialog:dialog.accept())
     page.get_by_role('button',name='Replace default export…',exact=True).click()
     page.get_by_role('button',name='Confirm export',exact=True).click()
     page.wait_for_timeout(300)
     assert page.get_by_text('Export failed:',exact=True).count()==0
    if mode=='offline':
     assert not any(u.startswith(('http:','https:')) for u in requests),requests
     page.get_by_role('button',name='Accept',exact=True).click()
     # Download decisions via the same app API used by its export control.
     with page.expect_download() as download:
      page.get_by_role('button',name='Finish review',exact=True).click()
      page.get_by_role('button',name='Confirm export',exact=True).click()
     destination=work/'offline-decisions.json';download.value.save_as(destination)
     result=apply_decisions(run,decisions_path=destination)
     assert Path(result['reviewed_table_path']).is_file()
    print(mode,'PDF rendering and authorization PASS',flush=True)
    page.close()
   browser.close()
 finally:server.shutdown();server.server_close()
