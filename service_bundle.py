"""Reproducible, source-only remote service download from an explicit file set.

Never walks user configuration/data/cache directories. Follow only local Python
imports reachable from the data service/SSH launcher; include generic examples
and hashes. No desktop binaries, credentials, real paths, media or annotations.
Build in clean native CI; source launches generate the same bundle on demand.
"""
import ast
import hashlib
import io
import json
from pathlib import Path
import zipfile


def bundle(root):
    root=Path(root);pending=['data_service','remote','launch_service'];files={}
    while pending:
        name=pending.pop();path=root/(name+'.py')
        if path.name in files or not path.is_file():continue
        raw=path.read_bytes();files[path.name]=raw
        for node in ast.walk(ast.parse(raw)):
            modules=[a.name for a in node.names] if isinstance(node,ast.Import) else [node.module] if isinstance(node,ast.ImportFrom) and node.level==0 and node.module else []
            pending.extend(module.split('.')[0] for module in modules if (root/(module.split('.')[0]+'.py')).is_file())
    files['VERSION']=(root/'VERSION').read_bytes()
    files['REMOTE_SETUP.md']=(root/'docs/REMOTE_SETUP.md').read_bytes()
    for name in ('RESOURCES.md','DEPLOYMENT.md'):
        files[name]=(root/'docs'/name).read_bytes()
    files['LICENSE']=(root/'LICENSE').read_bytes()
    for name in ('serve.pbs','serve.slurm'):
        files[name]=(root/'examples'/name).read_bytes().replace(b'--config "$SIGNCORRA_CONFIG"',b'--config "$SIGNCORRA_CONFIG" --data-only')
    # Windows native CI may check out CRLF. Every bundled file is text destined
    # for a remote Python/Linux shell; canonical LF keeps shebangs/jobs runnable.
    files={name:raw.replace(b'\r\n',b'\n') for name,raw in files.items()}
    manifest={name:hashlib.sha256(raw).hexdigest() for name,raw in sorted(files.items())}
    files['FILES.json']=(json.dumps({'version':files['VERSION'].decode().strip(),'sha256':manifest},indent=2)+'\n').encode()
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        for name,raw in sorted(files.items()):
            info=zipfile.ZipInfo('SignCorra-remote-service/'+name,date_time=(2020,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,raw)
    return output.getvalue()
