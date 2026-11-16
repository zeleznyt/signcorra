"""Resource manifests and reproducible candidate generation for SignCorra.

A resource is a media root plus a UTF-8 JSON manifest (a list of records).
Resource IDs are stable namespaces, not paths. Each record requires ``id``,
``file`` (relative to its root) and ``labels`` (a list preserving original text).
Optional speaker IDs are resource-local; missing IDs become ``unknown`` and
must never support a claim of signer-independent sampling.

A project chooses one source resource and one or more reference resources.
Every reference record belongs to exactly one class; both source and reference
records may have several original alternative labels. Multi-label reference
records require an explicit class_id, so synonyms are not separate copies of
one video. Single-label records use that label as their default class ID. Exact string comparison is the default.
Normalization is explicit, independent settings, applied only to lookup keys:
original display labels never change. Optional variant suffix handling is off
by default. Configuration and manifest byte hashes are frozen in the catalog.

Numbers are stable within each item/catalog. Sampling is a presentation choice:
all reference IDs remain in the catalog, while the viewer can choose one stable
recording per resource/class/speaker. Candidate changes require a new catalog
and decisions directory; never reinterpret saved numbers in place.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import unicodedata

SCHEMA = 'signcorra-catalog-v1'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def relative_file(value):
    p = PurePosixPath(value)
    if not isinstance(value, str) or not value or p.is_absolute() or '..' in p.parts or '\\' in value:
        raise ValueError('Media filenames must be safe relative POSIX paths')
    return value


def qualified(resource, value):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', resource) or not isinstance(value, str) or not value or '\x00' in value:
        raise ValueError('Invalid resource or record ID')
    return resource + '::' + value


def lookup_key(text, settings):
    """Transform lookup text only; preserve raw labels in records and outputs."""
    if not isinstance(text, str):
        raise ValueError('Labels must be strings')
    form = settings.get('unicode', 'none')
    if form not in ('none', 'NFC', 'NFKC'):
        raise ValueError('unicode must be none, NFC or NFKC')
    result = unicodedata.normalize(form, text) if form != 'none' else text
    if settings.get('casefold', False):
        result = result.casefold()
    if settings.get('diacritics', False):
        result = ''.join(c for c in unicodedata.normalize('NFD', result) if not unicodedata.combining(c))
    if settings.get('separators', False):
        result = '_'.join(re.findall(r'[^\W_]+', result, re.UNICODE))
    if settings.get('strip', False):
        result = result.strip()
    return result


def resources(project_path):
    """Resolve private machine-specific locations relative to the project file.

    Absolute paths are allowed for deployment but are never written into the
    public catalog. Manifest hashes, not machine paths, identify build inputs.
    """
    project_path = Path(project_path).resolve()
    project = read_json(project_path)
    result = {}
    for entry in project['resources']:
        rid = entry['id']
        qualified(rid, 'check')
        if rid in result:
            raise ValueError('Duplicate resource: ' + rid)
        row = dict(entry)
        for key in ('manifest', 'videos'):
            row[key] = (project_path.parent / entry[key]).resolve()
        result[rid] = row
    if project['source'] not in result or not project['references'] or len(set(project['references'])) != len(project['references']):
        raise ValueError('Choose one source and distinct reference resource IDs')
    if any(rid not in result for rid in project['references']):
        raise ValueError('Unknown reference resource')
    return project, result


def build(project_path):
    project, registry = resources(project_path)
    settings = project.get('normalization', {})
    allowed = {'unicode', 'casefold', 'diacritics', 'separators', 'strip', 'variant_suffixes'}
    if set(settings) - allowed:
        raise ValueError('Unknown normalization settings')
    lookup_key('', settings)
    manifests = {}
    for rid, config in registry.items():
        records = read_json(config['manifest'])
        if not isinstance(records, list):
            raise ValueError('Manifest must be a list')
        seen = set()
        for record in records:
            key = qualified(rid, record['id'])
            if key in seen:
                raise ValueError('Duplicate record: ' + key)
            seen.add(key)
            relative_file(record['file'])
            if not isinstance(record['labels'], list) or not record['labels'] or any(not isinstance(v, str) or not v for v in record['labels']):
                raise ValueError('Each record needs nonempty original labels')
            if not isinstance(record.get('interlaced', False), bool):
                raise ValueError('interlaced must be boolean')
            if record.get('interlaced', False) and record.get('field_order') not in ('bff', 'tff'):
                raise ValueError('Interlaced records require known field_order')
        manifests[rid] = records
    if not manifests[project['source']]:
        raise ValueError('Source manifest must contain at least one item')
    bank, groups, lookup = {}, {}, {}
    for rid in project['references']:
        for row in manifests[rid]:
            if len(row['labels']) > 1 and not row.get('class_id'):
                raise ValueError('Multi-label reference records require an explicit class_id')
            class_id = row.get('class_id', row['labels'][0])
            group = qualified(rid, class_id)
            if 'class_id' in row or len(row['labels']) > 1 or 'labels' in groups.get(group, {}):
                info = groups.setdefault(group, {'resource': rid, 'label': ''})
                info['class_id'] = class_id
                if 'labels' not in info:
                    info['labels'] = [info['label']] if info['label'] else []
                for label in row['labels']:
                    if label not in info['labels']:
                        info['labels'].append(label)
                info['label'] = ' / '.join(info['labels'])
            else:
                groups[group] = {'resource': rid, 'label': row['labels'][0]}
            bank.setdefault(group, []).append({'clip_id': qualified(rid, row['id']), 'local_id': row['id'], 'filename': row['file'], 'resource': rid, 'speaker': str(row.get('speaker', 'unknown')), 'interlaced': bool(row.get('interlaced', False)), 'field_order': row.get('field_order', 'progressive')})
            for label in row['labels']:
                key_label = label
                for suffix in settings.get('variant_suffixes', []):
                    if suffix and key_label.endswith(suffix):
                        key_label = key_label[:-len(suffix)]
                        break
                lookup.setdefault(lookup_key(key_label, settings), set()).add(group)
    for refs in bank.values():
        refs.sort(key=lambda ref: (ref['speaker'], ref['clip_id']))
    batches = {}
    if project.get('sampling', 'one_per_signer') not in ('one_per_signer', 'all'):
        raise ValueError('sampling must be one_per_signer or all')
    batch_size = int(project.get('batch_size', 20))
    if batch_size < 1:
        raise ValueError('batch_size must be positive')
    rid = project['source']
    for index, row in enumerate(manifests[rid]):
        candidates = sorted(set().union(*(lookup.get(lookup_key(label, settings), set()) for label in row['labels'])))
        if 'candidate_groups' in row:
            # An explicit ordered candidate union permits curated protocols.
            # Treat it as supplied evidence, not an automatic semantic match.
            candidates = [qualified(c['resource'], c.get('class', c.get('label'))) for c in row['candidate_groups']]
        if len(candidates) != len(set(candidates)) or any(c not in bank for c in candidates):
            raise ValueError('Unknown/duplicate candidate group')
        batch = row.get('batch', f'{index // batch_size + 1:04d}')
        if not re.fullmatch(r'[A-Za-z0-9_-]+', batch):
            raise ValueError('Unsafe batch ID')
        assigned = row.get('assigned_group')
        assigned = qualified(assigned['resource'], assigned.get('class', assigned.get('label'))) if assigned else None
        if assigned and assigned not in candidates:
            raise ValueError('Assigned group must occur among candidates')
        item = {'clip_id': qualified(rid, row['id']), 'local_id': row['id'], 'resource': rid,
                'source_filename': row['file'], 'translation_raw': row['labels'],
                'candidate_labels': candidates, 'assigned_label': assigned,
                'interlaced': bool(row.get('interlaced', False)), 'field_order': row.get('field_order', 'progressive')}
        batches.setdefault(batch, []).append(item)
    return {'schema': SCHEMA, 'title': project.get('title', 'SignCorra'),
            'sampling': project.get('sampling', 'one_per_signer'),
            'resources': {rid: {'name': row.get('name', rid)} for rid, row in registry.items()},
            'provenance': {'project_sha256': sha(project_path), 'manifest_sha256': {rid: sha(row['manifest']) for rid, row in registry.items()}, 'normalization': settings, 'candidate_policy': 'supplied candidate_groups override lexical lookup; no semantic inference'},
            'reference_groups': groups, 'reference_bank': bank, 'batches': batches}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    catalog = build(args.project)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(catalog, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print('Built', sum(map(len, catalog['batches'].values())), 'source items')


if __name__ == '__main__':
    main()
