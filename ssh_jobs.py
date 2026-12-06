"""Owned interactive setup jobs, separate from the active data tunnel."""
import json
import os
from pathlib import Path
import subprocess
import threading
import uuid
from remote_worker import atomic,terminate
from remote_session import RemoteSessions


class SSHJobs:
    def __init__(self,state_dir):self.root=Path(state_dir)/'ssh-setup';self.current=None;self.process=None;self.stop_event=threading.Event();self.lock=threading.RLock();self.thread=threading.Thread(target=self.heartbeat,daemon=True);self.thread.start()
    def heartbeat(self):
        count=0
        while not self.stop_event.wait(.5):
            with self.lock:
                if self.current:
                    count+=1
                    try:atomic(self.current/'heartbeat',count)
                    except OSError:pass
    def start(self,action,value):
        if action not in ('create_key','read_public','authorize_key'):raise ValueError('Unknown key setup operation')
        if value.get('transport','native') not in ('native','wsl'):raise ValueError('Choose a supported SSH environment')
        if os.name!='nt' and value.get('transport')=='wsl':raise ValueError('WSL is available in the Windows desktop build')
        if set(value)-{'transport','key_path','host','username','endpoint','connection_type','ssh_port','auth_method','http_port','public_key','config_path','confirmed'}:raise ValueError('Key setup accepts nonsecret settings only')
        if any(not isinstance(v,(str,bool)) or isinstance(v,str) and ('\0' in v or '\n' in v or '\r' in v or 'PRIVATE KEY' in v or len(v)>24000) for v in value.values()):raise ValueError('Invalid setup fields')
        if action=='authorize_key':
            if value.get('confirmed') is not True:raise ValueError('Confirm public-key authorization first')
            from remote_worker import validate
            validate(dict(id='setup',**{k:v for k,v in value.items() if k in ('host','username','endpoint','connection_type','ssh_port','auth_method','key_path','transport')}))
        with self.lock:
            if self.process and self.process.poll() is None:raise ValueError('Complete or cancel the current key operation first')
            folder=self.root/uuid.uuid4().hex;folder.mkdir(parents=True,mode=0o700)
            atomic(folder/'profile.json',value);atomic(folder/'launch.json',{'action':action});atomic(folder/'heartbeat',0);atomic(folder/'status.json',{'phase':'working','message':'Opening key setup console…'})
            self.process=subprocess.Popen(RemoteSessions.command(folder),creationflags=subprocess.CREATE_NEW_CONSOLE if os.name=='nt' else 0,start_new_session=os.name!='nt');self.current=folder
            return self.status()
    def status(self):
        with self.lock:
            if not self.current:return {'phase':'idle'}
            value=json.loads((self.current/'status.json').read_text(encoding='utf-8'))
            if self.process.poll() is not None and value.get('phase')=='working':return {'phase':'failed','message':'The setup console closed before completing the operation.'}
            return value
    def close(self):
        self.stop_event.set()
        with self.lock:
            if self.current:(self.current/'cancel').touch()
            if self.process and self.process.poll() is None:terminate(self.process)
        self.thread.join(timeout=2)

    @staticmethod
    def inspect(value):
        from ssh_setup import inspect_keys
        from remote_worker import validate
        transport=value.get('transport','native')
        if transport not in ('native','wsl'):raise ValueError('Choose an SSH environment')
        host=value.get('host','');username=value.get('username','')
        if host or username:validate(dict(host=host,username=username,connection_type='direct'))
        if transport=='native':return inspect_keys(host=host,username=username)
        if os.name!='nt':raise ValueError('WSL is available on Windows only')
        import sys
        source=Path(sys.executable).parent/'app/source/ssh_setup.py' if getattr(sys,'frozen',False) else Path(__file__).with_name('ssh_setup.py')
        path=subprocess.check_output(['wsl.exe','--exec','wslpath','-u',str(source)],text=True,timeout=10).strip()
        result=subprocess.run(['wsl.exe','--exec','python3',path,'--inspect','--host',host,'--username',username],capture_output=True,text=True,timeout=20)
        if result.returncode:raise ValueError('WSL key inspection failed: '+result.stderr[-2000:])
        return json.loads(result.stdout)
