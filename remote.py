"""Optional private SSH bridge for allocated remote hosts; no scheduler assumed.

Run this on a compute node or other host allowed to serve the project. It starts
loopback HTTP and a tunnel-only user sshd, then publishes connection.json in a
shared bridge directory. Frontend login and service login are deliberately
separate: collaborators authenticate to the frontend as themselves; explicitly
accepted public keys can forward to the shared service without a shell session.
No private user key is transferred. The generated server host key stays in an
owner-private directory outside public source. Keep both key directories and
connection metadata outside the distributable app tree.

The source tree and shared authorized-key list must be trusted. Giving someone
write access to running server code is a trust grant, not isolated tenant access.
The daemon disables shell channels, agent/X11/remote/Unix-socket forwarding and
allows only local TCP forwarding to the configured loopback HTTP port. Actual
site sshd/PAM/network behavior must be smoke-tested; templates cannot prove it.
"""
import argparse
import fcntl
import pwd
import json
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.request
from server import atomic_json, load_config


def private_directory(config_path, value, username):
    """Resolve the service owner's private space, never reuse another user's key.

    A shared configuration may contain {user}. All service owners still share
    one bridge/annotation lock, but each gets a distinct owner-only key folder.
    Changing owner changes the host key: clients must verify its fingerprint.
    """
    value = value.replace('{user}', username)
    if '{' in value or '}' in value:
        raise ValueError('Only {user} is supported in private_dir')
    return (Path(config_path).parent / value).resolve()


def prepare_private_directory(private):
    private.mkdir(parents=True, mode=0o700, exist_ok=True)
    if private.stat().st_uid != os.getuid() or stat.S_IMODE(private.stat().st_mode) & 0o077:
        raise ValueError('private_dir must be owned by service user with mode 0700; use a per-user private_dir, not a directory owned by a different account')


def start(config_path, data_only=False):
    config_path = Path(config_path).resolve()
    raw = json.loads(config_path.read_text())
    config = load_config(config_path)
    remote = raw['remote']
    service_user = pwd.getpwuid(os.getuid()).pw_name
    def path(key):
        return (config_path.parent / remote[key]).resolve()
    bridge, key_source = path('bridge_dir'), path('authorized_keys')
    private = private_directory(config_path, remote['private_dir'], service_user)
    bridge.mkdir(parents=True, exist_ok=True)
    port, ssh_port = int(config.get('port', 8787)), int(remote.get('ssh_port', 22087))
    if port == ssh_port or not all(1024 <= p <= 65535 for p in (port, ssh_port)):
        raise ValueError('Choose distinct unprivileged HTTP/SSH ports')
    processes = []
    endpoint = bridge / 'connection.json'
    print('Remote connection file (enter this in the desktop app): '+str(endpoint),flush=True)
    print('Relative to configuration directory: '+str(endpoint.relative_to(config_path.parent)) if endpoint.is_relative_to(config_path.parent) else 'Connection file is outside the configuration directory.',flush=True)
    print('Relative to working directory: '+os.path.relpath(endpoint,Path.cwd()),flush=True)
    print('Waiting for service readiness; the connection file becomes usable when Ready is printed.',flush=True)
    job = os.environ.get('PBS_JOBID', os.environ.get('SLURM_JOB_ID', 'manual-'+str(os.getpid())))
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with (bridge / 'server.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('SignCorra is already running for this shared project. Do not start another job; use the local connector with ' + str(endpoint), flush=True)
            return
        prepare_private_directory(private)
        subprocess.run([sys.executable, str(Path(__file__).with_name('data_service.py' if data_only else 'server.py')), '--config', str(config_path), '--check'], check=True)
        host_key = private / 'ssh_host_ed25519_key'
        if not host_key.exists():
            subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(host_key)], check=True)
        # Some inherited network ACLs broaden newly generated key modes. Only
        # this service-owned private key is tightened; shared project ACLs stay.
        host_key.chmod(0o600)
        if host_key.stat().st_uid != os.getuid():
            raise ValueError('Host key must belong to service user')
        # Public authorizations get a private runtime copy. Restart to add a new
        # reviewer key; do not make server host keys group-readable to enable it.
        keys = private / 'authorized_keys'
        lockpath=bridge/'key-enrollment.lock'
        keymode=stat.S_IMODE(key_source.stat().st_mode)
        try:
            lockfd=os.open(lockpath,os.O_CREAT|os.O_EXCL|os.O_RDWR,keymode);os.fchmod(lockfd,keymode)
        except FileExistsError:lockfd=os.open(lockpath,os.O_RDWR)
        with os.fdopen(lockfd,'a') as keylock:
            fcntl.flock(keylock,fcntl.LOCK_EX)
            lines = []
            for line in key_source.read_text().splitlines():
                if not line.strip() or line.lstrip().startswith('#'):
                    continue
                if not line.startswith(('ssh-ed25519 ', 'ssh-rsa ', 'ecdsa-sha2-')):
                    raise ValueError('Use plain public-key lines; bridge adds restrictions')
                lines.append('restrict,port-forwarding,permitopen="127.0.0.1:'+str(port)+'" '+line)
            if not lines:
                raise ValueError('No reviewer public keys configured')
            with os.fdopen(os.open(keys, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as out:
                out.write('\n'.join(lines)+'\n')
        fingerprint = subprocess.check_output(['ssh-keygen', '-lf', str(host_key)+'.pub'], text=True).split()[1]
        options = {'HostKey': str(host_key), 'AuthorizedKeysFile': str(keys), 'PidFile': str(private / 'sshd.pid'),
                   'PermitRootLogin': 'no', 'PasswordAuthentication': 'no', 'KbdInteractiveAuthentication': 'no',
                   'AllowUsers': service_user, 'MaxSessions': '0', 'AllowTcpForwarding': 'local',
                   'AllowStreamLocalForwarding': 'no', 'AllowAgentForwarding': 'no', 'X11Forwarding': 'no',
                   'PermitOpen': '127.0.0.1:'+str(port), 'LogLevel': 'VERBOSE',
                   'StrictModes': 'yes' if remote.get('strict_modes', True) else 'no'}
        command = [remote.get('sshd', '/usr/sbin/sshd'), '-D', '-e', '-p', str(ssh_port)]
        for key, value in options.items():
            command += ['-o', key+'='+value]
        subprocess.run(command[:1] + ['-t'] + command[3:], check=True)
        try:
            processes.append(subprocess.Popen(command))
            processes.append(subprocess.Popen([sys.executable, '-u', str(Path(__file__).with_name('data_service.py' if data_only else 'server.py')), '--config', str(config_path)]))
            for _ in range(120):
                if any(p.poll() is not None for p in processes):
                    raise RuntimeError('HTTP or private SSH exited during startup')
                try:
                    with urllib.request.urlopen('http://127.0.0.1:'+str(port)+'/readyz', timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(.5)
            else:
                raise RuntimeError('HTTP readiness timed out')
            atomic_json(endpoint, {'host': socket.getfqdn(), 'http_port': port, 'ssh_port': ssh_port,
                                   'config_path':str(config_path), 'service_user': service_user, 'job': job, 'host_key_fingerprint': fingerprint}, mode=0o640)
            print('Ready; shared connection file:', endpoint, flush=True)
            while all(p.poll() is None for p in processes):
                time.sleep(1)
            raise RuntimeError('One service exited; stopping the other')
        finally:
            if endpoint.exists() and json.loads(endpoint.read_text()).get('job') == job:
                endpoint.unlink()
            for process in processes:
                if process.poll() is None:
                    process.terminate()
            for process in processes:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--data-only', action='store_true', help='Serve JSON/videos without a remote web interface')
    args = parser.parse_args()
    try:
        start(args.config, args.data_only)
    except KeyboardInterrupt:
        pass
