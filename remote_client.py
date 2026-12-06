"""Personal remote-view preferences and unsent drafts; not accepted annotations.

Each deployment has a hash-named local directory independent of loopback port.
Per-tab sequence tombstones reject late checkpoints after a save acknowledgement.
Restoring a draft is explicit through the normal server preview/conflict workflow.
Catalog identity remains in each draft, never rewritten on reconnect. These files
contain annotations/comments and belong in private user state, never a service
bundle. Passwords and private keys are never accepted here.
"""
import hashlib
import json
import re
import threading
from pathlib import Path
from portable import atomic,now


class RemoteClient:
    def __init__(self,state_dir):self.root=Path(state_dir)/'remote-client';self.lock=threading.RLock()

    def folder(self,profile):return self.root/hashlib.sha256(profile.encode()).hexdigest()

    def preferences(self,profile,value=None):
        path=self.folder(profile)/'preferences.json'
        with self.lock:
            old=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            if value is not None:
                allowed={'reviewer','batch','source','speed','loop','mode','reference','tools_open','batch_progress_open'}
                if not isinstance(value,dict) or set(value)-allowed:raise ValueError('Invalid remote preferences')
                for key in ('reviewer','batch','source'):
                    if key in value and (not isinstance(value[key],str) or len(value[key])>1000):raise ValueError('Invalid remote preference')
                if 'mode' in value and value['mode'] not in ('simple','advanced'):raise ValueError('Invalid review mode')
                if 'reference' in value and (not isinstance(value['reference'],str) or len(value['reference'])>1000):raise ValueError('Invalid reference position')
                for key in ('tools_open','batch_progress_open'):
                    if key in value and type(value[key]) is not bool:raise ValueError('Invalid panel preference')
                if 'speed' in value and (type(value['speed']) not in (int,float) or value['speed'] not in (.25,.5,.75,1,1.25,1.5,2)):raise ValueError('Invalid playback speed')
                if 'loop' in value and type(value['loop']) is not bool:raise ValueError('Invalid loop preference')
                old.update(value);atomic(path,old)
            return old

    def checkpoint(self,profile,body):
        client=body.get('client');sequence=body.get('sequence');content=body.get('content')
        if not isinstance(client,str) or not re.fullmatch('[A-Za-z0-9_-]{1,120}',client) or type(sequence) is not int or sequence<0:raise ValueError('Invalid remote checkpoint')
        if content is not None and (not isinstance(content,dict) or not isinstance(content.get('states'),dict) or not re.fullmatch('[a-f0-9]{64}',content.get('catalog_sha256',''))):raise ValueError('Invalid remote pending snapshot')
        key=body.get('key')
        if not isinstance(key,str) or len(key)>1000:raise ValueError('Invalid recovery key')
        path=self.folder(profile)/'drafts'/(client+'.json')
        with self.lock:
            previous=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            if sequence<=previous.get('sequence',-1):return previous
            record={'client':client,'sequence':sequence,'key':key,'content':content,'updated_at':now()};atomic(path,record);return record

    def drafts(self,profile):
        with self.lock:
            return [record for path in sorted((self.folder(profile)/'drafts').glob('*.json')) if (record:=json.loads(path.read_text(encoding='utf-8'))).get('content')]

    def clear(self,profile,value):
        path=self.folder(profile)/'drafts'/(str(value.get('client'))+'.json')
        if not isinstance(value.get('client'),str) or not re.fullmatch('[A-Za-z0-9_-]{1,120}',value['client']):raise ValueError('Invalid checkpoint identity')
        with self.lock:
            record=json.loads(path.read_text(encoding='utf-8'))
            if record['sequence']!=value.get('sequence'):raise ValueError('Draft changed; reopen recovery before clearing')
            return self.checkpoint(profile,dict(record,sequence=record['sequence']+1,content=None))
