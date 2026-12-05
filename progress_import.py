"""Explicit desktop snapshot restore, separate from coordinator adjudication.

Only the currently open immutable project/catalog and exact comparison mapping
are accepted. Progress exports and completed result exports can be restored.
Cross-copy revision numbers are not a trustworthy common ancestor: differing
nonempty evidence always conflicts. Blank incoming evidence defaults to keeping
saved work; choosing imported explicitly can clear it. Preferences never replace
the active user's settings. Source context is immutable for expert assignments.

Original upload bytes, preview, selected resolutions and actor are retained.
All rows validate before one save_many revision. Stale previews never write;
retry after a crash is conservative (refresh/repreview), and successful token
retries are idempotent. Shared study data are never addressed by this module.
"""
import copy
import json
import re
import uuid
from expert_import import _raw_upload
from portable import atomic,now,sha,validate_results

DERIVED={'no_match','partial_group','multiple_labels'}
ISSUES=DERIVED|{'uncertain','unusable','other'}


def actor(value):
    if not isinstance(value,str) or not value.strip() or len(value)>200:raise ValueError('Enter your annotator name')
    return value.strip()


def pair_signature(record):
    record=record or {}
    return {'decision':record.get('decision'),'comment':record.get('comment','')}


def source_signature(record):
    return {'comment':record.get('comment',''),'flags':sorted(set(record.get('flags',[]))-DERIVED)}


def action(saved,incoming):
    if saved==incoming:return 'same'
    empty=lambda value:not any(value.values())
    if empty(saved):return 'restore'
    if empty(incoming):return 'keep'
    return 'conflict'


class ProgressImport:
    def __init__(self,project):
        self.project=project;self.folder=project.path.parent/'progress-imports'

    def validate(self,value,user):
        p=self.project;m=p.manifest
        if not isinstance(value,dict) or value.get('project_id')!=m['project_id'] or value.get('catalog_sha256')!=m['catalog_sha256']:
            raise ValueError('Export belongs to another project or catalog')
        if value.get('schema')=='signcorra-progress-export-v1':
            if value.get('final') is not False or value.get('purpose')!=m.get('purpose','expert') or value.get('comparisons')!=m['pairs']:
                raise ValueError('Progress comparison mapping or purpose changed')
            if bool(value.get('debug_only'))!=bool(m.get('debug_only')):raise ValueError('Debug scope changed')
            if type(value.get('revision')) is not int or value['revision']<0:raise ValueError('Invalid progress revision')
        else:validate_results(m,value)
        records=value.get('reviews')
        if not isinstance(records,dict) or set(records)!=set(p.pairs):raise ValueError('Export must contain exactly this project’s comparisons')
        for identity,record in records.items():
            if not isinstance(record,dict) or set(record)!={'decision','comment','reviewer','reviewed_at'}:raise ValueError('Invalid imported comparison')
            if record.get('decision') not in (None,'yes','no','partial'):raise ValueError('Invalid imported decision')
            if not isinstance(record.get('comment'),str) or not isinstance(record.get('reviewer'),str):raise ValueError('Invalid imported comment or attribution')
            stamp=record.get('reviewed_at')
            if record.get('decision') and (not isinstance(stamp,str) or not stamp):raise ValueError('Imported decision timestamp missing')
            if not record.get('decision') and stamp is not None:raise ValueError('Unanswered comparison has a decision timestamp')
            p._propose(dict(self.pair_edit(identity,record),revision=p.progress['revision']),p.progress)
        if value.get('schema')=='signcorra-progress-export-v1':
            allowed=('yes','no','partial') if m.get('purpose')=='matching' else ('yes','no')
            remaining=[key for key,record in records.items() if record.get('decision') not in allowed]
            listed=value.get('remaining')
            if not isinstance(listed,list) or any(not isinstance(key,str) for key in listed) or len(listed)!=len(set(listed)) or set(listed)!=set(remaining) or type(value.get('total')) is not int or value['total']!=len(p.pairs) or type(value.get('completed')) is not int or value['completed']!=len(p.pairs)-len(remaining):
                raise ValueError('Progress counts or unanswered comparison IDs changed')
        sources=value.get('sources',{})
        if not isinstance(sources,dict) or set(sources)-set(m['baselines']):raise ValueError('Unknown imported source context')
        if value.get('schema')=='signcorra-progress-export-v1' and set(sources)!=set(m['baselines']):raise ValueError('Source context is missing')
        for source,record in sources.items():
            if not isinstance(record,dict) or set(record)-{'comment','flags','reviewer','updated_at'}:raise ValueError('Invalid imported source context')
            if not isinstance(record.get('comment'),str) or len(record['comment'])>10000 or not isinstance(record.get('flags'),list) or any(not isinstance(flag,str) or flag not in ISSUES for flag in record['flags']):raise ValueError('Invalid source comments or issues')
            if not isinstance(record.get('reviewer'),str) or len(record['reviewer'])>200:raise ValueError('Invalid source attribution')
            stamp=record.get('updated_at')
            if stamp is not None and (not isinstance(stamp,str) or not stamp or len(stamp)>100):raise ValueError('Invalid source timestamp')
            if m.get('purpose')!='matching':
                if record!=p.source_state(source):raise ValueError('Expert baseline source context is read-only')
            else:p._propose(dict(self.source_edit(source,record,user),revision=p.progress['revision']),p.progress)
        return value

    @staticmethod
    def pair_edit(identity,record):
        value={'pair':identity,'decision':record['decision'],'comment':record['comment'],'pair_reviewer':record['reviewer']}
        if record.get('reviewed_at') is not None:value['pair_reviewed_at']=record['reviewed_at']
        return value

    @staticmethod
    def source_edit(source,record,user):
        value={'source':source,'source_comment':record['comment'],'source_flags':sorted(set(record['flags'])-DERIVED),'source_reviewer':record['reviewer'] or (user if not source_signature(record)['comment'] and not source_signature(record)['flags'] else '')}
        value['source_updated_at']=record.get('updated_at')
        return value

    def preview(self,request):
        user=actor(request.get('reviewer'))
        text=request.get('progress_text')
        if text is None:
            digest=request.get('upload_sha256','')
            if not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest):raise ValueError('Choose a results or progress JSON file')
            text=(self.folder/'uploads'/(digest+'.json')).read_text(encoding='utf-8')
        if not isinstance(text,str) or len(text.encode('utf-8'))>20000000:raise ValueError('Choose an export JSON smaller than 20 MB')
        value=self.validate(json.loads(text.lstrip('\ufeff')),user)
        p=self.project;rows=[]
        for identity,pair in p.pairs.items():
            saved=copy.deepcopy(p.progress['reviews'].get(identity,{'decision':None,'comment':'','reviewer':'','reviewed_at':None}))
            incoming=value['reviews'][identity]
            rows.append({'key':'pair:'+identity,'kind':'pair','identity':identity,'label':' / '.join(pair['source_labels'])+' → '+pair['reference_label']+' · #'+str(pair['number'])+' · '+str(pair.get('speaker') or 'unknown'),
                         'saved':saved,'incoming':incoming,'action':action(pair_signature(saved),pair_signature(incoming))})
        if p.manifest.get('purpose')=='matching':
            for source,record in value.get('sources',{}).items():
                saved=p.source_state(source)
                rows.append({'key':'source:'+source,'kind':'source','identity':source,'label':'Source comments / issues · '+source,
                             'saved':saved,'incoming':record,'action':action(source_signature(saved),source_signature(record))})
        digest=sha(text.encode('utf-8'));_raw_upload(self.folder/'uploads'/(digest+'.json'),text.encode('utf-8'),0o600)
        token=uuid.uuid4().hex
        plan={'token':token,'project_id':p.manifest['project_id'],'target_revision':p.progress['revision'],
              'upload_sha256':digest,'rows':rows,'status':'preview','created_at':now(),'reviewer':user}
        atomic(self.folder/'previews'/(token+'.json'),plan)
        return plan

    def commit(self,request):
        user=actor(request.get('reviewer'));token=request.get('token','')
        if not isinstance(token,str) or not re.fullmatch('[a-f0-9]{32}',token):raise ValueError('Invalid progress preview')
        path=self.folder/'previews'/(token+'.json');plan=json.loads(path.read_text(encoding='utf-8'))
        p=self.project
        if plan['project_id']!=p.manifest['project_id']:raise ValueError('The active project changed')
        if plan['status']=='applied':return {'already_applied':True,'revision':p.progress['revision'],'deferred':plan['deferred']}
        if p.progress['revision']!=plan['target_revision']:
            return {'stale_preview':True,'kind':'preview_stale','error':'Saved work changed. Refresh the import preview; the original upload is preserved.'}
        choices=request.get('resolutions',{})
        if not isinstance(choices,dict) or set(choices)-{row['key'] for row in plan['rows']}:raise ValueError('Unknown import resolution')
        edits=[];deferred=[];restored=[]
        for row in plan['rows']:
            choice=choices.get(row['key'],'incoming' if row['action']=='restore' else 'saved' if row['action']!='conflict' else '')
            if choice=='defer':deferred.append(row['key']);continue
            if choice=='saved':continue
            if choice!='incoming':raise ValueError('Choose Keep saved, Use imported or Defer for every conflict')
            edits.append(self.pair_edit(row['identity'],row['incoming']) if row['kind']=='pair' else self.source_edit(row['identity'],row['incoming'],user))
            restored.append(row['key'])
        # Validate all rows before one durable revision; local UI settings stay.
        p.save_many(plan['target_revision'],edits)
        plan.update(status='applied',resolved_by=user,resolutions=choices,deferred=deferred,restored=restored,applied_revision=p.progress['revision'],applied_at=now())
        atomic(path,plan)
        return {'revision':p.progress['revision'],'deferred':deferred,'restored':restored}
