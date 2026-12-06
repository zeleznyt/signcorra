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
import re
from pathlib import Path
import tempfile
import threading
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop import Workspace, create_service
from portable import build_review,build_matching

ROOT=Path(__file__).resolve().parents[1]


class FakeRemote:
    """Real JSON/video persistence fixture; fake SSH manager, no remote UI."""
    def __init__(self):
        from http.server import ThreadingHTTPServer
        sys.path.insert(0,str(ROOT/'tests'))
        from test_server import ReviewTests
        from data_service import DataHandler
        self.fixture=ReviewTests('test_saved_unicode_names_and_comments_are_utf8');self.fixture.setUp()
        fixture=self.fixture;requests=[];self.requests=requests
        fixture.app.video=lambda kind,clip:ROOT/'tests/fixtures/playback.mp4'
        class Handler(DataHandler):
            def do_GET(self):
                requests.append(('GET',self.path))
                if self.path=='/api/catalog':return self.json_response(dict(fixture.app.catalog,app_version='0.2.1',catalog_sha256=fixture.app.catalog_hash,capabilities=['clip-merge-v1','backup-restore-v1','pair-comments-v1']))
                super().do_GET()
            def do_POST(self):requests.append(('POST',self.path));super().do_POST()
            def log_message(self,*args):pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.server.app=fixture.app
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.phase='closed';self.stops=0;self.closed=False;self.profile={};self.serial=0
    def start(self,profile):self.profile=profile;self.phase='connected';self.serial+=1;return self.status()
    def status(self):return {'phase':self.phase,'session_id':'fixture-'+str(self.serial),'url':'http://127.0.0.1:'+str(self.server.server_port)+'/','message':self.phase,'name':'Synthetic remote','host':'frontend.invalid','profile_id':self.profile.get('id','')}
    def profile_for(self,session):
        if session!='fixture-'+str(self.serial):raise ValueError('Remote session ended')
        return self.profile['id']
    def target(self,session):
        if self.phase!='connected' or session!='fixture-'+str(self.serial):raise ValueError('Remote session ended')
        return {'port':self.server.server_port,'profile':self.profile['id']}
    def stop(self):self.stops+=1;self.phase='closed';return self.status()
    def close(self):
        if self.closed:return
        self.closed=True;self.server.shutdown();self.thread.join();self.server.server_close();self.fixture.tearDown()


def check_tab_lifetime(root,playwright,output):
    """Real Chrome tabs hold leases; unsent work survives a changed port."""
    from playwright.sync_api import expect
    workspace=Workspace(root/'lifetime-client')
    workspace.open(root/'One')
    server=create_service(workspace,auto_close=True,grace=.7,startup=10)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    browser=playwright.chromium.launch(channel='chrome')
    context=browser.new_context()
    base='http://127.0.0.1:'+str(server.server_port)
    try:
        page=context.new_page();page.goto(base+'/#'+server.token)
        expect(page.locator('#home')).to_be_visible()
        page.locator('#welcome-reviewer').fill('Lifetime tester')
        page.locator('#welcome-mode').select_option('simple');page.locator('#start').click()
        page.wait_for_function("document.getElementById('save-status').textContent==='Saved'")
        other=context.new_page();other.goto(base+'/')
        expect(other.locator('#home')).to_be_visible()
        page.close();other.wait_for_timeout(1300)
        assert thread.is_alive(),'Closing one browser tab stopped another'
        other.reload();expect(other.locator('#home')).to_be_visible()
        other.wait_for_timeout(1300);assert thread.is_alive(),'Refresh lost the lease'
        other.locator('#start').click()
        expect(other.locator('#review')).to_be_visible()
        other.wait_for_function("document.getElementById('save-status').textContent==='Saved'")
        other.route('**/api/save',lambda route:route.abort())
        def unavailable(*args,**kwargs):raise ValueError('Synthetic annotation storage unavailable')
        workspace.project.save_many=unavailable
        other.locator('#comment').fill('Durable browser-created draft')
        other.wait_for_function("document.getElementById('status').textContent.startsWith('UNSAVED:')")
        # Checkpoint is an independent write, not the failed annotation request.
        from browser_drafts import BrowserDrafts
        for _ in range(50):
            if BrowserDrafts(workspace.project).pending('simple'):break
            other.wait_for_timeout(100)
        assert BrowserDrafts(workspace.project).pending('simple')
        other.close();thread.join(timeout=10);assert not thread.is_alive()
    finally:
        if thread.is_alive():server.shutdown();thread.join(timeout=10)
        server.server_close();workspace.close();browser.close()
    # Restart on a new loopback origin: localStorage alone cannot recover this.
    workspace=Workspace(root/'lifetime-client');workspace.open(root/'One')
    server=create_service(workspace,auto_close=True,grace=.7,startup=10)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    browser=playwright.chromium.launch(channel='chrome')
    try:
        page=browser.new_page();page.goto('http://127.0.0.1:'+str(server.server_port)+'/#'+server.token)
        expect(page.locator('#home')).to_be_visible()
        page.locator('#start').click();expect(page.locator('#recovery')).to_be_visible()
        page.on('dialog',lambda dialog:dialog.accept())
        page.locator('#recover').click()
        expect(page.locator('#comment')).to_have_value('Durable browser-created draft')
        page.screenshot(path=str(output/'recovered-draft.png'),full_page=True)
        page.close();thread.join(timeout=10);assert not thread.is_alive()
    finally:
        if thread.is_alive():server.shutdown();thread.join(timeout=10)
        server.server_close();workspace.close();browser.close()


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
        payload={'batch':'0001','revision':1,'catalog_sha256':'a'*64,'states':{'source01::x':{'reviewed':True,'matches':{},'partial_matches':'1-2','flags':['uncertain'],'notes':'Original flagged explanation','reviewed_by':'Initial synthetic reviewer'}}}
        provider=lambda kind,cid:ROOT/'tests/fixtures/playback.mp4'
        first=root/'One';second=root/'Two'
        build_review(catalog,[payload],provider,first,title='Synthetic review one')
        build_review(catalog,[payload],provider,second,title='Synthetic review two')
        full=root/'projects/debug-full'
        matching_catalog=json.loads(json.dumps(catalog))
        matching_catalog['reference_bank']['source03::beta']=[{'clip_id':'source03::C','speaker':'C','resource':'source03'}]
        matching_catalog['batches']['0001'][0]['candidate_labels'].append('source03::beta')
        build_matching(matching_catalog,[payload],provider,full,title='DEBUG full matching',debug_only=True)
        keyboard_catalog=json.loads(json.dumps(catalog))
        keyboard_catalog['batches']['0001'].append(dict(keyboard_catalog['batches']['0001'][0],clip_id='source01::next'))
        build_matching(keyboard_catalog,[payload],provider,root/'projects/keyboard',title='DEBUG keyboard',debug_only=True)
        class Dialogs:
            def choose(self,kind):
                assert kind=='directory'
                return str(second)
        workspace=Workspace(root/'client',Dialogs(),base_dir=root)
        workspace.open(first)
        workspace.remote.close();workspace.remote=FakeRemote()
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
                expect(page.locator('#home')).to_be_visible()
                expect(page.locator('#selected-project')).to_have_text('Synthetic review one')
                expect(page.locator('#recent .current')).to_contain_text('Synthetic review one')
                expect(page.locator('#recent .current')).to_contain_text('Not opened on this device yet')
                expect(page.locator('#review')).to_be_hidden()
                expect(page.locator('#start')).to_be_disabled()
                page.locator('#welcome-reviewer').fill('Synthetic expert')
                page.locator('#welcome-mode').select_option('simple')
                page.screenshot(path=str(args.output/'welcome.png'),full_page=True)
                page.locator('#start').click()
                expect(page.locator('#review')).to_be_visible()
                expect(page.locator('#source-comment')).to_have_text('Original flagged explanation')
                expect(page.locator('#source-comment')).to_be_visible()
                expect(page.locator('#comparison-question')).to_contain_text('same form of signing')
                expect(page.locator('#comment')).to_be_visible()
                page.locator('#yes').click()
                page.locator('#comment').fill('First synthetic comment')
                page.keyboard.press('ArrowRight')
                expect(page.locator('#position')).to_contain_text('Comparison 1 / 2')
                page.locator('#comparison-question').click()
                page.keyboard.press('ArrowRight')
                expect(page.locator('#position')).to_contain_text('Comparison 2 / 2')
                with page.expect_download() as downloaded:
                    page.locator('#export').click()
                partial_path=args.output/'synthetic-progress.json'
                downloaded.value.save_as(str(partial_path))
                incomplete=json.loads(partial_path.read_text())
                assert not incomplete['final'] and incomplete['schema']=='signcorra-progress-export-v1'
                assert len(incomplete['remaining'])==1
                assert any(r['comment']=='First synthetic comment' for r in incomplete['reviews'].values())
                page.locator('#no').click()
                page.locator('#speed').select_option('0.5')
                page.locator('#play').click()
                page.wait_for_function("Array.from(document.querySelectorAll('video')).every(v=>v.readyState>=2 && v.currentTime>0.1 && v.playbackRate===0.5)")
                page.locator('#play').click()
                expect(page.locator('#play')).to_have_text('Resume together')
                page.screenshot(path=str(args.output/'simple.png'),full_page=True)

                page.locator('#mode').select_option('advanced')
                expect(page.locator('#matching-panel')).to_be_visible()
                expect(page.locator('#review')).to_be_hidden()
                frame=page.frame_locator('#matching-frame')
                expect(frame.locator('#main')).to_be_visible()
                expect(frame.locator('#source video')).to_have_count(1)
                frame.locator('#desktop-tools summary').first.click()
                frame.locator('.batch-overview summary').click()
                expect(frame.locator('#desktop-tools')).to_have_attribute('open','')
                expect(frame.locator('.batch-overview')).to_have_attribute('open','')
                frame.locator('#desktop-tools summary').first.click()
                expect(frame.locator('#desktop-tools')).not_to_have_attribute('open','')
                expect(frame.locator('[data-number]')).to_have_count(2)
                expect(frame.locator('#speed')).to_have_value('0.5')
                frame.locator('#play').click()
                expect(frame.locator('#play')).to_have_text('Pause all')
                frame.locator('#play').click()
                expect(frame.locator('#play')).to_have_text('Resume all')
                expect(frame.locator('#pause')).to_be_hidden()
                # These are controls in the original viewer.js, not a second grid.
                if not frame.locator('[data-number="1"] .reference-comments').evaluate('(e)=>e.open'):frame.locator('[data-number="1"] .reference-comments summary').click()
                expect(frame.locator('[data-number="2"] textarea')).to_be_visible()
                frame.locator('[data-number="1"] textarea').fill('Updated first comment')
                frame.locator('[data-number="2"] textarea').fill('Second comment')
                frame.locator('[data-number="1"] [data-match]').click()
                frame.locator('[data-number="2"] [data-no]').click()
                expect(frame.locator('#save-indicator')).to_contain_text('Saved')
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

                # A browser draft survives refresh and is explicitly previewed.
                page.locator('#mode').select_option('advanced')
                expect(frame.locator('#main')).to_be_visible()
                frame.locator('#main').evaluate('''async () => {
                  const id=window.SIGNCORRA_WORKSPACE.id;
                  const value=await api('/api/state/0001');
                  value.states['source01::x'].pair_comments['1']='Recovered after refresh';
                  value.reviewer='Synthetic expert';
                  value.base_revisions={'source01::x':value.revision};
                  value.schema='signcorra-pending-backup-v3';
                  localStorage.setItem('signcorra-pending-'+id+'-refresh-test',JSON.stringify(value));
                }''')
                page.reload()
                expect(page.locator('#home')).to_be_visible()
                page.locator('#start').click()
                expect(frame.locator('#main')).to_be_visible()
                if not frame.locator('#desktop-tools').evaluate('(e)=>e.open'):frame.locator('#desktop-tools summary').first.click()
                frame.locator('#recover-drafts').click()
                frame.get_by_role('button',name=re.compile('Restore browser draft')).click()
                expect(frame.locator('#recovery-title')).to_contain_text('Preview backup')
                frame.locator('#apply-recovery').click()
                expect(frame.locator('[data-number="1"] textarea')).to_have_value('Recovered after refresh')
                page.locator('#mode').select_option('simple')
                expect(page.locator('#comment')).to_have_value('Recovered after refresh')
                with page.expect_download() as downloaded:
                    page.locator('#export').click()
                downloaded.value.save_as(str(destination))
                assert any(r['comment']=='Recovered after refresh' for r in json.loads(destination.read_text())['reviews'].values())

                page.locator('#home-button').click()
                expect(page.locator('#welcome-reviewer')).to_have_value('Synthetic expert')
                before_selection=json.loads(page.evaluate("async()=>JSON.stringify(await (await fetch('/api/home')).json())"))['recent']
                page.locator('#open').click()
                expect(page.locator('#selected-project')).to_have_text('Synthetic review two')
                after_selection=json.loads(page.evaluate("async()=>JSON.stringify(await (await fetch('/api/home')).json())"))['recent']
                previous_paths={entry['path'] for entry in before_selection}
                assert [entry for entry in after_selection if entry['path'] in previous_paths]==before_selection
                assert all('opened_at' not in entry for entry in after_selection if entry['path'] not in previous_paths)
                page.locator('#welcome-reviewer').fill('Second synthetic expert')
                page.locator('#welcome-mode').select_option('advanced')
                page.locator('#start').click()
                expect(frame.locator('#main')).to_be_visible()
                expect(page.locator('#reviewer')).to_have_value('Second synthetic expert')
                page.locator('#home-button').click()
                page.locator('#recent .recent').filter(has_text='Synthetic review one').click()
                expect(page.locator('#welcome-reviewer')).to_have_value('Synthetic expert')
                expect(page.locator('#welcome-mode')).to_have_value('simple')
                page.locator('#start').click()
                expect(page.locator('#comment')).to_have_value('Recovered after refresh')
                page.locator('#progress-file').set_input_files(str(partial_path))
                expect(page.locator('#progress-import-dialog')).to_be_visible()
                expect(page.locator('#progress-import-summary')).to_contain_text('1 conflicts')
                for select in page.locator('.progress-resolution').all():select.select_option('saved')
                page.locator('.progress-resolution').first.select_option('incoming')
                page.screenshot(path=str(args.output/'progress-import.png'),full_page=True)
                page.locator('#apply-progress-import').click()
                expect(page.locator('#progress-import-dialog')).not_to_be_visible()
                expect(page.locator('#comment')).to_have_value('First synthetic comment')
                page.locator('#progress-file').set_input_files(str(destination))
                expect(page.locator('#progress-import-dialog')).to_be_visible()
                expect(page.locator('#apply-progress-import')).to_be_enabled()
                for select in page.locator('.progress-resolution').all():select.select_option('incoming')
                page.locator('#apply-progress-import').click()
                expect(page.locator('#comment')).to_have_value('Recovered after refresh')

                # A complete matching project retains every class and Partial match.
                page.locator('#home-button').click()
                page.locator('#recent .recent').filter(has_text='DEBUG full matching').click()
                page.locator('#welcome-reviewer').fill('Matching tester')
                page.locator('#welcome-mode').select_option('advanced')
                page.locator('#start').click()
                expect(frame.locator('#main')).to_be_visible()
                expect(frame.locator('.alternative-row')).to_have_count(2)
                expect(frame.locator('#source-review')).to_be_visible()
                expect(frame.locator('#source-review')).to_have_js_property('tagName','SECTION')
                expect(frame.locator('[data-item-flag="uncertain"]')).to_be_visible()
                expect(frame.locator('[data-number]')).to_have_count(3)
                expect(frame.locator('[data-number="1"] [data-match]')).to_have_text('Match')
                expect(frame.locator('[data-number="1"] [data-partial]')).to_contain_text('Partial match')
                expect(frame.locator('[data-number="1"] [data-no]')).to_have_text('No')
                frame.locator('[data-number="1"] [data-match]').click()
                frame.locator('[data-number="2"] [data-no]').click()
                expect(frame.locator('[data-item-flag="partial_group"]')).to_be_checked()
                frame.locator('[data-number="3"] [data-match]').click()
                expect(frame.locator('[data-item-flag="multiple_labels"]')).to_be_checked()
                for number in (1,2,3):frame.locator(f'[data-number="{number}"] [data-no]').click()
                expect(frame.locator('[data-item-flag="no_match"]')).to_be_checked()
                partial_height=frame.locator('[data-number="1"] [data-partial]').bounding_box()['height']
                frame.locator('[data-number="1"] [data-partial]').click()
                assert abs(frame.locator('[data-number="1"] [data-partial]').bounding_box()['height']-partial_height)<1
                expect(frame.locator('[data-item-flag="no_match"]')).not_to_be_checked()
                frame.locator('[data-number="2"] [data-no]').click()
                frame.locator('[data-number="3"] [data-match]').click()
                expect(frame.locator('#notes')).to_have_value('Original flagged explanation')
                frame.locator('#notes').fill('Updated source explanation')
                if not frame.locator('[data-number="1"] .reference-comments').evaluate('(e)=>e.open'):frame.locator('[data-number="1"] .reference-comments summary').click()
                frame.locator('[data-number="1"] textarea').fill('Variant observation')
                page.locator('#mode').select_option('simple')
                expect(page.locator('#pair-status')).to_contain_text('Partial match')
                expect(page.locator('#comment')).to_have_value('Variant observation')
                expect(page.locator('#source-comment')).to_have_text('Updated source explanation')
                expect(page.locator('#source-editor')).to_be_hidden()
                page.locator('#mode').select_option('advanced')
                expect(frame.locator('#main')).to_be_visible()
                page.screenshot(path=str(args.output/'full-matching.png'),full_page=True)
                page.locator('#home-button').click()
                page.locator('#recent .recent').filter(has_text='DEBUG keyboard').click()
                page.locator('#welcome-reviewer').fill('Keyboard tester')
                page.locator('#welcome-mode').select_option('advanced');page.locator('#start').click()
                expect(frame.locator('#main')).to_be_visible()
                expect(frame.locator('#clips button.active')).to_contain_text('1')
                frame.locator('#notes').fill('First source keyboard note')
                page.keyboard.press('ArrowRight')
                expect(frame.locator('#clips button.active')).to_contain_text('1')
                frame.locator('#source-labels').click();page.keyboard.press('ArrowRight')
                expect(frame.locator('#clips button.active')).to_contain_text('2')
                page.keyboard.press('ArrowLeft')
                expect(frame.locator('#clips button.active')).to_contain_text('1')
                expect(frame.locator('#notes')).to_have_value('First source keyboard note')
                page.locator('header h1').click();page.keyboard.press('ArrowRight')
                expect(frame.locator('#clips button.active')).to_contain_text('2')

                page.locator('#home-button').click()
                page.locator('#welcome-reviewer').fill('Remote synthetic reviewer')
                page.locator('#welcome-mode').select_option('advanced')
                page.locator('#remote-open').click()
                expect(page.locator('#connection-settings')).to_be_visible()
                page.locator('#remote-guide-open').click()
                expect(page.frame_locator('#remote-guide-frame').locator('h1')).to_have_text('Remote data, local interface')
                assert len(page.context.pages)==1
                page.locator('#remote-guide-close').click()
                expect(page.locator('#connection-settings')).to_be_visible()
                page.locator('#remote-type').select_option('direct')
                expect(page.locator('#bridge-fields')).to_be_hidden()
                expect(page.locator('#direct-fields')).to_be_visible()
                page.locator('#remote-auth').select_option('password')
                expect(page.locator('#remote-auth-help')).to_contain_text('never saved')
                page.locator('#remote-type').select_option('bridge')
                expect(page.locator('#remote-auth')).to_have_value('auto')
                page.route('**/api/ssh/inspect',lambda route:route.fulfill(json={'keys':[{'source':'file','path':'/synthetic/key','fingerprint':'SHA256:synthetic','usable':True,'public_key':'ssh-ed25519 c3ludGhldGlj SignCorra'}],'agent':'unavailable','default_path':'/synthetic/new-key'}))
                page.locator('#ssh-key-tools > summary').click();page.locator('#ssh-inspect').click()
                page.locator('#ssh-key-list button').click()
                expect(page.locator('#remote-key')).to_have_value('/synthetic/key')
                expect(page.locator('#ssh-public')).to_have_value('ssh-ed25519 c3ludGhldGlj SignCorra')
                page.locator('#ssh-authorize').click()
                expect(page.locator('#ssh-message')).to_contain_text('Confirm public-key authorization first')
                page.locator('#remote-key').fill('');page.locator('#remote-auth').select_option('auto')
                page.locator('#ssh-key-tools > summary').click()
                page.locator('#remote-name').fill('Synthetic remote')
                page.locator('#remote-host').fill('frontend.invalid')
                page.locator('#remote-user').fill('reviewer')
                page.locator('#remote-endpoint').fill('/shared/bridge/connection.json')
                page.locator('#remote-save').click()
                expect(page.locator('#connection-settings')).not_to_be_visible()
                expect(page.locator('#remote-home-connect')).to_have_text('Connect: Synthetic remote')
                page.route('**/api/remote/status',lambda route:route.fulfill(json={'phase':'failed','message':'Permission denied (publickey). Authentication was rejected.'}),times=1)
                page.locator('#remote-home-connect').click()
                expect(page.locator('#remote-action-help')).to_contain_text('Find, reuse or create an SSH key')
                expect(page.locator('#remote-cancel')).to_be_hidden()
                assert page.locator('#ssh-key-tools').evaluate('(e)=>e.open')
                page.locator('#remote-save').click()
                workspace.remote.stops=0
                page.locator('#remote-home-connect').click()
                remote_frame=page.frame_locator('#remote-frame')
                expect(remote_frame.locator('#main')).to_be_visible()
                expect(remote_frame.locator('#app-version')).to_contain_text('0.3.')
                expect(remote_frame.locator('#groups video')).to_have_count(6)
                batch_colors=remote_frame.locator('body').evaluate("""() => {
                    batchProgress[batch]=1;
                    renderBatchProgress();
                    const select=document.getElementById('batch');
                    return [getComputedStyle(select).backgroundColor,
                            getComputedStyle(select.selectedOptions[0]).backgroundColor];
                }""")
                assert batch_colors==['rgb(255, 255, 255)','rgb(230, 247, 237)'],batch_colors
                expect(remote_frame.locator('#playback-status')).to_contain_text('All videos ready')
                expect(page.locator('#reviewer')).to_have_value('Remote synthetic reviewer')
                original_preferences=workspace.remote_client.preferences
                def slow_preferences(profile,value=None):
                    import time
                    if value is not None:time.sleep(2)
                    return original_preferences(profile,value)
                workspace.remote_client.preferences=slow_preferences
                remote_frame.locator('#speed').select_option('0.5')
                page.locator('#mode').select_option('simple')
                expect(remote_frame.locator('body')).to_have_class(re.compile('remote-simple'),timeout=1000)
                workspace.remote_client.preferences=original_preferences
                expect(remote_frame.locator('#groups video')).to_have_count(1)
                page.keyboard.press('ArrowRight')
                expect(remote_frame.locator('#remote-simple-position')).to_contain_text('Comparison 2 /')
                page.keyboard.press('ArrowLeft')
                expect(remote_frame.locator('#remote-simple-position')).to_contain_text('Comparison 1 /')
                source_box=remote_frame.locator('#source video').bounding_box();reference_box=remote_frame.locator('#groups video').bounding_box()
                assert abs(source_box['y']-reference_box['y'])<3,(source_box,reference_box)
                remote_frame.locator('#source-labels').evaluate('(e)=>e.textContent="Long original alternative label ".repeat(18)')
                remote_frame.locator('body').evaluate('()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
                source_box=remote_frame.locator('#source video').bounding_box();reference_box=remote_frame.locator('#groups video').bounding_box()
                assert abs(source_box['y']-reference_box['y'])<3,(source_box,reference_box)
                remote_frame.locator('#remote-simple-yes').click()
                remote_frame.locator('#remote-simple-comment').fill('Per-reference remote comment')
                remote_frame.locator('#remote-simple-next').click()
                expect(remote_frame.locator('#remote-simple-position')).to_contain_text('Comparison 2 /')
                remote_frame.locator('#remote-simple-no').click()
                page.screenshot(path=str(args.output/'remote-simple.png'),full_page=True)
                page.locator('#mode').select_option('advanced')
                expect(remote_frame.locator('#groups video')).to_have_count(6)
                expect(remote_frame.locator('[data-number="1"] [data-match]')).to_have_attribute('aria-pressed','true')
                expect(remote_frame.locator('[data-number="2"] [data-no]')).to_have_attribute('aria-pressed','true')
                expect(remote_frame.locator('[data-number="1"] textarea')).to_have_value('Per-reference remote comment')
                remote_frame.locator('[data-number="3"] [data-partial]').click()
                page.locator('#mode').select_option('simple')
                expect(remote_frame.locator('#remote-simple-decision')).to_contain_text('Partial match')
                page.locator('#mode').select_option('advanced')
                expect(remote_frame.locator('#groups video')).to_have_count(6)
                page.screenshot(path=str(args.output/'remote-advanced.png'),full_page=True)
                page.route('**/remote-api/*/api/state/*',lambda route:route.abort() if route.request.method=='POST' else route.continue_())
                page.locator('#reviewer').fill('Remote synthetic reviewer');page.locator('#reviewer').blur()
                remote_frame.locator('#speed').select_option('0.5')
                remote_frame.locator('#notes').fill('Unsent remote annotation')
                expect(remote_frame.locator('#save-indicator')).to_contain_text('UNSAVED')
                page.locator('#home-button').click()
                expect(page.locator('#remote-workspace-message')).to_contain_text('Workspace remains open')
                assert workspace.remote.stops==0
                profile=workspace.remote.profile['id']
                assert workspace.remote_client.drafts(profile)
                # Simulate lost browser-origin storage: only the desktop's private
                # disk copy can rehydrate this pending snapshot after reload.
                page.evaluate("()=>{for(const key of Object.keys(localStorage))if(key.startsWith('signcorra-pending-'))localStorage.removeItem(key)}")
                page.once('dialog',lambda dialog:dialog.accept())
                page.reload()
                expect(remote_frame.locator('#main')).to_be_visible()
                expect(remote_frame.locator('#reviewer')).to_have_value('Remote synthetic reviewer')
                expect(remote_frame.locator('#speed')).to_have_value('0.5')
                remote_frame.locator('#desktop-tools > summary').click()
                remote_frame.locator('#recover-drafts').click()
                remote_frame.get_by_role('button',name=re.compile('Restore browser draft')).first.click()
                expect(remote_frame.locator('#recovery-title')).to_contain_text('Preview backup')
                expect(remote_frame.locator('#recovery-body')).to_contain_text('Per-reference remote comment')
                remote_frame.locator('#apply-recovery').click()
                try:expect(remote_frame.locator('#recovery-title')).to_have_text('Recovery applied')
                except Exception:
                    diagnostic=remote_frame.locator('body').evaluate("()=>({status:document.getElementById('status').textContent,reviewer,dirty:Object.keys(dirtyClips),preview:restoreContext?.preview,choices:restoreContext?.choices})")
                    (args.output/'remote-recovery-diagnostic.json').write_text(json.dumps(diagnostic,indent=2))
                    print(json.dumps(diagnostic));raise
                expect(remote_frame.locator('#notes')).to_have_value('Unsent remote annotation')
                assert workspace.remote.fixture.app.payload('0001')['states']['example']['notes']=='Unsent remote annotation'
                # Exercise a burst in one event-loop turn, beyond the last pair.
                remote_frame.locator('body').evaluate("""async () => {
                    const transport=window.SIGNCORRA_TRANSPORT;
                    transport.mode='simple';
                    render();
                    for(let i=0;i<20;i++)transport.navigateComparison(1);
                    await transport.navigationChain;
                }""")
                expect(remote_frame.locator('#remote-simple-position')).to_have_text('Comparison 6 / 6')
                assert workspace.remote_client.drafts(profile)==[]
                page.unroute('**/remote-api/*/api/state/*')
                page.locator('#home-button').click()
                expect(page.locator('#home')).to_be_visible()
                assert workspace.remote.stops==1
                assert not any(path in ('/','/viewer.js','/remote-view.js') for method,path in workspace.remote.requests)
                # Reconnect in Advanced and exercise the real preference API
                # with a second batch whose second source is distinctly named.
                def second_batch_catalog(route):
                    response=route.fetch()
                    value=response.json()
                    first=value['batches']['0001'][0]
                    value['batches']['0002']=[first,dict(first,clip_id='resume-source')]
                    route.fulfill(response=response,json=value)
                page.route('**/remote-api/*/api/catalog',second_batch_catalog)
                page.route('**/remote-api/*/api/state/0002',lambda route:route.fulfill(json={'revision':0,'states':{}}))
                page.locator('#welcome-mode').select_option('advanced')
                page.locator('#remote-home-connect').click()
                expect(remote_frame.locator('#main')).to_be_visible()
                remote_frame.locator('#desktop-tools').evaluate('(e)=>e.open=true')
                remote_frame.locator('#batch').select_option('0002')
                remote_frame.locator('#clips button').nth(1).click()
                expect(remote_frame.locator('#clip-id')).to_have_text('resume-source')
                page.locator('#home-button').click()
                expect(page.locator('#home')).to_be_visible()
                page.locator('#remote-home-connect').click()
                expect(remote_frame.locator('#clip-id')).to_have_text('resume-source')
                expect(remote_frame.locator('#batch')).to_have_value('0002')
                page.locator('#home-button').click()
                expect(page.locator('#home')).to_be_visible()
                expect(page.locator('#remote-saved')).to_contain_text('Synthetic remote')
                page.locator('#recent .recent').filter(has_text='Synthetic review one').click()
                page.locator('#start').click()
                page.locator('#mode').select_option('advanced')
                expect(frame.locator('#main')).to_be_visible()
                if not frame.locator('[data-number="1"] .reference-comments').evaluate('(e)=>e.open'):frame.locator('[data-number="1"] .reference-comments summary').click()
                frame.locator('[data-number="1"] textarea').fill('Saved by exit')
                page.locator('#exit').click()
                expect(page.locator('#closed')).to_be_visible()
                expect(page.locator('#review')).to_be_hidden()
                expect(page.locator('#home')).to_be_hidden()
                expect(page.locator('#matching-panel')).to_be_hidden()
                expect(page.locator('video')).to_have_count(0)
                expect(page.locator('#mode')).to_be_disabled()
                saved=json.loads((first/'project/progress.json').read_text())
                assert any(r['comment']=='Saved by exit' for r in saved['reviews'].values())
                page.screenshot(path=str(args.output/'closed.png'),full_page=True)
                thread.join(timeout=10)
                assert not thread.is_alive()
                assert not errors,errors
                report={'result':'pass','browser':browser.version,'checks':['real H264 playback at 0.5x','welcome and original Advanced viewer','Simple/original Advanced shared answers/comments and save-before-exit','final JSON download and explicit Advanced draft recovery after refresh','folder-picker API and per-project preferences','shutdown removes media and stops backend'],'native_dialog_focus':'requires manual Windows check'}
                (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
                browser.close()
                workspace.close()
                check_tab_lifetime(root,playwright,args.output)
        finally:
            if thread.is_alive():server.shutdown();thread.join(timeout=10)
            server.server_close();workspace.close()
    print('PASS: real Chromium layouts, H264 playback, comments, project switching, export and shutdown')


if __name__=='__main__':main()
