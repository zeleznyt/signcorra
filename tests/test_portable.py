"""Synthetic offline assignment, persistence and result-scope checks."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from portable import build_review, ReviewProject, validate_results, project_id, safe_media
from file_lock import FileLock


def fixture(root):
    refs = [{'clip_id': 'source02::a', 'resource': 'source02', 'filename': 'a.mp4', 'speaker': 'A'},
            {'clip_id': 'source02::a-repeat', 'resource': 'source02', 'filename': 'a-repeat.mp4', 'speaker': 'A'},
            {'clip_id': 'source02::b', 'resource': 'source02', 'filename': 'b.mp4', 'speaker': 'B'}]
    items = [{'clip_id': 'source01::'+x, 'resource': 'source01', 'source_filename': x+'.mp4',
              'translation_raw': ['alpha', 'alternative'], 'candidate_labels': ['source02::alpha'], 'assigned_label': None} for x in ('x', 'y')]
    catalog = {'schema': 'signcorra-catalog-v1', 'batches': {'0001': items}, 'reference_bank': {'source02::alpha': refs},
               'reference_groups': {'source02::alpha': {'label': 'alpha', 'resource': 'source02'}}}
    state = {'matching_mode': 'whole_item_v1', 'reference_scope': 'one_per_signer_v1', 'matches': {'0': '1'},
             'partial_matches': '3', 'reviewed': True, 'reviewed_by': 'Initial reviewer', 'reviewed_at': '2026-01-01T00:00:00Z', 'flags': [], 'notes': 'Original note'}
    payload = {'schema': 'signcorra-decisions-v1', 'batch': '0001', 'revision': 7, 'catalog_sha256': 'a'*64,
               'states': {i['clip_id']: copy.deepcopy(state) for i in items}}
    media = root/'prepared.mp4'
    media.write_bytes(b'fake prepared playback fixture')
    return catalog, [payload], lambda kind, cid: media


class PortableTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.catalog, self.payloads, self.provider = fixture(self.root)
        self.output = self.root/'review'

    def build(self, **kwargs):
        return build_review(self.catalog, self.payloads, self.provider, self.output, **kwargs)

    def test_only_yellow_references_with_deduplicated_context_and_stable_numbers(self):
        manifest = self.build()
        self.assertEqual(len(manifest['pairs']), 2)
        self.assertEqual(len(manifest['media']), 3)
        self.assertNotIn('source02::a', manifest['media'])
        self.assertNotIn('source02::a-repeat', manifest['media'])
        self.assertTrue(all(p['number'] == 3 for p in manifest['pairs']))
        self.assertTrue(all(':' not in v['file'] for v in manifest['media'].values()))
        self.assertEqual(manifest['baselines']['source01::x']['state'], self.payloads[0]['states']['source01::x'])

    def test_unfinished_and_unassigned_issue_cases_need_explicit_handling(self):
        self.payloads[0]['states']['source01::y']['reviewed'] = False
        with self.assertRaisesRegex(ValueError, 'Finish annotation'):
            self.build()
        self.payloads[0]['states']['source01::y'].update(reviewed=True, partial_matches='', flags=['uncertain'])
        with self.assertRaisesRegex(ValueError, 'without yellow'):
            self.build()
        result = self.build(other_issues='separate')
        self.assertEqual(len(result['pairs']), 1)
        self.assertEqual(result['separate_issues'][0]['source'], 'source01::y')

    def test_resume_preferences_attribution_and_final_output(self):
        manifest = self.build()
        p = ReviewProject(self.output/'project/project.json')
        ids = list(p.pairs)
        with self.assertRaisesRegex(ValueError, 'cover exactly'):
            p.results()
        p.save({'revision': 0, 'preferences': {'reviewer': 'Expert A', 'mode': 'advanced', 'position': 1, 'speed': .5, 'loop': False}})
        p.save({'revision': 1, 'pair': ids[0], 'decision': 'yes', 'comment': 'Variant confirmed'})
        p.save({'revision': 2, 'preferences': {'mode': 'simple', 'reviewer': 'Expert B'}})
        p.save({'revision': 3, 'pair': ids[1], 'decision': 'no', 'comment': ''})
        loaded = ReviewProject(self.output/'project/project.json')
        self.assertEqual(loaded.progress['preferences']['speed'], .5)
        self.assertEqual(loaded.progress['preferences']['position'], 1)
        result = loaded.results()
        self.assertEqual(result['reviews'][ids[0]]['reviewer'], 'Expert A')
        self.assertEqual(result['reviews'][ids[1]]['reviewer'], 'Expert B')
        self.assertEqual(result['project_id'], manifest['project_id'])
        result['reviews']['unassigned'] = dict(result['reviews'][ids[0]])
        with self.assertRaises(ValueError):
            validate_results(manifest, result)

    def test_stale_tab_scope_and_substituted_media_rejected(self):
        self.build()
        p = ReviewProject(self.output/'project/project.json')
        p.save({'revision': 0, 'preferences': {'reviewer': 'Expert'}})
        with self.assertRaisesRegex(ValueError, 'Another tab'):
            p.save({'revision': 0, 'pair': next(iter(p.pairs)), 'decision': 'yes'})
        with self.assertRaisesRegex(ValueError, 'outside'):
            p.save({'revision': 1, 'pair': 'unknown', 'decision': 'yes'})
        identity = next(iter(p.manifest['media']))
        path = p.media(identity)
        path.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'changed'):
            p.media(identity)
        for path in ('../outside.mp4', '/outside.mp4', 'C:\\outside.mp4'):
            with self.assertRaises(ValueError):
                safe_media(self.output, path)

    def test_orphan_history_is_never_overwritten_after_a_crash(self):
        self.build()
        p=ReviewProject(self.output/'project/project.json')
        history=self.output/'project/history';history.mkdir()
        orphan=history/'00000010.json';orphan.write_text('{"preserved":true}')
        result=p.save({'revision':0,'preferences':{'reviewer':'Expert'}})
        self.assertEqual(result['revision'],11)
        self.assertEqual(orphan.read_text(),'{"preserved":true}')

    def test_grouped_save_validates_every_pair_before_one_revision(self):
        self.build()
        p=ReviewProject(self.output/'project/project.json')
        ids=list(p.pairs)
        with self.assertRaises(ValueError):
            p.save_many(0,[{'pair':ids[0],'decision':'yes','pair_reviewer':'Expert'},
                           {'pair':ids[1],'decision':'invalid','pair_reviewer':'Expert'}])
        self.assertEqual(p.progress['revision'],0)
        self.assertFalse(p.progress_path.exists())
        p.save_many(0,[{'pair':identity,'decision':'yes','pair_reviewer':'Expert'} for identity in ids])
        self.assertEqual(p.progress['revision'],1)
        self.assertEqual(len(list((p.path.parent/'history').glob('*.json'))),1)

    def test_incomplete_export_keeps_unanswered_comments_and_refuses_final_import(self):
        manifest=self.build();project=ReviewProject(self.output/'project/project.json')
        ids=list(project.pairs)
        project.save({'revision':0,'pair':ids[0],'decision':None,'comment':'Observation before decision','pair_reviewer':'Expert'})
        revision=project.progress['revision']
        draft=project.results(allow_incomplete=True)
        self.assertFalse(draft['final'])
        self.assertEqual(draft['schema'],'signcorra-progress-export-v1')
        self.assertEqual(set(draft['reviews']),set(ids))
        self.assertEqual(set(draft['remaining']),set(ids))
        self.assertEqual(draft['reviews'][ids[0]]['comment'],'Observation before decision')
        self.assertEqual(draft['reviews'][ids[0]]['reviewer'],'Expert')
        self.assertIsNone(draft['reviews'][ids[1]]['decision'])
        self.assertEqual(project.progress['revision'],revision)
        self.assertEqual(draft['comparisons'],manifest['pairs'])
        with self.assertRaises(ValueError):validate_results(manifest,draft)
        project.save({'revision':revision,'pair':ids[0],'decision':'partial','comment':'Variant','pair_reviewer':'Expert'})
        self.assertIn(ids[0],project.results(allow_incomplete=True)['remaining'])
        for identity in ids:
            project.save({'revision':project.progress['revision'],'pair':identity,'decision':'yes','pair_reviewer':'Expert'})
        self.assertEqual(project.results(allow_incomplete=True)['schema'],'signcorra-expert-results-v1')
        self.assertTrue(project.results(allow_incomplete=True)['final'])

    def test_drawer_state_survives_reopen_without_annotation_revisions(self):
        self.build();project=ReviewProject(self.output/'project/project.json')
        self.assertEqual(project.view_settings(),{})
        project.view_settings({'tools_open':True,'batch_progress_open':True})
        reopened=ReviewProject(project.path)
        self.assertTrue(reopened.view_settings()['tools_open'])
        self.assertTrue(reopened.view_settings()['batch_progress_open'])
        self.assertEqual(project.progress['revision'],0)
        self.assertFalse(project.progress_path.exists())
        for settings in ({'tools_open':'false'},{'password':'secret'}):
            with self.assertRaises(ValueError):project.view_settings(settings)
        self.assertTrue(project.view_settings()['tools_open'])

    def test_existing_output_and_second_writer_are_protected(self):
        self.build()
        with self.assertRaises(FileExistsError):
            self.build()
        path = self.output/'project/runtime.lock'
        with FileLock(path):
            with self.assertRaisesRegex(RuntimeError, 'already.*open'):
                with FileLock(path):
                    pass
