"""Adapt frozen prepared projects to the original matching page.

Simple and Advanced share ReviewProject pair records and one revision history.
The manifest purpose fixes scope: expert projects contain only assigned yellow
relationships; matching projects contain every supplied candidate class/signer.
The adapter never expands either scope or edits the original shared annotations.

Original reference numbers stay fixed: unavailable baseline recordings occupy
metadata-only slots and are never displayed/served/judged. Group saves validate
all pair/source edits before one atomic revision. Unchanged evidence retains its
attribution. Source comments/issues are editable only for matching projects;
expert baselines are read-only context. Explicit partial and unanswered references
are separate records, even though both initially look yellow in expert review.
Pending numbers keep an unreviewed relationship from becoming a false decision.
Recovery includes pair comments, pending state and editable source comments/flags.
"""
import copy
import json
import re
import uuid
from collections import defaultdict
from portable import pair_id, atomic, sha, now
from server import numbers
from expert_import import _raw_upload
from browser_drafts import BrowserDrafts


class PreparedMatching:
    def __init__(self, project):
        self.project=project
        self.by_source=defaultdict(list)
        for pair in project.manifest['pairs']:
            order=project.manifest['baselines'][pair['source']]['reference_order']
            if pair['number']>len(order) or order[pair['number']-1]!=pair['reference']:
                raise ValueError('Assignment number does not match the frozen reference order')
            self.by_source[pair['source']].append(pair)

    def catalog(self, version):
        p=self.project
        batches=defaultdict(list);bank=defaultdict(list);groups={};resources={}
        for source,pairs in self.by_source.items():
            first=pairs[0]
            assigned={pair['reference']:pair for pair in pairs}
            order=p.manifest['baselines'][source]['reference_order']
            references=[];candidates=[]
            for number,identity in enumerate(order,1):
                pair=assigned.get(identity)
                if pair:
                    rid=pair.get('reference_resource') or 'reference'
                    key=pair.get('reference_group') or rid+'::'+pair['reference_label']
                    resources[rid]={'name':rid}
                    groups[key]={'resource':rid,'label':pair['reference_label']}
                    record={'clip_id':identity,'number':number,'label':key,'speaker':pair['speaker'],
                            'resource':rid,'available':True}
                    if key not in candidates:candidates.append(key)
                    if not any(r['clip_id']==identity for r in bank[key]):bank[key].append(record)
                else:
                    record={'clip_id':identity,'number':number,'label':'excluded','speaker':'unknown','available':False}
                references.append(record)
            batches[first['batch']].append({'clip_id':source,'translation_raw':first['source_labels'],
                'assigned_label':None,'candidate_labels':candidates,'review_reference_order':references})
        return {'schema':'signcorra-catalog-v1','title':p.manifest['title'],'review_mode':p.manifest.get('purpose','expert'),'desktop_project':True,
                'sampling':'all','batches':dict(batches),'reference_bank':dict(bank),'reference_groups':groups,
                'resources':resources,'catalog_sha256':p.manifest['project_id'],'app_version':version,
                'capabilities':['clip-merge-v1','backup-restore-v1'],'preferences':copy.deepcopy(p.progress['preferences'])}

    def payload(self, batch, progress=None):
        # Each committed progress dictionary is immutable; pin one snapshot.
        progress=progress if progress is not None else self.project.progress
        states={}
        for source,pairs in self.by_source.items():
            if pairs[0]['batch']!=batch:continue
            yes=[];no=[];pending=[];partial=[];comments={};reviews={}
            for pair in pairs:
                result=progress['reviews'].get(pair['id'],{})
                {'yes':yes,'no':no,'partial':partial}.get(result.get('decision'),pending).append(pair['number'])
                comments[str(pair['number'])]=result.get('comment','')
                if result:reviews[str(pair['number'])]=copy.deepcopy(result)
            editable=self.project.manifest.get('purpose')=='matching'
            source_info=self.project.source_state(source,progress)
            flags=list(source_info['flags']) if editable else []
            displayed_partial=partial if editable else partial+pending
            states[source]={'matching_mode':'whole_item_v1','matches':{'0':', '.join(map(str,yes))},
                'partial_matches':', '.join(map(str,displayed_partial)),'pending_numbers':pending,'rejected_numbers':no,'flags':flags,
                'initial_pair_comments':copy.deepcopy(self.project.manifest['baselines'][source]['state'].get('pair_comments',{})) if not editable else {},
                'notes':source_info['comment'],'initial_flags':self.project.manifest['baselines'][source]['state'].get('flags',[]),'source_editable':editable,'source_review':source_info,'pair_comments':comments,'pair_reviews':reviews,
                'reference_scope':'all_recordings','reviewed':not pending and (editable or not partial)}
        if not states:raise ValueError('Unknown assignment batch')
        return {'schema':'signcorra-decisions-v1','catalog_sha256':self.project.manifest['project_id'],
                'revision':progress['revision'],'batch':batch,'states':states,'conflicts':[]}

    def _edits(self,batch,request,preserve=False):
        if request.get('catalog_sha256')!=self.project.manifest['project_id']:
            raise ValueError('This edit belongs to a different project')
        states=request.get('states')
        if not isinstance(states,dict) or not isinstance(request.get('reviewer'),str):
            raise ValueError('Invalid Advanced edit')
        allowed={s:p for s,p in self.by_source.items() if p[0]['batch']==batch}
        if set(states)-set(allowed):raise ValueError('Source is outside this assignment batch')
        edits=[]
        for source,state in states.items():
            if not isinstance(state,dict):raise ValueError('Invalid source edit')
            pairs=allowed[source];maximum=len(self.project.manifest['baselines'][source]['reference_order'])
            full=set()
            if not isinstance(state.get('matches',{}),dict):raise ValueError('Invalid match selections')
            for value in state.get('matches',{}).values():full.update(numbers(value,maximum))
            partial=set(numbers(state.get('partial_matches',''),maximum))
            rejected=state.get('rejected_numbers',[])
            if not isinstance(rejected,list) or any(type(n) is not int for n in rejected):
                raise ValueError('Invalid rejected numbers')
            rejected=set(rejected);assigned={pair['number'] for pair in pairs}
            pending=state.get('pending_numbers',list(partial) if self.project.manifest.get('purpose')!='matching' else [])
            if not isinstance(pending,list) or any(type(n) is not int or n not in assigned for n in pending):raise ValueError('Invalid pending references')
            pending=set(pending)-(full|rejected)
            records=state.get('pair_reviews',{})
            if not isinstance(records,dict):raise ValueError('Invalid pair attribution records')
            comments=state.get('pair_comments',{})
            if not isinstance(comments,dict) or set(comments)-{str(n) for n in assigned}:
                raise ValueError('Comment is outside assigned reference scope')
            if (full|partial|rejected)-assigned or full&partial or full&rejected or partial&rejected:
                raise ValueError('Selections must be disjoint and inside assigned reference scope')
            for pair in pairs:
                number=pair['number']
                choice='yes' if number in full else 'no' if number in rejected else 'partial' if number in partial and number not in pending else None
                comment=comments.get(str(number),self.project.progress['reviews'].get(pair['id'],{}).get('comment',''))
                author=request['reviewer']
                old=records.get(str(number),{}) if preserve else {}
                if not isinstance(old,dict):raise ValueError('Invalid saved pair attribution')
                if old.get('decision')==choice and old.get('comment','')==comment:
                    author=old.get('reviewer') or author
                edit={'pair':pair['id'],'decision':choice,'comment':comment,'pair_reviewer':author}
                if preserve and old.get('decision')==choice and old.get('comment','')==comment and old.get('reviewed_at'):
                    edit['pair_reviewed_at']=old['reviewed_at']
                edits.append(edit)
            if self.project.manifest.get('purpose')=='matching':
                info=state.get('source_review',{}) if preserve else {}
                author=info.get('reviewer') if info.get('comment')==state.get('notes','') and info.get('flags')==state.get('flags',[]) else None
                edits.append({'source':source,'source_comment':state.get('notes',''),
                              'source_flags':state.get('flags',[]),'source_reviewer':author or request['reviewer']})
        return edits

    def save(self,batch,request):
        edits=self._edits(batch,request)
        self.project.save_many(request.get('revision'),edits)
        return self.payload(batch)

    def media(self,kind,identity):
        if kind=='source' and identity in self.by_source:return self.project.media(identity)
        if kind=='reference' and any(p['reference']==identity for p in self.project.manifest['pairs']):
            return self.project.media(identity)
        raise ValueError('Video is outside this assignment')

    def settings(self,value):
        preferences=value.get('preferences',{})
        return self.project.save({'revision':self.project.progress['revision'],'preferences':preferences})

    @property
    def recovery_dir(self):
        return self.project.path.parent/'advanced-recovery'

    def pending(self):
        result=[]
        for path in sorted((self.recovery_dir/'uploads').glob('*.meta.json')):
            value=json.loads(path.read_text(encoding='utf-8'))
            if value.get('status')=='pending':result.append(value)
        for record in BrowserDrafts(self.project).pending('advanced'):
            content=record['content']
            result.append({'draft_id':record['client_id'],'sequence':record['sequence'],'batch':content['batch'],
                           'reviewer':content.get('reviewer',''),'created_at':record['updated_at']})
        return result

    @staticmethod
    def signature(state):
        state=state or {}
        # Comments are semantic evidence; auto completion/flags are presentation.
        return {'full':sorted({n for text in state.get('matches',{}).values() for n in numbers(text,1000000)}),
                'partial':numbers(state.get('partial_matches',''),1000000),
                'rejected':sorted(state.get('rejected_numbers',[])),
                'comments':state.get('pair_comments',{}),'pending':sorted(state.get('pending_numbers',[])),
                'source':{'comment':state.get('notes',''),'flags':sorted(state.get('flags',[]))} if state.get('source_editable') else None}

    def preview(self,request):
        actor=request.get('reviewer','')
        if not isinstance(actor,str) or not actor.strip():raise ValueError('Enter your annotator name')
        text=request.get('backup_text')
        draft=None
        if request.get('draft_id'):
            draft=BrowserDrafts(self.project).get(request['draft_id'])
            if draft.get('kind')!='advanced' or not draft.get('content'):raise ValueError('This checkpoint is no longer pending')
            text=json.dumps(draft['content'],ensure_ascii=False)
        if text is None:
            digest=request.get('upload_sha256','')
            if not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest):raise ValueError('Invalid backup identity')
            text=(self.recovery_dir/'uploads'/(digest+'.json')).read_text(encoding='utf-8')
        if not isinstance(text,str) or len(text.encode('utf-8'))>20000000:raise ValueError('Choose an Advanced backup JSON')
        backup=json.loads(text)
        if not isinstance(backup,dict) or backup.get('catalog_sha256')!=self.project.manifest['project_id']:
            raise ValueError('Backup belongs to a different project')
        author=backup.get('reviewer') or actor
        if not isinstance(author,str) or len(author)>200:raise ValueError('Invalid backup annotator')
        batch=backup.get('batch');incoming=backup.get('states')
        version=backup.get('revision');versions=backup.get('base_revisions',{})
        if type(version) is not int or version<0 or not isinstance(versions,dict):
            raise ValueError('Invalid backup revision')
        # Validate all identities, choices and comments without writing progress.
        for edit in self._edits(batch,dict(backup,reviewer=author),preserve=True):
            self.project._propose(dict(edit,revision=self.project.progress['revision']),self.project.progress)
        current=self.payload(batch);rows=[]
        for clip,state in incoming.items():
            base_revision=versions.get(clip,version)
            if type(base_revision) is not int or base_revision<0:raise ValueError('Invalid clip base revision')
            history=self.project.path.parent/'history'/('{:08d}.json'.format(base_revision))
            base=None
            if base_revision==current['revision']:base=current['states'][clip]
            elif base_revision==0:base=self.payload(batch,{'reviews':copy.deepcopy(self.project.manifest.get('initial_reviews',{})),'revision':0})['states'][clip]
            elif history.is_file():
                progress=json.loads(history.read_text(encoding='utf-8'))
                if progress.get('project_id')==self.project.manifest['project_id']:
                    base=self.payload(batch,progress)['states'][clip]
            local=self.signature(state);remote=self.signature(current['states'][clip])
            original=None if base is None else self.signature(base)
            action='same' if local==remote else 'conflict' if base is None else 'server_only' if local==original else 'restore' if remote==original else 'conflict'
            rows.append({'clip_id':clip,'action':action,'base_available':base is not None,'base':base,
                         'incoming':state,'server':current['states'][clip]})
        digest=sha(text.encode('utf-8'));folder=self.recovery_dir/'uploads'
        _raw_upload(folder/(digest+'.json'),text.encode('utf-8'),0o600)
        atomic(folder/(digest+'.meta.json'),{'sha256':digest,'batch':batch,'reviewer':author,
               'created_at':now(),'status':'pending'})
        token=uuid.uuid4().hex
        result={'token':token,'batch':batch,'upload_sha256':digest,'target_revision':current['revision'],
                'rows':rows,'reviewer':author,'status':'preview'}
        if draft:result['browser_draft']={'client_id':draft['client_id'],'sequence':draft['sequence']}
        atomic(self.recovery_dir/'previews'/(token+'.json'),result)
        return result

    def commit(self,request):
        token=request.get('token','')
        if not isinstance(token,str) or not re.fullmatch('[a-f0-9]{32}',token):raise ValueError('Invalid preview token')
        path=self.recovery_dir/'previews'/(token+'.json')
        if not path.is_file():raise ValueError('Preview missing; upload the backup again')
        plan=json.loads(path.read_text(encoding='utf-8'))
        current=self.payload(plan['batch'])
        if plan['status']=='committed':return dict(current,already_applied=True,deferred=plan['deferred'])
        if current['revision']!=plan['target_revision']:
            return {'stale_preview':True,'kind':'preview_stale','error':'Saved work changed. Refresh the preview before applying; your backup is preserved.'}
        choices=request.get('resolutions',{})
        if not isinstance(choices,dict) or set(choices)-{r['clip_id'] for r in plan['rows']}:raise ValueError('Unknown resolution')
        edits=[];deferred=[];restored=[]
        actor=request.get('reviewer','')
        if not isinstance(actor,str) or not actor.strip():raise ValueError('Enter the resolving annotator name')
        for row in plan['rows']:
            resolution=choices.get(row['clip_id'],{})
            if not isinstance(resolution,dict):raise ValueError('Invalid resolution')
            choice=resolution.get('choice','incoming' if row['action']=='restore' else 'server' if row['action']!='conflict' else '')
            if choice=='defer':deferred.append(row['clip_id'])
            elif choice=='server':pass
            elif choice=='incoming':
                edits.extend(self._edits(plan['batch'],{'catalog_sha256':self.project.manifest['project_id'],
                    'states':{row['clip_id']:row['incoming']},'reviewer':plan['reviewer']},preserve=True))
                restored.append(row['clip_id'])
            else:raise ValueError('Choose saved, backup or defer for each conflict')
        self.project.save_many(current['revision'],edits)
        plan.update(status='committed',deferred=deferred,resolved_by=actor,applied_revision=self.project.progress['revision'])
        atomic(path,plan)
        meta=self.recovery_dir/'uploads'/(plan['upload_sha256']+'.meta.json')
        info=json.loads(meta.read_text(encoding='utf-8'));info['status']='pending' if deferred else 'restored';atomic(meta,info)
        if not deferred and plan.get('browser_draft'):
            try:BrowserDrafts(self.project).clear(plan['browser_draft']['client_id'],plan['browser_draft']['sequence'])
            except ValueError:pass
        return dict(self.payload(plan['batch']),deferred=deferred,restored_clips=restored)
