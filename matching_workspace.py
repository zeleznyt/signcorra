"""Adapt immutable expert assignments to the original matching page.

The original viewer keeps its source-left/reference-rows-right layout and media
controls. Simple and Advanced write ReviewProject's identical pair records and
single revision history. The adapter does not invent a second annotation file.

Original reference numbers stay fixed: unavailable baseline recordings occupy
metadata-only slots and are never displayed/served/judged. Exact assigned pairs
are the only writable scope. A grouped save validates all pairs before one atomic
history/current revision; unchanged pairs retain attribution. Source notes and
initial annotations are read-only context. This is an expert-assignment adapter,
not permission to broaden a package into a new resource-matching project.
"""
import copy
from collections import defaultdict
from portable import pair_id
from server import numbers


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
                    key=rid+'::'+pair['reference_label']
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
        return {'schema':'signcorra-catalog-v1','title':p.manifest['title'],'review_mode':'expert',
                'sampling':'all','batches':dict(batches),'reference_bank':dict(bank),'reference_groups':groups,
                'resources':resources,'catalog_sha256':p.manifest['project_id'],'app_version':version,
                'capabilities':['clip-merge-v1'],'preferences':copy.deepcopy(p.progress['preferences'])}

    def payload(self, batch):
        # Each committed progress dictionary is immutable; pin one snapshot.
        progress=self.project.progress
        states={}
        for source,pairs in self.by_source.items():
            if pairs[0]['batch']!=batch:continue
            yes=[];no=[];pending=[];comments={}
            for pair in pairs:
                result=progress['reviews'].get(pair['id'],{})
                {'yes':yes,'no':no}.get(result.get('decision'),pending).append(pair['number'])
                comments[str(pair['number'])]=result.get('comment','')
            states[source]={'matching_mode':'whole_item_v1','matches':{'0':', '.join(map(str,yes))},
                'partial_matches':', '.join(map(str,pending)),'rejected_numbers':no,'flags':[],
                'notes':pairs[0].get('source_comment',''),'pair_comments':comments,
                'reference_scope':'all_recordings','reviewed':not pending}
        if not states:raise ValueError('Unknown assignment batch')
        return {'schema':'signcorra-decisions-v1','catalog_sha256':self.project.manifest['project_id'],
                'revision':progress['revision'],'batch':batch,'states':states,'conflicts':[]}

    def save(self,batch,request):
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
            comments=state.get('pair_comments',{})
            if not isinstance(comments,dict) or set(comments)-{str(n) for n in assigned}:
                raise ValueError('Comment is outside assigned reference scope')
            if (full|partial|rejected)-assigned or full&partial or full&rejected or partial&rejected:
                raise ValueError('Selections must be disjoint and inside assigned reference scope')
            for pair in pairs:
                number=pair['number']
                edits.append({'pair':pair['id'],'decision':'yes' if number in full else 'no' if number in rejected else None,
                    'comment':comments.get(str(number),self.project.progress['reviews'].get(pair['id'],{}).get('comment','')),
                    'pair_reviewer':request['reviewer']})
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
