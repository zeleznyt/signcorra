"""Portable prepared datasets, pair persistence and scoped result validation.

A project assigns exact source/reference pairs. Media names are filesystem-safe
hashes; original namespaced IDs and reference numbers never become filenames or
get renumbered. Only yellow per-video partial selections from reviewed source
items enter an expert package. Matching/negative reference videos are excluded;
source recordings remain necessary comparison context. A reference shared by
several source cases is copied once, but each relationship is judged separately.

Project identity hashes the canonical immutable manifest, including assignment,
baseline states, media SHA-256 values and original catalog identity. Local view
preferences/progress live separately. Expert output contains only permitted pair
IDs, YES/NO decisions, comments and self-reported attribution. No credentials or
machine paths are needed. A final export requires every assigned pair to have a
YES/NO decision. Draft autosaves can contain pending pairs and are not final.

Complete matching projects use build_matching: all visible candidate classes/
signers, optional original evidence, editable source comments/issues, and a
separate matching-results schema allowing partial evidence. Debug projections
carry debug_only and cannot be expert-imported. Initial evidence participates in
project identity; subsequent edits and view settings never rewrite that manifest.

Normal shared-server annotations are never written by the package exporter.
Returned results require a separate explicit, scoped preview/commit operation.
"""
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading

SCHEMA = 'signcorra-review-project-v1'
RESULT_SCHEMA = 'signcorra-expert-results-v1'
MATCHING_RESULT_SCHEMA = 'signcorra-matching-results-v1'


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def sha(value):
    return hashlib.sha256(value).hexdigest()


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.'+path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')+b'\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if os.name != 'nt':
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def pair_id(source, reference):
    return sha(canonical([source, reference]))


def project_id(manifest):
    return sha(canonical({k: v for k, v in manifest.items() if k != 'project_id'}))


def safe_media(root, relative):
    if not isinstance(relative, str) or not relative or '\\' in relative or ':' in relative:
        raise ValueError('Unsafe portable media path')
    parts = Path(relative)
    if parts.is_absolute() or '..' in parts.parts:
        raise ValueError('Media paths must remain inside the project')
    path = (Path(root)/parts).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError('Media path escapes project folder')
    return path


def validate_manifest(manifest):
    if not isinstance(manifest, dict):
        raise ValueError('Choose a SignCorra project.json file')
    if manifest.get('schema') != SCHEMA or manifest.get('project_id') != project_id(manifest):
        raise ValueError('Review project identity is invalid')
    pairs = manifest.get('pairs')
    media = manifest.get('media')
    if not isinstance(pairs, list) or not pairs or not isinstance(media, dict):
        raise ValueError('Project needs assigned comparisons and media')
    seen = set()
    for pair in pairs:
        if not isinstance(pair, dict):
            raise ValueError('Invalid comparison record')
        if pair.get('id') != pair_id(pair.get('source'), pair.get('reference')) or pair['id'] in seen:
            raise ValueError('Duplicate or invalid comparison identity')
        seen.add(pair['id'])
        if pair['source'] not in media or pair['reference'] not in media:
            raise ValueError('Comparison media is missing')
        if type(pair.get('number')) is not int or pair['number'] < 1:
            raise ValueError('Original reference number is required')
    for record in media.values():
        if not isinstance(record, dict):
            raise ValueError('Invalid media record')
        safe_media(Path.cwd(), record['file'])
        if type(record.get('bytes')) is not int or record['bytes'] < 0:
            raise ValueError('Invalid media size')
        digest = record.get('sha256', '')
        if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise ValueError('Invalid media hash')
    return manifest


def build_review(catalog, payloads, media_provider, output, *, title='Expert review', other_issues='error', allow_incomplete=False, debug_only=False):
    """Build from frozen caller-supplied snapshots; media_provider returns MP4s.

    This is also used with synthetic fixtures. It refuses to decide silently
    what to do with item-level issues lacking yellow videos. `separate` records
    such cases for the coordinator, without adding green/red reference media.
    Caller must verify its input snapshots did not change during a real export.
    """
    from server import references, numbers
    if other_issues not in ('error', 'separate'):
        raise ValueError('other_issues must be error or separate')
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    states = {}
    revisions = {}
    catalog_hashes = set()
    for payload in payloads:
        name = payload['batch']
        if name in revisions:
            raise ValueError('Duplicate batch snapshot')
        revisions[name] = payload['revision']
        catalog_hashes.add(payload['catalog_sha256'])
        for clip, state in payload['states'].items():
            if clip in states:
                raise ValueError('Duplicate source state')
            states[clip] = state
    if len(catalog_hashes) != 1:
        raise ValueError('Use one frozen catalog')
    all_items = [(batch, item) for batch, items in catalog['batches'].items() for item in items]
    if set(states)-{item['clip_id'] for _, item in all_items}:
        raise ValueError('Snapshot contains unknown source IDs')
    if not allow_incomplete and any(not states.get(item['clip_id'], {}).get('reviewed') for _, item in all_items):
        raise ValueError('Finish annotation before creating the final expert package')
    sample_numbers = {item['clip_id']: index for items in catalog['batches'].values()
                      for index, item in enumerate(items, 1)}
    pairs = []
    baselines = {}
    separate = []
    wanted = {}
    for batch, item in all_items:
        source = item['clip_id']
        state = states.get(source, {})
        if not state.get('reviewed'):
            continue
        refs = references(catalog, item)
        partial = numbers(state.get('partial_matches', ''), len(refs))
        issues = sorted(set(state.get('flags', [])) - {'no_match', 'partial_group'})
        if issues and not partial:
            separate.append({'source': source, 'batch': batch, 'issues': issues})
        if not partial:
            continue
        baselines[source] = {'batch': batch, 'revision': revisions[batch], 'state': copy.deepcopy(state),
                             'reference_order': [r['clip_id'] for r in refs]}
        wanted[source] = ('source', item)
        for n in partial:
            reference = refs[n-1]
            wanted[reference['clip_id']] = ('reference', reference)
            group = catalog.get('reference_groups', {}).get(reference['label'], {})
            pairs.append({'id': pair_id(source, reference['clip_id']), 'source': source,
                          'reference': reference['clip_id'], 'number': n, 'batch': batch,
                          'sample_number': sample_numbers[source],
                          'source_labels': item['translation_raw'], 'reference_label': group.get('label', reference['label']),
                          'reference_group': reference['label'], 'reference_resource': reference.get('resource', ''), 'speaker': reference.get('speaker', 'unknown'),
                          'source_comment': state.get('notes', '')})
    if separate and other_issues == 'error':
        raise ValueError(str(len(separate))+' source items have issue flags without yellow references; choose separate handling explicitly')
    if not pairs:
        raise ValueError('No reviewed yellow reference selections to export')
    manifest={'schema':SCHEMA,'title':title,'created_at':now(),'catalog_sha256':next(iter(catalog_hashes)),
              'purpose':'expert','debug_only':bool(debug_only),'pairs':pairs,'baselines':baselines,'separate_issues':separate,'default_mode':'simple'}
    return _write_bundle(manifest,wanted,media_provider,output)


def _write_bundle(manifest,wanted,media_provider,output):
    output=Path(output).resolve()
    if output.exists():raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.'+output.name+'-', dir=output.parent))
    try:
        media = {}
        for identity, (kind, record) in wanted.items():
            original = Path(media_provider(kind, identity))
            if not original.is_file():
                raise ValueError('Prepared playback file is missing')
            relative = 'videos/'+('source' if kind == 'source' else 'reference')+'/'+sha(identity.encode())+'.mp4'
            target = stage/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, target)
            digest = sha(target.read_bytes())
            if digest != sha(original.read_bytes()):
                raise ValueError('Media changed during export')
            media[identity] = {'file': relative, 'sha256': digest, 'bytes': target.stat().st_size}
        manifest=dict(manifest,media=media)
        manifest['project_id'] = project_id(manifest)
        atomic(stage/'project/project.json', manifest)
        (stage/'results').mkdir()
        controls='Match, Partial match or No in Advanced mode' if manifest.get('purpose')=='matching' else 'YES or NO'
        (stage/'READ_ME_FIRST.txt').write_text('Open SignCorra.exe on Windows (or the supplied Linux launcher).\nEnter your name, confirm the supplied local data, and review each comparison.\nUse '+controls+', with optional comments. Work saves automatically.\nExport results creates final JSON when complete, or a marked progress snapshot while unfinished. Send final results back. Keep it outside this folder.\nKeep this folder until your coordinator confirms the returned file was imported.\n', encoding='utf-8')
        os.rename(stage, output)
        return manifest
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def build_matching(catalog,payloads,media_provider,output,*,source_ids=None,title='Matching project',seed=True,debug_only=False):
    """Prepare all visible candidate classes/signers, not an expert-only subset.

    Originals are read only. Original numbering, alternatives, class IDs and
    initial source comments/issues remain frozen in baselines. Sampling follows
    the catalog; explicit historical selections outside that sample are retained.
    A debug projection must be marked debug_only and cannot be expert-imported.
    Caller records/verifies snapshot/catalog hashes around a real data copy.
    """
    from server import references,numbers,sampled_references
    snapshots={p['batch']:p for p in payloads}
    hashes={p['catalog_sha256'] for p in payloads}
    if len(hashes)!=1:raise ValueError('Use one frozen catalog')
    items={item['clip_id']:(batch,item) for batch,rows in catalog['batches'].items() for item in rows}
    chosen=list(items) if source_ids is None else list(source_ids)
    if not chosen or len(set(chosen))!=len(chosen) or set(chosen)-set(items):raise ValueError('Choose valid unique source IDs')
    sample_numbers={item['clip_id']:index for rows in catalog['batches'].values()
                    for index,item in enumerate(rows,1)}
    pairs=[];wanted={};baselines={};initial={}
    for source in chosen:
        batch,item=items[source];payload=snapshots.get(batch,{})
        state=copy.deepcopy(payload.get('states',{}).get(source,{}))
        refs=references(catalog,item)
        if not refs:raise ValueError('Selected source has no candidate references')
        full={n for value in state.get('matches',{}).values() for n in numbers(value,len(refs))}
        partial=set(numbers(state.get('partial_matches',''),len(refs)))
        rejected=set(state.get('rejected_numbers',[]))
        selected=refs if catalog.get('sampling')=='all' else sampled_references(refs)
        visible={r['number'] for r in selected}|full|partial|rejected
        baselines[source]={'batch':batch,'revision':payload.get('revision',0),'state':state,
                           'reference_order':[r['clip_id'] for r in refs]}
        wanted[source]=('source',item)
        resolved=next((d for d in payload.get('decisions',[]) if d.get('clip_id')==source),{})
        author=(state.get('reviewed_by') if state.get('reviewed') else state.get('edited_by')) or resolved.get('reviewer') or payload.get('reviewer','')
        stamp=state.get('reviewed_at') or state.get('edited_at') or payload.get('saved_at') or now()
        for ref in refs:
            if ref['number'] not in visible:continue
            group=catalog.get('reference_groups',{}).get(ref['label'],{})
            identity=pair_id(source,ref['clip_id'])
            pair={'id':identity,'source':source,'reference':ref['clip_id'],'number':ref['number'],'batch':batch,
                  'sample_number':sample_numbers[source],
                  'source_labels':item['translation_raw'],'reference_label':group.get('label',ref['label']),
                  'reference_group':ref['label'],'reference_resource':ref.get('resource',''),
                  'speaker':ref.get('speaker','unknown'),'source_comment':state.get('notes','')}
            pairs.append(pair);wanted[ref['clip_id']]=('reference',ref)
            if seed:
                n=ref['number']
                decision='yes' if n in full else 'partial' if n in partial else 'no' if n in rejected or state.get('reviewed') else None
                if decision and not author:raise ValueError('Initial evidence needs its original annotator attribution')
                if decision:
                    initial[identity]={'decision':decision,'comment':state.get('pair_comments',{}).get(str(n),''),
                                       'reviewer':author,'reviewed_at':stamp}
    manifest={'schema':SCHEMA,'purpose':'matching','title':title,'created_at':now(),'catalog_sha256':next(iter(hashes)),
              'pairs':pairs,'baselines':baselines,'initial_reviews':initial,'debug_only':bool(debug_only),
              'separate_issues':[],'default_mode':'advanced'}
    return _write_bundle(manifest,wanted,media_provider,output)


def validate_results(manifest, value):
    validate_manifest(manifest)
    if not isinstance(value, dict):
        raise ValueError('Choose a final expert results JSON file')
    if value.get('schema') != (MATCHING_RESULT_SCHEMA if manifest.get('purpose')=='matching' else RESULT_SCHEMA) or value.get('project_id') != manifest['project_id'] or value.get('catalog_sha256') != manifest['catalog_sha256']:
        raise ValueError('Results belong to a different project/catalog')
    assigned = {p['id']: p for p in manifest['pairs']}
    records = value.get('reviews')
    if value.get('final') is not True or not isinstance(records, dict) or set(records) != set(assigned):
        raise ValueError('Final results must cover exactly the assigned comparisons')
    for identity, review in records.items():
        if not isinstance(review, dict):
            raise ValueError('Invalid expert review record')
        if review.get('decision') not in (('yes','no','partial') if manifest.get('purpose')=='matching' else ('yes','no')):
            raise ValueError('Every comparison needs a decision; expert results require YES or NO')
        if not isinstance(review.get('comment'), str) or len(review['comment']) > 10000:
            raise ValueError('Invalid comment')
        if not isinstance(review.get('reviewer'), str) or not review['reviewer'].strip() or len(review['reviewer']) > 200:
            raise ValueError('Enter an annotator name')
        if not isinstance(review.get('reviewed_at'), str) or not review['reviewed_at']:
            raise ValueError('Review time missing')
    return value


class ReviewProject:
    """One local project; caller holds its process lock for the open lifetime."""
    def __init__(self, manifest_path):
        self.path = Path(manifest_path).resolve()
        self.root = self.path.parent.parent
        self.manifest = validate_manifest(json.loads(self.path.read_text(encoding='utf-8')))
        self.lock = threading.RLock()
        self.pairs = {p['id']: p for p in self.manifest['pairs']}
        self.progress_path = self.path.parent/'progress.json'
        self.verified_media = {}
        for item in self.manifest['media'].values():
            if not safe_media(self.root, item['file']).is_file():
                raise ValueError('A project video is missing; locate the complete project folder')
        self.progress = json.loads(self.progress_path.read_text(encoding='utf-8')) if self.progress_path.exists() else {'project_id': self.manifest['project_id'], 'revision': 0, 'reviews': copy.deepcopy(self.manifest.get('initial_reviews',{})), 'preferences': {'reviewer': '', 'mode': self.manifest.get('default_mode','simple'), 'position': 0, 'speed': 1, 'loop': True}}
        if self.progress.get('project_id') != self.manifest['project_id']:
            raise ValueError('Saved progress belongs to another review project')

    def data(self):
        with self.lock:
            return {'manifest': self.manifest, 'progress': copy.deepcopy(self.progress),
                    'sources':{source:self.source_state(source) for source in self.manifest['baselines']}}

    def _propose(self, request, base):
        if not isinstance(request, dict) or type(request.get('revision')) is not int or not isinstance(request.get('preferences', {}), dict):
            raise ValueError('Invalid save request')
        if request.get('revision') != base['revision']:
            raise ValueError('Another tab saved this project. Reload before continuing; your latest edit was not saved.')
        proposed = copy.deepcopy(base)
        for key, value in request.get('preferences', {}).items():
            if key not in ('reviewer', 'mode', 'position', 'speed', 'loop'):
                raise ValueError('Unknown preference')
            if key == 'reviewer' and (not isinstance(value, str) or len(value) > 200):
                raise ValueError('Invalid annotator name')
            if key == 'mode' and value not in ('simple', 'advanced'):
                raise ValueError('Invalid mode')
            if key == 'position' and (type(value) is not int or not 0 <= value < len(self.pairs)):
                raise ValueError('Invalid position')
            if key == 'speed' and value not in (.5, .75, 1):
                raise ValueError('Invalid playback speed')
            if key == 'loop' and type(value) is not bool:
                raise ValueError('Invalid loop setting')
            proposed['preferences'][key] = value
        if 'pair' in request:
            identity = request['pair']
            if not isinstance(identity, str) or identity not in self.pairs:
                raise ValueError('Comparison is outside this assignment')
            decision = request.get('decision')
            if decision not in (None, 'yes', 'no','partial'):
                raise ValueError('Use Match, Partial match or No')
            comment = request.get('comment', '')
            if not isinstance(comment, str) or len(comment) > 10000:
                raise ValueError('Invalid comment')
            reviewer = request.get('pair_reviewer', proposed['preferences']['reviewer'])
            if not isinstance(reviewer, str) or len(reviewer) > 200:
                raise ValueError('Invalid pair reviewer')
            reviewer = reviewer.strip()
            if decision and not reviewer:
                raise ValueError('Enter your annotator name first')
            timestamp=request.get('pair_reviewed_at')
            if timestamp is not None and (not isinstance(timestamp,str) or not timestamp or len(timestamp)>100):
                raise ValueError('Invalid original review timestamp')
            old = proposed['reviews'].get(identity, {})
            # A view/name preference change never reattributes old reviews.
            same = old.get('decision') == decision and old.get('comment', '') == comment
            proposed['reviews'][identity] = old if same and old else {'decision': decision, 'comment': comment, 'reviewer': reviewer, 'reviewed_at': (timestamp or now()) if decision else None}
        if 'source' in request:
            source=request['source']
            if source not in {p['source'] for p in self.pairs.values()}:raise ValueError('Source is outside this project')
            if self.manifest.get('purpose')!='matching':raise ValueError('Initial expert source comments are read-only')
            previous=self.source_state(source,proposed)
            comment=request.get('source_comment',previous['comment']);flags=request.get('source_flags',previous['flags'])
            allowed={'no_match','partial_group','multiple_labels','uncertain','unusable','other'}
            if not isinstance(comment,str) or len(comment)>10000:raise ValueError('Invalid source comment')
            if not isinstance(flags,list) or any(flag not in allowed for flag in flags):raise ValueError('Invalid source flags')
            manual=lambda values:set(values)-{'no_match','partial_group','multiple_labels'}
            if comment!=previous['comment'] or manual(flags)!=manual(previous['flags']):
                author=request.get('source_reviewer',proposed['preferences']['reviewer'])
                if not isinstance(author,str) or not author.strip() or len(author)>200:raise ValueError('Enter your annotator name')
                stamp=request.get('source_updated_at')
                if stamp is not None and (not isinstance(stamp,str) or not stamp or len(stamp)>100):raise ValueError('Invalid source timestamp')
                proposed.setdefault('sources',{})[source]={'comment':comment,'flags':sorted(manual(flags)),'reviewer':author.strip(),'updated_at':request['source_updated_at'] if 'source_updated_at' in request else now()}
        return proposed

    def source_state(self,source,progress=None):
        progress=self.progress if progress is None else progress
        baseline=self.manifest['baselines'][source]['state']
        default={'comment':baseline.get('notes',''),'flags':baseline.get('flags',[]),
                 'reviewer':baseline.get('reviewed_by') or baseline.get('edited_by',''),'updated_at':baseline.get('reviewed_at')}
        value=copy.deepcopy(progress.get('sources',{}).get(source,default))
        if self.manifest.get('purpose')=='matching':
            # Source outcomes are a projection of exact saved pair choices in
            # either mode. Keep human issue flags and attribution; never mutate
            # the frozen baseline just to refresh derived checkboxes or exports.
            pairs=[pair for pair in self.manifest['pairs'] if pair['source']==source]
            choices={pair['id']:progress['reviews'].get(pair['id'],{}).get('decision') for pair in pairs}
            group=lambda pair:pair.get('reference_group',pair['reference_label'])
            groups={group(pair) for pair in pairs if choices[pair['id']]=='yes'}
            flags=[flag for flag in value['flags'] if flag not in ('partial_group','multiple_labels','no_match')]
            if len(groups)>1:flags.append('multiple_labels')
            if any(group(pair) in groups and choices[pair['id']] not in ('yes','partial') for pair in pairs):flags.append('partial_group')
            if pairs and all(choices[pair['id']]=='no' for pair in pairs):flags.append('no_match')
            value['flags']=flags
        return value

    def _commit(self, proposed):
        if proposed == self.progress:
            return copy.deepcopy(self.progress)
        history = self.path.parent/'history'
        existing = [int(p.stem) for p in history.glob('*.json') if p.stem.isdigit()]
        proposed['revision'] = max([proposed['revision']]+existing)+1
        atomic(history/('{:08d}.json'.format(proposed['revision'])), proposed)
        atomic(self.progress_path, proposed)
        self.progress = proposed
        return copy.deepcopy(proposed)

    def save(self, request):
        with self.lock:
            return self._commit(self._propose(request, self.progress))

    def save_many(self, revision, edits, preferences=None):
        """Validate an Advanced source edit completely before one durable revision.

        Both modes write these same pair records. A bad later comparison must
        never leave an earlier comparison partially committed.
        """
        with self.lock:
            proposed=self._propose({'revision':revision,'preferences':preferences or {}}, self.progress)
            for edit in edits:
                proposed=self._propose(dict(edit,revision=revision),proposed)
            return self._commit(proposed)

    def media(self, identity):
        record = self.manifest['media'][identity]
        path = safe_media(self.root, record['file'])
        st = path.stat()
        stamp = (st.st_size, st.st_mtime_ns)
        if self.verified_media.get(identity) != stamp:
            if st.st_size != record['bytes'] or sha(path.read_bytes()) != record['sha256']:
                raise ValueError('Project video changed; do not review substituted media')
            self.verified_media[identity] = stamp
        return path

    def view_settings(self,settings=None):
        """Project-local presentation state, independent of annotation revisions.

        The desktop's lifetime project lock serializes external writers. Drawer
        changes never invalidate in-flight annotations or change reviewer credit.
        Keeping this file beside the project survives runtime/loopback-port changes.
        """
        with self.lock:
            path=self.path.parent/'view-settings.json'
            value=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            if settings is not None:
                if not isinstance(settings,dict) or set(settings)-{'tools_open','batch_progress_open'} or any(type(v) is not bool for v in settings.values()):
                    raise ValueError('Invalid project view settings')
                value.update(settings);atomic(path,value)
            return value

    def results(self,*,allow_incomplete=False):
        """Export saved evidence; pending work is never invented as a decision.

        Strict final export/import stays unchanged. With allow_incomplete, a
        distinct progress-export schema retains every supplied comparison, source
        context, current comments/attribution, revision and resume preferences.
        It is an auditable snapshot, not an accepted expert adjudication or a
        restore operation. Unsent browser drafts must be recovered/saved first.
        """
        with self.lock:
            value = {'schema': MATCHING_RESULT_SCHEMA if self.manifest.get('purpose')=='matching' else RESULT_SCHEMA, 'project_id': self.manifest['project_id'],
                     'catalog_sha256': self.manifest['catalog_sha256'], 'final': True, 'debug_only':self.manifest.get('debug_only',False),
                     'exported_at': now(), 'reviews': copy.deepcopy(self.progress['reviews'])}
            if self.manifest.get('purpose')=='matching':
                value['sources']={source:self.source_state(source) for source in self.manifest['baselines']}
                value['debug_only']=self.manifest.get('debug_only',False)
            allowed=('yes','no','partial') if self.manifest.get('purpose')=='matching' else ('yes','no')
            remaining=[identity for identity in self.pairs if value['reviews'].get(identity,{}).get('decision') not in allowed]
            if allow_incomplete and remaining:
                value.update(schema='signcorra-progress-export-v1',final=False,
                             purpose=self.manifest.get('purpose','expert'),revision=self.progress['revision'],
                             comparisons=copy.deepcopy(self.manifest['pairs']),
                             preferences=copy.deepcopy(self.progress['preferences']),
                             remaining=remaining,completed=len(self.pairs)-len(remaining),total=len(self.pairs))
                value['reviews']={identity:copy.deepcopy(self.progress['reviews'].get(identity,{'decision':None,'comment':'','reviewer':'','reviewed_at':None})) for identity in self.pairs}
                value['sources']={source:self.source_state(source) for source in self.manifest['baselines']}
                value['debug_only']=self.manifest.get('debug_only',False)
            else:validate_results(self.manifest, value)
            return value
