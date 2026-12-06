"""Conservative three-way merge of whole-clip annotation states.

Only independent source clips merge automatically. Within one source clip,
full/partial selections, notes, flags and attribution form one semantic unit:
combining them could invent a judgement no person made. A known base comes
from immutable server history, never a client assertion. Empty UI placeholders
and numeric formatting are irrelevant. Deliberate draft rejections are retained.
If a base is unavailable, every difference requires explicit resolution.
"""
import copy
import re


def number_set(text):
    result = set()
    for part in re.split(r'[\s,]+', text.strip()) if text else []:
        bounds = [int(n) for n in part.split('-')]
        result.update(range(bounds[0], bounds[-1]+1))
    return sorted(result)


def canonical(state):
    state = state or {}
    matches = {str(k): number_set(v) for k, v in state.get('matches', {}).items() if number_set(v)}
    partial = number_set(state.get('partial_matches', ''))
    rejected = sorted(set(state.get('rejected_numbers', [])))
    reviewed = state.get('reviewed', False)
    result = {'matches': matches, 'partial': partial, 'rejected': rejected,
              'flags': sorted(set(state.get('flags', []))), 'notes': state.get('notes', ''), 'reviewed': reviewed}
    comments={str(k):v for k,v in state.get('pair_comments',{}).items() if v}
    if comments:result['pair_comments']=comments
    if state.get('expert_reviews'):
        result['expert_reviews'] = state['expert_reviews']
    if matches:
        result['matching_mode'] = state.get('matching_mode', 'per_equivalent_v2')
    if matches or partial or rejected or reviewed:
        result['reference_scope'] = state.get('reference_scope', 'all_recordings')
    if reviewed:
        result['reviewed_by'] = state.get('reviewed_by', '')
        result['reviewed_at'] = state.get('reviewed_at', '')
    return result


def classify(base, incoming, current):
    local, remote = canonical(incoming), canonical(current)
    if local == remote:
        return 'same'
    if base is None:
        return 'conflict'
    original = canonical(base)
    if local == original:
        return 'server_only'
    if remote == original:
        return 'restore'
    return 'conflict'


def plan(base_for_clip, incoming, current):
    merged = copy.deepcopy(current)
    rows = []
    for clip, local in incoming.items():
        base, remote = base_for_clip(clip), current.get(clip, {})
        action = classify(base, local, remote)
        if action == 'restore':
            merged[clip] = copy.deepcopy(local)
        rows.append({'clip_id': clip, 'action': action, 'base_available': base is not None,
                     'base': base, 'incoming': copy.deepcopy(local), 'server': copy.deepcopy(remote)})
    return merged, rows
