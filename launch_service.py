"""Print connection settings before an explicit foreground/scheduler launch.

Use --direct on a permitted ordinary SSH server (no scheduler/private sshd).
Cluster sites may supply --scheduler pbs/slurm and their adapted --job-script.
The wrapper does not invent resource requests, transfer keys or install tools.
All relative configuration paths resolve against the configuration file's parent.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


def describe(config_path,direct=False):
    path=Path(config_path).resolve();config=json.loads(path.read_text())
    print('Project configuration: '+str(path),flush=True)
    if direct:
        print('Desktop: choose Direct SSH; remote data-service port '+str(config.get('port',8787))+'. No connection file is required.',flush=True)
    else:
        endpoint=(path.parent/config['remote']['bridge_dir']/'connection.json').resolve()
        print('Remote connection file path: '+str(endpoint),flush=True)
        print('Relative to configuration directory: '+os.path.relpath(endpoint,path.parent),flush=True)
        try:relative=os.path.relpath(endpoint,Path.cwd())
        except ValueError:relative=str(endpoint)+' (different drive; use absolute path)'
        print('Relative to WORKDIR/current directory: '+relative,flush=True)
        print('Connect after the service is ready. This file is generated, not a local Windows file.',flush=True)
    return path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',required=True,type=Path);p.add_argument('--direct',action='store_true');p.add_argument('--scheduler',choices=['none','pbs','slurm'],default='none');p.add_argument('--job-script',type=Path);args=p.parse_args()
    config=describe(args.config,args.direct);root=Path(__file__).resolve().parent
    if args.scheduler!='none':
        if args.direct:p.error('For a scheduled service use an adapted job script and the cluster bridge')
        if not args.job_script:p.error('--job-script is required for scheduler submission')
        environment=dict(os.environ,SIGNCORRA_APP=str(root),SIGNCORRA_CONFIG=str(config))
        command=['qsub','-v','SIGNCORRA_APP,SIGNCORRA_CONFIG',str(args.job_script.resolve())] if args.scheduler=='pbs' else ['sbatch','--export=ALL',str(args.job_script.resolve())]
        return subprocess.call(command,env=environment)
    command=[sys.executable,str(root/('data_service.py' if args.direct else 'remote.py')),'--config',str(config)]
    if not args.direct:command.append('--data-only')
    return subprocess.call(command)


if __name__=='__main__':raise SystemExit(main())
