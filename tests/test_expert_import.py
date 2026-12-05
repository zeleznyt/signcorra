"""Expert results must never change nonassigned green/red judgements."""
import copy
import json
from pathlib import Path
import unittest
import expert_import
from portable import build_review, ReviewProject
import test_server
import server


class ExpertImportTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_server.ReviewTests('runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.app = self.fixture.app
        request = self.fixture.request()
        request['states']['example'].update(matching_mode='whole_item_v1', matches={'0':'1'}, partial_matches='2', reviewed_by='Initial reviewer')
        self.before = self.app.save('0001', request)
        output = self.fixture.root/'expert'
        self.manifest = build_review(self.fixture.catalog, [self.before],
            lambda kind, cid:self.fixture.root/'source/example.mp4', output)
        server.atomic_json(self.app.state_dir/'expert_packages'/self.manifest['project_id']/'project.json', self.manifest)
        project = ReviewProject(output/'project/project.json')
        self.pair = next(iter(project.pairs))
        project.save({'revision':0,'preferences':{'reviewer':'Expert'},'pair':self.pair,'decision':'yes','comment':'Distinctive movement confirmed'})
        self.results = project.results()
        self.text = json.dumps(self.results)

    def preview(self):
        return expert_import.preview(self.app, {'results_text':self.text,'reviewer':'Coordinator'})

    def test_debug_expert_pilot_cannot_enter_production_adjudication(self):
        output=self.fixture.root/'debug-expert'
        manifest=build_review(self.app.catalog,[self.before],lambda kind,cid:self.fixture.root/'source/example.mp4',output,debug_only=True)
        project=ReviewProject(output/'project/project.json')
        for identity in project.pairs:project.save({'revision':project.progress['revision'],'pair':identity,'decision':'yes','pair_reviewer':'Pilot expert'})
        server.atomic_json(self.app.state_dir/'expert_packages'/manifest['project_id']/'project.json',manifest)
        before=(self.app.state_dir/'0001.json').read_bytes()
        with self.assertRaisesRegex(ValueError,'Debug pilot'):
            expert_import.preview(self.app,{'results_text':json.dumps(project.results()),'reviewer':'Coordinator'})
        self.assertEqual((self.app.state_dir/'0001.json').read_bytes(),before)

    def test_scoped_preview_commit_attribution_and_idempotence(self):
        original = (self.app.state_dir/'0001.json').read_bytes()
        plan = self.preview()
        self.assertEqual((self.app.state_dir/'0001.json').read_bytes(),original)
        self.assertEqual(plan['rows'][0]['action'],'ready')
        result = expert_import.commit(self.app, {'token':plan['token'],'reviewer':'Coordinator'})
        self.assertEqual(result['applied'],1)
        state = self.app.payload('0001')['states']['example']
        self.assertEqual(state['matches'],{'0':'1, 2'})
        self.assertEqual(state['partial_matches'],'')
        self.assertEqual(state['reviewed_by'],'Initial reviewer')
        self.assertEqual(state['expert_reviews'][0]['reviewer'],'Expert')
        self.assertEqual(state['expert_reviews'][0]['comment'],'Distinctive movement confirmed')
        self.assertEqual(state.get('notes',''),self.before['states']['example'].get('notes',''))
        again = expert_import.commit(self.app, {'token':plan['token'],'reviewer':'Coordinator'})
        self.assertEqual(result,again)
        plan2 = self.preview()
        self.assertEqual(plan2['rows'][0]['action'],'already_applied')
        revision=self.app.payload('0001')['revision']
        expert_import.commit(self.app, {'token':plan2['token'],'reviewer':'Coordinator'})
        self.assertEqual(self.app.payload('0001')['revision'],revision)
        after=self.app.payload('0001')['decisions'][0]['reference_judgements']
        before=self.before['decisions'][0]['reference_judgements']
        self.assertEqual([r for r in after if r['number']!=2],[r for r in before if r['number']!=2])

    def change(self, **updates):
        state=copy.deepcopy(self.app.payload('0001')['states']['example'])
        state.update(updates)
        rev=self.app.payload('0001')['revision']
        return self.app.save_patch('0001',{'merge':True,'catalog_sha256':self.app.catalog_hash,'revision':rev,
            'reviewer':'Coordinator','states':{'example':state},'base_revisions':{'example':rev}})

    def test_same_pair_conflict_and_unrelated_notes_preserved(self):
        self.change(partial_matches='',rejected_numbers=[2],flags=['partial_group'],notes='New coordinator note')
        plan=self.preview()
        self.assertEqual(plan['rows'][0]['action'],'conflict')
        with self.assertRaises(ValueError):
            expert_import.commit(self.app,{'token':plan['token'],'reviewer':'Coordinator'})
        result=expert_import.commit(self.app,{'token':plan['token'],'reviewer':'Coordinator','choices':{self.pair:'expert'}})
        self.assertEqual(result['applied'],1)
        state=self.app.payload('0001')['states']['example']
        self.assertEqual(state['notes'],'New coordinator note')
        self.assertEqual(state['matches'],{'0':'1, 2'})

    def test_stale_preview_and_unassigned_results_refused(self):
        plan=self.preview()
        self.change(notes='Newer note')
        before=(self.app.state_dir/'0001.json').read_bytes()
        self.assertIsNone(expert_import.commit(self.app,{'token':plan['token'],'reviewer':'Coordinator'}))
        self.assertEqual((self.app.state_dir/'0001.json').read_bytes(),before)
        self.results['reviews']['not-assigned']=copy.deepcopy(self.results['reviews'][self.pair])
        with self.assertRaises(ValueError):
            expert_import.preview(self.app,{'results_text':json.dumps(self.results),'reviewer':'Coordinator'})

    def test_legacy_batch_reviewer_is_not_replaced_by_import_coordinator(self):
        payload=self.app.payload('0001')
        legacy=copy.deepcopy(payload['states'])
        legacy['example'].pop('reviewed_by',None)
        self.app.save('0001',{'revision':payload['revision'],'catalog_sha256':self.app.catalog_hash,
                            'states':legacy,'reviewer':'Legacy initial reviewer'})
        plan=self.preview()
        expert_import.commit(self.app,{'token':plan['token'],'reviewer':'Coordinator'})
        payload=self.app.payload('0001')
        self.assertEqual(payload['states']['example']['reviewed_by'],'Legacy initial reviewer')
        self.assertEqual(payload['decisions'][0]['reviewer'],'Legacy initial reviewer')

    def test_expert_no_leaves_original_green_match_and_records_red(self):
        self.results['reviews'][self.pair]['decision']='no'
        self.text=json.dumps(self.results)
        plan=self.preview()
        expert_import.commit(self.app,{'token':plan['token'],'reviewer':'Coordinator'})
        state=self.app.payload('0001')['states']['example']
        self.assertEqual(state['matches'],{'0':'1'})
        self.assertEqual(state['rejected_numbers'],[2])
        self.assertIn('partial_group',state['flags'])
        self.assertFalse(self.app.payload('0001')['decisions'][0]['needs_adjudication'])
