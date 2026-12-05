"""Exact-scope bridge between original matching UI and portable pair records."""
import copy
import json
import unittest
from matching_workspace import PreparedMatching
from portable import ReviewProject, build_review
import test_portable


class MatchingWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_portable.PortableTests('runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.manifest=self.fixture.build()
        self.project=ReviewProject(self.fixture.output/'project/project.json')
        self.adapter=PreparedMatching(self.project)

    def request(self,states,reviewer='Expert'):
        return {'catalog_sha256':self.manifest['project_id'],'revision':self.project.progress['revision'],
                'states':states,'reviewer':reviewer}

    def test_original_numbers_and_unavailable_baseline_scope(self):
        catalog=self.adapter.catalog('test')
        item=catalog['batches']['0001'][0]
        self.assertEqual([r['number'] for r in item['review_reference_order']],[1,2,3])
        self.assertEqual([r['number'] for r in item['review_reference_order'] if r['available']],[3])
        with self.assertRaises(ValueError):self.adapter.media('reference','source02::a')

    def test_both_modes_share_comments_decisions_and_attribution(self):
        state=self.adapter.payload('0001')['states']['source01::x']
        state.update(matches={'0':'3'},partial_matches='',pair_comments={'3':'Expert observation'})
        self.adapter.save('0001',self.request({'source01::x':state}))
        pair=next(p for p in self.manifest['pairs'] if p['source']=='source01::x')
        result=self.project.progress['reviews'][pair['id']]
        self.assertEqual((result['decision'],result['comment'],result['reviewer']),('yes','Expert observation','Expert'))
        self.project.save({'revision':self.project.progress['revision'],'pair':pair['id'],'decision':'no',
                           'comment':'Changed in Simple','pair_reviewer':'Second expert'})
        saved=self.adapter.payload('0001')['states']['source01::x']
        self.assertEqual(saved['rejected_numbers'],[3])
        self.assertEqual(saved['pair_comments'],{'3':'Changed in Simple'})
        # Merely saving the same source from Advanced preserves pair attribution.
        self.adapter.save('0001',self.request({'source01::x':saved},reviewer='Third expert'))
        self.assertEqual(self.project.progress['reviews'][pair['id']]['reviewer'],'Second expert')

    def test_invalid_later_source_cannot_partially_commit_first_source(self):
        before=copy.deepcopy(self.project.progress)
        states=self.adapter.payload('0001')['states']
        states['source01::x'].update(matches={'0':'3'},partial_matches='')
        states['source01::y'].update(matches={'0':'1'},partial_matches='')
        with self.assertRaises(ValueError):self.adapter.save('0001',self.request(states))
        self.assertEqual(self.project.progress,before)
        self.assertFalse(self.project.progress_path.exists())

    def test_distinct_classes_with_equal_display_labels_keep_separate_rows(self):
        catalog,payloads,provider=test_portable.fixture(self.fixture.root)
        refs=catalog['reference_bank']['source02::alpha']
        catalog['reference_bank']={'source02::v1':[refs[0]],'source02::v2':[refs[2]]}
        catalog['reference_groups']={key:{'resource':'source02','label':'Same label'} for key in catalog['reference_bank']}
        for item in catalog['batches']['0001']:item['candidate_labels']=list(catalog['reference_bank'])
        for state in payloads[0]['states'].values():state.update(matches={},partial_matches='1,2')
        output=self.fixture.root/'distinct-classes'
        manifest=build_review(catalog,payloads,provider,output)
        project=ReviewProject(output/'project/project.json')
        adapted=PreparedMatching(project).catalog('test')
        self.assertEqual(len(adapted['batches']['0001'][0]['candidate_labels']),2)
        self.assertEqual({pair['reference_group'] for pair in manifest['pairs']},{'source02::v1','source02::v2'})

    def test_advanced_backup_preview_restore_and_original_bytes(self):
        payload=self.adapter.payload('0001')
        state=payload['states']['source01::x']
        state.update(matches={'0':'3'},partial_matches='',pair_comments={'3':'Unsent comment'})
        text=json.dumps(dict(payload,states={'source01::x':state},reviewer='Original expert'),indent=4)
        plan=self.adapter.preview({'backup_text':text,'reviewer':'Coordinator'})
        self.assertEqual(self.project.progress['revision'],0)
        self.assertEqual(plan['rows'][0]['action'],'restore')
        raw=self.adapter.recovery_dir/'uploads'/(plan['upload_sha256']+'.json')
        self.assertEqual(raw.read_bytes(),text.encode())
        result=self.adapter.commit({'token':plan['token'],'reviewer':'Coordinator'})
        pair=next(p for p in self.manifest['pairs'] if p['source']=='source01::x')
        restored=self.project.progress['reviews'][pair['id']]
        self.assertEqual((restored['reviewer'],restored['comment']),('Original expert','Unsent comment'))
        self.assertEqual(self.adapter.pending(),[])
        self.assertTrue(self.adapter.commit({'token':plan['token'],'reviewer':'Coordinator'})['already_applied'])
        self.assertEqual(self.project.progress['revision'],result['revision'])

    def test_comment_conflict_and_stale_preview_preserve_work(self):
        pair=next(p for p in self.manifest['pairs'] if p['source']=='source01::x')
        self.project.save({'revision':0,'pair':pair['id'],'decision':'yes','comment':'Original','pair_reviewer':'Expert'})
        incoming=self.adapter.payload('0001')
        incoming['states']['source01::x']['pair_comments']['3']='Draft comment'
        self.project.save({'revision':1,'pair':pair['id'],'decision':'yes','comment':'Saved comment','pair_reviewer':'Expert'})
        plan=self.adapter.preview({'backup_text':json.dumps(dict(incoming,reviewer='Expert')),'reviewer':'Expert'})
        self.assertEqual(plan['rows'][0]['action'],'conflict')
        before=copy.deepcopy(self.project.progress)
        with self.assertRaises(ValueError):self.adapter.commit({'token':plan['token'],'reviewer':'Expert'})
        self.assertEqual(self.project.progress,before)
        self.project.save({'revision':2,'preferences':{'mode':'advanced'}})
        result=self.adapter.commit({'token':plan['token'],'reviewer':'Expert','resolutions':{'source01::x':{'choice':'incoming'}}})
        self.assertTrue(result['stale_preview'])
        self.assertEqual(self.project.progress['reviews'][pair['id']]['comment'],'Saved comment')
        self.assertTrue(self.adapter.pending())

    def test_stale_revision_and_other_project_are_rejected(self):
        request=self.request(self.adapter.payload('0001')['states'])
        self.project.save({'revision':0,'preferences':{'reviewer':'Expert'}})
        with self.assertRaisesRegex(ValueError,'Another tab'):self.adapter.save('0001',request)
        request=self.request({})
        request['catalog_sha256']='other'
        with self.assertRaisesRegex(ValueError,'different project'):self.adapter.save('0001',request)
