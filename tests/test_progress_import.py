"""Conservative full-project snapshot restore; originals and scope stay frozen."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from portable import ReviewProject,build_review,build_matching
from progress_import import ProgressImport
from test_portable import fixture


class ProgressImportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);catalog,payloads,provider=fixture(self.root)
        self.manifest=build_review(catalog,payloads,provider,self.root/'review')
        self.project=ReviewProject(self.root/'review/project/project.json');self.importer=ProgressImport(self.project)
        self.ids=list(self.project.pairs)

    def save(self,key,decision,comment='',name='Original expert'):
        return self.project.save({'revision':self.project.progress['revision'],'pair':key,'decision':decision,'comment':comment,'pair_reviewer':name})

    def preview(self,value):
        return self.importer.preview({'progress_text':json.dumps(value),'reviewer':'Coordinator'})

    def commit(self,plan,resolutions=None):
        return self.importer.commit({'token':plan['token'],'resolutions':resolutions or {},'reviewer':'Coordinator'})

    def test_partial_roundtrip_preserves_comments_attribution_pending_and_preferences(self):
        self.save(self.ids[0],'yes','Original observation')
        exported=self.project.results(allow_incomplete=True)
        original=copy.deepcopy(exported['reviews'][self.ids[0]])
        self.save(self.ids[0],None)
        self.project.save({'revision':self.project.progress['revision'],'preferences':{'reviewer':'Local name','speed':.5,'mode':'advanced'}})
        plan=self.preview(exported)
        self.assertEqual(plan['rows'][0]['action'],'restore')
        self.assertEqual(self.project.progress['reviews'][self.ids[0]]['decision'],None)
        revision=self.project.progress['revision'];self.commit(plan)
        self.assertEqual(self.project.progress['revision'],revision+1)
        self.assertEqual(self.project.progress['reviews'][self.ids[0]],original)
        self.assertNotIn(self.ids[1],self.project.progress['reviews'])
        self.assertEqual(self.project.progress['preferences']['reviewer'],'Local name')
        self.assertEqual(self.project.progress['preferences']['speed'],.5)
        self.assertTrue(self.commit(plan)['already_applied'])
        raw=self.importer.folder/'uploads'/(plan['upload_sha256']+'.json')
        self.assertEqual(raw.read_text(),json.dumps(exported))

    def test_blank_import_does_not_erase_saved_answer_without_explicit_choice(self):
        empty=self.project.results(allow_incomplete=True)
        self.save(self.ids[0],'no','Current observation')
        plan=self.preview(empty)
        self.assertEqual(plan['rows'][0]['action'],'keep')
        before=copy.deepcopy(self.project.progress);self.commit(plan)
        self.assertEqual(self.project.progress,before)
        plan=self.preview(empty)
        self.commit(plan,{'pair:'+self.ids[0]:'incoming'})
        self.assertIsNone(self.project.progress['reviews'][self.ids[0]]['decision'])

    def test_conflict_requires_explicit_choice_defer_and_stale_preview(self):
        self.save(self.ids[0],'yes','Incoming')
        incoming=self.project.results(allow_incomplete=True)
        self.save(self.ids[0],'no','Saved')
        plan=self.preview(incoming);self.assertEqual(plan['rows'][0]['action'],'conflict')
        before=copy.deepcopy(self.project.progress)
        with self.assertRaises(ValueError):self.commit(plan)
        self.assertEqual(self.project.progress,before)
        result=self.commit(plan,{'pair:'+self.ids[0]:'defer'})
        self.assertEqual(result['deferred'],['pair:'+self.ids[0]])
        self.assertEqual(self.project.progress,before)
        plan=self.preview(incoming)
        self.project.save({'revision':self.project.progress['revision'],'preferences':{'speed':.75}})
        self.assertTrue(self.commit(plan,{'pair:'+self.ids[0]:'incoming'})['stale_preview'])
        self.assertEqual(self.project.progress['reviews'][self.ids[0]]['comment'],'Saved')
        refreshed=self.importer.preview({'upload_sha256':plan['upload_sha256'],'reviewer':'Coordinator'})
        self.commit(refreshed,{'pair:'+self.ids[0]:'incoming'})
        self.assertEqual(self.project.progress['reviews'][self.ids[0]]['comment'],'Incoming')

    def test_bad_scope_mapping_counts_attribution_and_late_record_never_write(self):
        exported=self.project.results(allow_incomplete=True)
        cases=[]
        for field,value in [('project_id','f'*64),('catalog_sha256','f'*64),('remaining',[[]]),('total',99)]:
            record=copy.deepcopy(exported);record[field]=value;cases.append(record)
        record=copy.deepcopy(exported);record['comparisons'][0]['number']=99;cases.append(record)
        record=copy.deepcopy(exported);record['reviews'][self.ids[-1]]={'decision':'yes','comment':'bad','reviewer':'','reviewed_at':'time'};cases.append(record)
        record=copy.deepcopy(exported);record['sources'][next(iter(record['sources']))]['comment']='Changed expert baseline';cases.append(record)
        for record in cases:
            with self.subTest(record=record):
                with self.assertRaises((ValueError,KeyError)):self.preview(record)
                self.assertEqual(self.project.progress['revision'],0)
        self.assertFalse(self.importer.folder.exists())

    def test_final_results_restore_and_empty_record_never_reattributes_same_content(self):
        for key in self.ids:self.save(key,'yes','Comment')
        exported=self.project.results()
        plan=self.preview(exported);self.commit(plan)
        self.assertEqual(self.project.progress['reviews'][self.ids[0]]['reviewer'],'Original expert')
        self.save(self.ids[0],'no','Changed')
        plan=self.preview(exported);self.commit(plan,{'pair:'+self.ids[0]:'incoming'})
        self.assertEqual(self.project.progress['reviews'][self.ids[0]],exported['reviews'][self.ids[0]])

    def test_matching_source_notes_flags_timestamp_and_pair_restore_one_revision(self):
        catalog,payloads,provider=fixture(self.root)
        build_matching(catalog,payloads,provider,self.root/'matching',debug_only=True)
        p=ReviewProject(self.root/'matching/project/project.json');tool=ProgressImport(p)
        p.save({'revision':0,'source':'source01::x','source_comment':'Imported source note','source_flags':['uncertain'],'source_reviewer':'Source expert','source_updated_at':'2026-01-02T03:04:05Z'})
        # Make one comparison pending, so this is the progress-export format.
        first=next(iter(p.pairs));p.save({'revision':1,'pair':first,'decision':None,'comment':'Pending note','pair_reviewer':'Pair expert'})
        exported=p.results(allow_incomplete=True)
        p.save({'revision':2,'source':'source01::x','source_comment':'Saved source note','source_flags':['unusable'],'source_reviewer':'Local editor'})
        plan=tool.preview({'progress_text':json.dumps(exported),'reviewer':'Coordinator'})
        choices={row['key']:'incoming' for row in plan['rows'] if row['action']=='conflict'}
        before=p.progress['revision'];tool.commit({'token':plan['token'],'resolutions':choices,'reviewer':'Coordinator'})
        self.assertEqual(p.progress['revision'],before+1)
        restored=p.source_state('source01::x')
        self.assertEqual(restored['comment'],'Imported source note')
        self.assertEqual(restored['reviewer'],'Source expert')
        self.assertEqual(restored['updated_at'],'2026-01-02T03:04:05Z')
        self.assertIn('uncertain',restored['flags'])
        self.assertNotIn('unusable',restored['flags'])
