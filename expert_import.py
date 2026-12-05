"""Explicit, pair-scoped import of returned expert YES/NO results.

Only locally registered packages are trusted assignments. A returned file cannot
supply its own baseline or broaden the scope. Parent catalog hash AND full ordered
reference IDs must agree. Preview retains uploaded bytes without editing saved
annotations. Commit pins every involved batch revision before any write, preserves
all unassigned video choices and manual issues, and appends separate expert
attribution/comments. It never credits the expert with the initial annotation.

Same-pair changes after assignment require a coordinator's explicit choice. Edits
to unrelated references/notes are retained. Individual batch commits use the
existing atomic history protocol; a crash between batches can be retried because
each applied pair has an immutable result-hash receipt. This is not a filesystem
transaction spanning batches. Never silently restore a whole old batch snapshot.
"""
import copy
import json
import os
from pathlib import Path
import uuid
import tempfile
from portable import sha, now, validate_manifest, validate_results


def _actor(actor):
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 200:
        raise ValueError('Enter your reviewer name before importing expert results')
    return actor.strip()


def _identity(value):
    if not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
        raise ValueError('Invalid expert package/result identity')
    return value


def _raw_upload(path, raw, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.upload-', dir=path.parent)
    try:
        if os.name == 'nt':
            os.chmod(temporary, mode)
        else:
            os.fchmod(fd, mode)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            if path.read_bytes() != raw:
                raise ValueError('Stored upload hash mismatch')
    finally:
        os.unlink(temporary)


def _choice(state, number, maximum):
    from server import numbers
    full = {n for text in state.get('matches', {}).values() for n in numbers(text, maximum)}
    if number in full:
        return 'yes'
    if number in numbers(state.get('partial_matches', ''), maximum):
        return 'partial'
    return 'no' if state.get('reviewed') or number in state.get('rejected_numbers', []) else 'pending'


def preview(app, request):
    from server import references, atomic_json
    actor = _actor(request.get('reviewer'))
    text = request.get('results_text')
    if not isinstance(text, str) or len(text.encode('utf-8')) > 20_000_000:
        raise ValueError('Choose an expert results JSON file')
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError('Choose a final expert results JSON file')
    package = _identity(value.get('project_id'))
    path = app.state_dir/'expert_packages'/package/'project.json'
    if not path.is_file():
        raise ValueError('This expert package was not registered by this project')
    manifest = validate_manifest(json.loads(path.read_text(encoding='utf-8')))
    if manifest.get('purpose','expert')!='expert':raise ValueError('This is a matching-project export, not an expert assignment')
    if manifest.get('debug_only'):raise ValueError('Debug pilot results cannot be imported as production adjudication')
    validate_results(manifest, value)
    if manifest['catalog_sha256'] != app.catalog_hash:
        raise ValueError('Expert package belongs to another catalog')
    source_items = {i['clip_id']: i for batch in app.catalog['batches'].values() for i in batch}
    digest = sha(text.encode('utf-8'))
    with app.lock:
        current = {}
        rows = []
        for pair in manifest['pairs']:
            source = pair['source']
            base = manifest['baselines'][source]
            batch = base['batch']
            item = source_items[source]
            if item not in app.catalog['batches'][batch]:
                raise ValueError('Source batch changed')
            refs = references(app.catalog, item)
            if [r['clip_id'] for r in refs] != base['reference_order']:
                raise ValueError('Reference order changed; numeric choices cannot be imported')
            n = pair['number']
            if n > len(refs) or refs[n-1]['clip_id'] != pair['reference'] or _choice(base['state'], n, len(refs)) != 'partial':
                raise ValueError('Comparison was not an assigned yellow reference')
            saved = current.setdefault(batch, app._current(batch))
            state = saved['states'].get(source, {})
            decision = _choice(state, n, len(refs))
            incoming = value['reviews'][pair['id']]
            receipt = any(r.get('results_sha256') == digest and r.get('pair_id') == pair['id'] for r in state.get('expert_reviews', []))
            action = 'already_applied' if receipt else 'ready' if decision in ('partial', incoming['decision']) else 'conflict'
            rows.append({'pair_id': pair['id'], 'source': source, 'reference': pair['reference'], 'number': n,
                         'batch': batch, 'current': decision, 'incoming': incoming, 'action': action})
        _raw_upload(app.state_dir/'expert_imports/uploads'/(digest+'.json'), text.encode('utf-8'), app.annotation_mode)
        token = str(uuid.uuid4())
        plan = {'token': token, 'project_id': package, 'results_sha256': digest, 'reviewer': actor,
                'target_revisions': {b: p['revision'] for b, p in current.items()}, 'rows': rows, 'created_at': now()}
        atomic_json(app.state_dir/'expert_imports/previews'/(token+'.json'), plan, app.annotation_mode)
        return plan


def _apply(state, pair, review, refs, receipt):
    from server import numbers, sampled_references
    state = copy.deepcopy(state)
    full = {n for text in state.get('matches', {}).values() for n in numbers(text, len(refs))}
    partial = set(numbers(state.get('partial_matches', ''), len(refs)))
    rejected = set(state.get('rejected_numbers', []))
    n = pair['number']
    full.discard(n)
    partial.discard(n)
    rejected.discard(n)
    if review['decision'] == 'yes':
        full.add(n)
    else:
        rejected.add(n)
    if state.get('matching_mode', 'per_equivalent_v2') != 'whole_item_v1':
        state['legacy_equivalent_matches'] = copy.deepcopy(state.get('matches', {}))
    state['matching_mode'] = 'whole_item_v1'
    state['matches'] = {'0': ', '.join(map(str, sorted(full)))}
    state['partial_matches'] = ', '.join(map(str, sorted(partial)))
    state['rejected_numbers'] = sorted(rejected)
    # Only selection-derived markers change; manual uncertainty/issues remain.
    flags = set(state.get('flags', [])) - {'partial_group', 'multiple_labels'}
    labels = {r['label'] for r in refs if r['number'] in full}
    displayed = sampled_references(refs) if state.get('reference_scope') == 'one_per_signer_v1' else refs
    if len(labels) > 1:
        flags.add('multiple_labels')
    if any(r['label'] in labels and r['number'] not in full | partial for r in displayed):
        flags.add('partial_group')
    if full or partial:
        flags.discard('no_match')
    elif state.get('reviewed') and not flags & {'uncertain', 'unusable'}:
        flags.add('no_match')
    state['flags'] = sorted(flags)
    state.setdefault('expert_reviews', []).append(dict(receipt, decision=review['decision'], comment=review['comment'],
        reviewer=review['reviewer'], reviewed_at=review['reviewed_at'], reference_id=pair['reference'], reference_number=n))
    return state


def commit(app, request):
    from server import references, atomic_json
    actor = _actor(request.get('reviewer'))
    token = request.get('token')
    try:
        if str(uuid.UUID(token)) != token:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError('Invalid expert import preview') from None
    path = app.state_dir/'expert_imports/previews'/(token+'.json')
    choices = request.get('choices', {})
    if not isinstance(choices, dict):
        raise ValueError('Invalid resolutions')
    with app.lock:
        if not path.is_file():
            raise ValueError('Expert preview not found. Upload the results again.')
        plan = json.loads(path.read_text(encoding='utf-8'))
        if plan.get('status') == 'committed':
            return plan['result']
        if set(choices) - {r['pair_id'] for r in plan['rows']}:
            raise ValueError('Unknown comparison resolution')
        current = {b: app._current(b) for b in plan['target_revisions']}
        if any(current[b]['revision'] != revision for b, revision in plan['target_revisions'].items()):
            return None
        proposed = {b: copy.deepcopy(p['states']) for b, p in current.items()}
        applied = []
        deferred = []
        for row in plan['rows']:
            if row['action'] == 'already_applied':
                continue
            choice = choices.get(row['pair_id'], 'expert' if row['action'] == 'ready' else None)
            if choice not in ('expert', 'current', 'defer'):
                raise ValueError('Choose expert/current/defer for each conflict')
            if choice == 'defer':
                deferred.append(row['pair_id'])
            if choice != 'expert':
                continue
            item = next(i for i in app.catalog['batches'][row['batch']] if i['clip_id'] == row['source'])
            receipt = {'project_id': plan['project_id'], 'results_sha256': plan['results_sha256'],
                       'pair_id': row['pair_id'], 'imported_by': actor, 'imported_at': now()}
            state = proposed[row['batch']].get(row['source'], {})
            proposed[row['batch']][row['source']] = _apply(state, row, row['incoming'], references(app.catalog, item), receipt)
            applied.append(row['pair_id'])
        # Legacy snapshots may inherit reviewer identity from the batch-level
        # resolved records. Freeze that existing attribution before changing the
        # batch editor to the coordinator; never credit import as initial review.
        for batch, states in proposed.items():
            if states == current[batch]['states']:
                continue
            authors={d['clip_id']:d.get('reviewer','') for d in current[batch].get('decisions',[])}
            for source, state in states.items():
                if state.get('reviewed') and not state.get('reviewed_by'):
                    state['reviewed_by']=authors.get(source) or current[batch].get('reviewer','')
        # Validate all proposed batches before the first durable write.
        from server import decisions
        for batch, states in proposed.items():
            decisions(app.catalog, batch, states, actor)
        revisions = {}
        for batch, states in proposed.items():
            result = app._persist(batch, states, actor, current[batch],
                {'type': 'expert_import', 'project_id': plan['project_id'], 'results_sha256': plan['results_sha256']})
            revisions[batch] = result['revision']
        result = {'applied': len(applied), 'deferred': deferred, 'revisions': revisions}
        plan.update(status='committed', result=result)
        atomic_json(path, plan, app.annotation_mode)
        return result
