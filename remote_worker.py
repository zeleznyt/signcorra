"""Interactive OpenSSH worker. No passwords, key bytes or scheduler commands.

Runs in a visible OS console; SSH owns authentication/fingerprint prompts. On
Windows the console helper can delegate to the user's existing WSL Python/SSH.
Only nonsecret connection metadata and status live in an owner-only session dir.
A monotonic lease observing the launcher heartbeat ends orphaned tunnels after
20 seconds; a cancel marker closes only this worker's SSH processes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
import threading
import urllib.request


def atomic(path,value):
    path=Path(path);temporary=path.with_name(path.name+'.tmp-'+str(os.getpid()))
    fd=os.open(str(temporary),os.O_CREAT|os.O_TRUNC|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as stream:json.dump(value,stream)
    # Windows/WSL readers can briefly deny rename while opening the old file.
    for attempt in range(50):
        try:os.replace(temporary,path);break
        except PermissionError:
            if attempt==49:raise
            time.sleep(.02)


def validate(profile):
    allowed={'id','name','host','username','endpoint','key_path','transport','connection_type','auth_method','ssh_port','http_port'}
    if not isinstance(profile,dict) or set(profile)-allowed or any(not isinstance(v,str) or len(v)>4096 or any(c in v for c in ('\0','\n','\r')) or 'PRIVATE KEY' in v for v in profile.values()):raise ValueError('Use nonsecret connection fields only')
    if not re.fullmatch('[A-Za-z0-9_.-]+',profile.get('host','')) or profile['host'].startswith('-'):raise ValueError('Invalid frontend host')
    if not re.fullmatch('[A-Za-z0-9_-]+',profile.get('username','')) or profile['username'].startswith('-'):raise ValueError('Invalid SSH username')
    if profile.get('connection_type','bridge') not in ('bridge','direct'):raise ValueError('Choose a direct SSH server or cluster bridge')
    if profile.get('auth_method','auto') not in ('auto','key','password'):raise ValueError('Choose an SSH authentication method')
    if profile.get('auth_method')=='key' and not profile.get('key_path','').strip():raise ValueError('Select an existing key or create one before choosing key authentication')
    if profile.get('auth_method')=='password' and profile.get('connection_type','bridge')!='direct':raise ValueError('Password-only is available for Direct SSH. The cluster bridge private hop requires an authorized key; frontend login may still use a password.')
    for key,default in [('ssh_port','22'),('http_port','8787')]:
        if not str(profile.get(key,default)).isdigit() or not 1<=int(profile.get(key,default))<=65535:raise ValueError('Invalid '+key)
    if profile.get('connection_type','bridge')=='bridge' and not re.fullmatch('/[A-Za-z0-9_./-]+',profile.get('endpoint','')):raise ValueError('Enter the full remote Linux path to connection.json (for example /shared/app/bridge/connection.json). Ask your deployment coordinator for this path; do not select a Windows file or a video folder.')
    if profile.get('transport','native') not in ('native','wsl'):raise ValueError('Choose native SSH or WSL')
    return profile


def metadata(value):
    if not isinstance(value,dict):raise ValueError('Invalid server connection file')
    for key in ('host','service_user'):
        if not isinstance(value.get(key),str) or not re.fullmatch('[A-Za-z0-9_.-]+',value[key]) or value[key].startswith('-'):raise ValueError('Invalid server identity')
    for key in ('http_port','ssh_port'):
        if type(value.get(key)) is not int or not 1024<=value[key]<=65535:raise ValueError('Invalid server port')
    if not isinstance(value.get('host_key_fingerprint'),str) or not re.fullmatch('SHA256:[A-Za-z0-9+/=]+',value['host_key_fingerprint']):raise ValueError('Missing server fingerprint')
    return value


def terminate(process):
    if process.poll() is not None:return
    if os.name=='nt':subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    else:
        process.terminate()
    try:process.wait(timeout=4)
    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=4)


class Lease:
    def __init__(self,folder):self.folder=folder;self.previous=None;self.changed=time.monotonic()
    def check(self):
        if (self.folder/'cancel').exists():raise InterruptedError('Connection closed')
        try:value=(self.folder/'heartbeat').read_text()
        except OSError:value=None
        if value is not None and value!=self.previous:self.previous=value;self.changed=time.monotonic()
        if time.monotonic()-self.changed>20:raise InterruptedError('Launcher closed; stopping SSH tunnel')


def identity_options(profile):
    if profile.get('auth_method')=='password':
        return ['-o','PubkeyAuthentication=no','-o','PreferredAuthentications=keyboard-interactive,password']
    if profile.get('key_path'):
        return ['-i',os.path.expanduser(profile['key_path']),'-o','IdentitiesOnly=yes']
    return []


def start_ssh(command,capture_stdout=False):
    """Tee stderr (including prompts without newlines) without capturing stdin.

    Password/passphrase input belongs to OpenSSH's terminal, never to the API.
    Only the bounded diagnostic tail is returned to the local UI.
    """
    process=subprocess.Popen(command,stdin=subprocess.PIPE if capture_stdout else None,stdout=subprocess.PIPE if capture_stdout else None,stderr=subprocess.PIPE)
    process.diagnostic_tail='';stream=process.stderr
    def reader():
        try:
            while True:
                value=stream.read(1)
                if not value:break
                value=value.decode('utf-8',errors='replace')
                process.diagnostic_tail=(process.diagnostic_tail+value)[-8000:]
                sys.stderr.write(value);sys.stderr.flush()
        finally:stream.close()
    process.diagnostic_thread=threading.Thread(target=reader,daemon=True);process.diagnostic_thread.start()
    process.stderr=None  # communicate() must not race the tee reader.
    return process


def diagnostics(process):
    if process is None:return ''
    if process.poll() is not None and hasattr(process,'diagnostic_thread'):process.diagnostic_thread.join(timeout=1)
    value=getattr(process,'diagnostic_tail','')
    value=''.join(c for c in value if c in '\n\t' or ord(c)>=32)
    if 'Permission denied' in value:
        value+='\nAuthentication was rejected. Check the SSH environment and selected identity. For a cluster bridge, authorize your PUBLIC key for this project; a frontend password alone is insufficient.'
    return value.strip()


def run(folder,ssh_prefix=None):
    folder=Path(folder);profile=validate(json.loads((folder/'profile.json').read_text(encoding='utf-8')))
    port=json.loads((folder/'launch.json').read_text())['port']
    if type(port) is not int or not 1024<=port<=65535:raise ValueError('Invalid local port')
    lease=Lease(folder);process=None
    def status(phase,**extra):atomic(folder/'status.json',dict(phase=phase,**extra))
    try:
        ssh=ssh_prefix or [shutil.which('ssh') or 'ssh']
        identity=identity_options(profile)
        frontend=profile['username']+'@'+profile['host']
        if profile.get('connection_type','bridge')=='direct':
            status('authenticating',message='Complete SSH prompts in the connection window.')
            command=ssh+identity+['-N','-T','-p',profile.get('ssh_port','22'),'-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=30','-o','ServerAliveCountMax=3','-L','127.0.0.1:'+str(port)+':127.0.0.1:'+profile.get('http_port','8787'),frontend]
        else:
            endpoint=profile['endpoint']
            status('authenticating',message='Complete SSH prompts in the connection window.')
            print('Connecting to '+frontend+'. Complete any SSH prompts.',flush=True)
            process=start_ssh(ssh+identity+[frontend,"cat -- '"+endpoint+"'"],capture_stdout=True)
            deadline=time.monotonic()+300
            while True:
                lease.check()
                if time.monotonic()>deadline:raise TimeoutError('Frontend authentication timed out')
                try:raw,_=process.communicate(timeout=.25);break
                except subprocess.TimeoutExpired:pass
            if process.returncode:raise ValueError('Cannot read shared connection file. Check frontend access and whether the server job is running. '+diagnostics(process))
            if len(raw)>100000:raise ValueError('Server connection file is too large')
            server=metadata(json.loads(raw))
            alias='signcorra-'+hashlib.sha256((frontend+'\n'+endpoint+'\n'+server['service_user']).encode()).hexdigest()
            print('Verify the private server fingerprint: '+server['host_key_fingerprint'],flush=True)
            print('Private SSH identity: '+alias+' (service owner '+server['service_user']+')',flush=True)
            command=ssh+identity+['-N','-T','-J',frontend,'-p',str(server['ssh_port']),'-o','HostKeyAlias='+alias,'-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=30','-o','ServerAliveCountMax=3','-L','127.0.0.1:'+str(port)+':127.0.0.1:'+str(server['http_port']),server['service_user']+'@'+server['host']]
        process=start_ssh(command)
        url='http://127.0.0.1:'+str(port)+'/'
        deadline=time.monotonic()+300;ready=False
        while process.poll() is None:
            lease.check()
            if not ready:
                try:
                    with urllib.request.urlopen(url+'readyz',timeout=.5) as response:ready=json.load(response).get('ready') is True
                except (OSError,ValueError):pass
                if ready:status('connected',url=url,message='SSH connected. The remote workspace is ready.');print('Connected. Keep this console open while reviewing.',flush=True)
                elif time.monotonic()>deadline:raise TimeoutError('SSH/app readiness timed out. Check the server job and authentication prompts.')
            time.sleep(.25)
        if process.returncode:raise ValueError('SSH tunnel exited with code '+str(process.returncode)+'. '+diagnostics(process))
        status('closed',message='SSH connection closed.')
    except InterruptedError as error:status('closed',message=str(error))
    except Exception as error:status('failed',message=str(error));print('Connection failed: '+str(error),flush=True);return 1
    finally:
        if process is not None:terminate(process)
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('folder',type=Path);args=parser.parse_args()
    profile=json.loads((args.folder/'profile.json').read_text(encoding='utf-8'))
    action=json.loads((args.folder/'launch.json').read_text()).get('action')
    if not action:validate(profile)
    if os.name=='nt' and profile.get('transport')=='wsl':
        source=Path(sys.executable).parent/'source/remote_worker.py' if getattr(sys,'frozen',False) else Path(__file__).resolve()
        # Packaged helper is app/ssh/SignCorraSSH: shared source is app/source.
        if not source.is_file() and getattr(sys,'frozen',False):source=Path(sys.executable).parents[2]/'source/remote_worker.py'
        convert=lambda path:subprocess.check_output(['wsl.exe','--exec','wslpath','-u',str(path)],text=True,encoding='utf-8').strip()
        return subprocess.call(['wsl.exe','--exec','python3',convert(source),convert(args.folder)])
    if action:
        import ssh_setup
        return ssh_setup.run_job(args.folder)
    return run(args.folder)


if __name__=='__main__':
    try:sys.exit(main())
    except Exception as error:
        if len(sys.argv)>1:
            try:atomic(Path(sys.argv[1])/'status.json',{'phase':'failed','message':str(error)})
            except OSError:pass
        print('Connection failed: '+str(error),flush=True);sys.exit(1)
