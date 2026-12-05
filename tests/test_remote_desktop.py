"""Remote worker protocol via fake SSH; no accounts/network cluster required."""
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from remote_worker import run,atomic,validate,metadata
from portable import ReviewProject,build_review
from test_portable import fixture
from client_state import ClientState


class RemoteDesktopTests(unittest.TestCase):
    def test_profile_rejects_secrets_and_shell_injection(self):
        profile={'id':'one','host':'frontend.invalid','username':'reviewer','endpoint':'/shared/bridge/connection.json','transport':'native','key_path':''}
        self.assertEqual(validate(profile),profile)
        for extra in ({'password':'no'},{'host':'-option'},{'endpoint':"/shared/a'; command"},{'username':'-bad'}):
            with self.assertRaises(ValueError):validate(dict(profile,**extra))
        with self.assertRaises(ValueError):metadata({'host':'compute.invalid','service_user':'owner','http_port':8787,'ssh_port':True,'host_key_fingerprint':'SHA256:AAA'})

    def test_status_publish_retries_transient_windows_read_lock(self):
        from unittest.mock import patch
        import os
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'status.json';original=os.replace;attempts=[]
            def replace(source,target):
                attempts.append(1)
                if len(attempts)==1:raise PermissionError('Synthetic transient reader')
                return original(source,target)
            with patch('remote_worker.os.replace',replace):atomic(path,{'phase':'connected'})
            self.assertEqual(json.loads(path.read_text()),{'phase':'connected'})
            self.assertEqual(len(attempts),2)

    def test_selection_does_not_change_opened_dates_or_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=ClientState(Path(tmp)/'client.json')
            first=Path(tmp)/'one';second=Path(tmp)/'two'
            state.opened(first,'One');state.opened(second,'Two')
            before=json.loads(json.dumps(state.data['recent']))
            state.selected(first)
            self.assertEqual(state.data['recent'],before)
            self.assertEqual(state.data['last_project'],str(second.resolve()))
            self.assertEqual(state.data['selected_project'],str(first.resolve()))
            state.opened(first,'One')
            self.assertEqual(state.data['recent'][0]['title'],'One')

    def test_remote_selection_preserves_dates_and_survives_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'client.json';state=ClientState(path)
            profile={'id':'one','host':'frontend.invalid','username':'reviewer','endpoint':'/shared/bridge/connection.json'}
            state.connection(profile);state.select_remote('one')
            self.assertNotIn('remote_opened',state.data)
            state.opened_remote('one');stamp=state.data['remote_opened']['one']
            state.select_remote(None);state.select_remote('one')
            restored=ClientState(path)
            self.assertEqual(restored.data['selected_remote'],'one')
            self.assertEqual(restored.data['remote_opened']['one'],stamp)
            self.assertEqual(restored.data['connections'],[profile])
            with self.assertRaises(ValueError):state.opened_remote('unknown')

    def test_worker_reads_metadata_forwards_ready_and_cancels_owned_ssh(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);script=folder/'fake_ssh.py'
            script.write_text('''import json,sys
from http.server import BaseHTTPRequestHandler,HTTPServer
if any("cat --" in arg for arg in sys.argv):
 print(json.dumps({"host":"compute.invalid","service_user":"owner","http_port":8787,"ssh_port":22000,"host_key_fingerprint":"SHA256:AAA"}))
else:
 port=int(sys.argv[sys.argv.index('-L')+1].split(':')[1])
 class Handler(BaseHTTPRequestHandler):
  def do_GET(self):
   raw=b'{"ready":true}';self.send_response(200);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
  def log_message(self,*args):pass
 HTTPServer(('127.0.0.1',port),Handler).serve_forever()
''')
            with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            profile={'id':'one','host':'frontend.invalid','username':'reviewer','endpoint':'/shared/bridge/connection.json','transport':'native','key_path':'key with spaces'}
            atomic(folder/'profile.json',profile);atomic(folder/'launch.json',{'port':port});atomic(folder/'heartbeat',0)
            thread=threading.Thread(target=run,args=(folder,[sys.executable,str(script)]));thread.start()
            try:
                for _ in range(100):
                    path=folder/'status.json'
                    if path.exists() and json.loads(path.read_text())['phase']=='connected':break
                    time.sleep(.05)
                self.assertEqual(json.loads(path.read_text())['phase'],'connected')
                (folder/'cancel').touch();thread.join(timeout=10)
                self.assertFalse(thread.is_alive())
                self.assertEqual(json.loads(path.read_text())['phase'],'closed')
            finally:
                (folder/'cancel').touch();thread.join(timeout=10)
