"""Client-side SSH onboarding. Private keys/passphrases never enter the web API.

Inspection reads public files/configured paths/agent public identities only.
Creation is interactive in the owned console and publishes new files exclusively;
existing keys cannot be overwritten. Authorization sends only a public key over
an authenticated SSH session after explicit confirmation. No passwords are saved.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def public_info(text):
    fields=text.strip().split()
    if len(fields)<2 or not fields[0].startswith(('ssh-','ecdsa-','sk-')):raise ValueError('Not an SSH public key')
    try:blob=base64.b64decode(fields[1],validate=True)
    except Exception:raise ValueError('Invalid public key encoding') from None
    if not blob or len(blob)>20000:raise ValueError('Invalid public key size')
    return {'type':fields[0],'fingerprint':'SHA256:'+base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip('='),'public_key':fields[0]+' '+fields[1]+' SignCorra'}


def inspect_keys(home=None,host='',username=''):
    home=Path(home or Path.home());folder=home/'.ssh';paths=set()
    if folder.is_dir():
        paths.update(path.with_suffix('') for path in folder.glob('*.pub'))
        paths.update(folder/name for name in ('id_ed25519','id_rsa','id_ecdsa','signcorra_ed25519') if (folder/name).is_file())
    # ssh -G resolves Include/IdentityFile just as the real client does. A user's
    # own SSH config is trusted; no recursive home scan or private-byte reading.
    if host and username:
        try:
            result=subprocess.run(['ssh','-G',username+'@'+host],capture_output=True,text=True,stdin=subprocess.DEVNULL,timeout=5)
            if result.returncode==0:
                for line in result.stdout.splitlines():
                    if line.lower().startswith('identityfile '):
                        value=line.split(' ',1)[1]
                        if '%' not in value:paths.add(Path(os.path.expandvars(value)).expanduser())
        except (OSError,subprocess.TimeoutExpired):pass
    keys=[]
    for path in sorted(paths,key=str):
        public=Path(str(path)+'.pub')
        if not path.is_file() and not public.is_file():continue
        record={'path':str(path),'source':'file','usable':path.is_file()}
        try:record.update(public_info(public.read_text(encoding='utf-8')))
        except (OSError,ValueError,UnicodeError):record.update(fingerprint='Public file unavailable; use Show public key',type='unknown')
        keys.append(record)
    agent='unavailable'
    try:
        result=subprocess.run(['ssh-add','-L'],capture_output=True,text=True,stdin=subprocess.DEVNULL,timeout=3)
        if result.returncode==0:
            agent='available'
            for line in result.stdout.splitlines():
                try:keys.append(dict(public_info(line),path='',source='agent',usable=True))
                except ValueError:pass
    except (OSError,subprocess.TimeoutExpired):pass
    return {'keys':keys,'agent':agent,'default_path':str(folder/'signcorra_ed25519')}


def key_path(value):
    if not isinstance(value,str) or not value.strip() or '\0' in value or '\n' in value or '\r' in value or 'PRIVATE KEY' in value:raise ValueError('Choose a local key filename')
    path=Path(os.path.expandvars(value)).expanduser()
    if not path.is_absolute():raise ValueError('Use an absolute key path, or ~/.ssh/filename')
    return path


def create_key(value,runner=subprocess.run):
    path=key_path(value);public=Path(str(path)+'.pub')
    if path.exists() or public.exists():raise ValueError('That key filename already exists. Reuse it or choose another filename; nothing was overwritten.')
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.signcorra-key-',dir=path.parent) as tmp:
        temporary=Path(tmp)/'key'
        # No -N: ssh-keygen owns the passphrase prompt in the interactive console.
        result=runner(['ssh-keygen','-t','ed25519','-f',str(temporary),'-C','SignCorra'])
        if result.returncode:raise ValueError('Key generation was cancelled or failed')
        linked=False
        try:
            os.link(temporary,path);linked=True
            os.link(Path(str(temporary)+'.pub'),public)
        except Exception:
            if linked and path.exists() and os.path.samefile(path,temporary):path.unlink()
            raise
    return dict(public_info(public.read_text(encoding='utf-8')),path=str(path),message='Key created locally. Authorize its PUBLIC key before using it.')


def read_public(value,runner=subprocess.run):
    path=key_path(value);public=Path(str(path)+'.pub')
    if public.is_file():return dict(public_info(public.read_text(encoding='utf-8')),path=str(path))
    result=runner(['ssh-keygen','-y','-f',str(path)],stdout=subprocess.PIPE)
    if result.returncode:raise ValueError('Cannot read the public identity. Check the key path/passphrase.')
    return dict(public_info(result.stdout.decode('utf-8')),path=str(path))


def run_job(folder):
    from remote_worker import atomic,Lease,terminate
    import time
    folder=Path(folder);profile=json.loads((folder/'profile.json').read_text(encoding='utf-8'));launch=json.loads((folder/'launch.json').read_text())
    lease=Lease(folder);lease.check();atomic(folder/'status.json',{'phase':'working','message':'Complete any SSH/key passphrase prompts in the console.'})
    try:
        def interactive(command,**kwargs):
            process=subprocess.Popen(command,**kwargs)
            deadline=time.monotonic()+600
            try:
                while True:
                    lease.check()
                    if time.monotonic()>deadline:raise TimeoutError('Key setup timed out')
                    try:
                        stdout,stderr=process.communicate(timeout=.25)
                        return subprocess.CompletedProcess(command,process.returncode,stdout,stderr)
                    except subprocess.TimeoutExpired:pass
            finally:terminate(process)
        action=launch['action']
        if action=='create_key':result=create_key(profile['key_path'],runner=interactive)
        elif action=='read_public':result=read_public(profile['key_path'],runner=interactive)
        elif action=='authorize_key':
            from ssh_authorize import authorize
            result=authorize(profile,lease)
        else:raise ValueError('Unknown key setup operation')
        atomic(folder/'status.json',dict(phase='complete',**result));print(result.get('message','Public identity ready.'),flush=True);return 0
    except Exception as error:
        atomic(folder/'status.json',{'phase':'failed','message':str(error)});print('Key setup failed: '+str(error),flush=True);return 1


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--inspect',action='store_true');parser.add_argument('--host',default='');parser.add_argument('--username',default='');args=parser.parse_args()
    if args.inspect:print(json.dumps(inspect_keys(host=args.host,username=args.username)))
