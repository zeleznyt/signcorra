"""Actual loopback HTTP checks; no native desktop or study files required."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from client_state import ClientState
from desktop import Workspace, create_service, reopen_running, NativeDialogs
from portable import build_review
from test_portable import fixture


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        catalog,payloads,provider=fixture(self.root)
        self.manifest=build_review(catalog,payloads,provider,self.root/'Review α space')
        self.path=self.root/'Review α space/project/project.json'
        self.workspace=Workspace(self.root/'client')
        self.workspace.open(self.path)
        self.server=create_service(self.workspace)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
        self.connection=http.client.HTTPConnection(*self.server.server_address)
        self.addCleanup(self.connection.close)
        self.origin='http://127.0.0.1:'+str(self.server.server_port)
        self.cookie=''

    def stop(self):
        self.server.shutdown();self.thread.join();self.server.server_close();self.workspace.close()

    def request(self,path,body=None,origin=None,auth=True):
        headers={}
        if auth:headers['Cookie']=self.cookie
        if body is not None:
            headers.update({'Content-Type':'application/json','Origin':origin or self.origin})
        self.connection.request('POST' if body is not None else 'GET',path,None if body is None else json.dumps(body),headers)
        response=self.connection.getresponse();raw=response.read()
        return response,raw

    def login(self):
        r,raw=self.request('/api/session',{'token':self.server.token},auth=False)
        self.assertEqual(r.status,200)
        self.cookie=r.getheader('Set-Cookie').split(';')[0]

    def test_auth_origin_scope_video_ranges_and_final_export(self):
        self.assertEqual(self.request('/api/project',auth=False)[0].status,403)
        self.assertEqual(self.request('/api/session',{'token':self.server.token},origin='https://untrusted.invalid')[0].status,403)
        self.login()
        r,raw=self.request('/api/project');self.assertEqual(r.status,200)
        data=json.loads(raw);ids=[p['id'] for p in data['manifest']['pairs']]
        self.assertEqual(self.request('/api/results')[0].status,400)
        r,raw=self.request('/api/save',{'revision':0,'preferences':{'reviewer':'Expert','mode':'advanced','speed':.5},'pair':ids[0],'decision':'yes','comment':'Observed'})
        self.assertEqual(r.status,200)
        self.assertEqual(self.request('/api/save',{'revision':0,'pair':ids[1],'decision':'no'})[0].status,409)
        r,_=self.request('/api/save',{'revision':1,'pair':ids[1],'decision':'no','comment':''})
        self.assertEqual(r.status,200)
        r,raw=self.request('/api/results');self.assertEqual(r.status,200);self.assertTrue(json.loads(raw)['final'])
        media=next(iter(self.manifest['media']))
        from urllib.parse import quote
        self.connection.request('GET','/media?id='+quote(media,safe=''),headers={'Cookie':self.cookie,'Range':'bytes=0-3'})
        response=self.connection.getresponse();self.assertEqual(response.status,206);self.assertEqual(len(response.read()),4)
        self.assertEqual(self.request('/api/connection',{'id':'profile','host':'example.invalid','username':'reviewer','password':'must-not-persist'})[0].status,400)
        self.assertNotIn('must-not-persist',(self.root/'client/client.json').read_text())

    def test_incomplete_export_and_presentation_settings_over_http(self):
        self.login()
        response,raw=self.request('/api/results?allow_incomplete=1')
        self.assertEqual(response.status,200)
        value=json.loads(raw);self.assertFalse(value['final'])
        self.assertEqual(len(value['remaining']),len(self.manifest['pairs']))
        route='/matching-api/'+self.manifest['project_id']
        self.assertEqual(self.request(route+'/api/view-settings',{'tools_open':True})[0].status,200)
        _,raw=self.request(route+'/api/catalog')
        self.assertTrue(json.loads(raw)['view_preferences']['tools_open'])
        self.assertEqual(self.workspace.project.progress['revision'],0)
        self.assertEqual(self.request('/matching-api/other/api/view-settings',{'tools_open':False})[0].status,400)
        self.assertTrue(self.workspace.project.view_settings()['tools_open'])

    def test_progress_import_http_scope_preview_and_commit(self):
        self.login();identity=self.manifest['project_id'];draft=self.workspace.project.results(allow_incomplete=True)
        pair=self.manifest['pairs'][0]['id']
        self.request('/api/save',{'revision':0,'pair':pair,'decision':'yes','comment':'Saved','pair_reviewer':'Expert'})
        request={'project_id':identity,'progress_text':json.dumps(draft),'reviewer':'Coordinator'}
        self.assertEqual(self.request('/api/progress-import/preview',dict(request,project_id='other'))[0].status,400)
        response,raw=self.request('/api/progress-import/preview',request)
        self.assertEqual(response.status,200);plan=json.loads(raw)
        self.assertEqual(self.workspace.project.progress['revision'],1)
        response,raw=self.request('/api/progress-import/commit',{'project_id':identity,'token':plan['token'],'resolutions':{'pair:'+pair:'incoming'},'reviewer':'Coordinator'})
        self.assertEqual(response.status,200)
        self.assertIsNone(self.workspace.project.progress['reviews'][pair]['decision'])

    def test_recent_projects_and_independent_preferences(self):
        self.login()
        self.request('/api/start-review',{'project_id':self.manifest['project_id']})
        self.request('/api/save',{'revision':0,'preferences':{'reviewer':'Expert A','mode':'advanced','position':1,'speed':.5}})
        catalog,payloads,provider=fixture(self.root)
        build_review(catalog,payloads,provider,self.root/'other',title='Second project')
        self.request('/api/open',{'path':str(self.root/'other')})
        self.request('/api/start-review',{'project_id':self.workspace.project.manifest['project_id']})
        self.request('/api/save',{'revision':0,'preferences':{'reviewer':'Expert B','mode':'simple','position':0}})
        _,raw=self.request('/api/open',{'path':str(self.path)})
        prefs=json.loads(raw)['progress']['preferences']
        self.assertEqual(prefs['reviewer'],'Expert A');self.assertEqual(prefs['mode'],'advanced');self.assertEqual(prefs['position'],1)
        _,raw=self.request('/api/home');home=json.loads(raw)
        self.assertEqual(len(home['recent']),2)
        self.assertEqual(home['selected_project'],str(self.path.resolve()))
        self.assertEqual(home['recent'][0]['title'],'Second project')
        self.assertEqual(self.request('/api/open',{'path':str(self.root/'missing/project.json')})[0].status,400)
        self.assertFalse((self.root/'missing').exists())
        self.assertEqual(self.workspace.project.path,self.path.resolve())

    def test_malformed_requests_do_not_modify_a_project(self):
        self.login()
        original=self.workspace.project.data()
        for body in ({'revision':0,'preferences':[]},{'revision':0,'pair':[],'decision':'yes'},{'revision':0,'project_id':'another-project','preferences':{'mode':'advanced'}}):
            self.assertEqual(self.request('/api/save',body)[0].status,400)
        self.assertEqual(self.workspace.project.data(),original)
        wrong=self.root/'wrong.json';wrong.write_text('[]')
        self.assertEqual(self.request('/api/open',{'path':str(wrong)})[0].status,400)
        self.assertFalse((wrong.parent/'runtime.lock').exists())

    def test_repeated_launch_authenticates_the_existing_workspace(self):
        state=self.root/'client'
        runtime=state/'runtime.json'
        info={'port':self.server.server_port,'token':self.server.token}
        runtime.write_text(json.dumps(info))
        self.assertTrue(reopen_running(state,self.path,no_browser=True))
        runtime.write_text(json.dumps(dict(info,token='incorrect')))
        self.assertFalse(reopen_running(state,no_browser=True))
        self.assertFalse(reopen_running(self.root/'missing',no_browser=True))

    def test_open_folder_requests_picker_and_accepts_inner_project_folder(self):
        from types import SimpleNamespace
        chosen=[]
        self.workspace.dialogs=SimpleNamespace(choose=lambda kind:(chosen.append(kind) or str(self.path.parent.parent)))
        self.login()
        response,raw=self.request('/api/open',{})
        self.assertEqual(response.status,200)
        self.assertEqual(chosen,['directory'])
        self.assertEqual(json.loads(raw)['manifest']['project_id'],self.manifest['project_id'])
        self.assertEqual(self.request('/api/open',{'path':str(self.path.parent)})[0].status,200)
        self.workspace.dialogs=SimpleNamespace(choose=lambda kind:'')
        response,raw=self.request('/api/open',{})
        self.assertEqual(response.status,200)
        self.assertTrue(json.loads(raw)['cancelled'])
        self.assertEqual(self.workspace.project.path,self.path.resolve())

    def test_original_matching_page_is_authenticated_and_scope_pinned(self):
        identity=self.manifest['project_id']
        path='/matching-api/'+identity
        self.assertEqual(self.request(path+'/api/catalog',auth=False)[0].status,403)
        self.login()
        response,raw=self.request('/matching/?project_id='+identity)
        self.assertEqual(response.status,200)
        self.assertIn(b'/workspace-bridge.js',raw)
        self.assertIn(b'id="groups"',raw)
        self.assertEqual(self.request('/matching-api/other/api/catalog')[0].status,400)
        response,raw=self.request(path+'/api/state/0001')
        state=json.loads(raw)['states']['source01::x']
        state.update(matches={'0':'3'},partial_matches='',pair_comments={'3':'Shared expert comment'})
        response,raw=self.request(path+'/api/state/0001',{'revision':0,'catalog_sha256':identity,'reviewer':'Expert','states':{'source01::x':state}})
        self.assertEqual(response.status,200)
        _,raw=self.request('/api/project')
        progress=json.loads(raw)['progress']
        self.assertEqual(next(iter(progress['reviews'].values()))['comment'],'Shared expert comment')
        self.assertEqual(self.request(path+'/media/reference/source02%3A%3Aa')[0].status,400)
        _,raw=self.request(path+'/api/state/0001')
        backup=json.loads(raw);backup['reviewer']='Expert'
        backup['states']['source01::x']['pair_comments']['3']='Recovered through HTTP'
        response,raw=self.request(path+'/api/recovery/preview',{'backup_text':json.dumps(backup),'reviewer':'Coordinator'})
        self.assertEqual(response.status,200)
        plan=json.loads(raw)
        response,raw=self.request(path+'/api/recovery/commit',{'token':plan['token'],'reviewer':'Coordinator'})
        self.assertEqual(response.status,200)
        self.assertEqual(json.loads(raw)['states']['source01::x']['pair_comments']['3'],'Recovered through HTTP')

    def test_remove_connection_keeps_annotations_and_other_profiles(self):
        self.login()
        for identity in ('one','two'):
            self.workspace.client.connection({'id':identity,'host':'server.invalid','username':'reviewer','connection_type':'direct'})
        self.workspace.client.select_remote('one');self.workspace.client.opened_remote('one')
        before=self.workspace.project.data()['progress']
        response,raw=self.request('/api/connection/remove',{'id':'one'})
        self.assertEqual(response.status,200)
        state=ClientState(self.workspace.client.path).data
        self.assertEqual([p['id'] for p in state['connections']],['two']);self.assertIsNone(state['selected_remote']);self.assertNotIn('one',state['remote_opened'])
        self.assertEqual(self.workspace.project.data()['progress'],before)

    def test_connection_username_saved_without_secrets(self):
        state=ClientState(self.root/'profile.json')
        profile={'id':'one','host':'frontend.invalid','username':'reviewer01','endpoint':'/shared/project/connection.json','transport':'native','key_path':''}
        state.connection(profile)
        self.assertEqual(ClientState(state.path).data['connections'][0]['username'],'reviewer01')
        for field in ('password','passphrase','token','private_key'):
            with self.assertRaises(ValueError):state.connection(dict(profile,**{field:'secret'}))
        self.assertNotIn('secret',state.path.read_text())


class DialogTests(unittest.TestCase):
    def test_picker_has_visible_foreground_owner_and_hides_it_afterwards(self):
        import queue
        from types import SimpleNamespace
        from unittest.mock import patch
        class Owner:
            def __init__(self):self.visible=False;self.topmost=False
            def after(self,*args):pass
            def title(self,*args):pass
            def geometry(self,*args):pass
            def deiconify(self):self.visible=True
            def withdraw(self):self.visible=False
            def attributes(self,key,value):self.topmost=value
            def lift(self):pass
            def focus_force(self):pass
            def update_idletasks(self):pass
        for fails in (False,True):
            with self.subTest(picker_failure=fails):
                owner=Owner();dialogs=NativeDialogs(owner);result=queue.Queue()
                dialogs.requests.put(('directory',result))
                def choose(**kwargs):
                    self.assertTrue(owner.visible and owner.topmost)
                    self.assertIs(kwargs['parent'],owner)
                    self.assertEqual(Path(kwargs['initialdir']),dialogs.base_dir/'projects' if (dialogs.base_dir/'projects').is_dir() else dialogs.base_dir)
                    if fails:raise OSError('Synthetic dialog error')
                    return 'selected folder'
                fake=SimpleNamespace(filedialog=SimpleNamespace(askdirectory=choose))
                with patch.dict('sys.modules',{'tkinter':fake}):dialogs.poll()
                response=result.get_nowait()
                self.assertIsInstance(response,OSError) if fails else self.assertEqual(response,'selected folder')
                self.assertFalse(owner.visible or owner.topmost)


class BundleTests(unittest.TestCase):
    def test_discovery_default_and_recent_project_area(self):
        from desktop import bundled_projects,default_project
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);catalog,payloads,provider=fixture(root)
            build_review(catalog,payloads,provider,root/'projects/one',title='One')
            build_review(catalog,payloads,provider,root/'projects/two',title='Two')
            self.assertEqual({p['title'] for p in bundled_projects(root)},{'One','Two'})
            (root/'projects/default.json').write_text(json.dumps({'path':'two/project/project.json'}))
            self.assertEqual(default_project(root),(root/'projects/two/project/project.json').resolve())
            (root/'projects/default.json').write_text(json.dumps({'path':'../../outside'}))
            with self.assertRaises(ValueError):default_project(root)
