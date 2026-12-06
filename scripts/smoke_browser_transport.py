"""Exercise desktop requests in Chrome and Firefox, including a slow picker.

Uses synthetic fixtures and a fake SSH manager. This isolates local browser/API
transport from real authentication. No real account, key or dataset is used.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from desktop import Workspace,create_service
from portable import build_review
from test_portable import fixture
from smoke_browser import FakeRemote


def main():
    from playwright.sync_api import sync_playwright,expect
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    report=[]
    with tempfile.TemporaryDirectory(prefix='SignCorra-transport-') as tmp,sync_playwright() as pw:
        root=Path(tmp);catalog,payloads,provider=fixture(root)
        build_review(catalog,payloads,provider,root/'review')
        class Dialog:
            def choose(self,kind):time.sleep(6);return str(root/'review')
        for name in ('chrome','firefox'):
            workspace=Workspace(root/name,Dialog());workspace.open(root/'review')
            workspace.remote.close();workspace.remote=FakeRemote()
            server=create_service(workspace,auto_close=True,grace=1,startup=20)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            browser=pw.chromium.launch(channel='chrome') if name=='chrome' else pw.firefox.launch()
            row={'browser':name,'failures':[]};report.append(row)
            try:
                page=browser.new_page()
                page.on('requestfailed',lambda req:row['failures'].append({'method':req.method,'path':req.url.split('/')[-1],'error':req.failure}))
                page.goto('http://127.0.0.1:'+str(server.server_port)+'/#'+server.token)
                expect(page.locator('#selected-project')).not_to_have_text('Choose a project folder')
                page.locator('#open').click()
                expect(page.locator('#open')).to_be_enabled(timeout=15000)
                assert not page.locator('#status').evaluate('(e)=>e.classList.contains("error")'),page.locator('#status').inner_text()
                row['slow_picker']='pass'
                for transport in ('native','wsl'):
                    page.locator('#welcome-reviewer').fill('Transport reviewer')
                    page.locator('#welcome-mode').select_option('advanced')
                    page.locator('#remote-open').click()
                    for field,value in [('host','frontend.invalid'),('user','reviewer'),('endpoint','/shared/bridge/connection.json')]:page.locator('#remote-'+field).fill(value)
                    page.locator('#remote-transport').select_option(transport)
                    page.locator('#remote-save').click()
                    page.locator('#remote-home-connect').click()
                    expect(page.frame_locator('#remote-frame').locator('#groups video')).to_have_count(6)
                    page.locator('#home-button').click()
                    expect(page.locator('#home')).to_be_visible()
                    row[transport]='pass'
                expect(page.locator('#recent .current')).to_contain_text('Remote ·')
                before=page.evaluate("async()=> (await (await fetch('/api/home')).json()).remote_opened")
                page.locator('#recent .recent').filter(has_text='Local ·').click()
                expect(page.locator('#local-welcome-settings')).to_be_visible(timeout=15000)
                page.locator('#recent .recent').filter(has_text='Remote ·').click()
                expect(page.locator('#remote-home-connect')).to_be_visible()
                assert page.evaluate("async()=> (await (await fetch('/api/home')).json()).remote_opened")==before
                page.reload()
                expect(page.locator('#remote-home-connect')).to_be_visible()
                expect(page.locator('#recent .current')).to_contain_text('Remote ·')
                page.locator('#welcome-reviewer').fill('Resumed annotator')
                page.locator('#welcome-mode').select_option('simple')
                page.locator('#remote-home-connect').click()
                expect(page.frame_locator('#remote-frame').locator('#groups video')).to_have_count(1)
                expect(page.locator('#reviewer')).to_have_value('Resumed annotator')
                expect(page.locator('#mode')).to_have_value('simple')
                page.locator('#home-button').click()
                expect(page.locator('#home')).to_be_visible()
                row['welcome_remote_resume']='pass'
                row['status']='pass' 
            except Exception as error:
                row['status']='failed';row['error']=str(error);raise
            finally:
                (args.output/'transport.json').write_text(json.dumps(report,indent=2))
                browser.close();server.shutdown();thread.join();server.server_close();workspace.close()
    print(json.dumps(report))


if __name__=='__main__':main()
