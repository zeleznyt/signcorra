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
from urllib.parse import urlsplit, parse_qs
import webbrowser
from client_state import ClientState
from file_lock import FileLock
from portable import ReviewProject, atomic, now, validate_manifest
from matching_workspace import PreparedMatching

HERE = Path(__file__).resolve().parent


def default_state_dir():
    if os.name == 'nt':
        base = Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'AppData/Local')))
    else:
        base = Path(os.environ.get('XDG_STATE_HOME', str(Path.home()/'.local/state')))
    return base/'SignCorra'


class Workspace:
    def __init__(self, state_dir, dialogs=None):
        self.state_dir = Path(state_dir)
        self.client = ClientState(self.state_dir/'client.json')
        self.project = None
        self.project_lock = None
        self.lock = threading.RLock()
        self.dialogs = dialogs
        self.server = None

    def open(self, path):
        with self.lock:
            if not isinstance(path, (str, Path)):
                raise ValueError('Choose a project folder or project.json')
            path = Path(path).resolve()
            if path.is_dir():
                path = path/'project.json' if (path/'project.json').is_file() else path/'project/project.json'
            if self.project and path == self.project.path:
                return self.project.data()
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
            self.client.opened(path, candidate.manifest['title'])
            return candidate.data()

    def require_project(self):
        if self.project is None:
            raise ValueError('Open a review project first')
        return self.project

    def close(self):
        with self.lock:
            if self.project_lock:
                self.project_lock.__exit__()
                self.project_lock = None


class NativeDialogs:
    """Only called by the Tk owner thread; workers wait on a result queue."""
    def __init__(self, root):
        self.root = root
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
                    value = filedialog.askdirectory(parent=self.root, title='Choose the SignCorra project folder', mustexist=True)
                else:
                    value = filedialog.askopenfilename(parent=self.root, title='Open SignCorra project', filetypes=[('SignCorra project', '*.json')])
                result.put(value)
            except Exception as error:
                result.put(error)
            finally:
                self.root.attributes('-topmost', False)
                self.root.withdraw()
        self.root.after(100, self.poll)


class Handler(BaseHTTPRequestHandler):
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
            static={'/':('review.html','text/html; charset=utf-8'),'/review.js':('review.js','text/javascript; charset=utf-8'),'/favicon.png':('docs/linked_teal_video_frames.png','image/png')}
            if path in static:
                name,mime=static[path]
                return self.file(HERE/name,mime)
            if path=='/readyz':
                return self.json({'ready':True})
            if not self.authorized():
                return self.json({'error':'Open this workspace using SignCorra.exe or the launcher'},403)
            w=self.server.workspace
            if path=='/matching/':
                raw=(HERE/'viewer.html').read_text(encoding='utf-8').replace('<script src="/viewer.js">','<script src="/workspace-bridge.js"></script><script src="/viewer.js">').encode('utf-8')
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            if path in ('/viewer.js','/workspace-bridge.js'):
                return self.file(HERE/path[1:],'text/javascript; charset=utf-8')
            if path.startswith('/matching-api/'):
                _,_,identity,*parts=path.split('/')
                project=w.require_project()
                if identity!=project.manifest['project_id']:raise ValueError('The active project changed')
                adapter=PreparedMatching(project);route='/'+ '/'.join(parts)
                if route=='/api/catalog':return self.json(adapter.catalog((HERE/'VERSION').read_text().strip()))
                if route=='/api/settings':return self.json(project.data())
                if route=='/api/recovery/pending':return self.json(adapter.pending())
                if route.startswith('/api/state/'):return self.json(adapter.payload(route[len('/api/state/'):]))
                if route.startswith('/media/'):
                    _,_,kind,clip=route.split('/')
                    from urllib.parse import unquote
                    return self.file(adapter.media(kind,unquote(clip)),'video/mp4',True)
                raise ValueError('Unknown matching request')
            if path=='/api/home':
                return self.json(dict(w.client.data,version=(HERE/'VERSION').read_text().strip()))
            if path=='/api/project':
                return self.json(w.require_project().data())
            if path=='/api/results':
                value=w.require_project().results()
                raw=json.dumps(value,ensure_ascii=False,indent=2).encode('utf-8')
                self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8')
                self.send_header('Content-Disposition','attachment; filename="SignCorra-results.json"')
                self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
            if path=='/media':
                identity=parse_qs(urlsplit(self.path).query).get('id',[''])[0]
                return self.file(w.require_project().media(identity),'video/mp4',True)
            return self.json({'error':'Not found'},404)
        except (ValueError,KeyError,OSError) as error:
            self.json({'error':str(error)},400)

    def do_POST(self):
        try:
            if not self.allowed_host() or self.headers.get('Origin')!='http://'+self.headers.get('Host','') or self.headers.get('Content-Type')!='application/json':
                return self.json({'error':'Use the local app window'},403)
            length=int(self.headers.get('Content-Length','0'))
            maximum=20_000_000 if '/api/recovery/' in urlsplit(self.path).path else 2_000_000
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
                    raise ValueError('Unsupported action for a prepared expert assignment')
            if path=='/api/open':
                location=value.get('path')
                if not location and w.dialogs:
                    location=w.dialogs.choose('directory')
                    if not location:
                        return self.json({'cancelled':True})
                if not location:
                    raise ValueError('Choose a project folder or project.json')
                return self.json(w.open(location))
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
        except (ValueError,KeyError,OSError,RuntimeError) as error:
            self.json({'error':str(error)},409 if 'Another tab' in str(error) else 400)


def create_service(workspace, port=0):
    service=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    service.daemon_threads=True
    service.workspace=workspace
    service.token=secrets.token_urlsafe(32)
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
    args=parser.parse_args()
    executable=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path.cwd()
    project=args.project
    if not project and (executable/'project/project.json').is_file():
        project=executable/'project/project.json'
    state=args.state_dir or (project.resolve().parent if project else default_state_dir())
    if reopen_running(state,args.project,args.no_browser):
        return
    root=None
    dialogs=None
    if not args.headless:
        try:
            import tkinter as tk
            root=tk.Tk();root.withdraw();
            image=tk.PhotoImage(file=str(HERE/'docs/linked_teal_video_frames.png'));root.iconphoto(True,image);root._logo=image
            dialogs=NativeDialogs(root)
        except Exception as error:
            raise SystemExit('Native dialogs unavailable. Run with --headless or use a packaged desktop build: '+str(error))
    state.mkdir(parents=True,exist_ok=True)
    workspace=Workspace(state,dialogs)
    # A packaged project is the initial suggestion, not a command to discard
    # the last selected project on every launch. Explicit --project still wins.
    if not args.project and workspace.client.data.get('last_project'):
        project=Path(workspace.client.data['last_project'])
    if project and (args.project or project.is_file()):
        workspace.open(project)
    service=create_service(workspace)
    runtime=state/'runtime.json'
    atomic(runtime,{'pid':os.getpid(),'port':service.server_port,'token':service.token})
    if not args.no_browser:
        webbrowser.open('http://127.0.0.1:'+str(service.server_port)+'/#'+service.token)
    if sys.stdout:
        print('SignCorra ready on loopback port '+str(service.server_port),flush=True)
    try:
        if root:
            thread=threading.Thread(target=service.serve_forever,daemon=True);thread.start()
            def poll():
                if thread.is_alive():root.after(200,poll)
                else:root.quit()
            root.after(200,poll);root.mainloop()
        else:
            service.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        service.server_close();workspace.close()
        if runtime.exists():runtime.unlink()
        if root:root.destroy()


if __name__=='__main__':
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

