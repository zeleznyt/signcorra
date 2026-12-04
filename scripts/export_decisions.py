"""Export current adjudication evidence without changing annotations.

Default: reviewed items only; --include-drafts retains unfinished evidence.
One row per reference judgement (or a no_reference row) preserves exact IDs,
full versus partial evidence, attribution, scope and provenance. It does not
infer acceptance/scoring or assign a whole-item match to each alternative.

Only top-level current snapshots are read, never history/recovery duplicates.
All snapshots must share a catalog hash. --catalog additionally verifies the
supplied frozen catalog's byte hash. Each row pins its input snapshot hash;
retain those JSON snapshots and the catalog, because CSV is not a restorable
backup and intentionally omits raw UI state and legacy synonym associations.
The version column describes this exporter, not the historical annotation app.

Output is staged beside its destination and published only after validation.
An existing destination is never overwritten, including a concurrent creator.
Snapshot reads are individually consistent (atomic server writes), but a live
export is not a transaction across batches: freeze/copy inputs for a paper.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import tempfile
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review_policy import classify_record

FIELDS = ['batch', 'source_id', 'reference_id', 'reference_resource', 'reference_group', 'judgement',
          'reviewed', 'reviewer', 'reviewed_at', 'flags', 'notes', 'catalog_sha256', 'revision',
          'source_labels_json', 'matching_mode', 'reference_scope', 'reference_speaker',
          'reference_displayed', 'needs_adjudication', 'snapshot_sha256', 'exporter_version', 'confirmed_outcomes', 'expert_reviews_json']


def export(decisions, output, include_drafts=False, catalog=None):
    """Validate a homogeneous snapshot set and publish a complete UTF-8 CSV."""
    paths = sorted(Path(decisions).glob('*.json'))
    if not paths:
        raise ValueError('No current batch JSON snapshots found')
    expected = hashlib.sha256(Path(catalog).read_bytes()).hexdigest() if catalog else None
    version = (Path(__file__).resolve().parents[1] / 'VERSION').read_text(encoding='utf-8').strip()
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    fd, temporary = tempfile.mkstemp(prefix='.' + output.name + '.', dir=output.parent)
    try:
        with os.fdopen(fd, 'w', newline='', encoding='utf-8') as out:
            writer = csv.DictWriter(out, fieldnames=FIELDS)
            writer.writeheader()
            batches = set()
            for path in paths:
                raw = path.read_bytes()
                data = json.loads(raw)
                if data.get('schema') != 'signcorra-decisions-v1':
                    raise ValueError('Unsupported decision schema: ' + str(path))
                digest = data['catalog_sha256']
                if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                    raise ValueError('Invalid catalog hash: ' + str(path))
                expected = expected or digest
                if digest != expected:
                    raise ValueError('Catalog mismatch: ' + str(path))
                if data['batch'] in batches:
                    raise ValueError('Duplicate current batch: ' + str(data['batch']))
                batches.add(data['batch'])
                for saved_item in data['decisions']:
                    item = classify_record(saved_item)
                    if not item['reviewed'] and not include_drafts:
                        continue
                    for ref in item['reference_judgements'] or [{}]:
                        writer.writerow({'batch': data['batch'], 'source_id': item['clip_id'],
                            'reference_id': ref.get('clip_id', ''), 'reference_resource': ref.get('resource', ''),
                            'reference_group': ref.get('label', ''), 'judgement': ref.get('judgement', 'no_reference'),
                            'reviewed': item['reviewed'], 'reviewer': item['reviewer'], 'reviewed_at': item['reviewed_at'],
                            'flags': ';'.join(flag for flag in item['flags'] if flag != 'partial_group'), 'notes': item['notes'], 'catalog_sha256': digest,
                            'revision': data['revision'], 'source_labels_json': json.dumps(item['translation_raw'], ensure_ascii=False),
                            'matching_mode': item['matching_mode'], 'reference_scope': item['reference_scope'],
                            'reference_speaker': ref.get('speaker', ''),
                            'reference_displayed': ref.get('clip_id') in item['displayed_reference_ids'] if ref else '',
                            'needs_adjudication': item['needs_adjudication'],
                            'snapshot_sha256': hashlib.sha256(raw).hexdigest(), 'exporter_version': version,
                            'confirmed_outcomes': ';'.join(item['confirmed_outcomes']),
                            'expert_reviews_json': json.dumps([r for r in item.get('expert_reviews', []) if r.get('reference_id') == ref.get('clip_id')], ensure_ascii=False)})
            out.flush()
            os.fsync(out.fileno())
        # Hard-link publication is atomic and refuses an existing destination.
        os.link(temporary, output)
    finally:
        os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--decisions', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--include-drafts', action='store_true')
    parser.add_argument('--catalog', type=Path, help='Verify all snapshots against this frozen catalog')
    args = parser.parse_args()
    export(args.decisions, args.output, args.include_drafts, args.catalog)


if __name__ == '__main__':
    main()
