#!/usr/bin/env python3
"""Lightweight regression checks; fake media, no FFmpeg or cluster allocation."""
import copy
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import server
import catalog as catalog_module


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for folder in ('reference', 'source', 'cache', 'decisions'):
            (self.root / folder).mkdir()
        self.catalog = {'batches': {'0001': [{
            'clip_id': 'example', 'assigned_label': 'dog', 'translation_raw': ['dog', 'cat', 'pig'],
            'candidate_labels': ['cat', 'dog', 'pig'], 'source_filename': 'example.mp4',
            'field_order': 'progressive', 'interlaced': False}]},
            'reference_bank': {label: [{'clip_id': label+str(i), 'filename': label+str(i)+'.avi', 'speaker': str(i)}
                                      for i in range(2)] for label in ('cat', 'dog', 'pig')}}
        project = {'source': 'source01', 'references': ['source02'], 'resources': [
            {'id': 'source01', 'manifest': 'source01.json', 'videos': 'source'},
            {'id': 'source02', 'manifest': 'source02.json', 'videos': 'reference'}]}
        for name in ('source01.json', 'source02.json'):
            (self.root / name).write_text('[]')
        (self.root / 'project.json').write_text(json.dumps(project))
        self.catalog.update(schema='signcorra-catalog-v1', resources={'source01': {}, 'source02': {}},
            provenance={'project_sha256': catalog_module.sha(self.root / 'project.json'),
                        'manifest_sha256': {rid: catalog_module.sha(self.root / (rid+'.json')) for rid in ('source01', 'source02')}})
        self.catalog['batches']['0001'][0]['resource'] = 'source01'
        for refs in self.catalog['reference_bank'].values():
            for ref in refs:
                ref['resource'] = 'source02'
        (self.root / 'catalog.json').write_text(json.dumps(self.catalog))
        (self.root / 'viewer.html').write_text('fixture')
        (self.root / 'source/example.mp4').write_bytes(b'0123456789')
        for label in ('cat', 'dog', 'pig'):
            for i in range(2):
                (self.root / 'reference' / (label+str(i)+'.avi')).write_bytes(b'fake')
        config = {key: str(self.root / value) for key, value in (
            ('project', 'project.json'), ('catalog', 'catalog.json'), ('cache_dir', 'cache'), ('decisions_dir', 'decisions'))}
        self.config = config
        self.app = server.App(config, self.root)
        self.state = {'matches': {'1': '1-2'}, 'flags': [], 'reviewed': True, 'reviewed_at': '2026-11-11T00:00:00Z'}

    def tearDown(self):
        self.temp.cleanup()

    def request(self):
        return {'revision': 0, 'catalog_sha256': self.app.catalog_hash,
                'states': {'example': copy.deepcopy(self.state)}, 'reviewer': 'Tester'}

    def test_saved_unicode_names_and_comments_are_utf8(self):
        request = self.request()
        request['reviewer'] = 'Reviewer \u03a9'
        request['states']['example']['notes'] = 'Variant \u017e \u6f22'
        self.app.save('0001', request)
        raw = (self.root / 'decisions/0001.json').read_bytes()
        saved = json.loads(raw.decode('utf-8'))
        self.assertIn('Variant \u017e \u6f22', raw.decode('utf-8'))
        request['revision'] = saved['revision']
        self.app.save('0001', request)

    def test_changed_manifest_and_source_output_overlap_are_refused(self):
        config = dict(self.config, cache_dir=str(self.root / 'source'))
        with self.assertRaises(ValueError):
            server.App(config, self.root)
        (self.root / 'source01.json').write_text('[{}]')
        with self.assertRaises(ValueError):
            server.App(self.config, self.root)

    @unittest.skipIf(os.name == 'nt', 'POSIX group mode bits do not describe Windows ACLs')
    def test_shared_annotation_mode_applies_to_current_and_history(self):
        config = dict(self.config, annotation_file_mode='0660')
        app = server.App(config, self.root)
        app.save('0001', self.request())
        for path in (self.root / 'decisions/0001.json', self.root / 'decisions/history/0001/00000001.json'):
            self.assertEqual(path.stat().st_mode & 0o777, 0o660)

    def test_sampled_scope_preserves_ids_and_does_not_judge_hidden_repetitions(self):
        catalog = copy.deepcopy(self.catalog)
        catalog['reference_bank']['cat'][1]['speaker'] = '0'
        state = copy.deepcopy(self.state)
        state['matches'] = {'1': '1'}
        with self.assertRaises(ValueError):
            server.decisions(catalog, '0001', {'example': state}, 'Tester')
        state['reference_scope'] = 'one_per_signer_v1'
        record = server.decisions(catalog, '0001', {'example': state}, 'Tester')[0]
        self.assertEqual(record['reference_scope'], 'one_per_signer_v1')
        self.assertEqual(record['equivalent_matches'][1]['references'][0]['clip_id'], 'cat0')
        self.assertNotIn('cat1', record['displayed_reference_ids'])
        self.assertEqual(len(record['reference_order']), 6)
        with self.assertRaises(ValueError):
            server.decisions(self.catalog, '0001', {'example': state}, 'Tester')

    def test_whole_item_matches_do_not_claim_synonym_associations(self):
        state = copy.deepcopy(self.state)
        state['matches'] = {'0': '1-2'}
        state['matching_mode'] = 'whole_item_v1'
        state['reference_scope'] = 'one_per_signer_v1'
        record = server.decisions(self.catalog, '0001', {'example': state}, 'Tester')[0]
        self.assertEqual(record['translation_raw'], ['dog', 'cat', 'pig'])
        self.assertEqual(record['equivalent_matches'], [])
        self.assertEqual(record['accepted_groups'], ['cat'])
        self.assertEqual(record['item_matches']['video_numbers'], [1, 2])
        self.assertEqual([ref['clip_id'] for ref in record['item_matches']['references']], ['cat0', 'cat1'])

    def test_per_video_partial_matches_are_distinct_from_accepted_matches(self):
        state = copy.deepcopy(self.state)
        state.update(matching_mode='whole_item_v1', reference_scope='one_per_signer_v1', matches={'0': '1'}, partial_matches='2')
        record = server.decisions(self.catalog, '0001', {'example': state}, 'Tester')[0]
        self.assertEqual(record['item_matches']['video_numbers'], [1])
        self.assertEqual(record['partial_matches']['video_numbers'], [2])
        self.assertEqual(record['partial_matches']['references'][0]['clip_id'], 'cat1')
        self.assertEqual(record['accepted_groups'], ['cat'])
        self.assertTrue(record['needs_adjudication'])
        self.assertEqual([r['judgement'] for r in record['reference_judgements'][:2]], ['match', 'partial_match'])
        state['matches'] = {'0': ''}
        record = server.decisions(self.catalog, '0001', {'example': state}, 'Tester')[0]
        self.assertEqual(record['accepted_groups'], [])
        self.assertEqual(record['partial_groups'], ['cat'])
        state['flags'] = ['no_match']
        with self.assertRaises(ValueError):
            server.decisions(self.catalog, '0001', {'example': state}, 'Tester')
        state['flags'] = []
        state['matches'] = {'0': '2'}
        with self.assertRaises(ValueError):
            server.decisions(self.catalog, '0001', {'example': state}, 'Tester')
        state['matches'] = {'0': ''}
        state['partial_matches'] = '999'
        with self.assertRaises(ValueError):
            server.decisions(self.catalog, '0001', {'example': state}, 'Tester')

    def test_confirmed_signer_subset_is_not_expert_review(self):
        state = dict(self.state, matching_mode='whole_item_v1', reference_scope='one_per_signer_v1',
                     matches={'0': '1'}, flags=['partial_group'], reviewed_by='First reviewer')
        record = server.decisions(self.catalog, '0001', {'example': state}, 'Tester')[0]
        self.assertEqual(record['confirmed_outcomes'], ['some_signers_match'])
        self.assertFalse(record['needs_adjudication'])
        self.assertEqual(record['accepted_groups'], ['cat'])
        self.assertEqual(record['reference_judgements'][1]['judgement'], 'not_matched')
        state['partial_matches'] = '2'
        self.assertTrue(server.decisions(self.catalog, '0001', {'example': state}, 'Tester')[0]['needs_adjudication'])
        state['partial_matches'] = ''
        state['flags'].append('uncertain')
        self.assertTrue(server.decisions(self.catalog, '0001', {'example': state}, 'Tester')[0]['needs_adjudication'])

    def test_legacy_cached_outcome_reinterpreted_without_rewriting_history(self):
        request = self.request()
        request['states']['example'].update(matches={'0': '1'}, matching_mode='whole_item_v1', flags=['partial_group'])
        saved = self.app.save('0001', request)
        saved['decisions'][0]['needs_adjudication'] = True
        saved['decisions'][0].pop('confirmed_outcomes')
        path = self.root / 'decisions/0001.json'
        path.write_text(json.dumps(saved))
        before = path.read_bytes()
        result = self.app.payload('0001')
        self.assertFalse(result['decisions'][0]['needs_adjudication'])
        self.assertEqual(result['states'], saved['states'])
        self.assertEqual(path.read_bytes(), before)

    def test_all_alternatives_number_mapping(self):
        records = server.decisions(self.catalog, '0001', {'example': self.state}, 'Tester')
        self.assertEqual(records[0]['accepted_groups'], ['cat'])
        self.assertFalse(records[0]['assigned_label_selected'])
        self.assertEqual([r['clip_id'] for r in records[0]['equivalent_matches'][1]['references']], ['cat0', 'cat1'])
        self.assertEqual(len(records[0]['reference_order']), 6)

    def test_flags_and_ranges(self):
        self.assertEqual(server.numbers('1, 3-5 4', 6), [1, 3, 4, 5])
        for invalid in ('0', '7', '3-1', '-2', '1.2', '1-999999999'):
            with self.assertRaises(ValueError):
                server.numbers(invalid, 6)
        for matches, flag in [({}, 'no_match'), ({'1':'1'}, 'partial_group'), ({'1':'1-4'}, 'multiple_labels')]:
            state = dict(self.state, matches=matches)
            with self.assertRaises(ValueError):
                server.decisions(self.catalog, '0001', {'example': state}, 'Tester')
            state['flags'] = [flag]
            server.decisions(self.catalog, '0001', {'example': state}, 'Tester')

    def test_atomic_resume_conflict_and_history(self):
        request = self.request()
        first = self.app.save('0001', request)
        self.assertEqual(first['revision'], 1)
        self.assertEqual(self.app.payload('0001'), first)
        self.assertIsNone(self.app.save('0001', request))
        request['revision'] = 1
        second = self.app.save('0001', request)
        self.assertEqual(second['revision'], 2)
        self.assertEqual(json.loads((self.root / 'decisions/history/0001/00000001.json').read_text()), first)
        # A crash after writing history must not cause that evidence to be overwritten.
        server.atomic_json(self.root / 'decisions/history/0001/00000003.json', {'preserved': True})
        request['revision'] = 2
        self.assertEqual(self.app.save('0001', request)['revision'], 4)
        self.assertEqual(json.loads((self.root / 'decisions/history/0001/00000003.json').read_text()), {'preserved': True})

    def test_per_item_reviewer_preserved(self):
        state = dict(self.state, reviewed_by='First reviewer')
        record = server.decisions(self.catalog, '0001', {'example': state}, 'Second reviewer')[0]
        self.assertEqual(record['reviewer'], 'First reviewer')

    def test_demand_conversion_recipe_audit_and_cache(self):
        calls = []
        probe = json.dumps({'streams': [{'width': 720, 'height': 576, 'nb_read_frames': '12'}]}).encode()
        self.app.cache_mode = 0o660
        self.app.source['example']['interlaced'] = True
        self.app.source['example']['field_order'] = 'bff'
        def fake_run(command, **kwargs):
            calls.append(command)
            Path(command[-1]).write_bytes(b'encoded')
        with patch.object(server.subprocess, 'run', side_effect=fake_run), patch.object(server.subprocess, 'check_output', return_value=probe):
            path = self.app.video('source', 'example')
            self.assertEqual(self.app.video('source', 'example'), path)
        if os.name != 'nt':
            self.assertEqual(path.stat().st_mode & 0o777, 0o660)
            self.assertEqual(path.with_suffix('.json').stat().st_mode & 0o777, 0o660)
        self.assertEqual(len(calls), 1)
        self.assertIn('bwdif=mode=send_frame:parity=bff:deint=all', calls[0])
        self.assertIn('-vsync', calls[0])
        audit = json.loads(path.with_suffix('.json').read_text())
        self.assertEqual(audit['source_sha256'], server.digest(b'0123456789'))
        self.assertEqual(audit['encoded_sha256'], server.digest(b'encoded'))

    def test_private_cache_default_and_unsafe_modes(self):
        self.assertEqual(self.app.cache_mode, 0o600)
        with self.assertRaisesRegex(ValueError, 'cache_file_mode'):
            server.App(dict(self.config, cache_file_mode='0644'), self.root)

    def test_refuse_unknown_identity_and_changed_catalog(self):
        request = self.request()
        request['catalog_sha256'] = 'changed'
        with self.assertRaises(ValueError):
            self.app.save('0001', request)
        with self.assertRaises(ValueError):
            server.decisions(self.catalog, '0001', {'unknown': {}}, 'Tester')
        (self.root / 'reference/nested').mkdir()
        (self.root / 'reference/nested/cat0.avi').write_bytes(b'fake')
        with self.assertRaises(ValueError):
            server.media_index(self.root / 'reference', {'../source/example.mp4'})

    def test_http_ranges_and_save(self):
        service = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        service.app = self.app
        thread = threading.Thread(target=service.serve_forever, daemon=True)
        thread.start()
        try:
            connection = http.client.HTTPConnection(*service.server_address)
            with patch.object(self.app, 'video', return_value=self.root / 'source/example.mp4'):
                for byte_range, expected, status in [('bytes=2-5', b'2345', 206), ('bytes=-3', b'789', 206),
                                                     ('bytes=6-', b'6789', 206), ('bytes=20-', b'', 416)]:
                    connection.request('GET', '/media/source/example', headers={'Range': byte_range})
                    response = connection.getresponse()
                    self.assertEqual(response.status, status)
                    self.assertEqual(response.read(), expected)
            # The favicon is an explicit static route; arbitrary docs are not exposed.
            (self.root / 'docs').mkdir()
            logo = (server.HERE / 'docs/linked_teal_video_frames.png').read_bytes()
            (self.root / 'docs/linked_teal_video_frames.png').write_bytes(logo)
            connection.request('GET', '/favicon.png')
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader('Content-Type'), 'image/png')
            self.assertEqual(response.read(), logo)
            connection.request('GET', '/docs/linked_teal_video_frames.png')
            response = connection.getresponse()
            self.assertEqual(response.status, 404)
            response.read()
            origin = 'http://127.0.0.1:' + str(service.server_port)
            body = json.dumps(self.request())
            for request_origin, expected in [('http://elsewhere.invalid', 403), (origin, 200), (origin, 409)]:
                connection.request('POST', '/api/state/0001', body,
                                   {'Content-Type': 'application/json', 'Origin': request_origin})
                response = connection.getresponse()
                self.assertEqual(response.status, expected)
                response.read()
            connection.request('GET', '/api/catalog', headers={'Host': 'elsewhere.invalid'})
            response = connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
            connection.close()
        finally:
            service.shutdown()
            thread.join()
            service.server_close()


if __name__ == '__main__':
    unittest.main()
