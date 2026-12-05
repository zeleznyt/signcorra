"""Complete local matching datasets, kept distinct from yellow-only assignments."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from portable import build_matching,ReviewProject,validate_results
from matching_workspace import PreparedMatching
from browser_drafts import BrowserDrafts
from test_portable import fixture


class MatchingProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        catalog,payloads,provider=fixture(self.root)
        self.original=copy.deepcopy(payloads)
        self.manifest=build_matching(catalog,payloads,provider,self.root/'debug',title='DEBUG full matching',debug_only=True)
        self.assertEqual(payloads,self.original)
        self.project=ReviewProject(self.root/'debug/project/project.json')
        self.adapter=PreparedMatching(self.project)

    def test_full_scope_initial_comments_partial_and_distinct_export(self):
        self.assertEqual(len(self.manifest['pairs']),4)
        self.assertEqual({p['number'] for p in self.manifest['pairs']},{1,3})
        self.assertEqual(self.project.source_state('source01::x')['comment'],'Original note')
        state=self.adapter.payload('0001')['states']['source01::x']
        self.assertEqual(state['partial_matches'],'3')
        self.assertEqual(state['pending_numbers'],[])
        result=self.project.results()
        self.assertEqual(result['schema'],'signcorra-matching-results-v1')
        self.assertTrue(result['debug_only'])
        self.assertEqual({r['decision'] for r in result['reviews'].values()},{'yes','partial'})
        validate_results(self.manifest,result)
        self.assertEqual(self.project.progress['preferences']['mode'],'advanced')

    def test_source_comment_and_pair_decision_atomic_roundtrip(self):
        state=self.adapter.payload('0001')['states']['source01::x']
        state.update(notes='Source explanation',flags=['uncertain'],matches={},partial_matches='1',rejected_numbers=[3],pair_comments={'1':'Reference observation'})
        self.adapter.save('0001',{'states':{'source01::x':state},'revision':0,'catalog_sha256':self.manifest['project_id'],'reviewer':'Second'})
        loaded=ReviewProject(self.project.path)
        self.assertEqual(loaded.source_state('source01::x')['comment'],'Source explanation')
        self.assertEqual(loaded.source_state('source01::x')['flags'],['uncertain'])
        state=PreparedMatching(loaded).payload('0001')['states']['source01::x']
        self.assertEqual(state['partial_matches'],'1')
        self.assertEqual(state['rejected_numbers'],[3])
        self.assertEqual(state['pair_comments']['1'],'Reference observation')
        self.assertEqual(state['pair_comments'].get('3',''),'')

    def test_automatic_outcomes_follow_saved_simple_decisions(self):
        pairs=[p for p in self.manifest['pairs'] if p['source']=='source01::x']
        for pair in pairs:
            self.project.save({'revision':self.project.progress['revision'],'pair':pair['id'],'decision':'no','comment':'','pair_reviewer':'Tester'})
        state=self.adapter.payload('0001')['states']['source01::x']
        self.assertIn('no_match',state['flags'])
        self.assertIn('no_match',self.project.results()['sources']['source01::x']['flags'])
        self.project.save({'revision':self.project.progress['revision'],'pair':pairs[0]['id'],'decision':'yes','pair_reviewer':'Tester'})
        state=self.adapter.payload('0001')['states']['source01::x']
        self.assertNotIn('no_match',state['flags'])
        self.assertIn('partial_group',state['flags'])

    def test_checkpoint_sequence_tombstone_validation_and_saved_dedup(self):
        store=BrowserDrafts(self.project);pair=self.manifest['pairs'][0]['id']
        edit={'pair':pair,'decision':'no','comment':'Pending','pair_reviewer':'Reviewer'}
        body={'project_id':self.manifest['project_id'],'client_id':'simple-one','sequence':1,'kind':'simple','content':{'edits':{pair:edit}}}
        store.update(body)
        self.assertEqual(len(store.pending()),1)
        with self.assertRaises(ValueError):store.clear('simple-one',0)
        store.update(dict(body,sequence=2,content=None));store.update(body)
        self.assertEqual(store.pending(),[])
        with self.assertRaises(ValueError):store.update(dict(body,project_id='wrong'))
        with self.assertRaises(ValueError):store.update(dict(body,sequence=3,content={'edits':{'bad':{}}}))
        store.update(dict(body,sequence=3))
        self.project.save(dict(edit,revision=0))
        self.assertEqual(store.pending(),[])
        self.assertIsNone(store.get('simple-one')['content'])

    def test_advanced_checkpoint_recovered_with_comments_and_kept_attribution(self):
        store=BrowserDrafts(self.project)
        content=self.adapter.payload('0001');content['reviewer']='Draft reviewer'
        content['states']['source01::x']['notes']='Pending source comment'
        content['states']['source01::x']['pair_comments']['3']='Pending partial observation'
        store.update({'project_id':self.manifest['project_id'],'client_id':'advanced-one','sequence':1,'kind':'advanced','content':content})
        self.assertEqual(len(store.pending('advanced')),1)
        plan=self.adapter.preview({'draft_id':'advanced-one','reviewer':'Coordinator'})
        resolutions={row['clip_id']:{'choice':'incoming'} for row in plan['rows'] if row['action']=='conflict'}
        self.adapter.commit({'token':plan['token'],'reviewer':'Coordinator','resolutions':resolutions})
        self.assertEqual(self.project.source_state('source01::x')['comment'],'Pending source comment')
        self.assertEqual(store.pending(),[])
