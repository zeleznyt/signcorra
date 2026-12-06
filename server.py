#!/usr/bin/env python3
"""SignCorra local/remote review server (standard library only).

Reads a frozen catalog and private resource registry; never writes to source
media/manifests. Only configured cache and annotation directories are writable.
The same loopback HTTP app runs locally or behind an SSH tunnel. It has no public
web authentication: every connected browser has shared project access. Reviewer
names are attribution, not authentication. Use trusted accounts and tunnels.

Each save validates identities, selections and completion rules, resolves exact
reference IDs, then writes a revision-history copy followed by an atomic current
snapshot (file and directory fsync). Optimistic revisions reject stale browser
writes. A process lock prevents two servers owning one decisions directory.
Revisions are evidence, not an automatically applied relabelling or score policy.

Playback conversion is on demand at native dimensions/frame count with recorded
field-order handling only. Cached videos are derived visualization assets;
original bytes are never replaced. Transcode audits contain deployment paths and
belong outside the public source tree. The cache is regenerable; decisions are not.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import copy
import uuid
import merge
import expert_import
from file_lock import FileLock
from review_policy import classify_record, classify_payload
from urllib.parse import unquote, urlsplit
from catalog import resources, relative_file, read_json

HERE = Path(__file__).resolve().parent
FLAGS = {'no_match', 'multiple_labels', 'partial_group', 'uncertain', 'unusable', 'other'}


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic_json(path, value, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name, dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            if os.name == 'nt':
                os.chmod(temporary, mode)
            else:
                os.fchmod(stream.fileno(), mode)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if os.name != 'nt':
            directory = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def numbers(text, maximum):
    if not isinstance(text, str) or len(text) > 10000:
        raise ValueError('Invalid number list')
    result = set()
    for part in re.split(r'[\s,]+', text.strip()) if text.strip() else []:
        if not re.fullmatch(r'\d+(?:-\d+)?', part):
            raise ValueError('Use numbers or ranges, e.g. 1, 3-5')
        bounds = [int(value) for value in part.split('-')]
        start, end = bounds[0], bounds[-1]
        if not 1 <= start <= end <= maximum:
            raise ValueError('Video number outside grid')
        result.update(range(start, end + 1))
    return sorted(result)


def references(catalog, item):
    result = []
    for label in item['candidate_labels']:
        for ref in catalog['reference_bank'][label]:
            result.append(dict(ref, label=label, number=len(result) + 1))
    return result


def sampled_references(refs):
    seen = set()
    result = []
    for ref in refs:
        key = (ref['label'], ref['speaker'])
        if key not in seen:
            seen.add(key)
            result.append(ref)
    return result


def decisions(catalog, batch, states, reviewer):
    """Resolve durable review evidence without changing benchmark annotations.

    Full matches and per-video partial correspondences are disjoint. Partials
    retain exact reference IDs, never enter accepted_groups, and request
    later adjudication; their eventual linguistic/scoring interpretation is
    deliberately undefined. partial_group is a legacy marker for the confirmed outcome that
    some displayed signer references match and others do not; it is distinct from
    an individual video's partial_match judgement and does not alone require expert review. A full/partial combination
    covering every displayed signer needs no redundant partial_group flag.
    Old states default to no partials and preserve their prior matching mode.
    """
    if not isinstance(states, dict) or not isinstance(reviewer, str) or len(reviewer) > 200:
        raise ValueError('Invalid states/reviewer')
    known = {item['clip_id'] for item in catalog['batches'][batch]}
    if set(states) - known:
        raise ValueError('Unknown clip IDs')
    records = []
    for item in catalog['batches'][batch]:
        state = states.get(item['clip_id'], {})
        if not isinstance(state, dict):
            raise ValueError('Invalid state')
        refs = references(catalog, item)
        scope = state.get('reference_scope', 'all_recordings')
        if scope not in ('all_recordings', 'one_per_signer_v1'):
            raise ValueError('Unknown reference scope')
        displayed = sampled_references(refs) if scope == 'one_per_signer_v1' else refs
        matches = state.get('matches', {})
        if not isinstance(matches, dict) or set(matches) - {str(i) for i in range(len(item['translation_raw']))}:
            raise ValueError('Unknown equivalent row')
        matching_mode = state.get('matching_mode', 'per_equivalent_v2')
        if matching_mode not in ('per_equivalent_v2', 'whole_item_v1'):
            raise ValueError('Unknown matching mode')
        if matching_mode == 'whole_item_v1' and set(matches) - {'0'}:
            raise ValueError('Whole-item matches use one selection')
        associations = []
        for index, equivalent in enumerate(item['translation_raw']):
            chosen = numbers(matches.get(str(index), ''), len(refs))
            associations.append({'original_equivalent': equivalent, 'video_numbers': chosen,
                                 'references': [refs[n - 1] for n in chosen]})
        selected_refs = [ref for row in associations for ref in row['references']]
        item_matches = None
        if matching_mode == 'whole_item_v1':
            item_matches = {'video_numbers': numbers(matches.get('0', ''), len(refs)), 'references': selected_refs}
            associations = []
        partial_numbers = numbers(state.get('partial_matches', ''), len(refs))
        partial_refs = [refs[n - 1] for n in partial_numbers]
        if {ref['clip_id'] for ref in selected_refs} & {ref['clip_id'] for ref in partial_refs}:
            raise ValueError('A video cannot be both Match and Partial match')
        accepted = sorted({ref['label'] for ref in selected_refs})
        flags = state.get('flags', [])
        if not isinstance(flags, list) or any(flag not in FLAGS for flag in flags):
            raise ValueError('Unknown flag')
        rejected = state.get('rejected_numbers', [])
        if not isinstance(rejected, list) or any(type(n) is not int or not 1 <= n <= len(refs) for n in rejected):
            raise ValueError('Invalid rejected video number')
        reviewed = state.get('reviewed', False)
        if not isinstance(reviewed, bool):
            raise ValueError('Invalid reviewed status')
        selected_ids = {ref['clip_id'] for ref in selected_refs}
        partial_ids = {ref['clip_id'] for ref in partial_refs}
        partial = any(0 < sum(ref['clip_id'] in selected_ids for ref in displayed if ref['label'] == label)
                      and any(ref['clip_id'] not in selected_ids | partial_ids for ref in displayed if ref['label'] == label) for label in accepted)
        if reviewed:
            effective_reviewer = state.get('reviewed_by') or reviewer
            if not isinstance(effective_reviewer, str):
                raise ValueError('Invalid per-item reviewer')
            if not effective_reviewer.strip():
                raise ValueError('Enter reviewer name before marking reviewed')
            if not accepted and not partial_refs and not set(flags) & {'no_match', 'uncertain', 'unusable'}:
                raise ValueError('An empty match needs a no-match, uncertain or unusable flag')
            if (accepted or partial_refs) and 'no_match' in flags:
                raise ValueError('No-match flag conflicts with selected videos')
            if len(accepted) > 1 and 'multiple_labels' not in flags:
                raise ValueError('Flag multiple matching reference classes')
            if partial and 'partial_group' not in flags:
                raise ValueError('Confirm the outcome when some displayed signer recordings match and others do not')
            if not isinstance(state.get('reviewed_at'), str) or not state['reviewed_at']:
                raise ValueError('Reviewed timestamp missing')
        reviewed_by = state.get('reviewed_by', reviewer) if reviewed else state.get('edited_by', '')
        if not isinstance(reviewed_by, str) or len(reviewed_by) > 200 or (reviewed and not reviewed_by.strip()):
            raise ValueError('Invalid per-item reviewer')
        notes = state.get('notes', '')
        if not isinstance(notes, str) or len(notes) > 10000:
            raise ValueError('Invalid notes')
        comments=state.get('pair_comments',{})
        if not isinstance(comments,dict) or any(not isinstance(key,str) or not key.isdigit() or not 1<=int(key)<=len(refs) or not isinstance(text,str) or len(text)>10000 for key,text in comments.items()):raise ValueError('Invalid per-reference comments')
        expert_reviews = state.get('expert_reviews', [])
        if not isinstance(expert_reviews, list) or len(expert_reviews) > 10000:
            raise ValueError('Invalid expert review evidence')
        for expert in expert_reviews:
            if not isinstance(expert, dict) or expert.get('reference_id') not in {r['clip_id'] for r in refs} or expert.get('decision') not in ('yes','no') or not isinstance(expert.get('comment'), str) or len(expert['comment']) > 10000:
                raise ValueError('Invalid expert comparison evidence')
        records.append(classify_record({'clip_id': item['clip_id'], 'assigned_label': item['assigned_label'],
                        'translation_raw': item['translation_raw'], 'equivalent_matches': associations,
                        'matching_mode': matching_mode, 'item_matches': item_matches,
                        'partial_matches': {'video_numbers': partial_numbers, 'references': partial_refs},
                        'partial_groups': sorted({ref['label'] for ref in partial_refs}),
                        'reference_judgements': [dict(ref, judgement=('match' if ref['clip_id'] in selected_ids else 'partial_match' if ref['clip_id'] in partial_ids else 'not_matched' if reviewed else 'unreviewed')) for ref in refs if ref in displayed or ref['clip_id'] in selected_ids | partial_ids],
                        'reference_order': refs, 'reference_scope': scope,
                        'displayed_reference_ids': [ref['clip_id'] for ref in displayed],
                        'accepted_groups': accepted,
                        'assigned_label_selected': item['assigned_label'] in accepted,
                        'flags': flags, 'notes': notes, 'reviewed': reviewed,
                        'expert_reviews': state.get('expert_reviews', []),
                        'reviewer': reviewed_by, 'reviewed_at': state.get('reviewed_at'),
                        'edited_by': state.get('edited_by', ''), 'edited_at': state.get('edited_at')}))
    return records


def media_index(root, expected):
    """Resolve manifest filenames exactly, without guessing basenames recursively."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError('Video directory missing: ' + str(root))
    result = {}
    for name in expected:
        relative_file(name)
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError('Missing/outside-root video: ' + name)
        result[name] = path
    return result


class App:
    def __init__(self, config, bundle=HERE):
        self.bundle = Path(bundle)
        raw = Path(config['catalog']).read_bytes()
        self.catalog = json.loads(raw)
        if self.catalog.get('schema') != 'signcorra-catalog-v1':
            raise ValueError('Unsupported catalog schema')
        self.catalog_hash = digest(raw)
        project, registry = resources(config['project'])
        if set(self.catalog['resources']) - set(registry):
            raise ValueError('Catalog resource missing from project registry')
        # Catalog hashes pin labels/candidates; current project must match the
        # compiled configuration. Rebuild into new files to change candidates.
        if digest(Path(config['project']).read_bytes()) != self.catalog['provenance']['project_sha256']:
            raise ValueError('Project differs from frozen catalog; rebuild explicitly')
        for rid, entry in registry.items():
            if digest(entry['manifest'].read_bytes()) != self.catalog['provenance']['manifest_sha256'][rid]:
                raise ValueError('Resource manifest changed: ' + rid)
        self.state_dir = Path(config['decisions_dir']).resolve()
        self.cache = Path(config['cache_dir']).resolve()
        for output in (self.state_dir, self.cache):
            for entry in registry.values():
                media_root = entry['videos'].resolve()
                if output.is_relative_to(media_root) or media_root.is_relative_to(output):
                    raise ValueError('Outputs and source media roots must be disjoint')
            output.mkdir(parents=True, exist_ok=True)
        if self.state_dir == self.cache or self.state_dir.is_relative_to(self.cache) or self.cache.is_relative_to(self.state_dir):
            raise ValueError('Cache and decisions must be separate directories')
        self.annotation_mode = int(str(config.get('annotation_file_mode', '0600')), 8)
        if self.annotation_mode not in (0o600, 0o640, 0o660):
            raise ValueError('annotation_file_mode must be 0600, 0640 or 0660')
        # mkstemp intentionally starts owner-only. Publish playback/audit files
        # using an explicit mode so another trusted service owner can reuse them.
        self.cache_mode = int(str(config.get('cache_file_mode', '0600')), 8)
        if self.cache_mode not in (0o600, 0o640, 0o660):
            raise ValueError('cache_file_mode must be 0600, 0640 or 0660')
        self.ffmpeg = config.get('ffmpeg', 'ffmpeg')
        self.ffprobe = config.get('ffprobe', 'ffprobe')
        self.lock = threading.Lock()
        self.encoding = threading.Semaphore(2)
        self.media_locks = {}
        self.source = {item['clip_id']: item for items in self.catalog['batches'].values() for item in items}
        self.reference = {ref['clip_id']: ref for refs in self.catalog['reference_bank'].values() for ref in refs}
        if len(self.source) != sum(map(len, self.catalog['batches'].values())):
            raise ValueError('Duplicate source IDs')
        self.media = {'source': {}, 'reference': {}}
        expected = {}
        for row in list(self.source.values()) + list(self.reference.values()):
            name = row.get('source_filename', row.get('filename'))
            expected.setdefault(row['resource'], set()).add(name)
        indices = {rid: media_index(registry[rid]['videos'], names) for rid, names in expected.items()}
        for kind, rows in [('source', self.source), ('reference', self.reference)]:
            for clip, row in rows.items():
                name = row.get('source_filename', row.get('filename'))
                self.media[kind][clip] = indices[row['resource']][name]

    def payload(self, batch):
        with self.lock:
            path = self.state_dir / (batch + '.json')
            if path.exists():
                payload = json.loads(path.read_text(encoding='utf-8'))
                if payload['catalog_sha256'] != self.catalog_hash:
                    raise ValueError('Decisions belong to a different catalog. Use a separate decisions directory.')
                return classify_payload(payload)
            return {'schema': 'signcorra-decisions-v1', 'catalog_sha256': self.catalog_hash,
                    'batch': batch, 'revision': 0, 'states': {}, 'reviewer': '', 'decisions': []}

    def save(self, batch, request):
        if request.get('merge') is True:
            return self.save_patch(batch, request)
        records = decisions(self.catalog, batch, request['states'], request['reviewer'])
        with self.lock:
            path = self.state_dir / (batch + '.json')
            current = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'revision': 0}
            if request.get('catalog_sha256') != self.catalog_hash or current.get('catalog_sha256', self.catalog_hash) != self.catalog_hash:
                raise ValueError('Catalog changed')
            if request.get('revision') != current['revision']:
                return None
            history = self.state_dir / 'history' / batch
            previous_revisions = [int(p.stem) for p in history.glob('*.json') if p.stem.isdigit()]
            next_revision = max([current['revision']] + previous_revisions) + 1
            payload = {'schema': 'signcorra-decisions-v1', 'catalog_sha256': self.catalog_hash,
                       'batch': batch, 'revision': next_revision,
                       'saved_at': datetime.now(timezone.utc).isoformat(), 'states': request['states'],
                       'reviewer': request['reviewer'], 'decisions': records}
            # Preserve an immutable recovery copy before replacing the current state.
            atomic_json(self.state_dir / 'history' / batch / ('{:08d}.json'.format(payload['revision'])), payload, self.annotation_mode)
            atomic_json(path, payload, self.annotation_mode)
            return payload

    def _current(self, batch):
        path = self.state_dir / (batch + '.json')
        if path.exists():
            current = read_json(path)
            if current.get('catalog_sha256') != self.catalog_hash:
                raise ValueError('Decisions belong to a different catalog')
            return classify_payload(current)
        return {'schema': 'signcorra-decisions-v1', 'catalog_sha256': self.catalog_hash,
            'batch': batch, 'revision': 0, 'states': {}, 'reviewer': '', 'decisions': []}

    def _base(self, batch, revision, current):
        if type(revision) is not int or revision < 0 or revision > current['revision']:
            return None
        if revision == 0:
            return {}
        if revision == current['revision']:
            return current['states']
        path = self.state_dir / 'history' / batch / ('{:08d}.json'.format(revision))
        if not path.exists():
            return None
        old = read_json(path)
        return old['states'] if old.get('catalog_sha256') == self.catalog_hash and old.get('batch') == batch else None

    def _persist(self, batch, states, reviewer, current, event=None):
        resolved = decisions(self.catalog, batch, states, reviewer)
        if states == current['states']:
            return dict(current, no_op=True)
        history = self.state_dir / 'history' / batch
        previous = [int(p.stem) for p in history.glob('*.json') if p.stem.isdigit()]
        revision = max([current['revision']] + previous) + 1
        result = {'schema': 'signcorra-decisions-v1', 'catalog_sha256': self.catalog_hash,
                  'batch': batch, 'revision': revision, 'saved_at': datetime.now(timezone.utc).isoformat(),
                  'states': states, 'reviewer': reviewer, 'decisions': resolved}
        if event:
            result['event'] = event
        atomic_json(history / ('{:08d}.json'.format(revision)), result, self.annotation_mode)
        atomic_json(self.state_dir / (batch + '.json'), result, self.annotation_mode)
        return result

    def _validate_backup(self, backup):
        if not isinstance(backup, dict) or backup.get('catalog_sha256') != self.catalog_hash:
            raise ValueError('Backup belongs to another catalog. Reference numbers require an explicit migration.')
        if backup.get('schema') not in (None, 'signcorra-decisions-v1', 'SignCorra-pending-browser-backup-v2', 'signcorra-pending-backup-v3'):
            raise ValueError('Unsupported backup schema')
        batch = backup.get('batch')
        if batch not in self.catalog['batches']:
            raise ValueError('Unknown backup batch')
        if type(backup.get('revision')) is not int or backup['revision'] < 0:
            raise ValueError('Backup needs a nonnegative base revision')
        states = copy.deepcopy(backup.get('states'))
        if not isinstance(states, dict):
            raise ValueError('Backup must contain raw states, not only exported CSV/decisions')
        author = backup.get('reviewer', '')
        if not isinstance(author, str) or len(author) > 200:
            raise ValueError('Invalid backup reviewer')
        for state in states.values():
            if isinstance(state, dict) and state.get('reviewed') and not state.get('reviewed_by'):
                if not author.strip():
                    raise ValueError('Reviewed backup item has no reviewer attribution')
                state['reviewed_by'] = author
        decisions(self.catalog, batch, states, author)
        versions = backup.get('base_revisions', {})
        if not isinstance(versions, dict) or set(versions) - set(states) or any(type(v) is not int or v < 0 for v in versions.values()):
            raise ValueError('Invalid per-clip base revisions')
        return batch, states, versions

    def _store_upload(self, text, backup, actor):
        raw = text.encode('utf-8')
        sha = digest(raw)
        folder = self.state_dir / 'recovery' / 'uploads'
        path = folder / (sha + '.json')
        if not path.exists():
            folder.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(dir=folder, prefix='.upload-')
            try:
                with os.fdopen(fd, 'wb') as stream:
                    if os.name == 'nt':
                        os.chmod(temporary, self.annotation_mode)
                    else:
                        os.fchmod(stream.fileno(), self.annotation_mode)
                    stream.write(raw); stream.flush(); os.fsync(stream.fileno())
                os.replace(temporary, path)
                if os.name != 'nt':
                    descriptor = os.open(str(folder), os.O_RDONLY)
                    try: os.fsync(descriptor)
                    finally: os.close(descriptor)
            finally:
                if os.path.exists(temporary): os.unlink(temporary)
        if not (folder / (sha + '.meta.json')).exists():
            atomic_json(folder / (sha + '.meta.json'), {'sha256': sha, 'batch': backup['batch'],
                'reviewer': actor, 'created_at': datetime.now(timezone.utc).isoformat(), 'status': 'pending'}, self.annotation_mode)
        return sha

    def _upload(self, sha):
        if not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{64}', sha):
            raise ValueError('Invalid upload ID')
        return (self.state_dir / 'recovery' / 'uploads' / (sha + '.json')).read_text(encoding='utf-8')

    def save_patch(self, batch, request):
        """Merge dirty clips from their own base revisions, not stale batch copies.

        Conflicting clips remain unchanged on the server. Their submitted work
        is staged durably; independent clips save in the same atomic revision.
        Older clients retain strict saves and never accidentally opt into merge.
        """
        if request.get('catalog_sha256') != self.catalog_hash:
            raise ValueError('Catalog changed')
        changes = request['states']
        versions = request.get('base_revisions', {})
        if not isinstance(changes, dict) or not isinstance(versions, dict) or set(versions) != set(changes) or any(type(v) is not int or v < 0 for v in versions.values()):
            raise ValueError('Every changed clip needs its base revision')
        if type(request.get('revision')) is not int or request['revision'] < 0:
            raise ValueError('Invalid current revision')
        actor = request['reviewer']
        decisions(self.catalog, batch, changes, actor)
        with self.lock:
            current = self._current(batch)
            bases = {v: self._base(batch, v, current) for v in set(versions.values())}
            proposed, rows = merge.plan(lambda clip: None if bases[versions[clip]] is None else bases[versions[clip]].get(clip, {}), changes, current['states'])
            conflicts = [row['clip_id'] for row in rows if row['action'] == 'conflict']
            upload = None
            if conflicts:
                pending = {'schema': 'signcorra-pending-backup-v3', 'batch': batch, 'revision': request.get('revision', 0),
                           'catalog_sha256': self.catalog_hash, 'states': changes, 'reviewer': actor, 'base_revisions': versions}
                upload = self._store_upload(json.dumps(pending, ensure_ascii=False), pending, actor)
            result = self._persist(batch, proposed, actor, current, {'type': 'autosave_merge', 'base_revisions': versions})
            return dict(result, conflicts=conflicts, recovery_upload=upload)

    def recovery_preview(self, request):
        actor = request.get('reviewer', '')
        if not isinstance(actor, str) or len(actor) > 200:
            raise ValueError('Invalid importing reviewer')
        text = request.get('backup_text')
        if text is None:
            text = self._upload(request['upload_sha256'])
        if not isinstance(text, str):
            raise ValueError('Upload a JSON batch backup')
        backup = json.loads(text)
        batch, incoming, versions = self._validate_backup(backup)
        with self.lock:
            sha = self._store_upload(text, backup, actor)
            current = self._current(batch)
            metadata_path = self.state_dir / 'recovery' / 'uploads' / (sha + '.meta.json')
            metadata = read_json(metadata_path); metadata['status'] = 'pending'
            atomic_json(metadata_path, metadata, self.annotation_mode)
            base_cache = {}
            def base_for(clip):
                version = versions.get(clip, backup['revision'])
                if version not in base_cache:
                    base_cache[version] = self._base(batch, version, current)
                value = base_cache[version]
                return None if value is None else value.get(clip, {})
            proposed, rows = merge.plan(base_for, incoming, current['states'])
            token = uuid.uuid4().hex
            preview = {'token': token, 'batch': batch, 'upload_sha256': sha, 'target_revision': current['revision'],
                       'rows': rows, 'reviewer': actor, 'created_at': datetime.now(timezone.utc).isoformat(), 'status': 'preview'}
            atomic_json(self.state_dir / 'recovery' / 'previews' / (token + '.json'), preview, self.annotation_mode)
            return preview

    def recovery_commit(self, request):
        token = request.get('token', '')
        if not isinstance(token, str) or not re.fullmatch('[a-f0-9]{32}', token):
            raise ValueError('Invalid preview token')
        actor = request.get('reviewer', '')
        if not isinstance(actor, str) or not actor.strip() or len(actor) > 200:
            raise ValueError('Enter the importing reviewer name')
        with self.lock:
            path = self.state_dir / 'recovery' / 'previews' / (token + '.json')
            preview = read_json(path)
            current = self._current(preview['batch'])
            if preview['status'] == 'committed':
                return dict(current, already_applied=True, deferred=preview.get('deferred', []))
            if current['revision'] != preview['target_revision']:
                return {'stale_preview': True, 'error': 'The server changed after this preview. Refresh the preview and review the differences again. Your uploaded backup is preserved.', 'kind': 'preview_stale'}
            choices = request.get('resolutions', {})
            if not isinstance(choices, dict) or set(choices) - {row['clip_id'] for row in preview['rows']}:
                raise ValueError('Unknown resolution clip')
            states = copy.deepcopy(current['states'])
            deferred, applied = [], []
            for row in preview['rows']:
                clip = row['clip_id']
                resolution = choices.get(clip, {})
                if not isinstance(resolution, dict): raise ValueError('Invalid resolution')
                choice = resolution.get('choice', 'incoming' if row['action'] == 'restore' else 'server' if row['action'] != 'conflict' else '')
                if choice == 'defer':
                    deferred.append(clip)
                elif choice == 'server':
                    pass
                elif choice == 'incoming':
                    states[clip] = row['incoming']; applied.append(clip)
                elif choice == 'manual':
                    state = copy.deepcopy(resolution['state'])
                    if not isinstance(state, dict): raise ValueError('Invalid manual state')
                    state['reviewed'] = False; state['reviewed_at'] = None; state['matching_mode'] = 'whole_item_v1'
                    state['edited_by'] = actor; state['edited_at'] = datetime.now(timezone.utc).isoformat()
                    states[clip] = state; applied.append(clip)
                else:
                    raise ValueError('Choose server, backup, manual or defer for each conflicting clip')
            result = self._persist(preview['batch'], states, actor, current, {'type': 'backup_restore', 'upload_sha256': preview['upload_sha256'], 'preview_token': token, 'resolutions': choices})
            preview.update(status='committed', deferred=deferred, applied_revision=result['revision'], resolved_by=actor)
            atomic_json(path, preview, self.annotation_mode)
            meta = self.state_dir / 'recovery' / 'uploads' / (preview['upload_sha256'] + '.meta.json')
            metadata = read_json(meta); metadata['status'] = 'pending' if deferred else 'restored'
            atomic_json(meta, metadata, self.annotation_mode)
            return dict(result, deferred=deferred, restored_clips=applied)

    def recovery_list(self):
        with self.lock:
            return [read_json(p) for p in sorted((self.state_dir / 'recovery' / 'uploads').glob('*.meta.json')) if read_json(p).get('status') == 'pending']

    def video(self, kind, clip):
        source = self.media[kind][clip]
        stat = source.stat()
        record = (self.source if kind == 'source' else self.reference)[clip]
        field = record.get('field_order', 'progressive')
        # Include recipe and source fingerprint; never reuse files from another recipe/source.
        key = digest(json.dumps([str(source), stat.st_size, stat.st_mtime_ns, field, 'h264-crf18-native-v1']).encode())
        target = self.cache / (key + '.mp4')
        with self.lock:
            lock = self.media_locks.setdefault(key, threading.Lock())
        with lock:
            if target.exists():
                return target
            with self.encoding:
                fd, temporary = tempfile.mkstemp(suffix='.mp4', dir=str(self.cache))
                os.close(fd)
                try:
                    command = [self.ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-y',
                               '-threads', '2', '-filter_threads', '1', '-i', str(source),
                               '-map', '0:v:0', '-an']
                    if record.get('interlaced', False):
                        if field not in ('bff', 'tff'):
                            raise ValueError('Unknown interlaced field order')
                        command += ['-vf', 'bwdif=mode=send_frame:parity=' + field + ':deint=all']
                    command += ['-c:v', 'libx264', '-threads', '2', '-preset', 'fast', '-crf', '18',
                                '-pix_fmt', 'yuv420p', '-vsync', '0', '-movflags', '+faststart', temporary]
                    subprocess.run(command, check=True, timeout=600)
                    def probe(path):
                        return json.loads(subprocess.check_output([self.ffprobe, '-v', 'error', '-select_streams',
                            'v:0', '-count_frames', '-show_entries', 'stream=width,height,nb_read_frames',
                            '-of', 'json', str(path)], timeout=120))['streams'][0]
                    original, encoded = probe(source), probe(temporary)
                    if original != encoded or encoded.get('nb_read_frames') in (None, 'N/A', '0'):
                        raise ValueError('Native dimensions/frame counts changed during conversion')
                    audit = {'source': str(source), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns,
                             'field_order': field, 'command': command[:-1] + ['<temporary.mp4>'],
                             'probe_source': original, 'probe_encoded': encoded,
                             'source_sha256': digest(source.read_bytes()),
                             'encoded_sha256': digest(Path(temporary).read_bytes())}
                    os.chmod(temporary, self.cache_mode)
                    atomic_json(target.with_suffix('.json'), audit, self.cache_mode)
                    os.replace(temporary, target)
                finally:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
        return target


class Handler(BaseHTTPRequestHandler):
    def local_host(self):
        # Tunnel requests must use a loopback Host, including their local port.
        return bool(re.fullmatch(r'(127\.0\.0\.1|localhost):[0-9]+', self.headers.get('Host', '')))

    def json_response(self, value, status=200):
        raw = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        try:
            origin = self.headers.get('Origin')
            if not self.local_host() or origin != 'http://' + self.headers.get('Host', '') or self.headers.get('Content-Type') != 'application/json':
                self.json_response({'error': 'Same-origin JSON required'}, 403)
                return
            route = urlsplit(self.path).path
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= (20_000_000 if route.startswith(('/api/recovery/', '/api/expert/')) else 2_000_000):
                raise ValueError('Invalid request size')
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict): raise ValueError('JSON request must be an object')
            if route == '/api/expert/preview':
                return self.json_response(expert_import.preview(self.server.app, body))
            if route == '/api/expert/commit':
                result = expert_import.commit(self.server.app, body)
                if result is None:
                    return self.json_response({'error':'Saved annotations changed. Refresh the expert preview before applying.', 'kind':'preview_stale'},409)
                return self.json_response(result)
            if route == '/api/recovery/preview':
                return self.json_response(self.server.app.recovery_preview(body))
            if route == '/api/recovery/commit':
                result = self.server.app.recovery_commit(body)
                return self.json_response(result, 409 if result.get('stale_preview') else 200)
            batch = route[len('/api/state/'):]
            if route != '/api/state/' + batch or batch not in self.server.app.catalog['batches']:
                self.send_error(404); return
            result = self.server.app.save(batch, body)
            self.json_response(result if result else {'error': 'Another tab saved this batch. Reload before editing.'}, 200 if result else 409)
        except (ValueError, KeyError, TypeError) as error:
            self.json_response({'error': str(error)}, 400)

    def do_GET(self):
        try:
            if not self.local_host():
                return self.json_response({'error': 'Use a loopback URL through SSH'}, 403)
            app = self.server.app
            path = urlsplit(self.path).path
            if path == '/readyz':
                return self.json_response({'ready': True})
            if path == '/api/recovery/pending':
                return self.json_response(self.server.app.recovery_list())
            if path == '/api/catalog':
                return self.json_response(dict(app.catalog, app_version=(HERE / 'VERSION').read_text().strip(), catalog_sha256=app.catalog_hash, capabilities=['clip-merge-v1', 'backup-restore-v1','pair-comments-v1']))
            if path.startswith('/api/state/'):
                batch = path[len('/api/state/'):]
                if batch not in app.catalog['batches']:
                    raise KeyError(batch)
                return self.json_response(app.payload(batch))
            if path.startswith('/media/'):
                _, _, kind, clip = path.split('/')
                clip = unquote(clip)
                if kind not in app.media:
                    raise KeyError(kind)
                return self.file_response(app.video(kind, clip), 'video/mp4', ranges=True)
            static = {'/': ('viewer.html', 'text/html; charset=utf-8'),
                      '/viewer.js': ('viewer.js', 'text/javascript; charset=utf-8'),
                      '/favicon.png': ('docs/linked_teal_video_frames.png', 'image/png')}
            filename, mime = static[path]
            self.file_response(app.bundle / filename, mime)
        except (KeyError, ValueError) as error:
            self.log_error('%s', error)
            self.json_response({'error': str(error)}, 404)
        except (OSError, subprocess.SubprocessError) as error:
            self.log_error('%s', error)
            self.json_response({'error': 'Video conversion/read failed: ' + str(error)}, 500)

    def file_response(self, path, mime, ranges=False):
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        request = self.headers.get('Range') if ranges else None
        if request:
            match = re.fullmatch(r'bytes=(\d*)-(\d*)', request)
            if not match or not any(match.groups()):
                return self.range_error(size)
            first, last = match.groups()
            if first:
                start, end = int(first), min(int(last), size - 1) if last else size - 1
            else:
                start = max(0, size - int(last))
            if start > end or start >= size:
                return self.range_error(size)
            status = 206
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Cache-Control', 'private, max-age=3600' if ranges else 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if ranges:
            self.send_header('Accept-Ranges', 'bytes')
        if status == 206:
            self.send_header('Content-Range', 'bytes {}-{}/{}'.format(start, end, size))
        self.end_headers()
        try:
            with path.open('rb') as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining:
                    data = stream.read(min(65536, remaining))
                    if not data:
                        break
                    self.wfile.write(data)
                    remaining -= len(data)
        except (BrokenPipeError, ConnectionResetError):
            pass  # Seeking/navigation cancels browser requests normally.

    def range_error(self, size):
        self.send_response(416)
        self.send_header('Content-Range', 'bytes */' + str(size))
        self.send_header('Content-Length', '0')
        self.end_headers()


def load_config(path):
    path = Path(path).resolve()
    config = read_json(path)
    for key in ('project', 'catalog', 'cache_dir', 'decisions_dir'):
        config[key] = str((path.parent / config[key]).resolve())
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--check', action='store_true', help='Check catalog/media/tools; create output directories, no encoding or HTTP')
    args = parser.parse_args()
    config = load_config(args.config)
    app = App(config)
    for command in (app.ffmpeg, app.ffprobe):
        if not shutil.which(command):
            raise SystemExit('Missing executable: ' + command)
        subprocess.run([command, '-version'], check=True, stdout=subprocess.DEVNULL)
    print('PASS: catalog {}; {} source / {} reference videos'.format(
        app.catalog_hash, len(app.media['source']), len(app.media['reference'])), flush=True)
    if args.check:
        return
    with FileLock(app.state_dir / '.server.lock'):
        server = ThreadingHTTPServer(('127.0.0.1', int(config.get('port', 8787))), Handler)
        server.app = app
        print('Ready at http://127.0.0.1:{}'.format(server.server_port), flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
