/** Local interface for a remote data service. No prepared-project reinterpretation.
 * Shared save/recovery protocols and exact reference numbers stay unchanged.
 * Personal reviewer/position settings and sequence-guarded unsent copies live in
 * the desktop's private state so a changed tunnel/browser port cannot erase them.
 */
'use strict';
const remoteParams=new URLSearchParams(location.search);
let remoteCheckpointChain=Promise.resolve(),remoteSequence=0,remotePrefsChain=Promise.resolve(),remoteSavedDrafts=[],remoteDraftClients=new Map();
window.SIGNCORRA_TRANSPORT={
  id:remoteParams.get('session'),profile:remoteParams.get('profile'),
  url(path){return '/remote-api/'+encodeURIComponent(this.id)+path;},
  async client(path,body){
    const response=await fetch('/remote-client/'+encodeURIComponent(this.id)+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const value=await response.json();if(!response.ok)throw Error(value.error || 'Local remote-project settings unavailable');return value;
  },
  checkpoint(content,key){
    if(!remoteDraftClients.has(batch))remoteDraftClients.set(batch,pageId+'-'+remoteDraftClients.size);
    const body={client:remoteDraftClients.get(batch),sequence:++remoteSequence,key,content};this.lastCheckpoint=body;
    remoteCheckpointChain=remoteCheckpointChain.catch(()=>{}).then(()=>this.client('/checkpoint',body));
    remoteCheckpointChain.catch(()=>tell('Local draft copy could not be saved. Keep this tab open and download a batch backup.',true));
  },
  activeReviewer(){try{return parent.document.getElementById('reviewer')?.value ?? reviewer;}catch(_){return reviewer;}},
  status(kind,text){parent.postMessage({type:'signcorra:remote-status',session:this.id,kind,text},location.origin);},
  remember(){
    if(!catalog || !batch || !items?.length)return;
    const value={reviewer,batch,source:item().clip_id,speed:Number($('speed').value),loop:$('loop').checked,mode:this.mode,reference:this.reference};
    if(JSON.stringify(value)===JSON.stringify(this.lastPreferences))return;
    this.lastPreferences=value;
    remotePrefsChain=remotePrefsChain.catch(()=>{}).then(()=>this.client('/preferences',value));
    remotePrefsChain.catch(()=>tell('Personal remote settings could not be saved on this computer.',true));
  },
  async restore(){
    const prefs=await this.client('/preferences');this.loadedPreferences=prefs;this.mode=prefs.mode || 'advanced';this.reference=prefs.reference || '';this.lastPreferences=null;
    if(typeof prefs.reviewer==='string'){reviewer=prefs.reviewer;persistReviewerPreference(reviewer);}
    if(prefs.speed)$('speed').value=String(prefs.speed);
    if(typeof prefs.loop==='boolean')$('loop').checked=prefs.loop;
    remoteSavedDrafts=await this.client('/drafts');
    for(const record of remoteSavedDrafts){
      if(record.content.catalog_sha256===catalog.catalog_sha256)localStorage.setItem(record.key,JSON.stringify(record.content));
    }
    return prefs;
  },
  async removed(key){
    const draft=remoteSavedDrafts.find(record=>record.key===key);
    if(draft)await this.client('/clear-draft',{client:draft.client,sequence:draft.sequence});
  },
  ready(){
    this.install();this.remember();
    const requireName=event=>{
      const target=event.target?.closest?.('textarea,[data-match],[data-partial],[data-no],#mark,#outcomes,#flags,.group h3 button');
      if(target && !this.activeReviewer().trim()){event.preventDefault();event.stopImmediatePropagation();tell('Enter your annotator name in the header first.',true);return;}
      if(target)this.prepareEdit();
    };
    document.addEventListener('click',requireName,true);document.addEventListener('beforeinput',requireName,true);
    $('reviewer').addEventListener('input',()=>this.remember());
    for(const id of ['reviewer','speed','loop'])$(id).addEventListener('change',()=>this.remember());
    const style=document.createElement('style');style.textContent='.brand{display:none!important}';document.head.append(style);
    parent.postMessage({type:'signcorra:remote-ready',session:this.id,reviewer,mode:this.mode},location.origin);
  }
};
window.addEventListener('message',async event=>{
  const transport=window.SIGNCORRA_TRANSPORT,message=event.data;
  if(event.origin!==location.origin || event.source!==parent || !['signcorra:remote-flush','signcorra:remote-settings'].includes(message?.type) || message.session!==transport.id)return;
  // A mode-only change is presentation, not leaving the project. Keep pending
  // autosaves/recovery intact and do not wait for network or local disk queues.
  // Reviewer changes and actual disconnect still flush through the guarded path.
  if(message.type==='signcorra:remote-settings' && message.reviewer===reviewer && ['simple','advanced'].includes(message.mode) && !restoreContext?.edited){
    transport.mode=message.mode;render();document.activeElement?.blur?.();document.body.tabIndex=-1;document.body.focus();transport.remember();
    parent.postMessage({type:'signcorra:remote-flushed',session:transport.id,request:message.request,reviewer,mode:transport.mode},location.origin);return;
  }
  let saveError=null;
  try{clearTimeout(timer);await save();}catch(error){saveError=error;}
  try{
    // Even when the remote write fails, finish local recovery/preferences before
    // reporting that Disconnect was refused. A quick reload must retain them.
    await remoteCheckpointChain;transport.lastPreferences=null;transport.remember();await remotePrefsChain;
    if(saveError)throw saveError;
    if(Object.keys(dirtyClips).length || restoreContext?.edited)throw Error('Remote work is not saved. Preserve a batch backup and resolve pending edits before leaving.');
    if(message.type==='signcorra:remote-settings'){
      if(!['simple','advanced'].includes(message.mode) || typeof message.reviewer!=='string' || !message.reviewer.trim() || message.reviewer.length>200)throw Error('Choose a valid mode and annotator name.');
      reviewer=message.reviewer;persistReviewerPreference(reviewer);$('reviewer').value=reviewer;transport.mode=message.mode;render();document.activeElement?.blur?.();document.body.tabIndex=-1;document.body.focus();transport.remember();await remotePrefsChain;
    }
    parent.postMessage({type:'signcorra:remote-flushed',session:transport.id,request:message.request,reviewer,mode:transport.mode},location.origin);
  }catch(error){parent.postMessage({type:'signcorra:remote-flushed',session:transport.id,request:message.request,error:error.message,reviewer,mode:transport.mode},location.origin);}
});

/** A presentation of the same original-numbered clip states, never a new store. */
Object.assign(window.SIGNCORRA_TRANSPORT,{
  mode:'advanced',reference:'',installed:false,pairs:null,navigationDirection:0,navigationBusy:false,navigationChain:Promise.resolve(),
  comparisons(){
    if(!this.pairs)this.pairs=Object.entries(catalog.batches).flatMap(([name,clips])=>clips.flatMap(clip=>sampledReferences(referenceChoices(catalog,clip)).map(ref=>({batch:name,source:clip.clip_id,reference:ref.clip_id,number:ref.number}))));
    return this.pairs;
  },
  displayReferences(refs){
    if(!refs.some(ref=>ref.clip_id===this.reference))this.reference=refs[0]?.clip_id || '';
    return this.mode==='simple'?refs.filter(ref=>ref.clip_id===this.reference):refs;
  },
  currentReference(){return sampledReferences(referenceChoices(catalog,item())).find(ref=>ref.clip_id===this.reference);},
  focusReference(identity){this.reference=identity;this.remember();},
  decision(ref){
    if(!ref)return '';
    const value=state();
    if(selectionNumbers(value,referenceChoices(catalog,item()).length).includes(ref.number))return 'yes';
    if(parseNumbers(value.partial_matches || '',referenceChoices(catalog,item()).length).includes(ref.number))return 'partial';
    if((value.rejected_numbers || []).includes(ref.number) || value.reviewed && !needsExpertReview(value))return 'no';
    return '';
  },
  navigateComparison(direction){
    if(![-1,1].includes(direction))return;
    // Queue every keypress as a step; the cursor is read only after the prior
    // async load finishes, so batch changes cannot fall back to stale item state.
    this.navigationDirection+=direction;
    if(!this.navigationBusy){
      this.navigationBusy=true;
      this.navigationChain=this.drainNavigation();
    }
    return this.navigationChain;
  },
  async drainNavigation(){
    try{
      while(this.navigationDirection){
        const direction=Math.sign(this.navigationDirection);
        this.navigationDirection-=direction;
        if(restoreContext?.edited)throw Error('Finish or close the recovery preview before navigating.');
        await save();
        if(Object.keys(dirtyClips).length)throw Error('Resolve pending edits before navigating.');
        const pairs=this.comparisons();
        const index=pairs.findIndex(pair=>pair.batch===batch && pair.source===item().clip_id && pair.reference===this.reference);
        if(index<0)throw Error('Current comparison is missing from the frozen navigation list.');
        const next=pairs[index+direction];
        if(!next){this.navigationDirection=0;break;}
        this.reference=next.reference;
        if(next.batch===batch){
          current=items.findIndex(clip=>clip.clip_id===next.source);
          active=0;
          render();
        }else await loadBatch(next.batch,next.source);
        this.remember();
      }
    }catch(error){this.navigationDirection=0;tell(error.message,true);}
    finally{this.navigationBusy=false;}
  },
  choose(decision){
    const ref=this.currentReference();if(!ref)return;
    reviewer=this.activeReviewer();if(!reviewer.trim()){tell('Enter your annotator name in the header first.',true);return;}
    desktopChoice(ref.number,decision);this.layout();
  },
  prepareEdit(){
    const value=state();if(!value.reviewed || needsExpertReview(value))return;
    const refs=sampledReferences(referenceChoices(catalog,item())),full=new Set(selectionNumbers(value,referenceChoices(catalog,item()).length));
    value.rejected_numbers=[...new Set([...(value.rejected_numbers || []),...refs.filter(ref=>!full.has(ref.number)).map(ref=>ref.number)])];
  },
  afterChoice(){
    const refs=sampledReferences(referenceChoices(catalog,item()));
    const full=new Set(selectionNumbers(state(),referenceChoices(catalog,item()).length)),partial=new Set(parseNumbers(state().partial_matches || '',referenceChoices(catalog,item()).length)),no=new Set(state().rejected_numbers || []);
    if(refs.every(ref=>full.has(ref.number) || partial.has(ref.number) || no.has(ref.number)) && reviewer.trim() && !completionProblem(item(),state(),referenceChoices(catalog,item()),reviewer)){
      state().reviewed=true;state().reviewed_by=reviewer;state().reviewed_at=new Date().toISOString();
    }
  },
  install(){
    const prefs=this.loadedPreferences || {};
    window.SignCorraLayout.install(prefs,settings=>{remotePrefsChain=remotePrefsChain.catch(()=>{}).then(()=>this.client('/preferences',settings));});
    $('reviewer').parentElement.hidden=true;$('mark').hidden=true;
    this.playback=document.querySelector('#main>section:nth-child(2)>.controls');
    this.playbackParent=this.playback.parentElement;this.playbackAnchor=this.playback.nextSibling;
    const toolbar=document.createElement('div');toolbar.id='remote-simple-toolbar';toolbar.className='controls';
    const previous=document.createElement('button'),next=document.createElement('button'),position=document.createElement('strong');
    previous.id='remote-simple-previous';next.id='remote-simple-next';position.id='remote-simple-position';previous.textContent='← Previous';next.textContent='Next →';
    toolbar.tabIndex=-1;
    for(const [button,direction] of [[previous,-1],[next,1]]){
      button.onclick=()=>{
        toolbar.focus({preventScroll:true});
        return this.navigateComparison(direction);
      };
    }
    toolbar.append(previous,position,next);$('main').before(toolbar);
    const saveNow=document.createElement('button');
    saveNow.type='button';saveNow.textContent='Save now';
    saveNow.onclick=()=>$('retry').click();
    toolbar.append(saveNow);
    const location=document.createElement('p');
    location.id='remote-simple-location';location.className='hint';
    toolbar.after(location);
    const extra=document.createElement('section');extra.id='remote-simple-extra';
    const question=document.createElement('h2');question.textContent='Do the source and reference videos show the same form of signing?';
    const choices=document.createElement('div');choices.className='remote-simple-choices';
    for(const [id,text,decision] of [['remote-simple-yes','YES','yes'],['remote-simple-no','NO','no']]){
      const button=document.createElement('button');button.id=id;button.textContent=text;button.onclick=()=>this.choose(decision);choices.append(button);
    }
    const status=document.createElement('p');status.id='remote-simple-decision';
    const context=document.createElement('p');context.id='remote-simple-context';context.style.whiteSpace='pre-wrap';
    const label=document.createElement('label');label.textContent='Your comment about this comparison';
    const comment=document.createElement('textarea');comment.id='remote-simple-comment';comment.maxLength=10000;
    comment.oninput=()=>{const ref=this.currentReference();if(!ref || !catalog.capabilities.includes('pair-comments-v1'))return;state().pair_comments ||= {};state().pair_comments[String(ref.number)]=comment.value;changed(false);};
    const help=document.createElement('p');help.id='remote-simple-comment-help';help.className='hint';
    label.append(comment);extra.append(question,choices,status,context,label,help);$('main').after(extra);
    const style=document.createElement('style');style.textContent=`
      #remote-simple-toolbar,#remote-simple-extra,#remote-simple-location{display:none}body.remote-simple #remote-simple-location{display:block;margin:0 1rem .5rem}body.remote-simple #remote-simple-toolbar{display:flex;padding:.6rem 1rem;flex-wrap:wrap;gap:.6rem}body.remote-simple #remote-simple-extra{display:block;max-width:1000px;margin:0 auto;padding:1rem}
      .remote-simple-choices{display:flex;justify-content:center;gap:1rem}.remote-simple-choices button{font-size:1.2rem;font-weight:bold;padding:.7rem 2rem}#remote-simple-extra>h2,#remote-simple-decision{text-align:center}#remote-simple-context{background:#edf3f5;padding:.7rem;border-radius:6px}
      #remote-simple-yes{border:3px solid #31985a}#remote-simple-yes.selected{background:#c9eed5}#remote-simple-no{border:3px solid #c74750}#remote-simple-no.selected{background:#ffd9dc}
      body.remote-simple>#desktop-tools,body.remote-simple>nav,body.remote-simple #source-comments,body.remote-simple #source-review,body.remote-simple #mark,body.remote-simple #sampling-note,body.remote-simple #reference-summary,body.remote-simple #main>section:nth-child(2)>h2,body.remote-simple #playback-status,body.remote-simple #groups .group>h3,body.remote-simple .video-actions,body.remote-simple .reference-comments{display:none!important}
      body.remote-simple #main{grid-template-columns:1fr 1fr;gap:1rem;max-width:1100px;margin:auto}body.remote-simple .sticky{position:static;display:flex;flex-direction:column}body.remote-simple #source-labels{order:-1}body.remote-simple .sticky>h1{display:none}body.remote-simple #groups .alternative-row,body.remote-simple #groups .group,body.remote-simple #groups article{border:0;box-shadow:none;background:transparent;padding:0;margin:0}body.remote-simple #groups .grid{display:block}body.remote-simple video{max-height:38vh}body.remote-simple .controls{align-items:center}body.remote-simple #source-labels{font-size:1rem;margin:0 0 .5rem;min-height:2.5rem;display:flex;align-items:center}body.remote-simple #clip-id,body.remote-simple #clip-result{display:none}body.remote-simple #source{padding:0;border:0;margin:0}body.remote-simple #groups article>strong{display:flex;align-items:center;min-height:2.5rem;margin:0 0 .5rem;font-size:1rem}body.remote-simple #main>section{padding:0}body.remote-simple #main video{display:block;width:100%;height:38vh;object-fit:contain;margin:0}
      @media(max-width:700px){body.remote-simple #main{grid-template-columns:1fr}}`;
    document.head.append(style);this.installed=true;
    if(window.ResizeObserver){this.labelObserver=new ResizeObserver(()=>this.alignSimpleLabels());this.labelObserver.observe($('main'));}
    this.layout();
  },
  alignSimpleLabels(){
    const source=$('source-labels'),reference=document.querySelector('#groups article>strong');
    if(!source || !reference)return;source.style.minHeight='';reference.style.minHeight='';
    if(this.mode!=='simple')return;
    // Share the actual caption height: long alternative labels must not push
    // only one video down, including after resizing the browser window.
    const height=Math.ceil(Math.max(source.getBoundingClientRect().height,reference.getBoundingClientRect().height));
    source.style.minHeight=height+'px';reference.style.minHeight=height+'px';
  },
  layout(){
    if(!this.installed || !items?.length)return;
    window.SignCorraLayout.update();
    document.body.classList.toggle('remote-simple',this.mode==='simple');
    if(this.mode==='simple')$('remote-simple-toolbar').append(this.playback);else this.playbackParent.insertBefore(this.playback,this.playbackAnchor);
    const ref=this.currentReference(),answer=this.decision(ref),pairs=this.comparisons(),index=pairs.findIndex(pair=>pair.batch===batch && pair.source===item().clip_id && pair.reference===this.reference);
    $('remote-simple-location').textContent='Batch '+batch+' · Sample '+(current+1)+(ref?' · Reference '+ref.number:'');
    $('remote-simple-position').textContent='Comparison '+(index+1)+' / '+pairs.length;
    $('remote-simple-previous').disabled=index<=0;$('remote-simple-next').disabled=index>=pairs.length-1;
    $('remote-simple-yes').classList.toggle('selected',answer==='yes');$('remote-simple-no').classList.toggle('selected',answer==='no');
    $('remote-simple-yes').setAttribute('aria-pressed',String(answer==='yes'));$('remote-simple-no').setAttribute('aria-pressed',String(answer==='no'));
    $('remote-simple-decision').textContent=answer==='yes'?'Matching':answer==='no'?'Not matching':answer==='partial'?'Partial match · choose YES or NO to resolve':'Not answered yet';
    const prior=[state().notes?'Previous source comment: '+state().notes:'',(state().flags || []).some(flag=>!['no_match','partial_group'].includes(flag))?'Source review issues: '+state().flags.filter(flag=>!['no_match','partial_group'].includes(flag)).map(flag=>({...OUTCOME_LABELS,...FLAG_LABELS}[flag] || flag)).join(' · '):''].filter(Boolean).join('\n');
    $('remote-simple-context').textContent=prior;$('remote-simple-context').hidden=!prior;
    const card=ref?document.querySelector('[data-number="'+ref.number+'"]'):null;if(this.mode==='simple' && card)card.querySelector('strong').textContent=groupTitle(ref.label)+' · signer '+ref.speaker;
    const input=$('remote-simple-comment');if(document.activeElement!==input)input.value=ref?state().pair_comments?.[ref.number] || '':'';
    input.disabled=!ref || !catalog.capabilities.includes('pair-comments-v1');
    $('remote-simple-comment-help').textContent=input.disabled?'Per-video comments require the current remote data service. Existing source comments are preserved and editable in Advanced.':'';
    this.alignSimpleLabels();this.remember();
  }
});
window.addEventListener('message',event=>{
  const transport=window.SIGNCORRA_TRANSPORT,message=event.data;
  if(event.origin!==location.origin || event.source!==parent || message?.type!=='signcorra:remote-navigate' || message.session!==transport.id || ![-1,1].includes(message.direction) || restoreContext || document.querySelector('dialog[open]'))return;
  if(transport.mode==='simple')transport.navigateComparison(message.direction);
  else $(message.direction<0?'previous':'next').click();
});

window.addEventListener('message',event=>{
  const transport=window.SIGNCORRA_TRANSPORT,message=event.data;
  if(event.origin!==location.origin || event.source!==parent || message?.type!=='signcorra:remote-play' || message.session!==transport.id)return;
  if(transport.mode==='simple' && transport.installed && !restoreContext && !document.querySelector('dialog[open]'))$('play').click();
});
window.addEventListener('keydown',event=>{
  if(event.key!==' ' || event.repeat || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey)return;
  const transport=window.SIGNCORRA_TRANSPORT;
  if(transport.mode!=='simple' || !transport.installed || restoreContext || document.querySelector('dialog[open]'))return;
  if(event.target?.closest?.('button,input,textarea,select,summary,a,video,[contenteditable],dialog'))return;
  event.preventDefault();$('play').click();
},true);
window.addEventListener('keydown',event=>{
  if(window.SIGNCORRA_TRANSPORT.mode!=='simple' || !['ArrowLeft','ArrowRight'].includes(event.key) || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.repeat || restoreContext || event.target?.closest?.('input,textarea,select,video,[contenteditable]'))return;
  event.preventDefault();event.stopImmediatePropagation();window.SIGNCORRA_TRANSPORT.navigateComparison(event.key==='ArrowLeft'?-1:1);
},true);

// Unload must not depend on a queued debounce when the last-tab grace is short.
// Beacons are redundant, sequence-guarded copies; they do not accept annotations.
// Large drafts retain browser storage and the unsaved-work warning/backup path.
window.addEventListener('pagehide',()=>{
  const transport=window.SIGNCORRA_TRANSPORT;
  for(const [path,value] of [['/preferences',transport.lastPreferences],['/checkpoint',transport.lastCheckpoint]]){
    if(!value)continue;const blob=new Blob([JSON.stringify(value)],{type:'application/json'});
    if(blob.size<60000)try{navigator.sendBeacon('/remote-client/'+encodeURIComponent(transport.id)+path,blob);}catch(_){}
  }
});
