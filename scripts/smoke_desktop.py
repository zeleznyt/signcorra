"""Exercise the built executable with a synthetic project; no researcher files."""
import argparse
import json
import io
import hashlib
import zipfile
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from portable import build_review


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--executable',type=Path,required=True)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='SignCorra-smoke-') as tmp:
        root=Path(tmp);media=root/'prepared.mp4';media.write_bytes(b'fake synthetic HTTP media fixture')
        catalog={'batches':{'0001':[{'clip_id':'source01::x','candidate_labels':['source02::alpha'],'translation_raw':['alpha']}]},
                 'reference_bank':{'source02::alpha':[{'clip_id':'source02::x','label':'source02::alpha','speaker':'A','resource':'source02'}]}}
        payload={'batch':'0001','revision':1,'catalog_sha256':'a'*64,'states':{'source01::x':{'reviewed':True,'matches':{},'partial_matches':'1','flags':[]}}}
        project=root/'Review α space';manifest=build_review(catalog,[payload],lambda kind,cid:media,project)
        state=root/'client';log=(root/'runtime.log').open('w')
        command=[str(args.executable.resolve()),'--project',str(project/'project/project.json'),'--state-dir',str(state),'--no-browser','--keep-alive']
        if os.name!='nt':command+=['--headless']
        process=subprocess.Popen(command,stdout=log,stderr=log)
        try:
            runtime=state/'runtime.json'
            for _ in range(120):
                if process.poll() is not None:raise RuntimeError('Built app exited during startup: '+(root/'runtime.log').read_text())
                if runtime.exists():break
                time.sleep(.25)
            if not runtime.exists():raise RuntimeError('Built app did not publish readiness')
            info=json.loads(runtime.read_text());base='http://127.0.0.1:'+str(info['port'])
            def call(path,body=None):
                data=None if body is None else json.dumps(body).encode()
                headers={'X-SignCorra-Token':info['token']}
                if body is not None:headers.update({'Content-Type':'application/json','Origin':base})
                with urllib.request.urlopen(urllib.request.Request(base+path,data,headers),timeout=10) as r:return r.read()
            assert b'SIGNCORRA_TRANSPORT' in call('/remote-view.js')
            assert b'Remote data, local interface' in call('/remote-setup')
            with zipfile.ZipFile(io.BytesIO(call('/api/remote/setup-bundle'))) as service_zip:
                assert service_zip.testzip() is None
                service_files=json.loads(service_zip.read('SignCorra-remote-service/FILES.json'))
                for name,digest in service_files['sha256'].items():
                    raw_file=service_zip.read('SignCorra-remote-service/'+name)
                    assert hashlib.sha256(raw_file).hexdigest()==digest and b'\r\n' not in raw_file
                assert not any(name.endswith(('.html','.js','.mp4','.exe')) for name in service_zip.namelist())
            data=json.loads(call('/api/project'));assert data['manifest']['project_id']==manifest['project_id']
            # Repeated double-click must reuse the service, not fail a project lock.
            second=subprocess.run(command,stdout=log,stderr=log,timeout=15)
            assert second.returncode==0 and process.poll() is None
            assert json.loads(runtime.read_text())['port']==info['port']
            pair=manifest['pairs'][0]['id']
            call('/api/save',{'revision':0,'preferences':{'reviewer':'Synthetic expert','mode':'advanced','speed':.5},'pair':pair,'decision':'yes','comment':'Synthetic only'})
            results=json.loads(call('/api/results'));assert results['final'] and results['reviews'][pair]['decision']=='yes'
            call('/api/shutdown',{})
            process.wait(timeout=15);assert process.returncode==0
            # Reopen the same project: resume reviewer, mode, speed and decisions.
            process=subprocess.Popen(command,stdout=log,stderr=log)
            for _ in range(120):
                if process.poll() is not None:raise RuntimeError('Built app failed to resume')
                if runtime.exists():break
                time.sleep(.25)
            info=json.loads(runtime.read_text());base='http://127.0.0.1:'+str(info['port'])
            data=json.loads(call('/api/project'));prefs=data['progress']['preferences']
            assert prefs['reviewer']=='Synthetic expert' and prefs['mode']=='advanced' and prefs['speed']==.5
            assert data['progress']['reviews'][pair]['decision']=='yes'
            call('/api/shutdown',{});process.wait(timeout=15);assert process.returncode==0
            second_project=root/'Second project'
            second_manifest=build_review(catalog,[payload],lambda kind,cid:media,second_project,title='Second synthetic project')
            process=subprocess.Popen(command,stdout=log,stderr=log)
            for _ in range(120):
                if process.poll() is not None:raise RuntimeError('Built app failed before project-switch test')
                if runtime.exists():break
                time.sleep(.25)
            info=json.loads(runtime.read_text());base='http://127.0.0.1:'+str(info['port'])
            call('/api/open',{'path':str(second_project)})
            call('/api/save',{'revision':0,'preferences':{'reviewer':'Second expert','mode':'simple','speed':.75}})
            call('/api/shutdown',{});process.wait(timeout=15);assert process.returncode==0
            resume=[str(args.executable.resolve()),'--state-dir',str(state),'--no-browser','--keep-alive']
            if os.name!='nt':resume+=['--headless']
            process=subprocess.Popen(resume,stdout=log,stderr=log)
            for _ in range(120):
                if process.poll() is not None:raise RuntimeError('Built app failed to restore last project')
                if runtime.exists():break
                time.sleep(.25)
            info=json.loads(runtime.read_text());base='http://127.0.0.1:'+str(info['port'])
            data=json.loads(call('/api/project'))
            assert data['manifest']['project_id']==second_manifest['project_id']
            assert data['progress']['preferences']['reviewer']=='Second expert'
            assert data['progress']['preferences']['speed']==.75
            # Repeated ordinary launch keeps the active project, not the bundle default.
            assert subprocess.run(resume,stdout=log,stderr=log,timeout=15).returncode==0
            assert json.loads(call('/api/project'))['manifest']['project_id']==second_manifest['project_id']
            call('/api/shutdown',{});process.wait(timeout=15);assert process.returncode==0
            print('PASS: native startup, export/resume, remembered last project and repeated-launch safety')
        finally:
            if process.poll() is None:process.terminate();process.wait(timeout=10)
            log.close()


if __name__=='__main__':main()
