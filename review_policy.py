"""Interpret saved review outcomes without rewriting historical evidence.

The legacy raw marker ``partial_group`` confirms that some displayed signer
recordings match and the others do not. It is not a per-video partial match or
an unresolved linguistic question. Keep this marker in raw state/history for
compatible validation, imports and three-way merge. Expose a distinct confirmed
outcome, and do not request expert adjudication for this marker alone.

Per-video partial matches and all other issue flags still request adjudication.
This policy does not alter exact matches, rejected references, accepted groups,
review attribution or benchmark scoring. Apply it when reading old snapshots as
well as when producing new decisions, so cached derived fields cannot retain the
superseded interpretation. Classification itself never writes a file.
"""

NON_ADJUDICATION_MARKERS = {'no_match', 'partial_group'}


def classify_record(record):
    partial = record.get('partial_matches') or {}
    has_partial = bool(partial.get('video_numbers') or partial.get('references'))
    flags = set(record.get('flags', []))
    outcomes = ['some_signers_match'] if 'partial_group' in flags and record.get('accepted_groups') else []
    return dict(record, confirmed_outcomes=outcomes,
                needs_adjudication=has_partial or bool(flags - NON_ADJUDICATION_MARKERS))


def classify_payload(payload):
    return dict(payload, decisions=[classify_record(record) for record in payload.get('decisions', [])])
