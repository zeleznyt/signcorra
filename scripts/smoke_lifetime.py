"""Exercise automatic quit/relaunch with real processes and HTTP event streams.

No browser or real recordings are required. The browser test separately verifies
that tab/pagehide events drive these endpoints. --executable tests a native build;
without it, run the source launcher in the current Python environment.
"""
import argparse
import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from portable import build_review


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable',type=Path)
    args=parser.parse_args()
    launcher=[str(args.executable.resolve())] if args.executable else [sys.executable,str(Path(__file__).resolve().parents[1]/'desktop.py')]
    with tempfile.TemporaryDirectory(prefix='SignCorra-lifetime-') as tmp:
        root=Path(tmp);media=root/'clip.mp4';media.write_bytes(b'synthetic')
        catalog={'batches':{'0001':[{'clip_id':'source01::x','candidate_labels':['source02::alpha'],'translation_raw':['alpha']}]},'reference_bank':{'source02::alpha':[{'clip_id':'source02::a','resource':'source02','speaker':'A'}]}}
        payload={'batch':'0001','revision':1,'catalog_sha256':'a'*64,'states':{'source01::x':{'reviewed':True,'matches':{},'partial_matches':'1','flags':[]}}}
        manifest=build_review(catalog,[payload],lambda kind,cid:media,root/'review')
        state=root/'client';runtime=state/'runtime.json'
        command=launcher+['--project',str(root/'review/project/project.json'),'--state-dir',str(state),'--headless','--no-browser','--idle-timeout','0.5','--startup-timeout','5']
        processes=[]
        with (root/'runtime.log').open('w') as log:
            def launch():
                p=subprocess.Popen(command,stdout=log,stderr=log);processes.append(p)
                for _ in range(120):
                    if p.poll() is not None:raise AssertionError((root/'runtime.log').read_text())
                    if runtime.exists():return p,json.loads(runtime.read_text())
                    time.sleep(.1)
                raise AssertionError('No readiness record')
            def call(info,path,body=None):
                base='http://127.0.0.1:'+str(info['port'])
                headers={'X-SignCorra-Token':info['token'],'Origin':base,'Content-Type':'application/json'}
                with urllib.request.urlopen(urllib.request.Request(base+path,None if body is None else json.dumps(body).encode(),headers),timeout=5) as response:return json.loads(response.read())
            def presence(info,tab,lease):
                c=http.client.HTTPConnection('127.0.0.1',info['port'],timeout=5)
                c.request('GET','/api/presence?tab='+tab+'&lease='+lease,headers={'X-SignCorra-Token':info['token']})
                r=c.getresponse();assert r.status==200 and r.fp.readline()==b'data: ready\n';r.fp.readline()
                return c,r
            try:
                process,info=launch()
                c,r=presence(info,'one','first');c2,r2=presence(info,'two','first')
                pair=manifest['pairs'][0]['id']
                call(info,'/api/save',{'revision':0,'pair':pair,'decision':'yes','comment':'Saved before closing','pair_reviewer':'Synthetic reviewer'})
                pending={'pair':pair,'decision':'no','comment':'Unsent durable comment','pair_reviewer':'Synthetic reviewer'}
                call(info,'/api/checkpoint',{'project_id':manifest['project_id'],'client_id':'simple-test','sequence':1,'kind':'simple','content':{'edits':{pair:pending}}})
                call(info,'/api/leave',{'tab':'one','lease':'first'});r.close();c.close()
                time.sleep(1.3);assert process.poll() is None,'Closing one tab stopped another'
                call(info,'/api/leave',{'tab':'two','lease':'first'});r2.close();c2.close()
                # Immediate double-click during the grace reuses the same process.
                result=subprocess.run(command,stdout=log,stderr=log,timeout=10)
                assert result.returncode==0 and process.poll() is None
                c,r=presence(info,'one','reopened')
                time.sleep(1.3);assert process.poll() is None
                call(info,'/api/leave',{'tab':'one','lease':'reopened'});r.close();c.close()
                process.wait(timeout=10);assert process.returncode==0
                assert not runtime.exists()
                process,second=launch()
                assert second['port']==info['port'],'Preferred loopback port not reused'
                data=call(second,'/api/project')
                assert data['progress']['reviews'][pair]['comment']=='Saved before closing'
                assert data['drafts'][0]['content']['edits'][pair]['comment']=='Unsent durable comment'
                # A launcher without an opened tab also exits, without hidden processes.
                process.wait(timeout=10);assert process.returncode==0
                print('PASS: last-tab quit, multi-tab safety, immediate reopen, process restart, persisted saves/checkpoints and startup timeout')
            finally:
                for p in processes:
                    if p.poll() is None:p.terminate();p.wait(timeout=10)


if __name__=='__main__':main()
