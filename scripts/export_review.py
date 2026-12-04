"""Create a portable expert project from a completed, frozen annotation set.

No dataset is downloaded or altered. This operator command may prepare missing
playback copies through the existing configured FFmpeg toolchain. It refuses
unfinished annotation unless --allow-incomplete is explicitly supplied for a
pilot. Cases with issue flags but no yellow references require an explicit
--other-issues separate choice. No green/red reference recording is included
unless that exact recording is yellow for another assigned source relationship.

--runtime points at an extracted SignCorra desktop release (SignCorra.exe or
SignCorra, app (runtime) and app/source). The resulting folder opens offline.
Without it, the output is a data project for developers, not a Windows-ready app.
The parent server registers the immutable assignment for safe return import.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from portable import build_review
from server import App, load_config, atomic_json


def export(config_path, output, runtime=None, other_issues='error', allow_incomplete=False):
    config=load_config(config_path)
    app=App(config)
    output=Path(output).resolve()
    if output.exists():raise FileExistsError(output)
    runtime=Path(runtime).resolve() if runtime else None
    if runtime and not any((runtime/n).is_file() for n in ('SignCorra.exe','SignCorra')):
        raise ValueError('Choose an extracted desktop release containing SignCorra.exe or SignCorra')
    payloads=[];snapshots={}
    for batch in app.catalog['batches']:
        p=app.state_dir/(batch+'.json')
        if p.exists():
            raw=p.read_bytes();payload=json.loads(raw)
            if payload.get('catalog_sha256')!=app.catalog_hash or payload.get('batch')!=batch:
                raise ValueError('Snapshot/catalog identity mismatch: '+batch)
            if set(payload.get('states',{}))-{i['clip_id'] for i in app.catalog['batches'][batch]}:
                raise ValueError('Snapshot contains source IDs outside its batch')
            payloads.append(payload);snapshots[p]=hashlib.sha256(raw).hexdigest()
    output.parent.mkdir(parents=True,exist_ok=True)
    staging=Path(tempfile.mkdtemp(prefix='.SignCorra-export-',dir=output.parent))
    try:
        target=staging/'review'
        manifest=build_review(app.catalog,payloads,app.video,target,other_issues=other_issues,allow_incomplete=allow_incomplete)
        if runtime:
            for name in ('SignCorra.exe','SignCorra','app'):
                p=runtime/name
                if p.is_dir():shutil.copytree(p,target/name)
                elif p.is_file():shutil.copy2(p,target/name)
        for p,digest in snapshots.items():
            if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
                raise ValueError('Annotations changed during export. Pause editing and retry.')
        target.rename(output)
        atomic_json(app.state_dir/'expert_packages'/manifest['project_id']/'project.json',manifest,app.annotation_mode)
        return {'project_id':manifest['project_id'],'comparisons':len(manifest['pairs']),'unique_videos':len(manifest['media']),
                'video_bytes':sum(r['bytes'] for r in manifest['media'].values()),'separate_issues':manifest['separate_issues'],
                'desktop_runtime_included':runtime is not None}
    finally:
        if staging.exists():shutil.rmtree(staging)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--runtime',type=Path)
    parser.add_argument('--other-issues',choices=['error','separate'],default='error')
    parser.add_argument('--allow-incomplete',action='store_true')
    args=parser.parse_args()
    print(json.dumps(export(args.config,args.output,args.runtime,args.other_issues,args.allow_incomplete),indent=2))


if __name__=='__main__':main()
