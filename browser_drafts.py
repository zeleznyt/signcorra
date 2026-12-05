"""Durable unsent checkpoints beside a local project, separate from annotations.

Browser storage is a second copy, not the only recovery mechanism after process
exit or a changed loopback port. Full per-tab snapshots have increasing sequence
numbers. Older in-flight requests cannot resurrect a checkpoint after a newer
save acknowledgement. Clearing retains a sequence tombstone. Recovery requires
an explicit action and checks that a checkpoint did not change during recovery.
"""
import json
import re
from portable import atomic,now


class BrowserDrafts:
    def __init__(self,project):
        self.project=project;self.folder=project.path.parent/'browser-drafts'

    def path(self,client):
        if not isinstance(client,str) or not re.fullmatch('[A-Za-z0-9_-]{1,120}',client):
            raise ValueError('Invalid checkpoint identity')
        return self.folder/(client+'.json')

    def get(self,client):
        path=self.path(client)
        if not path.is_file():raise ValueError('Checkpoint no longer exists')
        return json.loads(path.read_text(encoding='utf-8'))

    def update(self,body):
        if body.get('project_id')!=self.project.manifest['project_id']:raise ValueError('Checkpoint belongs to another project')
        client=body.get('client_id');path=self.path(client);sequence=body.get('sequence')
        if type(sequence) is not int or sequence<0:raise ValueError('Invalid checkpoint sequence')
        kind=body.get('kind')
        if kind not in ('simple','advanced'):raise ValueError('Invalid checkpoint kind')
        content=body.get('content')
        if content is not None:
            if kind=='simple':
                if not isinstance(content,dict) or not isinstance(content.get('edits'),dict):raise ValueError('Invalid pending edits')
                for edit in content['edits'].values():
                    if not isinstance(edit,dict) or bool(edit.get('pair'))==bool(edit.get('source')):raise ValueError('Checkpoint needs one comparison or source per edit')
                    self.project._propose(dict(edit,revision=self.project.progress['revision']),self.project.progress)
            else:
                from matching_workspace import PreparedMatching
                if not isinstance(content,dict):raise ValueError('Invalid Advanced checkpoint')
                adapter=PreparedMatching(self.project)
                for edit in adapter._edits(content.get('batch'),content,preserve=True):
                    self.project._propose(dict(edit,revision=self.project.progress['revision']),self.project.progress)
        with self.project.lock:
            previous=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            if sequence<=previous.get('sequence',-1):return previous
            record={'project_id':body['project_id'],'client_id':client,'sequence':sequence,
                    'kind':kind,'content':content,'updated_at':now()}
            atomic(path,record)
            return record

    def same_as_saved(self,record):
        content=record.get('content')
        if not content:return True
        if record['kind']=='simple':
            for body in content['edits'].values():
                if body.get('pair'):
                    old=self.project.progress['reviews'].get(body['pair'],{})
                    if old.get('decision')!=body.get('decision') or old.get('comment','')!=body.get('comment',''):return False
                elif body.get('source'):
                    old=self.project.source_state(body['source'])
                    if old['comment']!=body.get('source_comment',old['comment']) or sorted(old['flags'])!=sorted(body.get('source_flags',old['flags'])):return False
                else:return False
            return True
        from matching_workspace import PreparedMatching
        adapter=PreparedMatching(self.project)
        current=adapter.payload(content['batch'])['states']
        return all(clip in current and adapter.signature(state)==adapter.signature(current[clip]) for clip,state in content['states'].items())

    def pending(self,kind=None):
        records=[]
        for path in sorted(self.folder.glob('*.json')):
            record=json.loads(path.read_text(encoding='utf-8'))
            if record.get('content') and (kind is None or record.get('kind')==kind):
                if self.same_as_saved(record):
                    try:self.clear(record['client_id'],record['sequence'])
                    except ValueError:pass
                else:records.append(record)
        return records

    def clear(self,client,sequence):
        with self.project.lock:
            record=self.get(client)
            if record['sequence']!=sequence:raise ValueError('Unsent work changed; review its latest checkpoint.')
            record.update(content=None,updated_at=now())
            atomic(self.path(client),record)
