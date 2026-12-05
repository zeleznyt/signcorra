"""Synthetic coordinator -> native expert -> snapshot restore -> return/import.

Uses the repository's existing H264 fixture. No media encoding, browser install,
real study data or shared deployment is involved. Both native OS builds execute
this check; without --executable, the same source launcher can be checked locally.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import expert_import
from portable import build_review
from server import atomic_json
from test_server import ReviewTests


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--executable',type=Path);args=parser.parse_args()
    fixture=ReviewTests('runTest');fixture.setUp()
    process=None
    try:
        app=fixture.app;request=fixture.request();request['reviewer']='Initial reviewer'
        request['states']['example'].update(matching_mode='whole_item_v1',matches={'0':'1'},partial_matches='2-3',flags=['uncertain'],notes='Initial source context',reviewed_by='Initial reviewer')
        baseline=app.save('0001',request);before=(app.state_dir/'0001.json').read_bytes()
        output=fixture.root/'Expert package'
        manifest=build_review(app.catalog,[baseline],lambda kind,cid:ROOT/'tests/fixtures/playback.mp4',output)
        atomic_json(app.state_dir/'expert_packages'/manifest['project_id']/'project.json',manifest)
        launcher=[str(args.executable.resolve())] if args.executable else [sys.executable,str(ROOT/'desktop.py')]
        state=fixture.root/'client'
        command=launcher+['--project',str(output/'project/project.json'),'--state-dir',str(state),'--headless','--no-browser','--keep-alive']
        log_path=fixture.root/'native.log'
        with log_path.open('w') as log:
            process=subprocess.Popen(command,stdout=log,stderr=log)
            runtime=state/'runtime.json'
            for _ in range(120):
                if process.poll() is not None:raise AssertionError(log_path.read_text())
                if runtime.exists():break
                time.sleep(.2)
            if not runtime.exists():raise AssertionError('Native expert app did not become ready')
            info=json.loads(runtime.read_text());base='http://127.0.0.1:'+str(info['port'])
            def call(path,body=None):
                headers={'X-SignCorra-Token':info['token'],'Origin':base,'Content-Type':'application/json'}
                with urllib.request.urlopen(urllib.request.Request(base+path,None if body is None else json.dumps(body).encode(),headers),timeout=10) as response:return json.loads(response.read())
            ids=[pair['id'] for pair in manifest['pairs']];assert len(ids)==2
            p=call('/api/project')['progress']
            call('/api/save',{'revision':p['revision'],'pair':ids[0],'decision':'yes','comment':'Expert confirmed form','pair_reviewer':'Native expert'})
            draft=call('/api/results?allow_incomplete=1');assert not draft['final'] and draft['remaining']==[ids[1]]
            original=draft['reviews'][ids[0]]
            p=call('/api/project')['progress']
            call('/api/save',{'revision':p['revision'],'pair':ids[0],'decision':'no','comment':'Later local answer','pair_reviewer':'Local editor'})
            plan=call('/api/progress-import/preview',{'project_id':manifest['project_id'],'progress_text':json.dumps(draft),'reviewer':'Coordinator'})
            assert plan['rows'][0]['action']=='conflict'
            call('/api/progress-import/commit',{'project_id':manifest['project_id'],'token':plan['token'],'resolutions':{'pair:'+ids[0]:'incoming'},'reviewer':'Coordinator'})
            p=call('/api/project')['progress'];assert p['reviews'][ids[0]]==original
            call('/api/save',{'revision':p['revision'],'pair':ids[1],'decision':'no','comment':'Different form','pair_reviewer':'Native expert'})
            final=call('/api/results');assert final['final'] and final['schema']=='signcorra-expert-results-v1'
            call('/api/shutdown',{});process.wait(timeout=15);assert process.returncode==0
        assert (app.state_dir/'0001.json').read_bytes()==before,'Local review changed coordinator data before import'
        plan=expert_import.preview(app,{'results_text':json.dumps(final),'reviewer':'Coordinator'})
        expert_import.commit(app,{'token':plan['token'],'reviewer':'Coordinator'})
        saved=app.payload('0001');source=saved['states']['example']
        assert source['matches']=={'0':'1, 2'} and source['partial_matches']==''
        assert 3 in source['rejected_numbers']
        assert source['notes']=='Initial source context' and source['reviewed_by']=='Initial reviewer'
        assert {record['reviewer'] for record in source['expert_reviews']}=={'Native expert'}
        assert {record['decision'] for record in source['expert_reviews']}=={'yes','no'}
        revision=saved['revision'];expert_import.commit(app,{'token':plan['token'],'reviewer':'Coordinator'})
        assert app.payload('0001')['revision']==revision
        print('PASS: prepared assignment -> native expert partial export/conflict restore -> final YES/NO -> coordinator preview/import; original green/context/attribution preserved; retry idempotent')
    finally:
        if process and process.poll() is None:process.terminate();process.wait(timeout=10)
        fixture.tearDown()


if __name__=='__main__':main()
