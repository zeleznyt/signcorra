"""Linux connector trust namespaces with a stub SSH, no credentials/network."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class ConnectorTests(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'This shell connector harness is POSIX-specific')
    def test_host_trust_follows_project_and_owner_not_compute_node(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stub = root / 'ssh'
            stub.write_text('''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
if '-N' in sys.argv:
 Path(os.environ['SSH_ARGS']).write_text(json.dumps(sys.argv[1:]))
else:
 print(os.environ['ENDPOINT_METADATA'])
''')
            stub.chmod(0o700)
            script = Path(__file__).resolve().parents[1] / 'scripts/connect.sh'
            def alias(owner='reviewer01', host='node01.invalid', endpoint='/shared/project/connection.json'):
                metadata=dict(host=host,service_user=owner,http_port=8787,ssh_port=22087,host_key_fingerprint='SHA256:synthetic')
                env=dict(os.environ,PATH=str(root)+os.pathsep+os.environ['PATH'],SSH_ARGS=str(root/'args.json'),ENDPOINT_METADATA=json.dumps(metadata))
                subprocess.run(['bash',str(script),'reviewer@frontend.invalid',endpoint],env=env,check=True,capture_output=True)
                args=json.loads((root/'args.json').read_text())
                self.assertIn('reviewer@frontend.invalid',args)
                return next(x for x in args if x.startswith('HostKeyAlias='))
            first=alias()
            expected='HostKeyAlias=signcorra-'+hashlib.sha256(b'reviewer@frontend.invalid\n/shared/project/connection.json\nreviewer01').hexdigest()
            self.assertEqual(first,expected)
            self.assertEqual(first,alias(host='node02.invalid'))
            self.assertNotEqual(first,alias(owner='reviewer02'))
            self.assertNotEqual(first,alias(endpoint='/shared/other/connection.json'))
