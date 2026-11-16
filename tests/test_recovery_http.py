"""Real loopback HTTP roundtrip: upload/preview/commit and independent editors."""
import copy
import http.client
import json
import threading
import unittest
import server
import test_recovery


class RecoveryHTTPTests(unittest.TestCase):
    def setUp(self):
        test_recovery.RecoveryTests.setUp(self)
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.http.app = self.app
        self.worker = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.worker.start()

    def tearDown(self):
        self.http.shutdown(); self.worker.join(); self.http.server_close()
        test_recovery.RecoveryTests.tearDown(self)

    def draft(self, text):
        return test_recovery.RecoveryTests.draft(self, text)

    def post(self, path, data):
        connection = http.client.HTTPConnection(*self.http.server_address)
        connection.request('POST', path, json.dumps(data), {'Content-Type': 'application/json',
            'Origin': 'http://127.0.0.1:'+str(self.http.server_port)})
        response = connection.getresponse()
        result = json.loads(response.read())
        status = response.status
        connection.close()
        return status, result

    def test_upload_preview_and_atomic_commit_over_http(self):
        body = {'catalog_sha256': self.app.catalog_hash, 'revision': 0, 'reviewer': 'Backup author', 'batch': '0001',
                'schema': 'SignCorra-pending-browser-backup-v2', 'states': {'example': self.draft('backup')}}
        status, preview = self.post('/api/recovery/preview', {'backup_text': json.dumps(body), 'reviewer': 'Reviewer'})
        self.assertEqual(status, 200)
        self.assertEqual(self.app.payload('0001')['revision'], 0)
        status, committed = self.post('/api/recovery/commit', {'token': preview['token'], 'reviewer': 'Reviewer'})
        self.assertEqual(status, 200)
        self.assertEqual(committed['states']['example']['notes'], 'backup')
        self.assertEqual(committed['event']['type'], 'backup_restore')

    def test_independent_requests_merge_and_conflicts_preserve_server(self):
        def request(clip,text):
            return {'merge': True, 'catalog_sha256': self.app.catalog_hash, 'revision': 0, 'reviewer': text,
                    'states': {clip:self.draft(text)}, 'base_revisions':{clip:0}}
        self.assertEqual(self.post('/api/state/0001', request('example','A'))[0], 200)
        status, second = self.post('/api/state/0001', request('other','B'))
        self.assertEqual(status, 200)
        self.assertEqual(second['states']['example']['notes'], 'A')
        status, conflicted = self.post('/api/state/0001', request('example','C'))
        self.assertEqual(status, 200)
        self.assertEqual(conflicted['conflicts'], ['example'])
        self.assertEqual(conflicted['states']['example']['notes'], 'A')
        self.assertTrue(conflicted['recovery_upload'])

    def test_simultaneous_clients_cannot_drop_each_others_clips(self):
        barrier = threading.Barrier(2)
        replies = []
        def edit(clip,actor):
            state = dict(self.draft(actor), edited_by=actor, edited_at='test')
            barrier.wait()
            replies.append(self.post('/api/state/0001', {'merge':True,'catalog_sha256':self.app.catalog_hash,
                'revision':0,'reviewer':actor,'states':{clip:state},'base_revisions':{clip:0}}))
        threads=[threading.Thread(target=edit,args=('example','A')),threading.Thread(target=edit,args=('other','B'))]
        for thread in threads:thread.start()
        for thread in threads:thread.join()
        self.assertEqual([status for status,_ in replies],[200,200])
        saved=self.app.payload('0001')
        self.assertEqual(saved['states']['example']['notes'],'A')
        self.assertEqual(saved['states']['other']['notes'],'B')
        self.assertEqual({row['clip_id']:row['reviewer'] for row in saved['decisions']},{'example':'A','other':'B'})

    def test_invalid_json_body_and_stale_preview_are_explicit(self):
        self.assertEqual(self.post('/api/recovery/preview', [])[0], 400)
        body={'catalog_sha256':self.app.catalog_hash,'revision':0,'batch':'0001','states':{'example':self.draft('backup')}}
        _, preview=self.post('/api/recovery/preview',{'backup_text':json.dumps(body)})
        self.app.save('0001', {'merge':True,'catalog_sha256':self.app.catalog_hash,'revision':0,'reviewer':'A',
            'states':{'other':self.draft('new')},'base_revisions':{'other':0}})
        status,value=self.post('/api/recovery/commit',{'token':preview['token'],'reviewer':'Reviewer'})
        self.assertEqual(status,409);self.assertEqual(value['kind'],'preview_stale')
