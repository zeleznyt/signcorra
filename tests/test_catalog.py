"""Synthetic manifests only: default exact matching, namespaces and provenance."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
import catalog


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.project = {'source': 'source01', 'references': ['source02', 'source03'], 'resources': [
            {'id': rid, 'manifest': rid+'.json', 'videos': rid} for rid in ('source01', 'source02', 'source03')]}
        rows = {'source01': [{'id': 'a', 'file': 'a.mp4', 'labels': ['Café', 'other']}],
                'source02': [{'id': 'a', 'file': 'a.avi', 'labels': ['cafe'], 'speaker': 'A'}],
                'source03': [{'id': 'a', 'file': 'a.mp4', 'labels': ['Café'], 'speaker': 'A'}]}
        for rid, records in rows.items():
            (self.root / (rid+'.json')).write_text(json.dumps(records))

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        p = self.root / 'project.json'
        p.write_text(json.dumps(self.project))
        return catalog.build(p)

    def test_exact_default_and_explicit_normalization(self):
        c = self.build()
        item = c['batches']['0001'][0]
        self.assertEqual(item['candidate_labels'], ['source03::Café'])
        self.project['normalization'] = {'casefold': True, 'diacritics': True}
        normalized = self.build()
        self.assertEqual(normalized['batches']['0001'][0]['candidate_labels'], ['source02::cafe', 'source03::Café'])
        self.assertEqual(normalized['batches']['0001'][0]['translation_raw'], ['Café', 'other'])
        self.assertNotEqual(c['provenance']['project_sha256'], normalized['provenance']['project_sha256'])

    def test_resource_namespaces_and_relative_path_safety(self):
        c = self.build()
        self.assertEqual(c['reference_bank']['source03::Café'][0]['clip_id'], 'source03::a')
        self.assertEqual(c['reference_bank']['source02::cafe'][0]['clip_id'], 'source02::a')
        for unsafe in ('../a.mp4', '/a.mp4', 'a\\b.mp4'):
            with self.assertRaises(ValueError):
                catalog.relative_file(unsafe)

    def test_dictionary_reference_alternatives_share_one_video_group(self):
        rows = [{'id': 'a', 'file': 'a.mp4', 'class_id': 'entry01', 'labels': ['Café', 'coffee'], 'speaker': 'A'}]
        (self.root / 'source03.json').write_text(json.dumps(rows))
        c = self.build()
        self.assertEqual(c['batches']['0001'][0]['candidate_labels'], ['source03::entry01'])
        self.assertEqual(len(c['reference_bank']['source03::entry01']), 1)
        self.assertEqual(c['reference_groups']['source03::entry01']['labels'], ['Café', 'coffee'])
        self.project['references'] = ['source03']
        # Repetitions retain supplied aliases within one explicit class.
        rows.append({'id': 'b', 'file': 'b.mp4', 'class_id': 'entry01', 'labels': ['Café'], 'speaker': 'B'})
        (self.root / 'source03.json').write_text(json.dumps(rows))
        self.assertEqual(len(self.build()['reference_bank']['source03::entry01']), 2)
        rows[0].pop('class_id')
        (self.root / 'source03.json').write_text(json.dumps(rows))
        with self.assertRaises(ValueError):
            self.build()

    def test_variant_handling_off_by_default(self):
        self.assertEqual(catalog.lookup_key('a_2', {}), 'a_2')
        self.project['normalization'] = {'unknown': True}
        with self.assertRaises(ValueError):
            self.build()


if __name__ == '__main__':
    unittest.main()
