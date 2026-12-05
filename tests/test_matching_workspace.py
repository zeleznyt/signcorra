"""Exact-scope bridge between original matching UI and portable pair records."""
import copy
import unittest
from matching_workspace import PreparedMatching
from portable import ReviewProject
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

    def test_stale_revision_and_other_project_are_rejected(self):
        request=self.request(self.adapter.payload('0001')['states'])
        self.project.save({'revision':0,'preferences':{'reviewer':'Expert'}})
        with self.assertRaisesRegex(ValueError,'Another tab'):self.adapter.save('0001',request)
        request=self.request({})
        request['catalog_sha256']='other'
        with self.assertRaisesRegex(ValueError,'different project'):self.adapter.save('0001',request)
