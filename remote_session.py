"""Desktop-owned SSH consoles; original remote server/jobs remain independent.

One session at a time, loopback-only automatic port, private status files and a
launcher heartbeat. A root desktop tab contains the remote iframe, so closing the
last tab stops the desktop and its tunnel after the ordinary grace. Disconnect
never stops a shared server job. Passwords/key bytes are handled only by OpenSSH.
"""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from remote_worker import atomic,validate,terminate


class RemoteSessions:
    def __init__(self,state_dir):
        self.folder=Path(state_dir)/'remote-sessions';self.current=None;self.process=None
        self.lock=threading.RLock();self.stop_event=threading.Event()
        self.thread=threading.Thread(target=self.heartbeat,daemon=True);self.thread.start()

    def heartbeat(self):
        counter=0
        while not self.stop_event.wait(.5):
            with self.lock:
                if self.current:
                    counter+=1
                    try:atomic(self.current/'heartbeat',counter)
                    except OSError:pass

    @staticmethod
    def command(folder):
        if os.name=='nt':
            helper=Path(sys.executable).parent/'app/ssh/SignCorraSSH/SignCorraSSH.exe'
            return [str(helper),str(folder)] if getattr(sys,'frozen',False) else [sys.executable,str(Path(__file__).with_name('remote_worker.py')),str(folder)]
        worker=[sys.executable,'--ssh-worker',str(folder)] if getattr(sys,'frozen',False) else [sys.executable,str(Path(__file__).with_name('remote_worker.py')),str(folder)]
        for executable,options in [('xterm',['-e']),('gnome-terminal',['--wait','--']),('konsole',['--nofork','-e']),('xfce4-terminal',['--disable-server','-x'])]:
            found=shutil.which(executable)
            if found:return [found]+options+worker
        raise ValueError('No supported terminal found. Use the supplied shell connector, or run on a desktop with xterm/gnome-terminal/konsole/xfce4-terminal.')

    def start(self,profile):
        with self.lock:
            validate(profile)
            if profile.get('transport')=='wsl' and os.name!='nt':raise ValueError('WSL transport is for Windows. Choose native SSH on Linux.')
            if self.current:raise ValueError('Disconnect the current remote session first')
            ports_path=self.folder.parent/'remote-ports.json'
            ports=json.loads(ports_path.read_text()) if ports_path.exists() else {}
            with socket.socket() as sock:
                try:sock.bind(('127.0.0.1',ports.get(profile.get('id'),8787)))
                except OSError:sock.bind(('127.0.0.1',0))
                port=sock.getsockname()[1]
            ports[profile['id']]=port;ports_path.parent.mkdir(parents=True,exist_ok=True);atomic(ports_path,ports)
            folder=self.folder/uuid.uuid4().hex;folder.mkdir(parents=True,mode=0o700)
            atomic(folder/'profile.json',profile);atomic(folder/'launch.json',{'port':port});atomic(folder/'heartbeat',0)
            atomic(folder/'status.json',{'phase':'starting','message':'Opening the SSH console. Complete authentication there.'})
            try:self.process=subprocess.Popen(self.command(folder),creationflags=subprocess.CREATE_NEW_CONSOLE if os.name=='nt' else 0,start_new_session=os.name!='nt')
            except Exception:
                (folder/'cancel').touch();raise
            self.current=folder;self.port=port;self.profile=dict(profile);self.ready_since=None
            return self.status()

    def status(self):
        with self.lock:
            if not self.current:return {'phase':'closed','message':'No remote connection'}
            value=json.loads((self.current/'status.json').read_text(encoding='utf-8'))
            value.update(session_id=self.current.name,profile_id=self.profile['id'],name=self.profile.get('name',''),host=self.profile['host'])
            if self.process.poll() is not None and value['phase'] not in ('failed','closed'):return dict(value,phase='failed',message='SSH console closed. Preserve any unsent backup, then disconnect and reconnect.')
            if value['phase']=='connected':
                # Particularly important for WSL localhost forwarding: readiness
                # must also be reachable from the Windows/native browser side.
                try:
                    with urllib.request.urlopen('http://127.0.0.1:'+str(self.port)+'/readyz',timeout=.5) as response:
                        if json.load(response).get('ready') is not True:raise ValueError('Not ready')
                except (OSError,ValueError):
                    if self.ready_since is None:self.ready_since=time.monotonic()
                    return {'phase':'forwarding','message':'SSH connected; waiting for local browser-side forwarding. Check WSL networking if this persists.'}
                value['url']='http://127.0.0.1:'+str(self.port)+'/'
            return value

    def profile_for(self,session):
        with self.lock:
            if not self.current or session!=self.current.name:raise ValueError('This remote session ended. Reconnect from Projects; stale tabs cannot write to a new session.')
            return self.profile['id']

    def target(self,session):
        with self.lock:
            if not self.current or session!=self.current.name:raise ValueError('This remote session ended. Reconnect from Projects; stale tabs cannot write to a new session.')
            status=json.loads((self.current/'status.json').read_text(encoding='utf-8'))
            if self.process.poll() is not None or status.get('phase')!='connected':raise ValueError('SSH connection is not ready. Preserve unsaved work and reconnect.')
            return {'port':self.port,'profile':self.profile['id']}

    def stop(self):
        with self.lock:
            folder=self.current;process=self.process
            if folder:(folder/'cancel').touch()
        if process:
            try:process.wait(timeout=7)
            except subprocess.TimeoutExpired:terminate(process)
        with self.lock:self.current=None;self.process=None
        return {'phase':'closed','message':'Disconnected. Shared server remains running.'}

    def close(self):
        self.stop();self.stop_event.set();self.thread.join(timeout=2)
