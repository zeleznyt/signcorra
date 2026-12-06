"""Check the frozen console helper rejects invalid input before any SSH/network."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

p=argparse.ArgumentParser(description=__doc__);p.add_argument('--executable',type=Path,required=True);args=p.parse_args()
with tempfile.TemporaryDirectory(prefix='SignCorra-helper-') as tmp:
    folder=Path(tmp)
    (folder/'profile.json').write_text(json.dumps({'id':'test','host':'invalid host','username':'reviewer','endpoint':'/shared/bridge/connection.json','transport':'native'}))
    (folder/'launch.json').write_text(json.dumps({'port':18001}))
    result=subprocess.run([str(args.executable.resolve()),str(folder)],capture_output=True,timeout=15)
    assert result.returncode==1
    assert json.loads((folder/'status.json').read_text())['phase']=='failed'
    print('PASS: native SSH helper starts and rejects invalid profile before authentication/network')

    # Exercise frozen onboarding imports without touching an actual identity.
    existing=folder/'existing';existing.write_text('synthetic file, never replace')
    (folder/'profile.json').write_text(json.dumps({'transport':'native','key_path':str(existing)}))
    (folder/'launch.json').write_text(json.dumps({'action':'create_key'}))
    result=subprocess.run([str(args.executable.resolve()),str(folder)],capture_output=True,timeout=15)
    assert result.returncode==1
    assert 'already exists' in json.loads((folder/'status.json').read_text())['message']
    assert existing.read_text()=='synthetic file, never replace'
    print('PASS: frozen key-setup imports and existing-key overwrite protection')

    (folder/'profile.json').write_text(json.dumps({'transport':'native','public_key':'invalid'}))
    (folder/'launch.json').write_text(json.dumps({'action':'authorize_key'}))
    result=subprocess.run([str(args.executable.resolve()),str(folder)],capture_output=True,timeout=15)
    assert result.returncode==1
    assert 'public key' in json.loads((folder/'status.json').read_text())['message']
    print('PASS: frozen public-enrollment imports reject malformed identity before SSH')
