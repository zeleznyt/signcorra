"""Public-only onboarding, explicit authorization and direct SSH regressions.

All key files/accounts are synthetic temporary fixtures. These tests never enroll
real accounts and do not claim to verify Windows server authentication policy.
"""
import base64
import contextlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from ssh_setup import inspect_keys,public_info,create_key
from remote_worker import validate,identity_options,run,atomic
from launch_service import describe

PUBLIC='ssh-ed25519 '+base64.b64encode(b'synthetic-public-fixture').decode()+' fixture'


class SSHSetupTests(unittest.TestCase):
    def test_inspection_uses_public_files_and_never_reads_private_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'.ssh';folder.mkdir();key=folder/'id_ed25519';key.write_text('PRIVATE MUST NOT BE READ');Path(str(key)+'.pub').write_text(PUBLIC)
            original=Path.read_text
            def read(path,*args,**kwargs):
                if path==key:raise AssertionError('private read')
                return original(path,*args,**kwargs)
            with patch('ssh_setup.subprocess.run',return_value=subprocess.CompletedProcess([],1,'','')),patch.object(Path,'read_text',read):result=inspect_keys(tmp)
            self.assertEqual(len(result['keys']),1);self.assertEqual(result['keys'][0]['public_key'],public_info(PUBLIC)['public_key'])
            self.assertTrue(result['keys'][0]['usable'])

    def test_generate_refuses_existing_files_and_publishes_exclusively(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'new';calls=[]
            def keygen(command):
                self.assertNotIn('-N',command);calls.append(command)
                target=Path(command[command.index('-f')+1]);target.write_text('synthetic private');Path(str(target)+'.pub').write_text(PUBLIC)
                return subprocess.CompletedProcess(command,0)
            result=create_key(str(path),runner=keygen)
            self.assertEqual(result['path'],str(path));self.assertTrue(path.exists())
            with self.assertRaises(ValueError):create_key(str(path),runner=keygen)
            self.assertEqual(len(calls),1);self.assertEqual(path.read_text(),'synthetic private')
            path.unlink()
            with self.assertRaises(ValueError):create_key(str(path),runner=keygen)
            self.assertFalse(path.exists())

    def test_direct_password_is_explicit_and_never_a_stored_secret(self):
        profile=dict(id='test',host='server.invalid',username='reviewer',connection_type='direct',auth_method='password',ssh_port='22',http_port='8787')
        self.assertEqual(validate(profile),profile)
        self.assertIn('PubkeyAuthentication=no',identity_options(profile))
        for extra in ({'password':'secret'},{'passphrase':'secret'},{'key_path':'-----BEGIN OPENSSH PRIVATE KEY-----'},{'connection_type':'bridge','endpoint':'/shared/bridge/connection.json'},{'ssh_port':'-bad'}):
            with self.assertRaises(ValueError):validate(dict(profile,**extra))

    def test_failed_ssh_detail_survives_console_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);script=folder/'fake.py';script.write_text("import sys\nsys.stderr.write('Permission denied (publickey).\\n');sys.stderr.flush();sys.exit(255)\n")
            atomic(folder/'profile.json',dict(host='server.invalid',username='reviewer',connection_type='direct'))
            atomic(folder/'launch.json',{'port':18001});atomic(folder/'heartbeat',0)
            self.assertEqual(run(folder,[sys.executable,str(script)]),1)
            result=json.loads((folder/'status.json').read_text());self.assertEqual(result['phase'],'failed');self.assertIn('Permission denied',result['message']);self.assertIn('SSH environment',result['message'])

    def test_direct_ssh_forwards_without_metadata_or_private_hop(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);script=folder/'fake.py';script.write_text('''import json,sys
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
Path(__file__).with_suffix('.args').write_text(json.dumps(sys.argv))
port=int(sys.argv[sys.argv.index('-L')+1].split(':')[1])
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  raw=b'{"ready":true}';self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 def log_message(self,*args):pass
HTTPServer(('127.0.0.1',port),Handler).serve_forever()
''')
            with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            atomic(folder/'profile.json',dict(host='server.invalid',username='reviewer',connection_type='direct',auth_method='password',http_port='9001'))
            atomic(folder/'launch.json',{'port':port});atomic(folder/'heartbeat',0)
            worker=threading.Thread(target=run,args=(folder,[sys.executable,str(script)]));worker.start()
            try:
                for _ in range(100):
                    if (folder/'status.json').exists() and json.loads((folder/'status.json').read_text())['phase']=='connected':break
                    time.sleep(.05)
                self.assertEqual(json.loads((folder/'status.json').read_text())['phase'],'connected')
                args=json.loads(script.with_suffix('.args').read_text());self.assertNotIn('-J',args);self.assertIn('PubkeyAuthentication=no',args);self.assertIn(':127.0.0.1:9001',' '.join(args))
            finally:(folder/'cancel').touch();worker.join(timeout=10)
            self.assertFalse(worker.is_alive())

    def test_launcher_prints_config_relative_and_workdir_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'config.json';path.write_text(json.dumps({'port':9001,'remote':{'bridge_dir':'bridge'}}))
            with contextlib.redirect_stdout(io.StringIO()) as output:describe(path)
            self.assertIn(str((path.parent/'bridge/connection.json').resolve()),output.getvalue());self.assertIn('WORKDIR',output.getvalue())
            with contextlib.redirect_stdout(io.StringIO()) as output:describe(path,True)
            self.assertIn('No connection file',output.getvalue())

    @unittest.skipIf(os.name=='nt','Remote enrollment target is a POSIX SSH server')
    def test_bridge_enrollment_idempotent_owner_activation_and_config_binding(self):
        import pwd
        from ssh_authorize import remote_enroll
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);bridge=root/'bridge';bridge.mkdir();private=root/'private';private.mkdir();runtime=private/'authorized_keys';runtime.write_text('')
            config=root/'config.json';config.write_text(json.dumps({'remote':{'bridge_dir':'bridge','authorized_keys':'keys','private_dir':'private'}}))
            endpoint=bridge/'connection.json';endpoint.write_text(json.dumps({'service_user':pwd.getpwuid(os.getuid()).pw_name,'http_port':8787,'config_path':str(config)}))
            request={'endpoint':str(endpoint),'public_key':PUBLIC}
            self.assertTrue(remote_enroll(request)['active']);self.assertTrue(remote_enroll(request)['active'])
            self.assertEqual((root/'keys').read_text().count('ssh-ed25519'),1);self.assertIn('restrict,port-forwarding,permitopen="127.0.0.1:8787"',runtime.read_text())
            before=runtime.read_text()
            alternate='ssh-ed25519 '+base64.b64encode(b'another-synthetic-key').decode()+' fixture'
            with patch('pwd.getpwnam',return_value=type('User',(),{'pw_uid':os.getuid()+1})()):
                pending=remote_enroll(dict(request,public_key=alternate))
            self.assertFalse(pending['active']);self.assertIn('not usable yet',pending['message']);self.assertEqual(runtime.read_text(),before)
            self.assertIn(alternate,(root/'keys').read_text())
            config.write_text(json.dumps({'remote':{'bridge_dir':'other','authorized_keys':'keys','private_dir':'private'}}))
            with self.assertRaises(ValueError):remote_enroll(request)


if __name__=='__main__':unittest.main()
