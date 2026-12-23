"""Additional private-preview fixture checks; preserves shared17-case evidence."""
from __future__ import annotations
import difflib
import hashlib
import importlib.util
import json
import sys
import traceback
from pathlib import Path
from urllib.parse import parse_qs,urlparse
sys.dont_write_bytecode=True
from playwright.sync_api import expect,sync_playwright
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('polish_fixture',HERE/'qa-polish.py')
qa=importlib.util.module_from_spec(spec)
spec.loader.exec_module(qa)
class LargeFixture(qa.Fixture):
    def tail(self,route):
        q=parse_qs(urlparse(route.request.url).query)
        if q.get('proc')==['Threads_Growth'] and q.get('kind')==['out']:
            route.fulfill(status=200,content_type='text/plain; charset=utf-8',body='\n'.join(f'[INFO] threads_growth: LARGE_ROW_{i:03d} kiểm tra mẫu.' for i in range(150)))
            return
        super().tail(route)
def many_sources(page,fixture):
    expect(qa.message(page,'THREADS_ONLY')).to_be_visible()
    result={}
    for label,marker in [('Video','VIDEO_HEAVY_ONLY'),('Tất cả','SHOPEE_ONLY')]:
        qa.button(page,label).click()
        expect(qa.message(page,marker)).to_be_visible()
        qa.check_overflow(page)
        box=page.locator('[data-log-row]').first.bounding_box()
        result[label]={'first_row_top':box['y'],'first_row_width':box['width'],'count':page.locator('[data-log-row]').count()}
        assert box['width']>200
        qa.screenshot(page,'extra-1024-'+('video' if label=='Video' else 'all')+'.png')
    source=page.locator("summary[aria-label='Xem nguồn nhật ký']")
    source.click()
    expect(source.locator('..').get_by_text('Đã đọc',exact=True)).to_have_count(9)
    return result
def large(page,fixture):
    expect(qa.message(page,'LARGE_ROW_149')).to_be_visible()
    expect(page.locator('[data-log-row]')).to_have_count(100)
    qa.button(page,'Xem thêm 50 mục').click()
    expect(page.locator('[data-log-row]')).to_have_count(150)
    assert qa.button(page,'Xem thêm 50 mục').count()==0
    search=page.get_by_placeholder('Tìm trong các dòng đã tải…')
    search.fill('LARGE_ROW_001')
    search.press('Enter')
    expect(page.locator('[data-log-row]')).to_have_count(1)
    expect(qa.message(page,'LARGE_ROW_001')).to_be_visible()
    qa.button(page,'Xóa tìm kiếm').click()
    expect(page.locator('[data-log-row]')).to_have_count(100)
    qa.check_overflow(page)
    return {'initial_rows':100,'expanded_rows':150,'search_rows':1,'reset_rows':100}
def main():
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in qa.SOURCES}
    final=json.loads((HERE/'qa-polish-results.json').read_text())
    assert len(final['scenarios'])==17 and all(x['status']=='PASS' for x in final['scenarios'])
    assert final['source_sha256']==before and final['source_unchanged'] and final['build_unchanged']
    diffs={}
    for rel in before:
        diffs[rel]=''.join(difflib.unified_diff((HERE/'before'/rel).read_text().splitlines(True),(ROOT/rel).read_text().splitlines(True),fromfile='before/'+rel,tofile=rel))
    assert not diffs['frontend/src/features/logs/api/logsApi.ts'],'API changed outside refinement boundary'
    (HERE/'review-source-diff.txt').write_text('\n'.join(diffs.values()))
    results=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--no-sandbox','--disable-background-networking'])
        try:
            for name,fixture,width,test in [('video_and_all_sources_at1024',qa.Fixture(),1024,many_sources),('more_than100_rows_show_more_search_reset',LargeFixture(),1440,large)]:
                ctx=browser.new_context(viewport={'width':width,'height':1000})
                page=ctx.new_page()
                page.set_default_timeout(8000)
                page.route('**/*',fixture.handle)
                page.on('pageerror',lambda e,f=fixture:f.page_errors.append(str(e)))
                result={'name':name,'status':'PASS'}
                try:
                    page.goto(qa.BASE+'/app/go/logs',wait_until='domcontentloaded')
                    result['measurements']=test(page,fixture)
                    assert not fixture.unexpected and not fixture.page_errors
                except Exception:
                    result['status']='FAIL'
                    result['error']=traceback.format_exc()
                    qa.screenshot(page,'extra-failure-'+name+'.png')
                finally:
                    result['unexpected_requests']=fixture.unexpected
                    result['page_errors']=fixture.page_errors
                    results.append(result)
                    ctx.close()
                    print(name+'='+result['status'])
        finally:browser.close()
    unchanged=all(hashlib.sha256((ROOT/r).read_bytes()).hexdigest()==h for r,h in before.items())
    report={'fixture_only':True,'live_server_used':False,'private_preview_used':True,'source_unchanged':unchanged,'scenarios':results}
    (HERE/'qa-extra-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    passed=all(x['status']=='PASS' for x in results) and unchanged
    print('EXTRA_QA='+('PASS' if passed else 'FAIL'))
    return 0 if passed else 1
if __name__=='__main__':sys.exit(main())
