/**
 * SignCorra browser state and interaction contract.
 *
 * The catalog is immutable: full reference numbering stays stable while the
 * displayed subset may sample one recording per resource/class/speaker. Raw
 * original source labels are shown together; whole-item choices do not infer
 * which synonym denotes the selected signed form.
 *
 * states[clip_id] is editable UI evidence. Full selections are stored in the
 * whole-item matches[0] bucket; partial_matches is disjoint, for adjudication.
 * rejected_numbers provides immediate toggle-off feedback. Only reviewed=true
 * counts as completion. Editing evidence clears that marker; marking reviewed
 * records the active browser-local reviewer and timestamp deliberately.
 *
 * Dirty clip generations and their individual base revisions track asynchronous saves. A save
 * response may acknowledge an earlier snapshot while the reviewer continues
 * editing; the save loop sends the next snapshot rather than losing edits.
 * Revision conflicts stop automatic writes. localStorage is a recovery aid,
 * not server state or authentication. Never adopt a batch's last editor as the
 * currently active person, and never silently import browser backup state.
 *
 * Each render replaces videos and invalidates pending playback status through
 * playbackGeneration. Every displayed source/reference preloads paused. Play
 * from start waits for media readiness/seek then starts together, approximately
 * synchronized rather than frame-locked. Item flags never override per-video
 * selection colors. Search normalization is UI-only and cannot change frozen
 * catalog candidates. Search/batch navigation saves pending evidence first.
 */
'use strict';
function parseNumbers(text, maximum) {
  const result = new Set();
  for (const part of text.trim() ? text.trim().split(/[\s,]+/) : []) {
    if (!/^\d+(-\d+)?$/.test(part)) throw Error('Use numbers or ranges, e.g. 1, 3-5.');
    const bounds = part.split('-').map(Number), start = bounds[0], end = bounds[bounds.length - 1];
    if (!(start >= 1 && end >= start && end <= maximum)) throw Error('Video number outside the grid.');
    for (let n = start; n <= end; n++) result.add(n);
  }
  return [...result].sort((a,b) => a-b);
}
function referenceChoices(catalog, item) {
  if(catalog.desktop_project)return item.review_reference_order;
  return item.candidate_labels.flatMap(label => catalog.reference_bank[label].map(ref => ({...ref,label})))
    .map((ref, index) => ({...ref,number:index+1}));
}
function sampledReferences(refs) {
  refs=refs.filter(ref=>ref.available!==false);
  if(typeof catalog!=='undefined' && catalog?.sampling==='all')return refs;
  const seen=new Set();
  return refs.filter(ref=>{const key=JSON.stringify([ref.label,ref.speaker]);if(seen.has(key))return false;seen.add(key);return true;});
}
function completionProblem(item, state, refs, reviewer) {
  if (!reviewer.trim()) return 'Enter your name in the Reviewer field before marking this clip reviewed.';
  const selected = new Set(item.translation_raw.flatMap((_,i) => parseNumbers(state.matches[i] || '', refs.length)));
  const partial=new Set(parseNumbers(state.partial_matches || '',refs.length));
  if([...partial].some(n=>selected.has(n)))return 'A video cannot be both Match and Partial match.';
  const labels = new Set(refs.filter(ref => selected.has(ref.number)).map(ref => ref.label));
  if (!selected.size && !partial.size && !state.flags.some(flag => ['no_match','uncertain','unusable'].includes(flag))) return 'No Reference videos are selected. Toggle matching videos, or choose No matching videos, Uncertain, or Video unusable.';
  if ((selected.size || partial.size) && state.flags.includes('no_match')) return 'Clear the no-match flag when videos are selected.';
  if (labels.size > 1 && !state.flags.includes('multiple_labels')) return 'You selected videos from several Reference classes. Tick Several Reference labels match, or deselect the unintended videos.';
  const displayed=state.reference_scope==='one_per_signer_v1' ? sampledReferences(refs) : refs;
  if ([...labels].some(label => displayed.some(ref => ref.label === label && !selected.has(ref.number) && !partial.has(ref.number))) && !state.flags.includes('partial_group')) return 'Some signer videos match and others are unselected. Confirm “Some signer videos match; others do not”, or finish selecting the matching videos.';
  return '';
}
function needsExpertReview(state) {
  return !!state?.reviewed && (!!(state.partial_matches || '').trim() || (state.flags || []).some(flag=>!['no_match','partial_group'].includes(flag)));
}
function synchronizeSelectionFlags(decision,refs,displayed) {
  // Only selection-derived existing categories are automatic. Never infer a
  // negative review or clear a person's uncertainty/unusable/other issue.
  const selected=new Set(selectionNumbers(decision,refs.length));
  const partial=new Set(parseNumbers(decision.partial_matches || '',refs.length));
  const labels=new Set(refs.filter(ref=>selected.has(ref.number)).map(ref=>ref.label));
  const subset=[...labels].some(label=>displayed.some(ref=>ref.label===label && !selected.has(ref.number) && !partial.has(ref.number)));
  const flags=(decision.flags || []).filter(flag=>!['partial_group','multiple_labels'].includes(flag));
  if(labels.size>1)flags.push('multiple_labels');
  if(subset)flags.push('partial_group');
  decision.flags=selected.size || partial.size?flags.filter(flag=>flag!=='no_match'):flags;
}
function reviewStatus(state) {
  if(!state?.reviewed)return 'pending';
  // Source-clip color answers whether any exact recording is a full match.
  // Expert-review counts are independent: green must not hide unresolved issues.
  if(Object.values(state.matches || {}).some(value=>value.trim()))return 'matched';
  if(needsExpertReview(state))return 'flagged';
  if((state.flags || []).includes('no_match'))return 'rejected';
  return 'matched';
}
function reviewMarker(state) {
  const status=reviewStatus(state);
  if(status==='matched')return needsExpertReview(state) || (state.flags || []).includes('partial_group')?'~':'✓';
  return status==='flagged'?'⚑':status==='rejected'?'×':'';
}
function batchStatus(completed,total) {
  return completed===total && total>0 ? 'complete' : completed>0 ? 'partial' : 'pending';
}
function selectionNumbers(state,maximum) {
  return [...new Set(Object.values(state.matches || {}).flatMap(value=>parseNumbers(value,maximum)))].sort((a,b)=>a-b);
}
function searchKey(value) {
  return value.normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase().replace(/[_ .-]+/g,' ').trim();
}
function searchItems(catalog,query) {
  const key=searchKey(query);if(!key)return [];
  return Object.entries(catalog.batches).flatMap(([batch,items])=>items.map((item,index)=>({batch,item,index})))
    .filter(({item})=>[item.clip_id,...item.translation_raw,...item.candidate_labels.flatMap(key=>[key,catalog.reference_groups?.[key]?.label || '',...(catalog.reference_groups?.[key]?.labels || [])])].some(value=>searchKey(value).includes(key)));
}
function warningDuration(text) {
  const words=text.trim().split(/\s+/).filter(Boolean).length;
  if(words<=12 && text.length<=100)return 1500;
  return Math.min(30000,Math.max(4000,1000+words*300,text.length*25));
}
function conflictMessage() {
  return 'This batch changed in another tab or by another reviewer. Your latest edits were not saved. Download batch backup before refreshing, then reload to see the saved version. Changes are not merged automatically. Work on separate batches to avoid conflicts.';
}
// Browser application. Server state is authoritative; browser storage is only a recovery backup.
const $ = id => document.getElementById(id);
const OUTCOME_LABELS = {no_match:'No matching videos',partial_group:'Some signer videos match; others do not'};
const FLAG_LABELS = {multiple_labels:'Several Reference labels match',uncertain:'Uncertain / needs adjudication',
  unusable:'Video unusable',other:'Other issue (describe in notes)'};
// The active annotator belongs to this browser, not to a batch's last editor.
// Never infer the current user's identity from shared annotation files.
function transportURL(path){return (window.SIGNCORRA_WORKSPACE || window.SIGNCORRA_TRANSPORT)?.url(path) || path;}
function personalNamespace(){return typeof window!=='undefined'?(window.SIGNCORRA_WORKSPACE?.id || window.SIGNCORRA_TRANSPORT?.profile || ''):'';}
function recoveryCatalogKey(){return catalog.catalog_sha256+(window.SIGNCORRA_TRANSPORT?'-remote-'+window.SIGNCORRA_TRANSPORT.profile:'');}
function loadReviewerPreference() {
  try{return localStorage.getItem(personalNamespace()?'signcorra-active-reviewer-'+personalNamespace():'signcorra-active-reviewer') || '';}catch(_){return '';}
}
function persistReviewerPreference(name) {
  try{localStorage.setItem(personalNamespace()?'signcorra-active-reviewer-'+personalNamespace():'signcorra-active-reviewer',name);}catch(_){/* In-memory identity still survives batch navigation. */}
}
let catalog, batch, items, states = {}, reviewer = loadReviewerPreference(), revision = 0, current = 0, active = 0;
const batchProgress = {};
const clipStatuses = {};
const clipMarkers = {};
let playbackGeneration = 0;
let generation = 0, savedGeneration = 0, saving = null, timer, conflict = false;
let dirtyClips={},clipBases={},blockedClips=new Set(),retryTimer,retryDelay=1000;
const pageId=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
let restoreContext=null;
let workId=pageId,recoveryStorageOK=true;
let warningTimer;
function tell(text,error=false) {
  $('status').textContent=text;$('status').classList.toggle('error',error);
  if(error){const overlay=$('warning-overlay');$('warning-message').textContent=text;overlay.classList.remove('visible');void overlay.offsetWidth;overlay.classList.add('visible');clearTimeout(warningTimer);warningTimer=setTimeout(()=>overlay.classList.remove('visible'),warningDuration(text));}
}
function dismissWarning() {clearTimeout(warningTimer);$('warning-overlay').classList.remove('visible');}
$('warning-close').onclick=dismissWarning;
// The overlay is pointer-through, so targets beneath its text are not children
// of the message. Check its screen bounds, in capture phase, without consuming
// the gesture. A new warning caused by that same click must remain visible.
window.addEventListener('pointerdown',event=>{
  if(!$('warning-overlay').classList.contains('visible'))return;
  const box=$('warning-content').getBoundingClientRect();
  if(event.clientX<box.left || event.clientX>box.right || event.clientY<box.top || event.clientY>box.bottom)dismissWarning();
},true);
async function api(path, options) {
  if(window.SIGNCORRA_WORKSPACE && options?.body && new Blob([options.body]).size<60000)options={...options,keepalive:true};
  const response = await fetch(transportURL(path), options), value = await response.json();
  if (!response.ok) { const error = Error(value.kind==='preview_stale'?value.error:response.status===409?conflictMessage():(value.error || response.statusText)); error.conflict=response.status===409;error.status=response.status;error.kind=value.kind; throw error; }
  return value;
}
function item() { return items[current]; }
function state() {const value=states[item().clip_id] ||= {};value.matches ||= {};value.flags ||= [];value.notes ??= '';value.reviewed ??= false;value.reviewed_at ??= null;return value;}
function clone(value){return JSON.parse(JSON.stringify(value));}
function checkpointKey(){return 'signcorra-pending-'+recoveryCatalogKey()+'-'+workId+'-'+batch;}
function pendingBackup(onlyBlocked=false) {
  const ids=Object.keys(dirtyClips).filter(id=>!onlyBlocked || blockedClips.has(id));
  return {schema:'signcorra-pending-backup-v3',catalog_sha256:catalog.catalog_sha256,batch,revision,reviewer,
    states:Object.fromEntries(ids.map(id=>[id,clone(states[id])])),
    base_revisions:Object.fromEntries(ids.map(id=>[id,clipBases[id]])),created_at:new Date().toISOString()};
}
function writeCheckpoint() {
  if(!catalog || !batch)return true;
  try {
    const pending=Object.keys(dirtyClips).length?pendingBackup():null;
    if(window.SIGNCORRA_WORKSPACE){
      const identity=window.SIGNCORRA_WORKSPACE.checkpoint(pending);
      if(pending)Object.assign(pending,identity);
    }
    window.SIGNCORRA_TRANSPORT?.checkpoint(pending,checkpointKey());
    if(pending)localStorage.setItem(checkpointKey(),JSON.stringify(pending));
    else localStorage.removeItem(checkpointKey());
    return true;
  } catch(_) {
    recoveryStorageOK=false;
    $('save-indicator').textContent='Browser recovery unavailable — download a backup';
    return false;
  }
}
function saveIndicator(kind,text) {
  window.SIGNCORRA_TRANSPORT?.status(kind,text);
  $('save-indicator').textContent=text+(recoveryStorageOK?'':' · browser checkpoint unavailable');
  $('save-indicator').className='save-indicator '+kind;
}
function payload() {
  return {schema:'signcorra-decisions-v1',catalog_sha256:catalog.catalog_sha256,revision,reviewer,states,
    base_revisions:Object.fromEntries(Object.keys(dirtyClips).map(id=>[id,clipBases[id]]))};
}
function backup(){writeCheckpoint();}
function assignState(id,value){const target=states[id] ||= {};Object.keys(target).forEach(key=>delete target[key]);Object.assign(target,clone(value || {}));}
function adoptServer(result,submitted={}) {
  const conflicts=new Set(result.conflicts || []);
  const all=new Set([...Object.keys(result.states),...Object.keys(states)]);
  all.forEach(id=>{
    if(conflicts.has(id)){blockedClips.add(id);return;}
    if(submitted[id]!==undefined){
      if(dirtyClips[id]===submitted[id]){delete dirtyClips[id];delete clipBases[id];assignState(id,result.states[id]);}
      else if(dirtyClips[id]!==undefined)clipBases[id]=result.revision;
    } else if(dirtyClips[id]===undefined)assignState(id,result.states[id]);
  });
  revision=result.revision;
  conflict=blockedClips.size>0;
  updateBatchProgress(batch,result.states);
  writeCheckpoint();
  navigation();
  const input=$('equivalent-0');
  if(input && item())input.value=selectionNumbers(state(),referenceChoices(catalog,item()).length).join(', ');
  if(conflict){
    saveIndicator('conflict',blockedClips.size+' clip conflict(s) — Review recovery');
    tell('Independent clips saved. Conflicting choices are preserved for recovery; other clips can still be annotated.',false);
  } else if(Object.keys(dirtyClips).length)saveIndicator('pending','Unsaved changes');
  else {
    saveIndicator('saved','Saved · revision '+revision);
    tell('Saved on server · revision '+revision+(result.saved_at?' · '+result.saved_at:''));
  }
}
async function save() {
  clearTimeout(timer);clearTimeout(retryTimer);
  if(saving){await saving;return Object.keys(dirtyClips).some(id=>!blockedClips.has(id))?save():undefined;}
  const eligible=Object.keys(dirtyClips).filter(id=>!blockedClips.has(id));
  if(!eligible.length){
    if(blockedClips.size)saveIndicator('conflict',blockedClips.size+' clip conflict(s) — Review recovery');
    return;
  }
  saving=(async()=>{
    while(true){
      const ids=Object.keys(dirtyClips).filter(id=>!blockedClips.has(id));
      if(!ids.length)break;
      const submitted=Object.fromEntries(ids.map(id=>[id,dirtyClips[id]]));
      const request={merge:true,catalog_sha256:catalog.catalog_sha256,revision,reviewer,
        states:Object.fromEntries(ids.map(id=>[id,clone(states[id])])),
        base_revisions:Object.fromEntries(ids.map(id=>[id,clipBases[id]]))};
      saveIndicator('saving','Saving…');writeCheckpoint();
      try{
        const result=await api('/api/state/'+batch,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request)});
        retryDelay=1000;adoptServer(result,submitted);
        if(result.conflicts?.length){
          saveIndicator('conflict',blockedClips.size+' clip conflict(s) — Review recovery');
          tell('Another reviewer changed the same clip. Your choices are preserved in browser recovery and on the server. Use Recover drafts to compare and resolve; other clips can still save.',true);
          refreshRecoveryCount();
        }
      }catch(error){
        if(error.status===409){ids.forEach(id=>blockedClips.add(id));conflict=true;}
        writeCheckpoint();saveIndicator('error',recoveryStorageOK?'UNSAVED — recovery checkpoint retained':'UNSAVED — download a backup');
        tell('UNSAVED: '+error.message+(recoveryStorageOK?' A browser recovery checkpoint is retained.':' Edits remain in this tab only.')+' Use Recover drafts or download a backup before leaving.',true);
        if(!error.status || error.status>=500){
          retryTimer=setTimeout(()=>save().catch(()=>{}),retryDelay);retryDelay=Math.min(retryDelay*2,15000);
        }
        throw error;
      }
    }
  })();
  try{await saving;}finally{saving=null;}
}
function changed(invalidate=true) {
  if(window.SIGNCORRA_TRANSPORT)reviewer=window.SIGNCORRA_TRANSPORT.activeReviewer();
  const id=item().clip_id;
  if(invalidate){state().reviewed=false;state().reviewed_at=null;state().reference_scope=catalog.sampling==='all'?'all_recordings':'one_per_signer_v1';}
  if(dirtyClips[id]===undefined)clipBases[id]=revision;
  state().edited_by=reviewer;state().edited_at=new Date().toISOString();
  dirtyClips[id]=++generation;
  if(invalidate)window.SIGNCORRA_TRANSPORT?.afterChoice();
  writeCheckpoint();
  if(blockedClips.has(id)){saveIndicator('conflict','This clip needs conflict resolution');$('status').textContent='UNSAVED: This clip is preserved as a local draft. Use Recover drafts to resolve it; other clips can still save.';$('status').classList.add('error');}
  else{saveIndicator('pending','Unsaved changes');tell('Changes pending server save…');}
  clearTimeout(timer);timer=setTimeout(()=>save().catch(()=>{}),600);navigation();
  if(window.SIGNCORRA_WORKSPACE)window.SIGNCORRA_WORKSPACE.layout();
  window.SIGNCORRA_TRANSPORT?.layout();
}
function applyPlaybackSpeed(node) {
  const rate=Number($('speed').value);
  // load() resets the current rate to defaultPlaybackRate. Set both so a new
  // source/preload keeps the selected speed, including native play controls.
  node.defaultPlaybackRate=rate;node.playbackRate=rate;
}
function video(kind, clip) {
  const node=document.createElement('video'); node.src=transportURL('/media/'+kind+'/'+encodeURIComponent(clip));
  node.preload='auto'; node.muted=true; node.controls=true; node.playsInline=true; node.loop=$('loop').checked;
  applyPlaybackSpeed(node);
  node.addEventListener('loadedmetadata',()=>applyPlaybackSpeed(node));
  node.addEventListener('play',()=>applyPlaybackSpeed(node));
  for(const event of ['play','pause','ended'])node.addEventListener(event,updatePlaybackToggle);
  node.onerror=() => tell('Video unavailable: '+clip+'. Check the server log. First playback may wait for conversion.',true);
  return node;
}
function paintStatus(node,status) {
  ['matched','rejected','flagged','pending','complete','partial'].forEach(value=>node.classList.toggle('review-'+value,value===status));
}
function updateBatchProgress(name,savedStates) {
  batchProgress[name]=catalog.batches[name].filter(clip=>savedStates[clip.clip_id]?.reviewed).length;
  clipStatuses[name]=Object.fromEntries(catalog.batches[name].map(clip=>[clip.clip_id,reviewStatus(savedStates[clip.clip_id])]));
  clipMarkers[name]=Object.fromEntries(catalog.batches[name].map(clip=>[clip.clip_id,reviewMarker(savedStates[clip.clip_id])]));
  paintSearchResults();
  renderBatchProgress();
}
function renderOverallProgress() {
  const names=Object.keys(catalog.batches);
  const loaded=names.filter(name=>clipStatuses[name]!==undefined);
  // Unknown batches must not be presented as unannotated while requests load.
  if(loaded.length!==names.length){
    $('overall-progress').textContent='Loading overall progress… '+loaded.length+' / '+names.length+' batches';
    return;
  }
  const counts={matched:0,flagged:0,rejected:0,pending:0};
  names.forEach(name=>catalog.batches[name].forEach(clip=>counts[clipStatuses[name][clip.clip_id] || 'pending']++));
  const annotated=counts.matched+counts.flagged+counts.rejected,total=annotated+counts.pending;
  $('overall-progress').replaceChildren();
  [['annotated','Annotated',annotated+' / '+total],['matched','Matched',counts.matched],
   ['flagged','Flagged',counts.flagged],['rejected','Rejected',counts.rejected],['pending','Missing',counts.pending]].forEach(([kind,label,value])=>{
    const tile=document.createElement('span'),caption=document.createElement('span'),number=document.createElement('strong');
    tile.className='progress-metric '+kind;caption.textContent=label;number.textContent=value;
    tile.append(caption,number);$('overall-progress').append(tile);
  });
}
function renderBatchProgress() {
  $('batch-progress').replaceChildren();
  [...$('batch').options].forEach(option=>{
    const name=option.value,total=catalog.batches[name].length,done=batchProgress[name];
    const status=done===undefined?'pending':batchStatus(done,total);
    const caption=name;
    option.textContent=caption;paintStatus(option,status);
    const button=document.createElement('button');button.textContent=caption;button.title='Batch '+name+': '+(done===undefined?'loading':done+'/'+total+' reviewed');paintStatus(button,status);button.classList.toggle('active',name===batch);
    button.onclick=async()=>{try{await save();await loadBatch(name);}catch(error){tell(error.message,true);}};
    $('batch-progress').append(button);
  });
  // Native dropdowns can use the select's background for every option.
  // Keep the control neutral and apply progress colors to individual batches.
  paintStatus($('batch'),'pending');
  renderOverallProgress();
}
async function loadBatchProgress() {
  const names=Object.keys(catalog.batches);let index=0;
  await Promise.all(Array.from({length:4},async()=>{
    while(index<names.length){const name=names[index++];if(name===batch)continue;
      try{const result=await api('/api/state/'+name);updateBatchProgress(name,result.states);}catch(_){/* Leave unknown progress neutral. */}
    }
  }));
  const loaded=Object.keys(catalog.batches).filter(name=>clipStatuses[name]!==undefined).length;
  if(loaded!==Object.keys(catalog.batches).length)$('overall-progress').textContent='Overall progress unavailable · '+loaded+' / '+Object.keys(catalog.batches).length+' batches loaded. Refresh to retry.';
}
function navigation() {
  $('clips').replaceChildren();
  items.forEach((clip,i)=>{
    const status=reviewStatus(states[clip.clip_id]),button=document.createElement('button');
    const text={pending:'Not finished',matched:'Matched',rejected:'Rejected',flagged:'Flagged'}[status];
    const marker=reviewMarker(states[clip.clip_id]);
    const number=document.createElement('span'), statusMarker=document.createElement('span');
    number.className='clip-number';number.textContent=String(i+1);
    statusMarker.className='clip-marker';statusMarker.textContent=marker;
    statusMarker.setAttribute('aria-hidden','true');
    button.append(number,statusMarker);
    button.title='Clip '+(i+1)+': '+text+(marker==='~'?' — selected matches; subset or review issue':'');button.setAttribute('aria-label',button.title);paintStatus(button,status);
    button.classList.toggle('active',i===current);button.onclick=()=>{current=i;active=0;render();};$('clips').append(button);
  });
  $('progress').textContent=items.filter(clip=>states[clip.clip_id]?.reviewed).length+' / '+items.length+' reviewed';
  $('mark').textContent=state().reviewed?'Reviewed ✓':'Mark reviewed';
  const status=reviewStatus(state());paintStatus($('source'),status);
  $('clip-result').textContent=status==='matched' && reviewMarker(state())==='~'?(needsExpertReview(state())?'Matched ~ — expert review remains':'Matched ~ — selected signer videos'):{pending:'Not finished',matched:'Matched',rejected:'Rejected — no match',flagged:'Flagged for review'}[status];
  if(catalog.review_mode==='expert')$('clip-result').textContent=!state().reviewed?'Assignment not finished':selectionNumbers(state(),referenceChoices(catalog,item()).length).length?'Assigned references reviewed · some match':'Assigned references reviewed · none match';
  highlights();paintSearchResults();
}
function highlights() {
  document.querySelectorAll('[data-item-flag]').forEach(input=>input.checked=state().flags.includes(input.dataset.itemFlag));
  let selected;try{selected=new Set(selectionNumbers(state(),referenceChoices(catalog,item()).length));}catch(_){return;}
  const partial=new Set(parseNumbers(state().partial_matches || '',referenceChoices(catalog,item()).length));
  const rejected=new Set(state().rejected_numbers || []);
  document.querySelectorAll('[data-number]').forEach(card=>{
    const number=Number(card.dataset.number),chosen=selected.has(number),isPartial=partial.has(number);
    const status=chosen?'matched':isPartial?'flagged':rejected.has(number) || state().reviewed?'rejected':'pending';
    card.classList.toggle('chosen',chosen);paintStatus(card,status);
    const button=card.querySelector('[data-match]');if(button){button.setAttribute('aria-pressed',String(chosen));button.textContent=chosen?'Match\u00a0✓':'Match';}
    const noButton=card.querySelector('[data-no]');if(noButton){noButton.setAttribute('aria-pressed',String(rejected.has(number)));noButton.textContent=rejected.has(number)?'No\u00a0×':'No';}
    const partialButton=card.querySelector('[data-partial]');if(partialButton){partialButton.setAttribute('aria-pressed',String(isPartial));partialButton.textContent=isPartial?'Partial match\u00a0⚑':'Partial match';}
    card.title=chosen?'Matched to this Source clip':isPartial?'Partial match — for expert discussion':status==='rejected'?'Not matched':'Not decided';
  });
}
function ensureWholeItemSelection() {
  const decision=state();
  if(decision.matching_mode!=='whole_item_v1'){
    decision.legacy_equivalent_matches=JSON.parse(JSON.stringify(decision.matches));
    decision.matches={'0':selectionNumbers(decision,referenceChoices(catalog,item()).length).join(', ')};
    decision.matching_mode='whole_item_v1';
  }
  active=0;
}
function syncSelectionFlags() {
  const refs=referenceChoices(catalog,item());
  synchronizeSelectionFlags(state(),refs,sampledReferences(refs));
  if(catalog.desktop_project && catalog.review_mode==='matching' || window.SIGNCORRA_TRANSPORT){
    const selected=selectionNumbers(state(),refs.length),partial=parseNumbers(state().partial_matches || '',refs.length);
    const rejected=new Set(state().rejected_numbers || []);
    const complete=sampledReferences(refs).every(ref=>rejected.has(ref.number));
    state().flags=state().flags.filter(flag=>flag!=='no_match');
    if(!selected.length && !partial.length && complete)state().flags.push('no_match');
  }
  document.querySelectorAll('[data-item-flag]').forEach(input=>input.checked=state().flags.includes(input.dataset.itemFlag));
}
function setSelection(values) {
  window.SIGNCORRA_TRANSPORT?.prepareEdit();
  const before=selectionNumbers(state(),referenceChoices(catalog,item()).length);ensureWholeItemSelection();
  const rejected=new Set(state().rejected_numbers || []);
  before.forEach(n=>{if(!values.has(n))rejected.add(n);});values.forEach(n=>rejected.delete(n));
  state().partial_matches=parseNumbers(state().partial_matches || '',referenceChoices(catalog,item()).length).filter(n=>!values.has(n)).join(', ');
  state().rejected_numbers=[...rejected];state().matches={'0':[...values].sort((a,b)=>a-b).join(', ')};
  $('equivalent-0').value=state().matches['0'];syncSelectionFlags();changed();highlights();
}
function desktopChoice(number,decision) {
  desktopChoices([number],decision);
}
function desktopChoices(numbers,decision) {
  window.SIGNCORRA_TRANSPORT?.prepareEdit();
  ensureWholeItemSelection();
  const full=new Set(selectionNumbers(state(),referenceChoices(catalog,item()).length));
  const pending=new Set(parseNumbers(state().partial_matches || '',referenceChoices(catalog,item()).length));
  const rejected=new Set(state().rejected_numbers || []);
  const selected=new Set(numbers);
  for(const number of selected){
    full.delete(number);pending.delete(number);rejected.delete(number);
    if(decision==='yes')full.add(number);else if(decision==='partial')pending.add(number);else rejected.add(number);
  }
  state().pending_numbers=(state().pending_numbers || []).filter(n=>!selected.has(n));
  state().matches={'0':[...full].sort((a,b)=>a-b).join(', ')};
  state().partial_matches=[...pending].sort((a,b)=>a-b).join(', ');
  state().rejected_numbers=[...rejected];
  if(catalog.review_mode==='matching' || window.SIGNCORRA_TRANSPORT)syncSelectionFlags();
  changed();highlights();
}
function togglePartial(number) {
  window.SIGNCORRA_TRANSPORT?.prepareEdit();
  ensureWholeItemSelection();
  const partial=new Set(parseNumbers(state().partial_matches || '',referenceChoices(catalog,item()).length));
  const selected=new Set(selectionNumbers(state(),referenceChoices(catalog,item()).length));
  const rejected=new Set(state().rejected_numbers || []);
  if(partial.has(number)){partial.delete(number);rejected.add(number);}
  else{partial.add(number);selected.delete(number);rejected.delete(number);}
  state().partial_matches=[...partial].sort((a,b)=>a-b).join(', ');
  state().matches={'0':[...selected].sort((a,b)=>a-b).join(', ')};state().rejected_numbers=[...rejected];
  $('equivalent-0').value=state().matches['0'];syncSelectionFlags();changed();highlights();
}
function groupTitle(key) {
  const group=catalog.reference_groups?.[key];
  return group ? (catalog.resources?.[group.resource]?.name || group.resource)+' · '+group.label : key;
}
function render() {
  playbackGeneration++;
  document.querySelectorAll('video').forEach(node=>node.pause());
  const clip=item(), decision=state(), refs=referenceChoices(catalog,clip);
  $('clip-id').textContent=clip.clip_id;$('source').replaceChildren(video('source',clip.clip_id));
  const details=document.createElement('details'), summary=document.createElement('summary');summary.textContent='Current annotation target';
  const target=document.createElement('p');target.textContent=clip.assigned_label?groupTitle(clip.assigned_label):'No prior target';details.append(summary,target);$('assigned').replaceChildren(details);
  $('source-labels').textContent=clip.translation_raw.join(' / ');
  $('equivalents').replaceChildren();
  // Keep the internal selection mirror for save/control handlers; choices are
  // edited through the per-video buttons rather than a second numeric UI.
  const numbersInput=document.createElement('input');numbersInput.type='hidden';
  numbersInput.id='equivalent-0';numbersInput.value=selectionNumbers(decision,refs.length).join(', ');
  $('equivalents').append(numbersInput);
  // Retain legacy raw markers for compatible saves; confirmed outcomes are
  // separate controls, not expert-review flags.
  [['outcomes','Confirmed outcome',OUTCOME_LABELS],['flags','Expert review / issues',FLAG_LABELS]].forEach(([id,title,labels])=>{
    $(id).replaceChildren();const legend=document.createElement('legend');legend.textContent=title;$(id).append(legend);
    Object.entries(labels).forEach(([key,text])=>{const label=document.createElement('label'),input=document.createElement('input');
      input.type='checkbox';input.dataset.itemFlag=key;input.checked=decision.flags.includes(key);if((catalog.desktop_project && catalog.review_mode==='matching' || window.SIGNCORRA_TRANSPORT) && ['no_match','partial_group','multiple_labels'].includes(key)){input.disabled=true;input.title='Calculated automatically from the reference video choices';}if(['partial_group','multiple_labels'].includes(key))input.title='Updated automatically from the selected videos';input.onchange=()=>{decision.flags=input.checked?[...new Set([...decision.flags,key])]:decision.flags.filter(flag=>flag!==key);changed();};
      label.append(input,document.createTextNode(' '+text));$(id).append(label);
    });
  });
  $('notes').value=decision.notes;$('groups').replaceChildren();
  const allDisplayed=sampledReferences(refs),displayed=window.SIGNCORRA_TRANSPORT?window.SIGNCORRA_TRANSPORT.displayReferences(allDisplayed):allDisplayed;
  const visibleNumbers=new Set(displayed.map(ref=>ref.number));
  const hiddenSelected=[...selectionNumbers(decision,refs.length),...parseNumbers(decision.partial_matches || '',refs.length)]
    .some(n=>!visibleNumbers.has(n));
  $('sampling-note').hidden=!hiddenSelected;
  $('sampling-note').textContent=hiddenSelected?'Saved choices include recordings hidden by this view; they remain preserved.':'';
  const versions=clip.candidate_labels.length;
  $('reference-summary').textContent=versions+' reference version'+(versions===1?'':'s')+' · '+displayed.length+' video'+(displayed.length===1?'':'s');
  function addGroup(container,label,row) {
    const members=displayed.filter(ref=>ref.label===label), group=document.createElement('div'), heading=document.createElement('h3'), select=document.createElement('button'), clear=document.createElement('button'), grid=document.createElement('div');
    group.className='group';grid.className='grid';heading.textContent=groupTitle(label)+' · '+members.length+' signer references';
    select.textContent='Match all';select.className='group-match';clear.textContent='Clear';
    function groupSelection(add) {try{
      const index=0; active=0;
      const values=new Set(selectionNumbers(decision,refs.length));
      refs.filter(ref=>ref.label===label).forEach(ref=>values.delete(ref.number));
      if(add)members.forEach(ref=>values.add(ref.number));
      else{const groupNumbers=new Set(refs.filter(ref=>ref.label===label).map(ref=>ref.number));
        decision.partial_matches=parseNumbers(decision.partial_matches || '',refs.length).filter(n=>!groupNumbers.has(n)).join(', ');
        decision.rejected_numbers=[...new Set([...(decision.rejected_numbers || []),...groupNumbers])];}
      setSelection(values);
    }catch(error){tell(error.message,true);}}
    select.onclick=()=>groupSelection(true);clear.onclick=()=>groupSelection(false);
    if(catalog.review_mode!=='expert'){
      const reject=document.createElement('button');
      reject.textContent='No match';reject.className='group-reject';reject.title='Reject all shown signers in this reference group';
      reject.disabled=!members.length;
      reject.onclick=()=>{try{desktopChoices(members.map(ref=>ref.number),'no');}catch(error){tell(error.message,true);}};
      const groupActions=document.createElement('span');
      groupActions.className='group-actions';
      groupActions.append(select,reject,clear);heading.append(groupActions);
    }
    group.append(heading,grid);
    members.forEach(ref=>{
      const index=0;
      const card=document.createElement('article'), title=document.createElement('strong'), file=document.createElement('small'), button=document.createElement('button');
      if(window.SIGNCORRA_TRANSPORT)card.addEventListener('pointerdown',()=>window.SIGNCORRA_TRANSPORT.focusReference(ref.clip_id));
      card.dataset.number=ref.number;card.dataset.equivalent=index;title.textContent='#'+ref.number+' · signer '+ref.speaker;file.textContent=ref.clip_id;button.textContent='Match';button.dataset.match='';
      button.onclick=()=>{try{if(catalog.desktop_project){desktopChoice(ref.number,'yes');return;}active=0;const values=new Set(selectionNumbers(decision,refs.length));values.has(ref.number)?values.delete(ref.number):values.add(ref.number);setSelection(values);}catch(error){tell(error.message,true);}};
      const partialButton=document.createElement('button');partialButton.dataset.partial='';partialButton.textContent='Partial match';
      partialButton.title='Record a possible or variant correspondence for expert discussion';
      partialButton.onclick=()=>{try{if(catalog.desktop_project){desktopChoice(ref.number,'partial');return;}togglePartial(ref.number);}catch(error){tell(error.message,true);}};
      const actions=document.createElement('div');actions.className='video-actions';actions.append(button,partialButton);
      if(catalog.desktop_project || window.SIGNCORRA_TRANSPORT){
        const no=document.createElement('button');no.dataset.no='';no.textContent='No';no.title='This reference does not match';
        no.onclick=()=>{try{desktopChoice(ref.number,'no');}catch(error){tell(error.message,true);}};
        actions.append(no);
      }
      card.append(title,video('reference',ref.clip_id),file,actions);
      if(catalog.desktop_project || window.SIGNCORRA_TRANSPORT && catalog.capabilities.includes('pair-comments-v1')){
        const prior=decision.initial_pair_comments?.[ref.number];
        if(prior){const context=document.createElement('p');context.className='prior-comment';context.textContent='Previous comment: '+prior;card.append(context);}
        const label=document.createElement('details'),summary=document.createElement('summary'),comment=document.createElement('textarea');
        label.className='reference-comments';summary.textContent='Comments'+(decision.pair_comments?.[ref.number]?' · added':'');label.append(summary);comment.value=decision.pair_comments?.[ref.number] || '';comment.maxLength=10000;
        comment.dataset.pairComment=ref.number;
        comment.oninput=()=>{decision.pair_comments ||= {};decision.pair_comments[ref.number]=comment.value;summary.textContent='Comments'+(comment.value?' · added':'');changed(false);};
        // Expanding one comment reveals all comments in this class row. Use a
        // synchronous click handler: asynchronous toggle events can race each other.
        summary.onclick=event=>{event.preventDefault();const open=!label.open;grid.querySelectorAll('.reference-comments').forEach(block=>block.open=open);};
        label.open=members.some(member=>decision.pair_comments?.[member.number]);
        label.append(comment);card.append(label);
      }
      (decision.expert_reviews || []).filter(r=>r.reference_id===ref.clip_id).forEach(r=>{const note=document.createElement('p');note.className='hint';note.textContent='Expert '+r.reviewer+' · '+r.decision.toUpperCase()+(r.comment?' · '+r.comment:'');card.append(note);});grid.append(card);
    });container.append(group);
  }
  clip.candidate_labels.forEach(label=>{
    if(window.SIGNCORRA_TRANSPORT?.mode==='simple' && !displayed.some(ref=>ref.label===label))return;
    const row=document.createElement('div');row.className='alternative-row';addGroup(row,label,0);$('groups').append(row);
  });
  navigation();highlights();
  preloadPageVideos();updatePlaybackToggle();
  window.SIGNCORRA_TRANSPORT?.remember();
  if(window.SIGNCORRA_WORKSPACE)window.SIGNCORRA_WORKSPACE.layout();
  window.SIGNCORRA_TRANSPORT?.layout();
}
async function loadBatch(name,clipId=null,discardResolved=false) {
  if(!discardResolved && Object.keys(dirtyClips).length){
    await save();
    if(Object.keys(dirtyClips).length && !writeCheckpoint())throw Error('Download your pending backup before switching: browser recovery storage is unavailable.');
  }
  const data=await api('/api/state/'+name);
  batch=name;items=catalog.batches[batch];states=data.states;revision=data.revision;
  dirtyClips={};clipBases={};blockedClips=new Set();clearTimeout(retryTimer);workId=pageId+'-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
  current=clipId?Math.max(0,items.findIndex(item=>item.clip_id===clipId)):0;active=0;generation=0;savedGeneration=0;conflict=false;$('reviewer').value=reviewer;$('batch').value=batch;
  updateBatchProgress(batch,data.states);
  $('main').hidden=false;render();saveIndicator('saved','Loaded · revision '+revision);tell('Loaded server revision '+revision+'. Decisions save automatically.'+(localRecoveries().some(entry=>entry.value.batch===batch)?' Pending browser work exists for this batch: use Recover drafts.':''));refreshRecoveryCount();
}
$('batch').onchange=async event=>{const next=event.target.value;try{await save();await loadBatch(next);}catch(error){$('batch').value=batch;tell(error.message,true);}};
function paintSearchResults() {
  document.querySelectorAll('[data-search-clip]').forEach(button=>{
    const status=button.dataset.searchBatch===batch ? reviewStatus(states[button.dataset.searchClip]) : clipStatuses[button.dataset.searchBatch]?.[button.dataset.searchClip] || 'pending';
    const marker=button.dataset.searchBatch===batch?reviewMarker(states[button.dataset.searchClip]):clipMarkers[button.dataset.searchBatch]?.[button.dataset.searchClip] || '';
    button.textContent=button.dataset.searchCaption+(marker?' '+marker:'');
    paintStatus(button,status);
    button.title=button.dataset.searchClip+' · '+{matched:'Matched',rejected:'Rejected',flagged:'Flagged',pending:'Not finished'}[status];
  });
}
function runSearch() {
  if(!catalog){tell('The review is still loading. Try Search again in a moment.',true);return;}
  const query=$('search-sign').value,results=searchItems(catalog,query),container=$('search-results');
  container.replaceChildren();container.hidden=!query.trim();if(container.hidden)return;
  const title=document.createElement('p');title.textContent=results.length+' matching clips';container.append(title);
  results.forEach(({batch:name,item:clip,index})=>{
    const button=document.createElement('button');button.textContent=clip.translation_raw.join(' / ')+' · Reference '+clip.candidate_labels.map(groupTitle).join(', ')+' · batch '+name+' / clip '+(index+1);button.dataset.searchCaption=button.textContent;button.title=clip.clip_id;button.dataset.searchClip=clip.clip_id;button.dataset.searchBatch=name;
    button.onclick=async()=>{try{await save();await loadBatch(name,clip.clip_id);container.hidden=true;}catch(error){tell(error.message,true);}};container.append(button);
  });
  paintSearchResults();
}
$('search-button').onclick=runSearch;
$('search-sign').onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();runSearch();}};
$('search-sign').oninput=()=>{if(!$('search-sign').value.trim())$('search-results').hidden=true;};
$('reviewer').oninput=event=>{reviewer=event.target.value;persistReviewerPreference(reviewer);writeCheckpoint();};
$('notes').oninput=event=>{state().notes=event.target.value;changed();};
$('mark').onclick=()=>{try{ensureWholeItemSelection();syncSelectionFlags();state().reference_scope=catalog.sampling==='all'?'all_recordings':'one_per_signer_v1';const error=completionProblem(item(),state(),referenceChoices(catalog,item()),reviewer);if(error)throw Error(error);
  state().reviewed=true;state().reviewed_by=reviewer;state().reviewed_at=new Date().toISOString();changed(false);save().catch(()=>{});}catch(error){tell(error.message,true);}};
$('retry').onclick=()=>save().then(()=>{if(blockedClips.size)showRecoverySources();}).catch(error=>tell(error.message,true));
$('previous').onclick=()=>{current=Math.max(0,current-1);active=0;render();};$('next').onclick=()=>{current=Math.min(items.length-1,current+1);active=0;render();};
$('speed').onchange=()=>document.querySelectorAll('video').forEach(applyPlaybackSpeed);
$('loop').onchange=()=>document.querySelectorAll('video').forEach(node=>node.loop=$('loop').checked);
/** Recovery UI uses the same server-side three-way plan as live autosave.
 * Uploaded originals are durable before preview. Every commit pins a revision;
 * a changed server requires a fresh comparison. No preview writes annotations.
 * Manual combinations are drafts, never silently credited as expert reviews.
 */
function localRecoveries() {
  const found=[];
  try{
    for(let i=0;i<localStorage.length;i++){
      const key=localStorage.key(i);
      if(!key)continue;
      const legacyPrefix='SignCorra-v2-'+catalog.catalog_sha256+'-';
      const legacy=!window.SIGNCORRA_TRANSPORT && key.startsWith(legacyPrefix);
      if(!(legacy || key.startsWith('signcorra-pending-'+recoveryCatalogKey()) || key.startsWith('signcorra-restore-'+recoveryCatalogKey())))continue;
      const value=JSON.parse(localStorage.getItem(key));
      if(legacy){value.batch=key.slice(legacyPrefix.length);value.schema='SignCorra-pending-browser-backup-v2';value.legacy_snapshot=true;if(!catalog.batches[value.batch])continue;}
      if(value?.catalog_sha256===catalog.catalog_sha256)found.push({key,value});
    }
  }catch(_){}
  return found;
}
async function refreshRecoveryCount() {
  let uploads=[];
  try{const value=await api('/api/recovery/pending');if(Array.isArray(value))uploads=value;}catch(_){}
  const count=localRecoveries().length+uploads.length;
  $('recover-drafts').textContent='Recover drafts'+(count?' ('+count+')':'');
  return uploads;
}
function rememberResolution() {
  if(!restoreContext)return;
  restoreContext.edited=true;
  try{
    localStorage.setItem(restoreContext.draftKey,JSON.stringify({kind:'resolution',catalog_sha256:catalog.catalog_sha256,
      source:restoreContext.source,choices:restoreContext.choices,batch:restoreContext.preview.batch,created_at:new Date().toISOString()}));
  }catch(_){}
}
async function showRecoverySources() {
  $('recovery-panel').hidden=false;$('recovery-title').textContent='Recover pending work';
  $('apply-recovery').hidden=true;$('refresh-recovery').hidden=true;
  const body=$('recovery-body');body.replaceChildren();
  const intro=document.createElement('p');intro.textContent='Upload a batch backup or review a preserved draft. Preview first; server annotations do not change until you apply reviewed choices.';body.append(intro);
  function entry(text,action){const button=document.createElement('button');button.textContent=text;button.onclick=()=>action().catch(error=>tell(error.message,true));body.append(button);}
  if(Object.keys(dirtyClips).length){
    entry('Review current pending edits / clip conflicts',async()=>startPreview({backup_text:JSON.stringify(pendingBackup())},{kind:'current',journalKey:checkpointKey()}));
  }
  localRecoveries().forEach(({key,value})=>{
    if(key===checkpointKey())return;
    entry((value.kind==='resolution'?'Resume resolution':value.legacy_snapshot?'Review older browser snapshot (may already be saved)':'Restore browser draft')+' · batch '+value.batch+' · '+(value.created_at || ''),
      async()=>startPreview(value.kind==='resolution'?value.source:{backup_text:JSON.stringify(value)},
        {kind:'journal',journalKey:key,choices:value.choices}));
  });
  const uploads=await refreshRecoveryCount();
  uploads.forEach(upload=>entry('Uploaded backup · batch '+upload.batch+' · '+upload.reviewer+' · '+upload.created_at,
    async()=>startPreview(upload.draft_id?{draft_id:upload.draft_id}:{upload_sha256:upload.sha256},{kind:'upload'})));
}
function stateDescription(value,item) {
  const refs=referenceChoices(catalog,item),byNumber=new Map(refs.map(ref=>[ref.number,ref]));
  function names(numbers){return numbers.map(n=>{const ref=byNumber.get(n);return '#'+n+(ref?' '+groupTitle(ref.label)+' / '+ref.speaker:'');}).join('\n') || 'None';}
  return 'Match:\n'+names(selectionNumbers(value || {},refs.length))+'\n\nPartial match:\n'+names(parseNumbers(value?.partial_matches || '',refs.length))+
    '\n\nFlags: '+((value?.flags || []).join(', ') || 'None')+'\nNotes: '+(value?.notes || '')+'\nReference comments:\n'+(Object.entries(value?.pair_comments || {}).filter(([,text])=>text).map(([number,text])=>'#'+number+' · '+(byNumber.get(Number(number))?.clip_id || 'original reference')+': '+text).join('\n') || 'None')+
    '\n'+(value?.reviewed?'Reviewed by '+(value.reviewed_by || 'recorded reviewer'):'Draft / not reviewed'+(value?.edited_by?' · edited by '+value.edited_by:''));
}
function manualControls(container,row,item,resolution) {
  if(!resolution.state){
    resolution.state=clone(row.server || {});
    resolution.state.matching_mode='whole_item_v1';
    resolution.state.matches={'0':selectionNumbers(resolution.state,referenceChoices(catalog,item).length).join(', ')};
    resolution.state.reviewed=false;resolution.state.reviewed_at=null;
  }
  const value=resolution.state,refs=referenceChoices(catalog,item);
  const relevant=new Set(sampledReferences(refs).map(ref=>ref.number));
  [row.server,row.incoming].forEach(state=>{
    selectionNumbers(state || {},refs.length).forEach(n=>relevant.add(n));
    parseNumbers(state?.partial_matches || '',refs.length).forEach(n=>relevant.add(n));
  });
  const flagInputs=[];
  const table=document.createElement('table');
  refs.filter(ref=>relevant.has(ref.number)).forEach(ref=>{
    const tr=document.createElement('tr'),name=document.createElement('td'),field=document.createElement('td'),select=document.createElement('select');
    name.textContent='#'+ref.number+' · '+groupTitle(ref.label)+' · signer '+ref.speaker;name.title=ref.clip_id;
    [['','No choice'],['match','Match'],['partial','Partial match'],['reject','Not matched']].forEach(([key,text])=>{const option=document.createElement('option');option.value=key;option.textContent=text;select.append(option);});
    const selected=new Set(selectionNumbers(value,refs.length)),partial=new Set(parseNumbers(value.partial_matches || '',refs.length));
    select.value=selected.has(ref.number)?'match':partial.has(ref.number)?'partial':(value.rejected_numbers || []).includes(ref.number)?'reject':'';
    select.onchange=()=>{
      const full=new Set(selectionNumbers(value,refs.length)),possible=new Set(parseNumbers(value.partial_matches || '',refs.length)),rejected=new Set(value.rejected_numbers || []);
      full.delete(ref.number);possible.delete(ref.number);rejected.delete(ref.number);
      if(select.value==='match')full.add(ref.number);if(select.value==='partial')possible.add(ref.number);if(select.value==='reject')rejected.add(ref.number);
      value.matches={'0':[...full].sort((a,b)=>a-b).join(', ')};value.partial_matches=[...possible].sort((a,b)=>a-b).join(', ');value.rejected_numbers=[...rejected];
      synchronizeSelectionFlags(value,refs,sampledReferences(refs));
      flagInputs.forEach(({input,key})=>input.checked=value.flags.includes(key));rememberResolution();
    };
    field.append(select);
    if(catalog.capabilities?.includes('pair-comments-v1')){
      const comment=document.createElement('textarea');comment.value=value.pair_comments?.[ref.number] || '';comment.maxLength=10000;comment.setAttribute('aria-label','Resolved comment for reference '+ref.number);
      comment.oninput=()=>{value.pair_comments ||= {};value.pair_comments[String(ref.number)]=comment.value;rememberResolution();};field.append(comment);
    }
    tr.append(name,field);table.append(tr);
  });
  const notes=document.createElement('textarea');notes.value=value.notes || '';notes.setAttribute('aria-label','Manually resolved notes');
  notes.oninput=()=>{value.notes=notes.value;rememberResolution();};
  const flags=document.createElement('fieldset'),legend=document.createElement('legend');legend.textContent='Resolved outcomes and expert-review issues';flags.append(legend);
  Object.entries({...OUTCOME_LABELS,...FLAG_LABELS}).forEach(([key,text])=>{
    const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.checked=(value.flags || []).includes(key);flagInputs.push({input,key});
    input.onchange=()=>{value.flags=input.checked?[...new Set([...(value.flags || []),key])]:(value.flags || []).filter(flag=>flag!==key);rememberResolution();};
    label.append(input,document.createTextNode(text));flags.append(label);
  });
  const hint=document.createElement('p');hint.textContent='Manual combinations return to draft. Review and mark complete after restoration.';
  container.append(hint,table,notes,flags);
}
async function startPreview(source,origin={kind:'upload'}) {
  const sourceVersions=origin.kind==='current'?clone(dirtyClips):{};
  try{await save();}catch(_){/* Local checkpoints remain; preview itself is read-only. */}
  const preview=await api('/api/recovery/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...source,reviewer})});
  const oldChoices=origin.choices || {};
  const choices={};
  preview.rows.forEach(row=>{
    const previous=oldChoices[row.clip_id];
    choices[row.clip_id]=previous?clone(previous):{choice:row.action==='restore'?'incoming':row.action==='conflict'?'':'server'};
    if(previous && ((previous.server_snapshot && JSON.stringify(previous.server_snapshot)!==JSON.stringify(row.server)) || (previous.incoming_snapshot && JSON.stringify(previous.incoming_snapshot)!==JSON.stringify(row.incoming))))choices[row.clip_id].choice='';
    choices[row.clip_id].server_snapshot=clone(row.server);choices[row.clip_id].incoming_snapshot=clone(row.incoming);
  });
  restoreContext={preview,source,origin,choices,localVersions:sourceVersions,draftKey:'signcorra-restore-'+recoveryCatalogKey()+'-'+pageId+'-'+preview.token,edited:false};
  renderRecoveryPreview();
}
function renderRecoveryPreview() {
  const ctx=restoreContext,preview=ctx.preview;
  $('recovery-panel').hidden=false;$('recovery-title').textContent='Preview backup · batch '+preview.batch+' · server revision '+preview.target_revision;
  $('apply-recovery').hidden=false;$('apply-recovery').disabled=false;$('refresh-recovery').hidden=false;
  const body=$('recovery-body');body.replaceChildren();
  const summary=document.createElement('p');
  summary.textContent=preview.rows.filter(r=>r.action==='restore').length+' safe restorations; '+preview.rows.filter(r=>r.action==='conflict').length+
    ' conflicts. Original upload is preserved. Choose explicitly for each conflict; partial matches are never promoted automatically.';
  body.append(summary);
  preview.rows.forEach(row=>{
    const item=catalog.batches[preview.batch].find(item=>item.clip_id===row.clip_id),wrapper=document.createElement(row.action==='same' || row.action==='server_only'?'details':'div');
    wrapper.className='recovery-row';
    const title=document.createElement(wrapper.tagName==='DETAILS'?'summary':'h3');
    const position=catalog.batches[preview.batch].findIndex(candidate=>candidate.clip_id===row.clip_id)+1;
    const actionText={restore:'Ready to restore',conflict:'Needs your decision',same:'Already the same',server_only:'Only the saved version changed'}[row.action];
    title.textContent='Clip '+position+' · '+item.translation_raw.join(' / ')+' · '+actionText+(row.base_available?'':' · original version unavailable');
    const identifier=document.createElement('small');identifier.textContent=item.local_id || item.clip_id;wrapper.append(title,identifier);
    const compare=document.createElement('div');compare.className='recovery-compare';
    [['Current server',row.server],['Backup / pending edits',row.incoming]].forEach(([name,state])=>{
      const side=document.createElement('div'),heading=document.createElement('strong'),text=document.createElement('pre');
      heading.textContent=name;text.textContent=stateDescription(state,item);side.append(heading,text);compare.append(side);
    });
    if(row.base_available){
      const original=document.createElement('details'),heading=document.createElement('summary'),text=document.createElement('pre');
      heading.textContent='Original version used for comparison';text.textContent=stateDescription(row.base,item);original.append(heading,text);wrapper.append(original);
    }
    const select=document.createElement('select');select.setAttribute('aria-label','Resolve '+item.clip_id);
    [['','Choose a resolution…'],['server','Keep current server'],['incoming','Use backup'],['manual','Resolve video choices manually'],['defer','Defer — keep backup for later']].forEach(([key,text])=>{
      if(catalog.desktop_project && key==='manual')return;
      const option=document.createElement('option');option.value=key;option.textContent=text;select.append(option);
    });
    const resolution=ctx.choices[row.clip_id];select.value=resolution.choice;
    const manual=document.createElement('div');manual.className='recovery-manual';
    function updateManual(){manual.replaceChildren();manual.hidden=select.value!=='manual';if(!manual.hidden)manualControls(manual,row,item,resolution);}
    select.onchange=()=>{resolution.choice=select.value;updateManual();rememberResolution();};
    updateManual();wrapper.append(compare,select,manual);body.append(wrapper);
  });
}
async function applyRecovery() {
  const ctx=restoreContext;
  if(!ctx)return;
  if(!reviewer.trim())throw Error('Enter the importing reviewer name before applying recovery.');
  for(const row of ctx.preview.rows)if(!ctx.choices[row.clip_id].choice)throw Error('Choose a resolution or Defer for each conflicting clip.');
  const activeCurrent=ctx.origin.kind==='current' && batch===ctx.preview.batch;
  if(activeCurrent){
    for(const id of Object.keys(ctx.localVersions))if(dirtyClips[id]!==undefined && dirtyClips[id]!==ctx.localVersions[id])throw Error('Local edits changed after this preview. Refresh the preview before applying.');
  }else{
    if(ctx.origin.kind==='current' && ctx.origin.journalKey){
      const stored=JSON.parse(localStorage.getItem(ctx.origin.journalKey) || 'null');
      if(stored)for(const row of ctx.preview.rows)if(stored.states[row.clip_id] && JSON.stringify(stored.states[row.clip_id])!==JSON.stringify(row.incoming))throw Error('Preserved local edits changed after preview. Refresh the preview before applying.');
    }
    await save();
    if(Object.keys(dirtyClips).length)throw Error('Resolve current local drafts first. This uploaded backup is already preserved and can be reopened from Recover drafts.');
  }
  $('apply-recovery').disabled=true;rememberResolution();
  try{
    const result=await api('/api/recovery/commit',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:ctx.preview.token,reviewer,resolutions:ctx.choices})});
    const deferred=new Set(result.deferred || []);
    if(activeCurrent){
      for(const row of ctx.preview.rows)if(!deferred.has(row.clip_id) && (dirtyClips[row.clip_id]===undefined || dirtyClips[row.clip_id]===ctx.localVersions[row.clip_id])){delete dirtyClips[row.clip_id];delete clipBases[row.clip_id];blockedClips.delete(row.clip_id);}
      adoptServer(result);render();
    }else if(Object.keys(dirtyClips).length){
      writeCheckpoint();
      if(batch===ctx.preview.batch){adoptServer(result);render();}
      else updateBatchProgress(ctx.preview.batch,result.states);
    }else await loadBatch(ctx.preview.batch,result.restored_clips?.[0],true);
    if(!deferred.size){
      try{if(ctx.origin.journalKey){localStorage.removeItem(ctx.origin.journalKey);await window.SIGNCORRA_TRANSPORT?.removed(ctx.origin.journalKey);}localStorage.removeItem(ctx.draftKey);}catch(_){}
    }
    ctx.edited=false;
    $('recovery-title').textContent='Recovery applied';
    $('recovery-body').textContent='Saved as revision '+result.revision+'. '+deferred.size+' deferred clip(s) remain recoverable. Original uploaded backup and prior history are retained.';
    $('apply-recovery').hidden=true;$('refresh-recovery').hidden=true;
    writeCheckpoint();refreshRecoveryCount();
  }catch(error){
    $('apply-recovery').disabled=error.kind==='preview_stale';
    throw error;
  }
}
$('import-backup').onclick=()=>$('backup-file').click();
$('backup-file').onchange=async event=>{
  const file=event.target.files?.[0];if(!file)return;
  try{await startPreview({backup_text:await file.text()},{kind:'file'});}catch(error){tell(error.message,true);}
  event.target.value='';
};
$('recover-drafts').onclick=()=>showRecoverySources().catch(error=>tell(error.message,true));
$('apply-recovery').onclick=()=>applyRecovery().catch(error=>tell(error.message,true));
$('refresh-recovery').onclick=async()=>{
  if(!restoreContext)return;
  const ctx=restoreContext;let source=ctx.source,origin={...ctx.origin,choices:clone(ctx.choices)};
  if(ctx.origin.kind==='current'){
    if(batch===ctx.preview.batch)source={backup_text:JSON.stringify(pendingBackup())};
    else{
      const stored=localStorage.getItem(ctx.origin.journalKey);
      if(stored){source={backup_text:stored};origin.kind='journal';}
    }
  }
  try{await startPreview(source,origin);}catch(error){tell(error.message,true);}
};
$('close-recovery').onclick=()=>{$('recovery-panel').hidden=true;restoreContext=null;refreshRecoveryCount();};

function waitForMedia(node,event,ready) {
  if(ready())return Promise.resolve();
  return new Promise((resolve,reject)=>{
    const timeout=setTimeout(()=>finish(Error('Video preparation timed out')),180000);
    function finish(error){clearTimeout(timeout);node.removeEventListener(event,onready);node.removeEventListener('error',onerror);error?reject(error):resolve();}
    function onready(){finish();}function onerror(){finish(Error('Video unavailable'));}
    node.addEventListener(event,onready);node.addEventListener('error',onerror);
  });
}
async function preloadPageVideos() {
  const request=playbackGeneration,videos=[...document.querySelectorAll('video')],status=$('playback-status');
  let loaded=0;
  status.textContent='Loading videos… 0 / '+videos.length+' ready. They remain paused.';
  const results=await Promise.allSettled(videos.map(async node=>{
    node.pause();node.muted=true;
    const ready=waitForMedia(node,'canplaythrough',()=>node.readyState>=4);
    node.load();
    await ready;
    if(request===playbackGeneration && node.isConnected){loaded++;status.textContent='Loading videos… '+loaded+' / '+videos.length;}
  }));
  if(request!==playbackGeneration || !videos.every(node=>node.isConnected))return;
  const failed=results.filter(result=>result.status==='rejected').length;
  status.textContent=failed ? failed+' videos could not load. Use their individual controls to retry.' : 'All videos ready · paused at start.';
}
async function resetVideos(videos,request) {
  videos.forEach(node=>{node.pause();node.muted=true;});
  await Promise.all(videos.map(async node=>{
    const ready=waitForMedia(node,'loadeddata',()=>node.readyState>=2);
    if(node.readyState<2 && node.networkState===0)node.load();
    await ready;
    if(request!==playbackGeneration)return;
    if(node.currentTime!==0){node.currentTime=0;await waitForMedia(node,'seeked',()=>!node.seeking);}
  }));
}
async function playVideos(fromStart) {
  const request=++playbackGeneration, videos=[...document.querySelectorAll('video')], status=$('playback-status');
  try{
    if(fromStart){status.textContent='Preparing all videos at the start… First use may take a little longer.';await resetVideos(videos,request);}
    if(request!==playbackGeneration)return;
    status.textContent='Starting all videos…';
    const results=await Promise.allSettled(videos.map(node=>{node.muted=true;applyPlaybackSpeed(node);return node.play();}));
    if(request!==playbackGeneration || !videos.every(node=>node.isConnected))return;
    const failed=results.filter(result=>result.status==='rejected').length;
    status.textContent=failed ? failed+' videos could not start. Retry or use individual controls.' : 'Playing all videos. Playback is approximate, not frame-locked.';
  }catch(error){if(request===playbackGeneration)status.textContent=error.message;}
}
function updatePlaybackToggle(){
  const nodes=[...document.querySelectorAll('video')];
  const playing=nodes.some(node=>!node.paused && !node.ended);
  $('play').textContent=playing?'Pause all':'Resume all';$('play').setAttribute('aria-pressed',String(playing));
}
$('play').onclick=()=>{
  if([...document.querySelectorAll('video')].some(node=>!node.paused && !node.ended)){
    playbackGeneration++;document.querySelectorAll('video').forEach(node=>node.pause());$('playback-status').textContent='All videos paused.';updatePlaybackToggle();
  }else playVideos(false);
};
$('play-start').onclick=()=>playVideos(true);
$('reset').onclick=async()=>{
  const request=++playbackGeneration,videos=[...document.querySelectorAll('video')];
  $('playback-status').textContent='Preparing all videos at the start…';
  try{await resetVideos(videos,request);if(request===playbackGeneration)$('playback-status').textContent='All videos paused at the start.';}
  catch(error){if(request===playbackGeneration)$('playback-status').textContent=error.message;}
};
$('pause').onclick=()=>{playbackGeneration++;document.querySelectorAll('video').forEach(node=>node.pause());$('playback-status').textContent='All videos paused.';updatePlaybackToggle();};
$('export').onclick=async()=>{
  try{await save();if(Object.keys(dirtyClips).length){download(pendingBackup(),'UNSAVED-backup');tell('Downloaded pending edits. Use Import batch backup to restore them.');return;}const result=await api('/api/state/'+batch);download(result,'decisions');}
  catch(error){download({...payload(),batch,schema:'signcorra-pending-backup-v3'},'UNSAVED-backup');tell('Downloaded pending state backup. '+error.message,true);}
};
function download(value,suffix){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const anchor=document.createElement('a');anchor.href=url;anchor.download='SignCorra_'+batch+'_'+suffix+'.json';anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
// Expert results are scoped to a registered assignment, separate from a
// whole-batch backup. The coordinator explicitly previews conflicts per pair.
$('import-expert').onclick=()=>$('expert-file').click();
$('expert-file').onchange=async event=>{const file=event.target.files?.[0];if(!file)return;try{
  await save();if(Object.keys(dirtyClips).length)throw Error('Save or resolve current pending edits before importing expert results.');
  await previewExpert(await file.text());
}catch(error){tell(error.message,true);}finally{event.target.value='';}};
async function previewExpert(text){
  if(!reviewer.trim())throw Error('Enter your reviewer name before importing expert results.');
  const preview=await api('/api/expert/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({results_text:text,reviewer})});
  restoreContext={kind:'expert',text,preview,choices:{},edited:false};
  $('recovery-panel').hidden=false;$('recovery-title').textContent='Preview expert results · '+preview.rows.length+' comparisons';$('recovery-body').replaceChildren();
  const hint=document.createElement('p');hint.textContent='Only assigned comparisons can change. Original green/red choices, comments and reviewer attribution are preserved; expert evidence is recorded separately.';$('recovery-body').append(hint);
  preview.rows.forEach(row=>{
    const section=document.createElement('div');section.className='recovery-row';
    const label=document.createElement('strong');label.textContent=row.source+' ↔ '+row.reference;
    const info=document.createElement('p');info.textContent='Saved: '+row.current+' · Expert: '+row.incoming.decision.toUpperCase()+' · '+row.incoming.reviewer+' · '+row.incoming.comment;
    const choice=document.createElement('select');
    const options=row.action==='already_applied'?[['current','Already imported — keep current']]:row.action==='conflict'?[['','Choose a resolution'],['current','Keep current'],['expert','Use expert'],['defer','Defer']]:[['expert','Apply expert'],['current','Keep current'],['defer','Defer']];
    options.forEach(([value,text])=>{const o=document.createElement('option');o.value=value;o.textContent=text;choice.append(o);});
    choice.value=row.action==='conflict'?'':row.action==='already_applied'?'current':'expert';restoreContext.choices[row.pair_id]=choice.value;
    choice.onchange=()=>{restoreContext.choices[row.pair_id]=choice.value;restoreContext.edited=true;};
    section.append(label,info,choice);$('recovery-body').append(section);
  });
}
const refreshOrdinaryRecovery=$('refresh-recovery').onclick,applyOrdinaryRecovery=$('apply-recovery').onclick;
$('refresh-recovery').onclick=()=>restoreContext?.kind==='expert'?previewExpert(restoreContext.text).catch(error=>tell(error.message,true)):refreshOrdinaryRecovery();
$('apply-recovery').onclick=async()=>{
  if(restoreContext?.kind!=='expert')return applyOrdinaryRecovery();
  try{
    if(Object.keys(dirtyClips).length)throw Error('Save new local edits before applying expert results; then refresh this preview.');
    const result=await api('/api/expert/commit',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:restoreContext.preview.token,choices:restoreContext.choices,reviewer})});
    restoreContext=null;$('recovery-body').textContent='Imported '+result.applied+' expert comparisons; '+result.deferred.length+' deferred. Original history is retained.';
    await loadBatch(batch);await loadBatchProgress();
  }catch(error){tell(error.message,true);}
};
window.addEventListener('beforeunload',event=>{if(Object.keys(dirtyClips).length || restoreContext?.edited){event.preventDefault();event.returnValue='Unsaved decisions';}});
(async()=>{try{
  catalog=await api('/api/catalog');
  if(catalog.app_version)$('app-version').textContent='v'+catalog.app_version;
  if(!catalog.capabilities?.includes('clip-merge-v1'))throw Error('Server upgrade in progress. Keep your backup and reconnect after the shared server restarts.');
  if(window.SIGNCORRA_WORKSPACE){
    const prefs=catalog.preferences;
    reviewer=prefs.reviewer;persistReviewerPreference(reviewer);
    $('speed').value=String(prefs.speed);$('loop').checked=prefs.loop;
    document.querySelector('.brand').hidden=true;$('reviewer').parentElement.hidden=true;
    for(const id of ['mark','assigned','import-expert'])$(id).hidden=true;
    if(catalog.review_mode==='expert')for(const id of ['outcomes','flags'])$(id).hidden=true;
    $('notes').readOnly=catalog.review_mode==='expert';$('notes').title='Read-only context from the original review';
    $('selection-guide').textContent='Match · Partial match · No. Comments can be added to each reference.';
    $('backup-help').textContent='Expert assignment: only the supplied reference videos are editable. Answers and per-video comments save automatically.';
  }
  Object.keys(catalog.batches).sort().forEach(name=>{const option=document.createElement('option');option.value=name;option.textContent=name;$('batch').append(option);});
  let initial=Object.keys(catalog.batches).sort()[0],target=null;
  if(window.SIGNCORRA_WORKSPACE){
    const settings=await api('/api/settings');
    target=settings.manifest.pairs[catalog.preferences.position]?.source;
    initial=Object.keys(catalog.batches).find(name=>catalog.batches[name].some(clip=>clip.clip_id===target)) || initial;
  }
  if(window.SIGNCORRA_TRANSPORT){
    const prefs=await window.SIGNCORRA_TRANSPORT.restore();
    if(prefs.batch && catalog.batches[prefs.batch])initial=prefs.batch;
    if(prefs.source && catalog.batches[initial].some(clip=>clip.clip_id===prefs.source))target=prefs.source;
  }
  await loadBatch(initial,target);loadBatchProgress();refreshRecoveryCount();
  if(window.SIGNCORRA_WORKSPACE)window.SIGNCORRA_WORKSPACE.ready();
  window.SIGNCORRA_TRANSPORT?.ready();
}catch(error){tell(error.message,true);}})();

window.addEventListener('pagehide',()=>{
  if(!window.SIGNCORRA_WORKSPACE)return;
  window.SIGNCORRA_WORKSPACE.leave();
  save().catch(()=>{});
});

window.addEventListener('keydown',event=>{
  if(!['ArrowLeft','ArrowRight'].includes(event.key) || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.repeat || !catalog || !items?.length || restoreContext)return;
  if(event.target?.closest?.('input,textarea,select,video,[contenteditable],[role="textbox"],[role="slider"]'))return;
  event.preventDefault();$(event.key==='ArrowLeft'?'previous':'next').click();
});
