"""Explicit public-key enrollment using the caller's existing frontend rights.

This never copies a private key. The remote helper uses project config/endpoint
identity checks, existing OS permissions and an exclusive file lock. A collaborator
may submit to a shared public allowlist but cannot edit another service owner's
0700 runtime directory. Activation is reported separately from submission.
"""
import json
import shlex
import subprocess
import time


# Keep the remote program as text: inspect.getsource is unavailable in frozen
# executables. The identical helper is exercised locally in temporary fixtures.
REMOTE_HELPER = r'''
def remote_enroll(request):
    import base64,fcntl,json,os,pwd,stat,tempfile
    from pathlib import Path
    public=request['public_key'].strip();parts=public.split()
    if len(parts)<2 or not parts[0].startswith(('ssh-','ecdsa-','sk-')):raise ValueError('Invalid public key')
    base64.b64decode(parts[1],validate=True)
    def contains(text):return any(len(row.split())>=2 and row.split()[:2]==parts[:2] for row in text.splitlines() if row.strip() and not row.startswith('#'))
    def append(path,line):
        path=Path(path);old=path.read_text() if path.exists() else ''
        if contains(old) or any(' '.join(parts[:2]) in row for row in old.splitlines()):return
        mode=stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
        fd,name=tempfile.mkstemp(prefix='.signcorra-public-',dir=path.parent)
        try:
            os.fchmod(fd,mode)
            with os.fdopen(fd,'w') as stream:stream.write(old.rstrip()+'\n'+line+'\n');stream.flush();os.fsync(stream.fileno())
            os.replace(name,path)
        finally:
            if os.path.exists(name):os.unlink(name)
    if request.get('connection_type')=='direct':
        folder=Path.home()/'.ssh';folder.mkdir(mode=0o700,exist_ok=True)
        with (folder/'signcorra-enroll.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX);append(folder/'authorized_keys',public)
        return {'active':False,'message':'Public key added to your SSH account authorized_keys. Test the connection: site SSH policy may use a different authorization source.'}
    endpoint=Path(request['endpoint']).resolve();metadata=json.loads(endpoint.read_text())
    candidate=metadata.get('config_path') or request.get('config_path') or str(endpoint.parent.parent/'config.json')
    config_path=Path(candidate).resolve()
    if not config_path.is_file():raise ValueError('This deployment needs its owner to authorize the public key. Copy/save the public key and send it to the coordinator.')
    config=json.loads(config_path.read_text());remote=config['remote'];base=config_path.parent
    if (base/remote['bridge_dir']/'connection.json').resolve()!=endpoint:raise ValueError('Configuration does not belong to this connection file')
    source=(base/remote['authorized_keys']).resolve();owner=metadata['service_user']
    runtime=(base/remote['private_dir'].replace('{user}',owner)/'authorized_keys').resolve()
    active=False
    lockpath=endpoint.parent/'key-enrollment.lock'
    mode=stat.S_IMODE(source.stat().st_mode) if source.exists() else int(str(config.get('annotation_file_mode','0600')),8)
    try:
        lockfd=os.open(lockpath,os.O_CREAT|os.O_EXCL|os.O_RDWR,mode);os.fchmod(lockfd,mode)
    except FileExistsError:lockfd=os.open(lockpath,os.O_RDWR)
    with os.fdopen(lockfd,'a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);append(source,public)
        if pwd.getpwnam(owner).pw_uid==os.getuid():
            prefix='restrict,port-forwarding,permitopen="127.0.0.1:'+str(int(metadata['http_port']))+'" '
            append(runtime,prefix+public);active=True
    return {'active':active,'message':'Public key authorized for the running project. Test the connection.' if active else 'Public key submitted to the shared allowlist. The service owner must activate it or restart the service; it is not usable yet.'}

'''
_remote_namespace={}
exec(REMOTE_HELPER,_remote_namespace)
remote_enroll=_remote_namespace['remote_enroll']


def authorize(profile,lease):
    from remote_worker import start_ssh,diagnostics,identity_options
    from ssh_setup import public_info
    public=public_info(profile['public_key'])['public_key']
    # Only public enrollment data travels on stdin. The command itself is fixed,
    # shell-quoted Python source, not a composition of user paths/key text.
    source=REMOTE_HELPER+'\nimport sys,json\nprint(json.dumps(remote_enroll(json.load(sys.stdin))))'
    command=['ssh']+identity_options(profile)+['-p',str(profile.get('ssh_port','22')),profile['username']+'@'+profile['host'],'python3 -c '+shlex.quote(source)]
    process=start_ssh(command,capture_stdout=True)
    try:
        payload=json.dumps(dict(profile,public_key=public)).encode();deadline=time.monotonic()+300
        while True:
            lease.check()
            if time.monotonic()>deadline:raise TimeoutError('Public-key authorization timed out')
            try:raw,_=process.communicate(payload,timeout=.25);break
            except subprocess.TimeoutExpired:payload=None
        if process.returncode:raise ValueError('Public-key authorization failed. '+diagnostics(process))
        return json.loads(raw)
    finally:
        from remote_worker import terminate
        terminate(process)
