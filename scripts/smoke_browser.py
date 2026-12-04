"""Real Chromium check of prepared-review layouts, playback and shutdown.

Uses an existing Google Chrome installation; downloads no browser/media toolchain.
Run with optional requirements-browser.txt dependencies in an isolated CI/test
environment. The normal application has no Playwright/browser install dependency.
The sole media fixture is an intentionally generated moving test pattern.
Native folder focus is a separate manual OS check: this harness substitutes the
picker result, then follows the real authenticated API and project-switch UI.
Screenshots/results contain only synthetic project metadata.
"""
import argparse
import json
from pathlib import Path
import tempfile
import threading
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop import Workspace, create_service
from portable import build_review

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    from playwright.sync_api import sync_playwright, expect
    with tempfile.TemporaryDirectory(prefix='SignCorra-browser-') as tmp:
        root=Path(tmp)
        catalog={'batches':{'0001':[{'clip_id':'source01::x','candidate_labels':['source02::alpha'],'translation_raw':['alpha']}]},
                 'reference_bank':{'source02::alpha':[{'clip_id':'source02::'+name,'label':'source02::alpha','speaker':name,'resource':'source02'} for name in ('A','B')]}}
        payload={'batch':'0001','revision':1,'catalog_sha256':'a'*64,'states':{'source01::x':{'reviewed':True,'matches':{},'partial_matches':'1-2','flags':[]}}}
        provider=lambda kind,cid:ROOT/'tests/fixtures/playback.mp4'
        first=root/'One';second=root/'Two'
        build_review(catalog,[payload],provider,first,title='Synthetic review one')
        build_review(catalog,[payload],provider,second,title='Synthetic review two')
        class Dialogs:
            def choose(self,kind):
                assert kind=='directory'
                return str(second)
        workspace=Workspace(root/'client',Dialogs())
        workspace.open(first)
        server=create_service(workspace)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        errors=[]
        try:
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch(channel='chrome')
                context=browser.new_context(viewport={'width':1400,'height':1000},accept_downloads=True)
                page=context.new_page()
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto('http://127.0.0.1:'+str(server.server_port)+'/#'+server.token)
                expect(page.locator('#review')).to_be_visible()
                page.locator('#reviewer').fill('Synthetic expert')
                page.locator('#reviewer').blur()
                page.locator('#yes').click()
                page.locator('#comment').fill('First synthetic comment')
                page.locator('#next').click()
                expect(page.locator('#position')).to_contain_text('Comparison 2 / 2')
                page.locator('#no').click()
                page.locator('#speed').select_option('0.5')
                page.locator('#play').click()
                page.wait_for_function("Array.from(document.querySelectorAll('video')).every(v=>v.readyState>=2 && v.currentTime>0.1 && v.playbackRate===0.5)")
                page.locator('#pause').click()
                page.screenshot(path=str(args.output/'simple.png'),full_page=True)

                page.locator('#mode').select_option('advanced')
                expect(page.locator('#advanced-comparison')).to_be_visible()
                expect(page.locator('#simple-comparison')).to_be_hidden()
                expect(page.locator('.reference-card')).to_have_count(2)
                expect(page.locator('video')).to_have_count(3)
                page.wait_for_function("Array.from(document.querySelectorAll('video')).every(v=>v.readyState>=2)")
                comments=page.locator('.reference-card textarea')
                comments.nth(0).fill('Updated first comment')
                comments.nth(1).fill('Second comment')
                page.locator('.reference-card').nth(1).get_by_role('button',name='NO',exact=True).click()
                page.screenshot(path=str(args.output/'advanced.png'),full_page=True)
                page.locator('#mode').select_option('simple')
                expect(page.locator('#comment')).to_have_value('Second comment')
                page.locator('#previous').click()
                expect(page.locator('#comment')).to_have_value('Updated first comment')
                with page.expect_download() as downloaded:
                    page.locator('#export').click()
                destination=args.output/'synthetic-results.json'
                downloaded.value.save_as(str(destination))
                results=json.loads(destination.read_text())
                assert {r['decision'] for r in results['reviews'].values()}=={'yes','no'}

                page.locator('#home-button').click()
                page.locator('#open').click()
                expect(page.locator('#project-title')).to_have_text('Synthetic review two')
                page.locator('#reviewer').fill('Second synthetic expert')
                page.locator('#reviewer').blur()
                page.locator('#home-button').click()
                page.locator('#recent .recent').filter(has_text='Synthetic review one').click()
                expect(page.locator('#reviewer')).to_have_value('Synthetic expert')
                expect(page.locator('#comment')).to_have_value('Updated first comment')
                page.locator('#exit').click()
                expect(page.locator('#closed')).to_be_visible()
                expect(page.locator('#review')).to_be_hidden()
                expect(page.locator('#home')).to_be_hidden()
                expect(page.locator('video')).to_have_count(0)
                expect(page.locator('#mode')).to_be_disabled()
                page.screenshot(path=str(args.output/'closed.png'),full_page=True)
                thread.join(timeout=10)
                assert not thread.is_alive()
                assert not errors,errors
                report={'result':'pass','browser':browser.version,'checks':['real H264 playback at 0.5x','simple and grouped advanced layouts','per-card comment flush and shared decisions','final JSON download','folder-picker API and per-project preferences','shutdown removes media and stops backend'],'native_dialog_focus':'requires manual Windows check'}
                (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
                browser.close()
        finally:
            if thread.is_alive():server.shutdown();thread.join(timeout=10)
            server.server_close();workspace.close()
    print('PASS: real Chromium layouts, H264 playback, comments, project switching, export and shutdown')


if __name__=='__main__':main()
