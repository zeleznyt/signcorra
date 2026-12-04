"""Synthetic evidence export: exact provenance, scopes and failure atomicity."""
import copy
import csv
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from scripts.export_decisions import export


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.inputs = self.root / 'decisions'
        self.inputs.mkdir()
        self.catalog = self.root / 'catalog.json'
        self.catalog.write_bytes(b'{"synthetic":true}')
        self.hash = hashlib.sha256(self.catalog.read_bytes()).hexdigest()
        self.output = self.root / 'evidence.csv'
        self.item = dict(clip_id='source01::x', reviewed=True, reviewer='Reviewer A', reviewed_at='2026-01-01T00:00:00Z',
            flags=['uncertain'], notes='A comma, newline\nand Unicode: α', translation_raw=['alpha', 'α'],
            matching_mode='whole_item_v1', reference_scope='one_per_signer_v1', needs_adjudication=True,
            displayed_reference_ids=['source02::a', 'source03::b'], reference_judgements=[
                dict(clip_id='source02::a',resource='source02',label='source02::entry',speaker='A',judgement='match'),
                dict(clip_id='source03::b',resource='source03',label='source03::entry',speaker='B',judgement='partial_match')])
        self.data = dict(schema='signcorra-decisions-v1',batch='0001',revision=111,catalog_sha256=self.hash,decisions=[self.item])
        self.write()

    def write(self, name='0001.json', data=None):
        (self.inputs / name).write_text(json.dumps(data or self.data), encoding='utf-8')

    def rows(self):
        with self.output.open(encoding='utf-8', newline='') as stream:
            return list(csv.DictReader(stream))

    def test_exact_evidence_and_provenance_no_history_duplicates(self):
        (self.inputs / 'history').mkdir()
        (self.inputs / 'history/old.json').write_text('invalid')
        export(self.inputs, self.output, catalog=self.catalog)
        rows = self.rows()
        self.assertEqual([r['judgement'] for r in rows], ['match', 'partial_match'])
        self.assertEqual([r['reference_id'] for r in rows], ['source02::a', 'source03::b'])
        self.assertEqual(rows[0]['notes'], self.item['notes'])
        self.assertEqual(json.loads(rows[0]['source_labels_json']), ['alpha', 'α'])
        self.assertEqual(rows[0]['snapshot_sha256'], hashlib.sha256((self.inputs/'0001.json').read_bytes()).hexdigest())
        self.assertEqual(rows[0]['revision'], '111')
        self.assertEqual(rows[0]['reviewer'], 'Reviewer A')
        self.assertEqual(rows[1]['reference_scope'], 'one_per_signer_v1')
        self.assertEqual(rows[1]['needs_adjudication'], 'True')

    def test_old_partial_group_marker_exports_as_confirmed_outcome(self):
        self.item.update(flags=['partial_group'], accepted_groups=['source02::entry'],
                         partial_matches={'video_numbers': [], 'references': []}, needs_adjudication=True)
        self.item['reference_judgements'][1]['judgement'] = 'not_matched'
        self.write()
        before = (self.inputs/'0001.json').read_bytes()
        export(self.inputs, self.output)
        rows = self.rows()
        self.assertEqual(rows[0]['confirmed_outcomes'], 'some_signers_match')
        self.assertEqual(rows[0]['flags'], '')
        self.assertEqual(rows[0]['needs_adjudication'], 'False')
        self.assertEqual(rows[1]['judgement'], 'not_matched')
        self.assertEqual((self.inputs/'0001.json').read_bytes(), before)

    def test_drafts_opt_in_and_no_reference_coverage(self):
        self.item.update(reviewed=False, reference_judgements=[], displayed_reference_ids=[])
        self.write()
        export(self.inputs, self.output)
        self.assertEqual(self.rows(), [])
        second = self.root/'drafts.csv'
        export(self.inputs, second, include_drafts=True)
        with second.open() as stream:
            self.assertEqual(next(csv.DictReader(stream))['judgement'], 'no_reference')

    def test_invalid_later_input_leaves_no_partial_output(self):
        (self.inputs/'0002.json').write_text('{')
        with self.assertRaises(ValueError):export(self.inputs, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob('.evidence.csv.*')), [])

    def test_mixed_catalog_and_duplicate_batches_refused(self):
        other = copy.deepcopy(self.data)
        other.update(batch='0002',catalog_sha256='f'*64)
        self.write('0002.json', other)
        with self.assertRaisesRegex(ValueError,'Catalog mismatch'):export(self.inputs,self.output)
        self.write('0002.json', self.data)
        with self.assertRaisesRegex(ValueError,'Duplicate'):export(self.inputs,self.output)

    def test_catalog_mismatch_and_existing_output_refused(self):
        self.catalog.write_text('{}')
        with self.assertRaisesRegex(ValueError,'Catalog mismatch'):export(self.inputs,self.output,catalog=self.catalog)
        self.output.write_bytes(b'preserve')
        with self.assertRaises(FileExistsError):export(self.inputs,self.output)
        self.assertEqual(self.output.read_bytes(),b'preserve')

    def test_missing_input_refused(self):
        with self.assertRaisesRegex(ValueError,'No current'):export(self.root/'missing',self.output)
