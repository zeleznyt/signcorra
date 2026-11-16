"""Create synthetic test-pattern clips and a local three-resource project.

These are generated color clips, not signs and not linguistic match examples.
The demo exercises alternative labels, multiple reference resources, signer
sampling and a source item without candidates. Never use its choices as data.
Refuses an existing directory; writes only below --output, outside app source.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--ffmpeg', default='ffmpeg')
    p.add_argument('--ffprobe', default='ffprobe')
    args = p.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    rows = {'source01': [{'id': 'clip01', 'file': 'clip01.mp4', 'labels': ['alpha', 'beta']}, {'id': 'clip02', 'file': 'clip02.mp4', 'labels': ['gamma']}],
            'source02': [{'id': label+'-'+speaker, 'file': label+'-'+speaker+'.mp4', 'labels': [label], 'speaker': speaker} for label in ('alpha', 'beta') for speaker in ('A', 'B')],
            'source03': [{'id': 'alpha-X', 'file': 'alpha-X.mp4', 'labels': ['alpha'], 'speaker': 'X'}]}
    colors = iter(['blue', 'purple', 'green', 'lime', 'orange', 'yellow', 'teal'])
    resources = []
    for rid, records in rows.items():
        folder = root / 'media' / rid
        folder.mkdir(parents=True)
        for record in records:
            subprocess.run([args.ffmpeg, '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=c='+next(colors)+':s=320x240:r=25:d=2',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(folder / record['file'])], check=True)
        (root / (rid+'.json')).write_text(json.dumps(records, indent=2)+'\n')
        resources.append({'id': rid, 'name': rid.replace('source', 'Source '), 'manifest': rid+'.json', 'videos': 'media/'+rid})
    project = {'title': 'SignCorra synthetic demo', 'source': 'source01', 'references': ['source02', 'source03'],
               'resources': resources, 'normalization': {}, 'sampling': 'one_per_signer', 'batch_size': 20}
    (root / 'project.json').write_text(json.dumps(project, indent=2)+'\n')
    (root / 'catalog.json').write_text(json.dumps(catalog.build(root / 'project.json'), indent=2)+'\n')
    (root / 'config.json').write_text(json.dumps({'project': 'project.json', 'catalog': 'catalog.json', 'cache_dir': 'cache',
        'decisions_dir': 'decisions', 'port': 8787, 'ffmpeg': args.ffmpeg, 'ffprobe': args.ffprobe}, indent=2)+'\n')
    print('Demo config:', root / 'config.json')


if __name__ == '__main__':
    main()
