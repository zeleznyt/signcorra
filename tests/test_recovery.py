"""Synthetic recovery: preserve both authors, never infer combined judgements."""
import copy
import json
import unittest
from pathlib import Path
import server
import test_server


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        test_server.ReviewTests.setUp(self)
        other = copy.deepcopy(self.catalog['batches']['0001'][0])
        other.update(clip_id='other', source_filename='other.mp4')
        self.catalog['batches']['0001'].append(other)
        (self.root / 'source/other.mp4').write_bytes(b'other')
        (self.root / 'catalog.json').write_text(json.dumps(self.catalog))
        self.app = server.App(self.config, self.root)

    def tearDown(self):
        test_server.ReviewTests.tearDown(self)

    def draft(self, text):
        return {'matches': {'0': ''}, 'matching_mode': 'whole_item_v1', 'reference_scope': 'one_per_signer_v1',
                'flags': [], 'notes': text, 'reviewed': False, 'reviewed_at': None}

    def patch(self, states, versions, actor='Reviewer A'):
        return self.app.save('0001', {'merge': True, 'states': states, 'base_revisions': versions,
            'catalog_sha256': self.app.catalog_hash, 'revision': min(versions.values(), default=0), 'reviewer': actor})

    def upload(self, states, revision, actor='Backup reviewer'):
        backup = {'schema': 'SignCorra-pending-browser-backup-v2', 'batch': '0001', 'catalog_sha256': self.app.catalog_hash,
                  'revision': revision, 'states': states, 'reviewer': actor}
        text = json.dumps(backup)
        preview = self.app.recovery_preview({'backup_text': text, 'reviewer': 'Importing reviewer'})
        self.assertEqual(self.app._upload(preview['upload_sha256']), text)
        return preview

    def commit(self, preview, choices=None):
        return self.app.recovery_commit({'token': preview['token'], 'reviewer': 'Importing reviewer', 'resolutions': choices or {}})

    def test_two_clients_different_clips_merge_with_stale_batch(self):
        first = self.patch({'example': self.draft('A')}, {'example': 0})
        second = self.patch({'other': self.draft('B')}, {'other': 0}, 'Reviewer B')
        self.assertEqual(second['revision'], first['revision']+1)
        self.assertEqual(second['states']['example']['notes'], 'A')
        self.assertEqual(second['states']['other']['notes'], 'B')
        self.assertEqual(second['conflicts'], [])

    def test_conflicted_clip_does_not_block_independent_autosave(self):
        self.patch({'example': self.draft('A')}, {'example': 0})
        result = self.patch({'example': self.draft('local'), 'other': self.draft('safe')}, {'example': 0, 'other': 0})
        self.assertEqual(result['conflicts'], ['example'])
        self.assertEqual(result['states']['example']['notes'], 'A')
        self.assertEqual(result['states']['other']['notes'], 'safe')
        backup = json.loads(self.app._upload(result['recovery_upload']))
        self.assertEqual(backup['states']['example']['notes'], 'local')

    def test_import_uses_history_and_preserves_unrelated_server_changes(self):
        base = self.patch({'example': self.draft('base')}, {'example': 0})
        self.patch({'example': self.draft('new server')}, {'example': base['revision']})
        preview = self.upload({'example': self.draft('base'), 'other': self.draft('recovered')}, base['revision'])
        self.assertEqual([r['action'] for r in preview['rows']], ['server_only', 'restore'])
        restored = self.commit(preview)
        self.assertEqual(restored['states']['example']['notes'], 'new server')
        self.assertEqual(restored['states']['other']['notes'], 'recovered')
        repeated = self.commit(preview)
        self.assertEqual(repeated['revision'], restored['revision'])
        self.assertTrue(repeated['already_applied'])

    def test_conflicting_restore_requires_choice_and_preserves_partial_evidence(self):
        self.patch({'example': self.draft('server')}, {'example': 0})
        preview = self.upload({'example': self.draft('backup')}, 0)
        self.assertEqual(preview['rows'][0]['action'], 'conflict')
        with self.assertRaises(ValueError):
            self.commit(preview)
        manual = self.draft('combined by explicit decision')
        manual.update(matches={'0': '1'}, partial_matches='2', reviewed=True, reviewed_at='untrusted completion')
        result = self.commit(preview, {'example': {'choice': 'manual', 'state': manual}})
        item = result['decisions'][0]
        self.assertFalse(item['reviewed'])
        self.assertEqual(item['item_matches']['video_numbers'], [1])
        self.assertEqual(item['partial_matches']['video_numbers'], [2])
        self.assertTrue(item['needs_adjudication'])

    def test_stale_preview_does_not_write_and_can_be_repreviewed(self):
        preview = self.upload({'example': self.draft('backup')}, 0)
        self.patch({'other': self.draft('newer')}, {'other': 0})
        result = self.commit(preview)
        self.assertTrue(result['stale_preview'])
        self.assertNotIn('example', self.app.payload('0001')['states'])
        fresh = self.app.recovery_preview({'upload_sha256': preview['upload_sha256'], 'reviewer': 'Importing reviewer'})
        self.assertEqual(self.commit(fresh)['states']['example']['notes'], 'backup')

    def test_missing_base_and_deferred_cases_remain_explicit(self):
        self.patch({'example': self.draft('current')}, {'example': 0})
        preview = self.upload({'example': self.draft('old')}, 999)
        self.assertFalse(preview['rows'][0]['base_available'])
        self.assertEqual(preview['rows'][0]['action'], 'conflict')
        result = self.commit(preview, {'example': {'choice': 'defer'}})
        self.assertEqual(result['states']['example']['notes'], 'current')
        self.assertEqual(result['deferred'], ['example'])
        self.assertEqual(self.app.recovery_list()[0]['sha256'], preview['upload_sha256'])

    def test_restore_preserves_original_review_attribution(self):
        reviewed = copy.deepcopy(self.state)
        reviewed['reviewed_by'] = 'Original reviewer'
        preview = self.upload({'example': reviewed}, 0)
        record = self.commit(preview)['decisions'][0]
        self.assertEqual(record['reviewer'], 'Original reviewer')
        self.assertTrue(record['reviewed'])

    def test_invalid_uploads_are_rejected_before_annotation_writes(self):
        backup = {'schema': 'signcorra-pending-backup-v3', 'batch': '0001', 'catalog_sha256': 'wrong', 'revision': 0, 'states': {}, 'reviewer': ''}
        with self.assertRaises(ValueError):
            self.app.recovery_preview({'backup_text': json.dumps(backup)})
        backup['catalog_sha256'] = self.app.catalog_hash
        for states in ({'unknown': self.draft('bad')}, {'example': dict(self.draft('bad'), partial_matches='999')}):
            backup['states'] = states
            with self.assertRaises(ValueError):
                self.app.recovery_preview({'backup_text': json.dumps(backup)})
        self.assertEqual(self.app.payload('0001')['revision'], 0)
