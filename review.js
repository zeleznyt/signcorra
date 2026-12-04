'use strict';
/** Prepared expert assignments share one decision store across both views.
 * Simple displays one assigned pair. Advanced groups all assigned references for
 * the source; it cannot broaden assignment scope or restore excluded recordings.
 * Edits capture their exact pair and reviewer. Serialized saves never replace
 * later local edits with older acknowledgements. Unsent edits stay journaled.
 * Save & exit flushes every comment, stops media and makes this page inert.
 */
const $ = id => document.getElementById(id);
let data=null, home=null, position=0, chain=Promise.resolve(), pending=0, blocked=false;
let closed=false, closing=false, opening=false, journal={}, journalKey='';
const commentTimers=new Map(), cards=new Map();
const tabId=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
function tell(message,error=false){
  if(closed)return;
  $('status').textContent=message;
  $('status').classList.toggle('error',error);
}
async function api(path,body){
  if(closed)throw Error('SignCorra is closed. Relaunch the app to continue.');
  const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};
  const response=await fetch(path,options), value=await response.json();
  if(closed)throw Error('SignCorra is closed.');
  if(!response.ok)throw Error(value.error || 'Request failed');
  return value;
}
function pair(){return data.manifest.pairs[position];}
function review(identity=pair().id){return data.progress.reviews[identity] || {decision:null,comment:''};}
function preferences(){return data.progress.preferences;}
function saveJournal(){
  try{
    if(Object.keys(journal).length)localStorage.setItem(journalKey,JSON.stringify({project_id:data.manifest.project_id,edits:journal}));
    else localStorage.removeItem(journalKey);
  }catch(_){tell('Browser recovery storage is unavailable. Keep this page open until Saved is shown.',true);}
}
function enqueue(body){
  if(closed || blocked)return Promise.reject(Error('Saving is paused. Preserve the unsent backup before reopening.'));
  const projectId=data.manifest.project_id;
  pending++;tell('Saving…');
  const operation=chain.then(async()=>{
    if(blocked)throw Error('Saving is paused; preserve the unsent backup before reopening.');
    if(data.manifest.project_id!==projectId)throw Error('The active project changed before saving. Preserve the unsent backup.');
    const result=await api('/api/save',{...body,project_id:projectId,revision:data.progress.revision});
    data.progress.revision=result.revision;
    if(body.pair && JSON.stringify(journal[body.pair])===JSON.stringify(body)){
      delete journal[body.pair];saveJournal();
    }
  });
  chain=operation.catch(error=>{blocked=true;tell('UNSAVED: '+error.message,true);});
  return operation.finally(()=>{pending--;if(!pending && !blocked)tell('Saved on this computer.');});
}
function captureEdit(identity,decision,comment){
  const old=review(identity), name=$('reviewer').value.trim();
  const body={pair:identity,decision,comment,pair_reviewer:name};
  data.progress.reviews[identity]={decision,comment,reviewer:name,reviewed_at:old.reviewed_at};
  journal[identity]=body;saveJournal();return body;
}
function clearCommentTimer(identity){
  if(commentTimers.has(identity)){clearTimeout(commentTimers.get(identity));commentTimers.delete(identity);}
}
function stageComment(identity,comment){
  if(closed || closing || opening)return;
  const body=captureEdit(identity,review(identity).decision,comment);
  clearCommentTimer(identity);
  commentTimers.set(identity,setTimeout(()=>{
    commentTimers.delete(identity);enqueue(body).catch(()=>{});
  },500));
}
async function flush(){
  // A grouped view can have drafts for several reference comments.
  for(const identity of [...commentTimers.keys()]){
    clearCommentTimer(identity);if(journal[identity])enqueue(journal[identity]).catch(()=>{});
  }
  await chain;
  if(blocked)throw Error('Some edits are not saved. Download the unsent backup and keep this page open.');
}
function persistPreferences(){
  if(!data || closed || closing || opening)return;
  const prefs={reviewer:$('reviewer').value,mode:$('mode').value,position,speed:Number($('speed').value),loop:$('loop').checked};
  Object.assign(preferences(),prefs);enqueue({preferences:prefs}).catch(()=>{});
}
function videos(){return [...document.querySelectorAll('video')];}
function clearMedia(){
  videos().forEach(video=>{
    video.pause();video.onerror=null;video.removeAttribute('src');video.load();
  });
  for(const id of ['source-video','reference-video','advanced-source-video','reference-groups'])$(id).replaceChildren();
  cards.clear();
}
function makeVideo(identity){
  const video=document.createElement('video');
  video.src='/media?id='+encodeURIComponent(identity);video.controls=true;video.preload='auto';
  video.muted=true;video.playsInline=true;video.loop=$('loop').checked;
  const speed=()=>{video.defaultPlaybackRate=Number($('speed').value);video.playbackRate=Number($('speed').value);};
  speed();video.addEventListener('loadedmetadata',speed);video.addEventListener('play',speed);
  video.onerror=()=>tell('Video unavailable or changed. Keep the project folder complete and contact your coordinator.',true);
  return video;
}
function drawProgress(){
  const rows=data.manifest.pairs, done=rows.filter(p=>['yes','no'].includes(review(p.id).decision)).length;
  $('progress').textContent='Reviewed '+done+' / '+rows.length+' · Remaining '+(rows.length-done);
  $('progress-bar').max=rows.length;$('progress-bar').value=done;
  $('queue').replaceChildren();
  rows.forEach((p,index)=>{
    const button=document.createElement('button'), decision=review(p.id).decision;
    button.className=(decision || 'pending')+(index===position?' current':'');
    button.textContent=(index+1)+(decision==='yes'?' ✓':decision==='no'?' ×':'');
    button.title=p.source_labels.join(' / ')+' · '+p.reference_label;
    button.onclick=()=>navigate(index);$('queue').append(button);
  });
}
function decisionText(decision){return decision==='yes'?'Matched':decision==='no'?'Not matched':'Awaiting your decision';}
function updateReviewerControls(){
  const disabled=!$('reviewer').value.trim() || closed || closing || opening;
  for(const id of ['yes','no','comment'])$(id).disabled=disabled;
  for(const card of cards.values())for(const key of ['yes','no','comment'])card[key].disabled=disabled;
}
function drawDecision(){
  const current=review();
  for(const decision of ['yes','no']){
    $(decision).classList.toggle('selected',current.decision===decision);
    $(decision).setAttribute('aria-pressed',String(current.decision===decision));
  }
  $('pair-status').textContent=decisionText(current.decision);
  for(const [identity,card] of cards){
    const value=review(identity).decision;
    card.root.className='reference-card '+(value || 'pending');
    card.status.textContent=decisionText(value);
    for(const decision of ['yes','no']){
      card[decision].classList.toggle('selected',value===decision);
      card[decision].setAttribute('aria-pressed',String(value===decision));
    }
  }
  drawProgress();updateReviewerControls();
}
function choosePair(identity,decision,comment){
  if(closed || closing || opening)return;
  if(!$('reviewer').value.trim()){tell('Enter your annotator name first.',true);$('reviewer').focus();return;}
  clearCommentTimer(identity);
  enqueue(captureEdit(identity,decision,comment)).catch(()=>{});
  drawDecision();
}
function renderAdvanced(){
  const current=pair(), assigned=data.manifest.pairs.filter(p=>p.source===current.source), groups=new Map();
  $('advanced-source-label').textContent='Source · '+current.source_labels.join(' / ');
  $('advanced-source-video').append(makeVideo(current.source));
  $('advanced-source-comment').textContent=current.source_comment || '';
  $('reference-count').textContent=assigned.length+' assigned reference video'+(assigned.length===1?'':'s');
  assigned.forEach(p=>{
    const key=JSON.stringify([p.reference_resource || '',p.reference_label]);
    if(!groups.has(key)){
      const section=document.createElement('section'), heading=document.createElement('h3'), grid=document.createElement('div');
      section.className='reference-group';grid.className='reference-grid';
      heading.textContent=[p.reference_resource,p.reference_label].filter(Boolean).join(' · ');
      section.append(heading,grid);$('reference-groups').append(section);groups.set(key,grid);
    }
    const root=document.createElement('article'), caption=document.createElement('h4'), status=document.createElement('span');
    const actions=document.createElement('div'), label=document.createElement('label'), comment=document.createElement('textarea');
    caption.textContent='Reference #'+p.number+' · '+p.speaker;
    actions.className='actions';status.className='save';
    comment.value=review(p.id).comment || '';comment.maxLength=10000;comment.placeholder='Optional comment';
    label.textContent='Comment ';label.append(comment);
    const card={root,status,comment};
    for(const decision of ['yes','no']){
      const button=document.createElement('button');button.textContent=decision.toUpperCase();button.className='decision '+decision;
      button.onclick=()=>choosePair(p.id,decision,comment.value);actions.append(button);card[decision]=button;
    }
    comment.oninput=()=>stageComment(p.id,comment.value);
    root.append(caption,makeVideo(p.reference),actions,status,label);groups.get(key).append(root);cards.set(p.id,card);
  });
}
function sourcePositions(){
  const seen=new Set(),positions=[];
  data.manifest.pairs.forEach((value,index)=>{if(!seen.has(value.source)){seen.add(value.source);positions.push(index);}});
  return positions;
}
function updateNavigation(){
  const advanced=$('mode').value==='advanced';
  let index=position,total=data.manifest.pairs.length;
  if(advanced){const starts=sourcePositions();index=starts.findIndex(start=>data.manifest.pairs[start].source===pair().source);total=starts.length;}
  $('position').textContent=(advanced?'Source ':'Comparison ')+(index+1)+' / '+total;
  $('previous').textContent=advanced?'← Previous source':'← Previous';
  $('next').textContent=advanced?'Next source →':'Next →';
  $('previous').disabled=index===0;$('next').disabled=index===total-1;
}
function navigateNeighbor(direction){
  if(closed || closing || opening)return;
  if($('mode').value!=='advanced')return navigate(position+direction);
  const starts=sourcePositions(),index=starts.findIndex(start=>data.manifest.pairs[start].source===pair().source)+direction;
  if(index>=0 && index<starts.length)return navigate(starts[index]);
}
function render(){
  if(closed)return;
  const current=pair(), advanced=$('mode').value==='advanced';
  $('home').hidden=true;$('review').hidden=false;$('project-title').textContent=data.manifest.title;
  updateNavigation();
  $('advanced').hidden=!advanced;$('advanced-comparison').hidden=!advanced;$('simple-comparison').hidden=advanced;
  $('identities').textContent=current.source+' · assigned references only';
  clearMedia();
  if(advanced)renderAdvanced();
  else{
    $('source-label').textContent='Source · '+current.source_labels.join(' / ');
    $('reference-label').textContent='Reference · '+current.reference_label+' · '+current.speaker;
    $('source-video').append(makeVideo(current.source));$('reference-video').append(makeVideo(current.reference));
    $('comment').value=review().comment || '';
    $('source-comment').textContent=current.source_comment || 'No original comment.';
  }
  drawDecision();
}
async function navigate(index){
  if(closed || closing || opening)return;
  try{await flush();if(closed || closing || opening)return;position=Math.max(0,Math.min(index,data.manifest.pairs.length-1));persistPreferences();render();}
  catch(error){tell(error.message,true);}
}
function journalEntries(){
  const result=[];
  for(let i=0;i<localStorage.length;i++){
    const key=localStorage.key(i);
    if(key?.startsWith('SignCorra-portable-'+data.manifest.project_id+'-') && key!==journalKey){
      try{const value=JSON.parse(localStorage.getItem(key));if(value.project_id===data.manifest.project_id && Object.keys(value.edits || {}).length)result.push({key,value});}catch(_){}
    }
  }
  return result;
}
async function openProject(path){
  if(closed || closing || opening)return;
  opening=true;disableInputs(true);
  try{
    await flush();
    tell(path?'Opening project…':'Choose a project folder in the selection window. Check the Windows taskbar if it is behind your browser.');
    const opened=await api('/api/open',{path});
    if(closed)return;
    if(opened.cancelled){tell('Project selection cancelled. Your current project is unchanged.');return;}
    data=opened;position=preferences().position || 0;blocked=false;chain=Promise.resolve();journal={};
    journalKey='SignCorra-portable-'+data.manifest.project_id+'-'+tabId;
    $('reviewer').value=preferences().reviewer || home.reviewer || '';$('mode').value=preferences().mode || 'simple';
    $('speed').value=String(preferences().speed || 1);$('loop').checked=preferences().loop!==false;
    $('recovery').hidden=!journalEntries().length;render();
    tell($('reviewer').value?'Project opened. Work saves on this computer.':'Enter your annotator name to start reviewing.');
  }catch(error){tell(error.message,true);}
  finally{
    opening=false;
    if(!closed){disableInputs(false);updateReviewerControls();if(data)updateNavigation();}
  }
}
async function showHome(){
  if(closed || closing || opening)return;
  try{
    await flush();home=await api('/api/home');$('version').textContent='v'+home.version;
    clearMedia();$('home').hidden=false;$('review').hidden=true;$('continue').disabled=!home.last_project;$('recent').replaceChildren();
    home.recent.forEach(project=>{
      const button=document.createElement('button'),title=document.createElement('strong'),path=document.createElement('small');
      button.className='recent';title.textContent=project.title;path.textContent=project.path;button.append(title,path);
      button.onclick=()=>openProject(project.path);$('recent').append(button);
    });
    tell('Choose a project.');
  }catch(error){tell(error.message,true);}
}
function download(value,name){
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'})), link=document.createElement('a');
  link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function disableInputs(disabled){document.querySelectorAll('button,input,select,textarea').forEach(element=>element.disabled=disabled);}
async function exitWorkspace(){
  if(closed || closing || opening)return;
  closing=true;disableInputs(true);
  try{
    await flush();await api('/api/shutdown',{});
    clearMedia();$('home').hidden=true;$('review').hidden=true;$('closed').hidden=false;
    tell('All work saved. SignCorra has stopped. You can close this browser tab.');
    closed=true;
  }catch(error){
    closing=false;disableInputs(false);if(data && !$('review').hidden)render();tell(error.message,true);
  }
}
$('yes').onclick=()=>choosePair(pair().id,'yes',$('comment').value);
$('no').onclick=()=>choosePair(pair().id,'no',$('comment').value);
$('comment').oninput=()=>stageComment(pair().id,$('comment').value);
$('previous').onclick=()=>navigateNeighbor(-1);$('next').onclick=()=>navigateNeighbor(1);
$('next-pending').onclick=()=>{
  if(closed || closing || opening)return;
  const rows=data.manifest.pairs;
  for(let offset=1;offset<=rows.length;offset++){const next=(position+offset)%rows.length;if(!review(rows[next].id).decision){navigate(next);return;}}
  tell('Every comparison has a YES/NO decision. You can export the results.');
};
$('reviewer').oninput=updateReviewerControls;
$('reviewer').onchange=()=>{updateReviewerControls();persistPreferences();};
$('mode').onchange=async()=>{
  if(!data || closed || closing || opening)return;
  try{await flush();persistPreferences();render();tell($('mode').value==='advanced'?'Advanced: compare all assigned references for this source.':'Simple: review one comparison at a time.');}
  catch(error){$('mode').value=preferences().mode;tell(error.message,true);}
};
$('speed').onchange=()=>{
  videos().forEach(video=>{video.defaultPlaybackRate=Number($('speed').value);video.playbackRate=Number($('speed').value);});persistPreferences();
};
$('loop').onchange=()=>{videos().forEach(video=>video.loop=$('loop').checked);persistPreferences();};
$('play').onclick=async()=>{
  if(closed || closing || opening)return;
  try{await Promise.all(videos().map(video=>{video.defaultPlaybackRate=Number($('speed').value);video.playbackRate=Number($('speed').value);return video.play();}));}
  catch(error){tell('Playback could not start: '+error.message,true);}
};
$('pause').onclick=()=>videos().forEach(video=>video.pause());
$('reset').onclick=()=>videos().forEach(video=>{video.pause();video.currentTime=0;});
$('home-button').onclick=showHome;$('continue').onclick=()=>openProject(home.last_project);
$('open').onclick=()=>openProject(null);$('open-path').onclick=()=>openProject($('project-path').value);
$('export').onclick=async()=>{
  if(closed || closing || opening)return;
  try{await flush();const value=await api('/api/results');download(value,'SignCorra-results-'+data.manifest.project_id.slice(0,8)+'.json');tell('Results exported. Send the JSON file to your coordinator and keep it outside this review folder.');}
  catch(error){tell(error.message,true);}
};
$('download-draft').onclick=()=>download({project_id:data.manifest.project_id,edits:journal,previous:journalEntries()},'SignCorra-unsent-backup.json');
$('recover').onclick=async()=>{
  if(closed || closing || opening)return;
  try{
    await flush();
    for(const entry of journalEntries()){
      for(const body of Object.values(entry.value.edits)){
        if(!data.manifest.pairs.some(p=>p.id===body.pair))throw Error('Unsent edit belongs to an unknown comparison');
        const current=data.progress.reviews[body.pair];
        if(current && !confirm('An unsent edit differs from saved work. Restore it for comparison '+(data.manifest.pairs.findIndex(p=>p.id===body.pair)+1)+'?'))continue;
        await enqueue(body);data.progress.reviews[body.pair]={decision:body.decision,comment:body.comment,reviewer:body.pair_reviewer};
      }
      localStorage.removeItem(entry.key);
    }
    $('recovery').hidden=true;render();
  }catch(error){tell(error.message,true);}
};
$('exit').onclick=exitWorkspace;
window.addEventListener('beforeunload',event=>{
  if(pending || commentTimers.size || Object.keys(journal).length){event.preventDefault();event.returnValue='Some edits are not saved yet';}
});
(async()=>{
  try{
    const token=location.hash.slice(1);
    if(token){await api('/api/session',{token});history.replaceState(null,'',location.pathname);}
    await showHome();
    try{const active=await api('/api/project');if(active.manifest)await openProject(home.last_project);}catch(_){}
  }catch(error){tell(error.message,true);}
})();
