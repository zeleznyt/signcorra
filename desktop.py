"""Local desktop review launcher; stdlib-only, packaged as SignCorra.exe.

Windows 10/11 x64 are packaging targets; Linux can run this source launcher.
Prepared review packs need no SSH, Python installation or FFmpeg on the expert
PC. The frozen executable supplies Python; the media is already browser-ready.

The local HTTP workspace binds only to loopback on a free port. A random launch
capability is passed in the browser fragment, exchanged for a per-port HttpOnly
SameSite cookie, and required for private APIs/media. Mutating requests also
require same Origin and JSON. Native dialogs run on Tk's main thread through a
queue, never in HTTP worker threads. A headless test mode disables dialogs/browser.
No external web page can invoke the folder picker or read local projects.

One desktop process can switch projects without losing each project's autosave
or per-project reviewer/mode/position/speed settings. A process lock protects each
open review directory; an invalid new project does not close the working one.
The ordinary shared matching server/advanced interface remains independently
usable; opening this desktop workspace never submits cluster jobs.
"""
import argparse
import copy
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import secrets
import sys
import threading
import time
from urllib.parse import urlsplit, parse_qs
import webbrowser
from client_state import ClientState
from file_lock import FileLock
from portable import ReviewProject, atomic, now, validate_manifest
from matching_workspace import PreparedMatching
from lifecycle import DesktopHTTPServer,BrowserLifetime,Stopping
from browser_drafts import BrowserDrafts
from progress_import import ProgressImport
from remote_session import RemoteSessions
from ssh_jobs import SSHJobs
from remote_client import RemoteClient
from remote_gateway import forward as forward_remote

HERE = Path(__file__).resolve().parent


def default_state_dir():
    if os.name == 'nt':
        base = Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'AppData/Local')))
    else:
        base = Path(os.environ.get('XDG_STATE_HOME', str(Path.home()/'.local/state')))
    return base/'SignCorra'


def bundled_projects(base_dir):
    base=Path(base_dir)
    paths=[base/'project/project.json']
    if (base/'projects').is_dir():
        paths+=sorted((base/'projects').glob('*/project/project.json'))
        paths+=sorted((base/'projects').glob('*/project.json'))
    result=[]
    for path in paths:
        if not path.is_file():continue
        try:
            manifest=json.loads(path.read_text(encoding='utf-8'))
            if manifest.get('schema')=='signcorra-review-project-v1':
                result.append({'path':str(path.resolve()),'title':manifest['title']})
        except (ValueError,KeyError,OSError):pass
    return result


def default_project(base_dir):
    base=Path(base_dir)
    selection=base/'projects/default.json'
    if selection.is_file():
        value=json.loads(selection.read_text(encoding='utf-8'))
        path=(selection.parent/value['path']).resolve()
        if not path.is_relative_to(selection.parent.resolve()):raise ValueError('Default project must stay inside the app project area')
        return path
    projects=bundled_projects(base)
    return Path(projects[0]['path']) if projects else None


class Workspace:
    def __init__(self, state_dir, dialogs=None, base_dir=None):
        self.state_dir = Path(state_dir)
        self.base_dir=Path(base_dir or self.state_dir.parent).resolve()
        self.client = ClientState(self.state_dir/'client.json')
        self.project = None
        self.project_lock = None
        self.lock = threading.RLock()
        self.dialogs = dialogs
        self.server = None
        self.remote=RemoteSessions(self.state_dir)
        self.ssh_jobs=SSHJobs(self.state_dir)
        self.remote_client=RemoteClient(self.state_dir)

    def open(self, path):
        with self.lock:
            if not isinstance(path, (str, Path)):
                raise ValueError('Choose a project folder or project.json')
            path = Path(path).resolve()
            if path.is_dir():
                path = path/'project.json' if (path/'project.json').is_file() else path/'project/project.json'
            if self.project and path == self.project.path:
                return dict(self.project.data(),drafts=BrowserDrafts(self.project).pending())
            if not path.is_file():
                raise ValueError('Project file not found. Locate the complete review folder.')
            validate_manifest(json.loads(path.read_text(encoding='utf-8')))
            held = FileLock(path.parent/'runtime.lock')
            held.__enter__()
            try:
                candidate = ReviewProject(path)
            except Exception:
                held.__exit__()
                raise
            previous = self.project_lock
            self.project, self.project_lock = candidate, held
            if previous:
                previous.__exit__()
            self.client.selected(path,candidate.manifest['title'])
            return dict(candidate.data(),drafts=BrowserDrafts(candidate).pending())

    def require_project(self):
        if self.project is None:
            raise ValueError('Open a review project first')
        return self.project

    def close(self):
        self.ssh_jobs.close()
        self.remote.close()
        with self.lock:
            if self.project_lock:
                self.project_lock.__exit__()
                self.project_lock = None


class NativeDialogs:
    """Only called by the Tk owner thread; workers wait on a result queue."""
    def __init__(self, root, base_dir=None):
        self.root = root
        self.base_dir=Path(base_dir or Path.cwd()).resolve()
        self.requests = queue.Queue()
        self.active = threading.Lock()
        root.after(100, self.poll)

    def choose(self, kind):
        if not self.active.acquire(blocking=False):
            raise ValueError('The project picker is already open. Check the Windows taskbar.')
        try:
            result = queue.Queue()
            self.requests.put((kind, result))
            try:
                value = result.get(timeout=600)
            except queue.Empty:
                raise ValueError('Folder selection timed out') from None
            if isinstance(value, Exception):
                raise ValueError(str(value))
            return value
        finally:
            self.active.release()

    def poll(self):
        from tkinter import filedialog
        try:
            kind, result = self.requests.get_nowait()
        except queue.Empty:
            pass
        else:
            try:
                # A withdrawn owner can leave the Windows dialog behind the
                # browser. Present a small, foreground owner for the duration.
                self.root.title('SignCorra — choose project')
                self.root.geometry('440x100')
                self.root.deiconify()
                self.root.attributes('-topmost', True)
                self.root.lift()
                self.root.focus_force()
                self.root.update_idletasks()
                if kind == 'directory':
                    value = filedialog.askdirectory(parent=self.root, title='Choose the SignCorra project folder', mustexist=True, initialdir=str(self.base_dir/'projects' if (self.base_dir/'projects').is_dir() else self.base_dir))
                elif kind == 'ssh_key':
                    value = filedialog.askopenfilename(parent=self.root,title='Select your existing SSH private key (kept on this computer)',initialdir=str(Path.home()/'.ssh'),filetypes=[('SSH keys','*')])
                else:
                    value = filedialog.askopenfilename(parent=self.root, title='Open SignCorra project', initialdir=str(self.base_dir), filetypes=[('SignCorra project', '*.json')])
                result.put(value)
            except Exception as error:
                result.put(error)
            finally:
                self.root.attributes('-topmost', False)
                self.root.withdraw()
        self.root.after(100, self.poll)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *_):
        pass  # No credentials, filesystem paths or comments in request logs.

    def allowed_host(self):
        return self.headers.get('Host') in ('127.0.0.1:'+str(self.server.server_port), 'localhost:'+str(self.server.server_port))

    def authorized(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
        except Exception:
            return False
        key = self.server.cookie_name
        value = cookie[key].value if key in cookie else self.headers.get('X-SignCorra-Token', '')
        return secrets.compare_digest(value, self.server.token)

    def json(self, value, status=200, session=False):
        raw = json.dumps(value, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        if session:
            self.send_header('Set-Cookie', self.server.cookie_name+'='+self.server.token+'; HttpOnly; SameSite=Strict; Path=/')
        self.end_headers()
        self.wfile.write(raw)

    def file(self, path, mime, media=False):
        # Open before sending headers: permission failures must not produce a
        # misleading 206 followed by a second HTTP error response.
        with Path(path).open('rb') as stream:
            size = os.fstat(stream.fileno()).st_size
            start, end = 0, size-1
            status = 200
            if media and self.headers.get('Range'):
                import re
                match = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers['Range'])
                if not match or not any(match.groups()):
                    self.send_response(416);self.send_header('Content-Range','bytes */'+str(size));self.send_header('Content-Length','0');self.end_headers();return
                first, last = match.groups()
                if first:
                    start = int(first);end = min(int(last),end) if last else end
                else:
                    start = max(0,size-int(last))
                if start>end or start>=size:
                    self.send_response(416);self.send_header('Content-Range','bytes */'+str(size));self.send_header('Content-Length','0');self.end_headers();return
                status=206
            self.send_response(status)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(max(0,end-start+1)))
            self.send_header('Cache-Control','no-store')
            if media:
                self.send_header('Accept-Ranges','bytes')
            if status==206:
                self.send_header('Content-Range','bytes '+str(start)+'-'+str(end)+'/'+str(size))
            self.end_headers()
            stream.seek(start)
            remaining=end-start+1
            while remaining>0:
                chunk=stream.read(min(1024*1024,remaining))
                if not chunk:break
                self.wfile.write(chunk);remaining-=len(chunk)

    def do_GET(self):
        try:
            if not self.allowed_host():
                return self.json({'error':'Use the local app address'},403)
            path=urlsplit(self.path).path
            static={'/remote-closed':('remote-closed.html','text/html; charset=utf-8'),'/':('review.html','text/html; charset=utf-8'),'/remote-setup-ui.js':('remote-setup-ui.js','text/javascript; charset=utf-8'),'/review.js':('review.js','text/javascript; charset=utf-8'),'/session.js':('session.js','text/javascript; charset=utf-8'),'/favicon.png':('docs/linked_teal_video_frames.png','image/png')}
            if path in static:
                if path=='/' and self.authorized():self.server.lifetime.reserve_launch()
                name,mime=static[path]
                return self.file(HERE/name,mime)
            if path=='/readyz':
                return self.json({'ready':True})
            if not self.authorized():
                return self.json({'error':'Open this workspace using SignCorra.exe or the launcher'},403)
            w=self.server.workspace
            if path=='/api/remote/setup-bundle':
                archive=HERE/'remote-service.zip'
                raw=archive.read_bytes() if archive.is_file() else __import__('service_bundle').bundle(HERE)
                self.send_response(200);self.send_header('Content-Type','application/zip');self.send_header('Content-Disposition','attachment; filename="SignCorra-remote-service.zip"');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            if path.startswith('/remote-workspace/'):
                session=path.split('/')[2];w.remote.target(session)
                raw=(HERE/'viewer.html').read_text(encoding='utf-8').replace('<script src="/viewer.js">','<script src="/matching-layout.js"></script><script src="/remote-view.js"></script><script src="/viewer.js">').encode('utf-8')
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            if path=='/remote-setup-guide':return self.file(HERE/'docs/REMOTE_SETUP.md','text/plain; charset=utf-8')
            if path=='/remote-setup':return self.file(HERE/'remote-setup.html','text/html; charset=utf-8')
            if path=='/remote-view.js':return self.file(HERE/'remote-view.js','text/javascript; charset=utf-8')
            if path.startswith('/remote-api/'):
                _,_,session,*parts=path.split('/')
                return forward_remote(self,session,'/'+'/'.join(parts))
            if path.startswith('/remote-client/'):
                _,_,session,*parts=path.split('/');profile=w.remote.profile_for(session);route='/'+ '/'.join(parts)
                if route=='/preferences':return self.json(w.remote_client.preferences(profile))
                if route=='/drafts':return self.json(w.remote_client.drafts(profile))
                raise ValueError('Unknown local remote-project request')
            if path=='/api/presence':
                query=parse_qs(urlsplit(self.path).query)
                key=self.server.lifetime.attach(query.get('tab',[''])[0],query.get('lease',[''])[0])
                try:
                    self.send_response(200);self.send_header('Content-Type','text/event-stream')
                    self.send_header('Cache-Control','no-store');self.send_header('Connection','keep-alive');self.end_headers()
                    self.wfile.write(b'data: ready\n\n');self.wfile.flush()
                    while self.server.lifetime.connected(key):
                        if self.server.lifetime.stop_event.wait(.5):break
                        self.wfile.write(b': alive\n\n');self.wfile.flush()
                except (OSError,BrokenPipeError,ConnectionResetError):pass
                finally:self.server.lifetime.detach(key)
                return
            if path=='/matching/':
                raw=(HERE/'viewer.html').read_text(encoding='utf-8').replace('<script src="/viewer.js">','<script src="/session.js"></script><script src="/matching-layout.js"></script><script src="/workspace-bridge.js"></script><script src="/viewer.js">').encode('utf-8')
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            if path in ('/viewer.js','/workspace-bridge.js','/matching-layout.js'):
                return self.file(HERE/path[1:],'text/javascript; charset=utf-8')
            if path.startswith('/matching-api/'):
                _,_,identity,*parts=path.split('/')
                project=w.require_project()
                if identity!=project.manifest['project_id']:raise ValueError('The active project changed')
                adapter=PreparedMatching(project);route='/'+ '/'.join(parts)
                if route=='/api/catalog':return self.json(dict(adapter.catalog((HERE/'VERSION').read_text().strip()),view_preferences=project.view_settings()))
                if route=='/api/settings':return self.json(project.data())
                if route=='/api/recovery/pending':return self.json(adapter.pending())
                if route.startswith('/api/state/'):return self.json(adapter.payload(route[len('/api/state/'):]))
                if route.startswith('/media/'):
                    _,_,kind,clip=route.split('/')
                    from urllib.parse import unquote
                    return self.file(adapter.media(kind,unquote(clip)),'video/mp4',True)
                raise ValueError('Unknown matching request')
            if path=='/api/home':
                projects=list(w.client.data['recent']);known={p['path'] for p in projects}
                if w.project and str(w.project.path) not in known:projects.append({'path':str(w.project.path),'title':w.project.manifest['title']});known.add(str(w.project.path))
                projects.extend(p for p in bundled_projects(w.base_dir) if p['path'] not in known)
                return self.json(dict(w.client.data,version=(HERE/'VERSION').read_text().strip(),projects=projects,remote_preferences={profile['id']:w.remote_client.preferences(profile['id']) for profile in w.client.data['connections']},
                                     native_dialogs=w.dialogs is not None,project_area=str(w.base_dir/'projects')))
            if path=='/api/project':
                project=w.require_project()
                return self.json(dict(project.data(),drafts=BrowserDrafts(project).pending()))
            if path=='/api/ssh/status':return self.json(w.ssh_jobs.status())
            if path=='/api/remote/status':return self.json(w.remote.status())
            if path=='/api/results':
                value=w.require_project().results(allow_incomplete=parse_qs(urlsplit(self.path).query).get('allow_incomplete')==['1'])
                raw=json.dumps(value,ensure_ascii=False,indent=2).encode('utf-8')
                self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8')
                self.send_header('Content-Disposition','attachment; filename="'+('SignCorra-results.json' if value['final'] else 'SignCorra-progress.json')+'"')
                self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            if path=='/media':
                identity=parse_qs(urlsplit(self.path).query).get('id',[''])[0]
                return self.file(w.require_project().media(identity),'video/mp4',True)
            return self.json({'error':'Not found'},404)
        except Stopping as error:
            self.json({'error':str(error),'kind':'workspace_stopping'},409)
        except (ValueError,KeyError,OSError) as error:
            self.json({'error':str(error)},400)

    def do_POST(self):
        try:
            with self.server.lifetime.activity():return self.post()
        except Stopping as error:
            self.json({'error':str(error),'kind':'workspace_stopping'},409)

    def post(self):
        try:
            if not self.allowed_host() or self.headers.get('Origin')!='http://'+self.headers.get('Host','') or self.headers.get('Content-Type')!='application/json':
                return self.json({'error':'Use the local app window'},403)
            length=int(self.headers.get('Content-Length','0'))
            maximum=24_000_000 if any(part in urlsplit(self.path).path for part in ('/api/recovery/','/api/expert/','/api/progress-import/')) else 2_000_000
            if not 0<length<=maximum:
                raise ValueError('Invalid request size')
            value=json.loads(self.rfile.read(length))
            if not isinstance(value,dict):
                raise ValueError('Invalid request')
            path=urlsplit(self.path).path
            if path=='/api/session':
                if not secrets.compare_digest(str(value.get('token','')),self.server.token):
                    return self.json({'error':'Invalid workspace session'},403)
                return self.json({'ready':True},session=True)
            if not self.authorized():
                return self.json({'error':'Open the app using its launcher'},403)
            w=self.server.workspace
            if path.startswith('/remote-api/'):
                _,_,session,*parts=path.split('/')
                return forward_remote(self,session,'/'+'/'.join(parts),json.dumps(value).encode('utf-8'))
            if path.startswith('/remote-client/'):
                _,_,session,*parts=path.split('/');profile=w.remote.profile_for(session);route='/'+ '/'.join(parts)
                if route=='/preferences':return self.json(w.remote_client.preferences(profile,value))
                if route=='/checkpoint':return self.json(w.remote_client.checkpoint(profile,value))
                if route=='/clear-draft':return self.json(w.remote_client.clear(profile,value))
                raise ValueError('Unknown local remote-project mutation')
            if path=='/api/ssh/inspect':return self.json(w.ssh_jobs.inspect(value))
            if path=='/api/ssh/job':return self.json(w.ssh_jobs.start(value.get('action'),value.get('profile',{})))
            if path=='/api/ssh/browse':
                if not w.dialogs:raise ValueError('Native file selection is unavailable; enter a key path instead')
                return self.json({'path':w.dialogs.choose('ssh_key')})
            if path=='/api/resume':
                self.server.lifetime.reserve_launch()
                return self.json({'ready':True})
            if path=='/api/leave':
                self.server.lifetime.leave(value.get('tab'),value.get('lease'))
                return self.json({'left':True})
            if path=='/api/close-tab':
                others=self.server.lifetime.close_tab(value.get('tab'))
                self.json({'other_tabs':others,'stopping':not others})
                if not others:threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            if path=='/api/checkpoint':
                with w.lock:return self.json(BrowserDrafts(w.require_project()).update(value))
            if path=='/api/clear-checkpoint':
                with w.lock:
                    project=w.require_project()
                    if value.get('project_id')!=project.manifest['project_id']:raise ValueError('The active project changed')
                    BrowserDrafts(project).clear(value.get('client_id'),value.get('sequence'))
                    return self.json({'cleared':True})
            if path=='/api/flush-close':
                with w.lock:
                    project=w.require_project()
                    if value.get('project_id')!=project.manifest['project_id']:raise ValueError('The active project changed')
                    return self.json(project.save_many(value.get('revision'),list(value.get('edits',{}).values())))
            if path.startswith('/matching-api/'):
                with w.lock:
                    _,_,identity,*parts=path.split('/')
                    project=w.require_project()
                    if identity!=project.manifest['project_id']:raise ValueError('The active project changed')
                    adapter=PreparedMatching(project);route='/'+ '/'.join(parts)
                    if route=='/api/recovery/preview':return self.json(adapter.preview(value))
                    if route=='/api/recovery/commit':
                        result=adapter.commit(value)
                        return self.json(result,409 if result.get('stale_preview') else 200)
                    if route.startswith('/api/state/'):return self.json(adapter.save(route[len('/api/state/'):],value))
                    if route=='/api/settings':return self.json(adapter.settings(value))
                    if route=='/api/view-settings':return self.json(project.view_settings(value))
                    raise ValueError('Unsupported action for a prepared expert assignment')
            if path in ('/api/progress-import/preview','/api/progress-import/commit'):
                with w.lock:
                    project=w.require_project()
                    if value.get('project_id')!=project.manifest['project_id']:raise ValueError('The active project changed')
                    importer=ProgressImport(project)
                    result=importer.preview(value) if path.endswith('/preview') else importer.commit(value)
                    return self.json(result,409 if result.get('stale_preview') else 200)
            if path=='/api/remote/connect':
                with w.lock:
                    w.client.connection(value)
                    return self.json(w.remote.start(value))
            if path=='/api/remote/preferences':
                identity=value.get('id')
                if not any(profile['id']==identity for profile in w.client.data['connections']):raise ValueError('Saved remote project not found')
                return self.json(w.remote_client.preferences(identity,value.get('preferences')))
            if path=='/api/connection/remove':
                with w.lock:
                    status=w.remote.status()
                    if status.get('profile_id')==value.get('id') and status.get('phase') not in ('closed','failed'):raise ValueError('Disconnect this connection before removing it')
                    w.client.remove_connection(value.get('id'))
                    return self.json({'removed':True})
            if path=='/api/remote/select':
                with w.lock:
                    w.client.select_remote(value.get('id'))
                    return self.json({'selected':True})
            if path=='/api/remote/opened':
                with w.lock:
                    status=w.remote.status()
                    if status.get('phase')!='connected' or status.get('profile_id')!=value.get('id'):
                        raise ValueError('Remote workspace is not connected yet')
                    w.client.opened_remote(value['id'])
                    return self.json({'opened':True})
            if path=='/api/remote/disconnect':return self.json(w.remote.stop())
            if path=='/api/open':
                location=value.get('path')
                if not location and w.dialogs:
                    location=w.dialogs.choose('directory')
                    if not location:
                        return self.json({'cancelled':True})
                if not location:
                    raise ValueError('Choose a project folder or project.json')
                result=w.open(location)
                w.client.select_remote(None)
                return self.json(result)
            if path=='/api/start-review':
                with w.lock:
                    project=w.require_project()
                    if value.get('project_id')!=project.manifest['project_id']:raise ValueError('The selected project changed')
                    w.client.opened(project.path,project.manifest['title'])
                    return self.json({'started':True})
            if path=='/api/save':
                with w.lock:
                    project=w.require_project()
                    if 'project_id' in value and value['project_id']!=project.manifest['project_id']:
                        raise ValueError('The active project changed. Preserve unsent work and reopen the correct project.')
                    result=project.save(value)
                    w.client.reviewer(result['preferences']['reviewer'])
                    return self.json(result)
            if path=='/api/connection':
                w.client.connection(value)
                return self.json(w.client.data)
            if path=='/api/shutdown':
                self.json({'stopping':True})
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            return self.json({'error':'Not found'},404)
        except Stopping:
            raise
        except (ValueError,KeyError,OSError,RuntimeError) as error:
            self.json({'error':str(error)},409 if 'Another tab' in str(error) else 400)


def create_service(workspace, port=0, *, auto_close=False, grace=.5, startup=60):
    service=DesktopHTTPServer(('127.0.0.1',port),Handler)
    service.lifetime=BrowserLifetime(enabled=auto_close,grace=grace,startup=startup)
    service.workspace=workspace
    service.token=secrets.token_urlsafe(32)
    service.asset_root=HERE
    service.cookie_name='SignCorra_'+str(service.server_port)
    workspace.server=service
    return service


def reopen_running(state, project=None, no_browser=False):
    """A repeated double-click reopens this user's authenticated local workspace.

    Never trust a stale PID/port alone. Verify the random capability against the
    existing service first; another process on a recycled port cannot impersonate
    it. No SSH or password participates in this local handshake.
    """
    import urllib.request
    import urllib.error
    try:
        info=json.loads((Path(state)/'runtime.json').read_text(encoding='utf-8'))
        port=info['port'];token=info['token']
        if type(port) is not int or not 1<=port<=65535 or not isinstance(token,str):
            return False
        base='http://127.0.0.1:'+str(port)
        headers={'X-SignCorra-Token':token}
        request=urllib.request.Request(base+'/api/home',headers=headers)
        with urllib.request.urlopen(request,timeout=2) as response:
            existing=json.load(response)
            if not isinstance(existing,dict) or not isinstance(existing.get('recent'),list):
                return False
    except (OSError,ValueError,KeyError,TypeError):
        return False
    if project:
        target=Path(project).resolve()
        if target.is_dir():target=target/'project.json' if (target/'project.json').is_file() else target/'project/project.json'
        previous=existing.get('last_project')
        if previous and target!=Path(previous).resolve():
            raise RuntimeError('A SignCorra workspace is running. Use Projects in its browser to switch after saving.')
        headers.update({'Content-Type':'application/json','Origin':base})
        request=urllib.request.Request(base+'/api/open',json.dumps({'path':str(project)}).encode('utf-8'),headers)
        with urllib.request.urlopen(request,timeout=10) as response:
            response.read()
    request=urllib.request.Request(base+'/api/resume',b'{}',dict(headers,**{'Content-Type':'application/json','Origin':base}))
    try:
        with urllib.request.urlopen(request,timeout=2) as response:response.read()
    except urllib.error.HTTPError as error:
        if error.code==409:return False
        if error.code!=404:raise
    except OSError:return False
    if not no_browser:
        webbrowser.open(base+'/#'+token)
    if sys.stdout:
        print('SignCorra is already running; reopening its workspace.',flush=True)
    return True


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',type=Path)
    parser.add_argument('--state-dir',type=Path)
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--headless',action='store_true')
    parser.add_argument('--keep-alive',action='store_true',help='Keep an unattended/API workspace alive without browser tabs')
    parser.add_argument('--idle-timeout',type=float,default=.5,help='Grace seconds after the last tab closes')
    parser.add_argument('--startup-timeout',type=float,default=60,help='Seconds allowed for the first browser connection')
    args=parser.parse_args()
    executable=Path(sys.executable).parent if getattr(sys,'frozen',False) else HERE
    project=args.project
    if not project:project=default_project(executable)
    state=args.state_dir or (project.resolve().parent if project else default_state_dir())
    if args.idle_timeout<.2 or args.startup_timeout<.2:raise ValueError('Timeouts must be at least 0.2 seconds')
    state.mkdir(parents=True,exist_ok=True)
    owned=None
    deadline=time.monotonic()+20
    while owned is None:
        if reopen_running(state,args.project,args.no_browser):return
        candidate=FileLock(state/'workspace.lock')
        try:candidate.__enter__();owned=candidate
        except RuntimeError:
            if time.monotonic()>=deadline:raise RuntimeError('The previous workspace is still finishing. Keep pending work safe and retry shortly.')
            time.sleep(.1)
    root=None
    dialogs=None
    if not args.headless:
        try:
            import tkinter as tk
            root=tk.Tk();root.withdraw();
            image=tk.PhotoImage(file=str(HERE/'docs/linked_teal_video_frames.png'));root.iconphoto(True,image);root._logo=image
            dialogs=NativeDialogs(root,executable)
        except Exception as error:
            raise SystemExit('Native dialogs unavailable. Run with --headless or use a packaged desktop build: '+str(error))
    state.mkdir(parents=True,exist_ok=True)
    workspace=Workspace(state,dialogs,executable)
    # A packaged project is the initial suggestion, not a command to discard
    # the last selected project on every launch. Explicit --project still wins.
    if not args.project and (workspace.client.data.get('selected_project') or workspace.client.data.get('last_project')):
        project=Path(workspace.client.data.get('selected_project') or workspace.client.data['last_project'])
    if project and (args.project or project.is_file()):
        workspace.open(project)
    preferred=state/'service-port.json'
    port=json.loads(preferred.read_text()).get('port',0) if preferred.is_file() else 0
    try:service=create_service(workspace,port,auto_close=not args.keep_alive,grace=args.idle_timeout,startup=args.startup_timeout)
    except OSError:service=create_service(workspace,0,auto_close=not args.keep_alive,grace=args.idle_timeout,startup=args.startup_timeout)
    atomic(preferred,{'port':service.server_port})
    thread=threading.Thread(target=lambda:service.serve_forever(poll_interval=.1),daemon=True);thread.start()
    runtime=state/'runtime.json'
    atomic(runtime,{'pid':os.getpid(),'port':service.server_port,'token':service.token})
    if not args.no_browser:
        webbrowser.open('http://127.0.0.1:'+str(service.server_port)+'/#'+service.token)
    if sys.stdout:
        print('SignCorra ready on loopback port '+str(service.server_port),flush=True)
    try:
        if root:
            def poll():
                if thread.is_alive():root.after(200,poll)
                else:root.quit()
            root.after(200,poll);root.mainloop()
        else:
            while thread.is_alive():thread.join(.2)
    except KeyboardInterrupt:
        pass
    finally:
        if thread.is_alive():service.shutdown();thread.join()
        service.server_close();workspace.close()
        if runtime.exists():runtime.unlink()
        if root:root.destroy()
        owned.__exit__()


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--ssh-worker':
        import remote_worker
        sys.argv=[sys.argv[0],sys.argv[2]]
        raise SystemExit(remote_worker.main())
    try:
        main()
    except Exception as error:
        import traceback
        folder=default_state_dir()
        if '--state-dir' in sys.argv:
            folder=Path(sys.argv[sys.argv.index('--state-dir')+1])
        folder.mkdir(parents=True,exist_ok=True)
        (folder/'startup-error.log').write_text(traceback.format_exc(),encoding='utf-8')
        if '--no-browser' not in sys.argv:
            try:
                from tkinter import messagebox
                messagebox.showerror('SignCorra',str(error)+'\nSee startup-error.log in your local app settings folder.')
            except Exception:
                pass
        if sys.stderr:
            print('SignCorra could not start: '+str(error),file=sys.stderr)
        raise SystemExit(1)

