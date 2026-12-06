"""Local UI/data-only transport against actual validated remote persistence."""
import hashlib
import http.client
import io
import json
from pathlib import Path
import subprocess
import sys
import threading
import unittest
import zipfile
from data_service import DataHandler
from desktop import Workspace,create_service,HERE
from remote_client import RemoteClient
from service_bundle import bundle
import test_server as server_tests
from http.server import ThreadingHTTPServer


class RemoteDataTests(unittest.TestCase):
    def setUp(self):
        self.fixture=server_tests.ReviewTests('test_saved_unicode_names_and_comments_are_utf8');self.fixture.setUp()
        fixture=self.fixture;fixture.app.video=lambda kind,clip:fixture.root/'source/example.mp4';self.requests=[];requests=self.requests
        class Handler(DataHandler):
            def do_GET(self):
                requests.append(self.path)
                if self.path=='/api/catalog':return self.json_response(dict(fixture.app.catalog,app_version='0.2.1',catalog_sha256=fixture.app.catalog_hash,capabilities=['clip-merge-v1']))
                super().do_GET()
            def log_message(self,*args):pass
        self.upstream=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.upstream.app=fixture.app
        self.upthread=threading.Thread(target=self.upstream.serve_forever,daemon=True);self.upthread.start()
        port=self.upstream.server_port
        class Session:
            identity='session-one'
            def profile_for(self,identity):
                if identity!=self.identity:raise ValueError('Stale session')
                return 'profile-one'
            def target(self,identity):return {'port':port,'profile':self.profile_for(identity)}
            def close(self):pass
        self.workspace=Workspace(fixture.root/'desktop');self.workspace.remote.close();self.workspace.remote=Session()
        self.service=create_service(self.workspace);self.thread=threading.Thread(target=self.service.serve_forever,daemon=True);self.thread.start()
        self.origin='http://127.0.0.1:'+str(self.service.server_port);self.cookie=''
        self.addCleanup(self.close)
        status,headers,raw=self.request('/api/session',{'token':self.service.token},auth=False)
        self.cookie=headers['Set-Cookie'].split(';')[0]

    def close(self):
        self.service.shutdown();self.thread.join();self.service.server_close();self.workspace.close()
        self.upstream.shutdown();self.upthread.join();self.upstream.server_close();self.fixture.tearDown()

    def request(self,path,body=None,auth=True,extra=None):
        connection=http.client.HTTPConnection(*self.service.server_address)
        headers={'Cookie':self.cookie} if auth else {}
        if body is not None:headers.update({'Content-Type':'application/json','Origin':self.origin})
        headers.update(extra or {})
        connection.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),headers)
        response=connection.getresponse();result=response.status,dict(response.getheaders()),response.read();connection.close();return result

    def test_local_ui_and_catalog_do_not_request_remote_scripts(self):
        self.assertEqual(self.request('/remote-workspace/session-one/?session=session-one')[0],200)
        body=self.request('/remote-workspace/session-one/?session=session-one')[2]
        self.assertIn(b'/remote-view.js',body);self.assertNotEqual(body,b'fixture')
        status,_,raw=self.request('/remote-api/session-one/api/catalog');self.assertEqual(status,200)
        catalog=json.loads(raw);self.assertEqual(catalog['app_version'],(HERE/'VERSION').read_text().strip())
        self.assertEqual(catalog['remote_storage_version'],'0.2.1')
        self.assertEqual(self.requests,['/api/catalog'])
        self.assertEqual(self.request('/remote-api/session-one/viewer.js')[0],400)
        self.assertEqual(self.request('/remote-api/session-one/api/catalog',auth=False)[0],403)
        self.workspace.remote.identity='session-two'
        self.assertEqual(self.request('/remote-api/session-one/api/catalog')[0],400)
        self.assertEqual(self.requests,['/api/catalog'])

    def test_range_json_save_and_conflict_status_are_preserved(self):
        status,headers,body=self.request('/remote-api/session-one/media/source/example',extra={'Range':'bytes=1-3'})
        self.assertEqual((status,body),(206,b'123'));self.assertEqual(headers['Content-Range'],'bytes 1-3/10')
        request=self.fixture.request()
        self.assertEqual(self.request('/remote-api/session-one/api/state/0001',request,extra={'Origin':'https://untrusted.invalid'})[0],403)
        self.assertEqual(self.request('/remote-api/session-one/api/state/0001',request)[0],200)
        saved=self.fixture.app.payload('0001')
        request['revision']=999
        self.assertEqual(self.request('/remote-api/session-one/api/state/0001',request)[0],409)
        self.assertEqual(self.fixture.app.payload('0001'),saved)
        self.assertTrue((self.fixture.root/'decisions/history/0001/00000001.json').is_file())

    def test_data_service_denies_ui_routes(self):
        connection=http.client.HTTPConnection(*self.upstream.server_address)
        for path in ('/','/viewer.js','/remote-view.js'):
            connection.request('GET',path);response=connection.getresponse();self.assertEqual(response.status,404);response.read()
        connection.close()

    def test_durable_sequence_tombstones_and_personal_preferences(self):
        client=RemoteClient(self.fixture.root/'personal')
        body={'client':'tab-one','sequence':1,'key':'pending-one','content':{'catalog_sha256':'a'*64,'states':{'example':{'notes':'Unsent'}}}}
        client.checkpoint('one',body);self.assertEqual(len(client.drafts('one')),1)
        client.clear('one',{'client':'tab-one','sequence':1});client.checkpoint('one',body)
        self.assertEqual(client.drafts('one'),[])
        self.assertEqual(client.drafts('two'),[])
        with self.assertRaises(ValueError):client.preferences('one',{'password':'never'})
        client.preferences('one',{'reviewer':'Expert','batch':'0001','source':'example','speed':.5,'loop':True})
        self.assertEqual(RemoteClient(self.fixture.root/'personal').preferences('one')['reviewer'],'Expert')
        self.assertEqual(self.request('/remote-client/session-one/preferences',{'reviewer':'Own name'})[0],200)
        self.assertEqual(json.loads(self.request('/remote-client/session-one/preferences')[2])['reviewer'],'Own name')

    def test_comment_only_updates_persist_and_conflict_with_stale_edits(self):
        import copy
        request=self.fixture.request();request['states']['example']['pair_comments']={'1':'Original comment'}
        self.fixture.app.save('0001',request)
        changed=copy.deepcopy(request);changed.update(revision=1,merge=True,base_revisions={'example':1})
        changed['states']['example']['pair_comments']['1']='Updated comment'
        self.fixture.app.save('0001',changed)
        self.assertEqual(self.fixture.app.payload('0001')['states']['example']['pair_comments']['1'],'Updated comment')
        stale=copy.deepcopy(request);stale.update(revision=1,merge=True,base_revisions={'example':1})
        stale['states']['example']['notes']='Concurrent notes'
        result=self.fixture.app.save('0001',stale)
        self.assertEqual(result['conflicts'],['example'])
        self.assertEqual(result['states']['example']['pair_comments']['1'],'Updated comment')
        invalid=copy.deepcopy(request);invalid['states']['example']['pair_comments']={'0':'Wrong reference'}
        with self.assertRaises(ValueError):self.fixture.app.save('0001',invalid)

    def test_service_bundle_is_reproducible_source_only_and_imports(self):
        raw=bundle(HERE);self.assertEqual(raw,bundle(HERE))
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            records=json.loads(archive.read('SignCorra-remote-service/FILES.json'))['sha256']
            for name,digest in records.items():
                raw_file=archive.read('SignCorra-remote-service/'+name)
                self.assertEqual(hashlib.sha256(raw_file).hexdigest(),digest);self.assertNotIn(b'\r\n',raw_file)
            self.assertFalse(any(name.endswith(('.html','.js','.mp4','.exe')) for name in archive.namelist()))
            self.assertIn(b'--data-only',archive.read('SignCorra-remote-service/serve.pbs'))
            archive.extractall(self.fixture.root/'bundle')
        result=subprocess.run([sys.executable,'data_service.py','--help'],cwd=self.fixture.root/'bundle/SignCorra-remote-service',capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        self.assertEqual(self.request('/api/remote/setup-bundle',auth=False)[0],403)
        self.assertEqual(self.request('/api/remote/setup-bundle')[2],raw)
