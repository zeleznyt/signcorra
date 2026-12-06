"""Build a native portable runtime; run on the target OS, not on research data.

Windows output: SignCorra.exe with the approved logo icon, app (bundled runtime) and a
source snapshot. Linux output: SignCorra plus the same layout. No media or project
configuration is bundled. The coordinator adds an assignment using export_review.
Source copies use Git's tracked-file list, never a recursive copy of ignored local
configs/credentials. Build in clean CI; published binaries must not embed private
workspace paths. Source/configuration and output remain separate.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();output=args.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(ROOT))
    from service_bundle import bundle as service_bundle
    service_assets=output/'service-assets';service_assets.mkdir(parents=True,exist_ok=True)
    service_zip=service_assets/'remote-service.zip';service_zip.write_bytes(service_bundle(ROOT))
    name='SignCorra'
    command=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--name',name,
             '--contents-directory','app','--distpath',str(output),
             '--workpath',str(output/'build'),'--specpath',str(output/'spec'),
             '--hidden-import','tkinter.filedialog','--hidden-import','tkinter.messagebox']
    if os.name=='nt':command+=['--windowed','--icon',str(ROOT/'docs/linked_teal_video_frames.png')]
    for filename in ['review.html','remote-closed.html','remote-setup.html','remote-view.js','remote-setup-ui.js','matching-layout.js','review.js','viewer.html','viewer.js','workspace-bridge.js','session.js','VERSION']:
        command+=['--add-data',str(ROOT/filename)+':.']
    command+=['--add-data',str(service_zip)+':.','--add-data',str(ROOT/'docs/REMOTE_SETUP.md')+':docs']
    command+=['--add-data',str(ROOT/'docs/linked_teal_video_frames.png')+':docs',str(ROOT/'desktop.py')]
    subprocess.run(command,cwd=ROOT,check=True)
    bundle=output/name
    if os.name=='nt':
        helper_output=output/'ssh-helper'
        subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--console',
                        '--name','SignCorraSSH','--contents-directory','app','--distpath',str(helper_output),
                        '--workpath',str(output/'build-ssh'),'--specpath',str(output/'spec-ssh'),str(ROOT/'remote_worker.py')],cwd=ROOT,check=True)
        target=bundle/'app/ssh';target.mkdir(parents=True)
        shutil.copytree(helper_output/'SignCorraSSH',target/'SignCorraSSH')
    tracked=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().split('\0')
    source=bundle/'app/source';source.mkdir(parents=True)
    manifest={}
    for relative in tracked:
        if not relative:continue
        original=ROOT/relative
        if not original.is_file():continue
        target=source/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(original,target)
        manifest[relative]=hashlib.sha256(original.read_bytes()).hexdigest()
    metadata={'version':(ROOT/'VERSION').read_text().strip(),'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
              'target':platform.system(),'architecture':platform.machine(),'python':platform.python_version(),
              'pyinstaller':importlib.metadata.version('pyinstaller'),'files':manifest}
    (source/'SOURCE_FILES.json').write_text(json.dumps(metadata,indent=2)+'\n')
    shutil.copyfile(ROOT/'LICENSE',bundle/'LICENSE')
    (bundle/'READ_ME_FIRST.txt').write_text('SignCorra desktop runtime\n\nOpen SignCorra.exe on Windows or SignCorra on Linux.\nOpen a supplied project.json using Open project. No Python or FFmpeg installation is needed for prepared review projects.\n\nA coordinator can combine this runtime with an expert assignment using scripts/export_review.py.\nThe full source is in app/source.\n',encoding='utf-8')
    archive=output/('SignCorra-'+metadata['version']+'-'+metadata['target']+'-'+metadata['architecture']+'.zip')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for path in sorted(bundle.rglob('*')):
            if path.is_file():z.write(path,Path(name)/path.relative_to(bundle))
    (output/'SHA256SUMS').write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+'  '+archive.name+'\n')
    print('Built',archive.name)


if __name__=='__main__':main()
