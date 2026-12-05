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
const commentTimers=new Map();
let frameActive=false,frameReady=null,resolveFrame=null;
const frameRequests=new Map();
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
async function flushMatching(){
  if(!frameActive)return;
  let readyTimeout;
  try{await Promise.race([frameReady,new Promise((_,reject)=>{readyTimeout=setTimeout(()=>reject(Error('Advanced is still loading. Check its message before leaving.')),30000);})]);}
  finally{clearTimeout(readyTimeout);}
  const requestId=Date.now().toString(36)+Math.random().toString(36).slice(2);
  await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{frameRequests.delete(requestId);reject(Error('Advanced did not confirm saving. Keep this page open and download a backup.'));},30000);
    frameRequests.set(requestId,{resolve,reject,timer});
    $('matching-frame').contentWindow.postMessage({type:'signcorra:flush',request_id:requestId,project_id:data.manifest.project_id},location.origin);
  });
  const fresh=await api('/api/project');
  data.progress=fresh.progress;position=data.progress.preferences.position;
  $('speed').value=String(preferences().speed);$('loop').checked=preferences().loop;
}
function detachMatching(){
  if(!frameActive)return;
  $('matching-frame').src='about:blank';frameActive=false;frameReady=null;
  $('matching-panel').hidden=true;
}
window.addEventListener('message',event=>{
  if(event.origin!==location.origin || event.source!==$('matching-frame').contentWindow || event.data?.project_id!==data?.manifest.project_id)return;
  if(event.data.type==='signcorra:ready'){resolveFrame?.();return;}
  if(event.data.type==='signcorra:flushed'){
    const pending=frameRequests.get(event.data.request_id);if(!pending)return;
    clearTimeout(pending.timer);frameRequests.delete(event.data.request_id);
    event.data.error?pending.reject(Error(event.data.error)):pending.resolve();
  }
});
async function flush(){
  await flushMatching();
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
  for(const id of ['source-video','reference-video'])$(id).replaceChildren();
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

}
function decisionText(decision){return decision==='yes'?'Matched':decision==='no'?'Not matched':'Awaiting your decision';}
function updateReviewerControls(){
  const disabled=!$('reviewer').value.trim() || closed || closing || opening;
  for(const id of ['yes','no','comment'])$(id).disabled=disabled;
}
function drawDecision(){
  const current=review();
  for(const decision of ['yes','no']){
    $(decision).classList.toggle('selected',current.decision===decision);
    $(decision).setAttribute('aria-pressed',String(current.decision===decision));
  }
  $('pair-status').textContent=decisionText(current.decision);
  drawProgress();updateReviewerControls();
}
function choosePair(identity,decision,comment){
  if(closed || closing || opening)return;
  if(!$('reviewer').value.trim()){tell('Enter your annotator name first.',true);$('reviewer').focus();return;}
  clearCommentTimer(identity);
  enqueue(captureEdit(identity,decision,comment)).catch(()=>{});
  drawDecision();
}
function updateNavigation(){
  $('position').textContent='Comparison '+(position+1)+' / '+data.manifest.pairs.length;
  $('previous').disabled=position===0;$('next').disabled=position===data.manifest.pairs.length-1;
}
function navigateNeighbor(direction){return navigate(position+direction);}
function render(){
  if(closed)return;
  const current=pair(), advanced=$('mode').value==='advanced';
  $('home').hidden=true;$('session-controls').hidden=false;$('home-button').hidden=false;
  $('workspace-export').hidden=!advanced;
  if(advanced){
    clearMedia();$('review').hidden=true;$('matching-panel').hidden=false;
    if(!frameActive){
      frameActive=true;frameReady=new Promise(resolve=>{resolveFrame=resolve;});
      $('matching-frame').src='/matching/?project_id='+encodeURIComponent(data.manifest.project_id);
    }
    tell('Advanced matching workspace · '+data.manifest.title);
    return;
  }
  detachMatching();$('review').hidden=false;$('project-title').textContent=data.manifest.title;
  updateNavigation();
  clearMedia();
  {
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
    $('recovery').hidden=!journalEntries().length;
    home=await api('/api/home');paintRecentProjects();
    detachMatching();clearMedia();$('review').hidden=true;$('home').hidden=false;
    $('session-controls').hidden=true;$('home-button').hidden=true;populateWelcome();
    tell('Project selected. Confirm your name and mode, then start reviewing.');
  }catch(error){tell(error.message,true);}
  finally{
    opening=false;
    if(!closed){disableInputs(false);updateReviewerControls();updateWelcome();if(data)updateNavigation();}
  }
}
async function showHome(){
  if(closed || closing || opening)return;
  try{
    await flush();home=await api('/api/home');$('version').textContent='v'+home.version;
    detachMatching();clearMedia();$('home').hidden=false;$('review').hidden=true;$('session-controls').hidden=true;$('home-button').hidden=true;$('continue').disabled=!home.last_project;$('recent').replaceChildren();
    paintRecentProjects();
    populateWelcome();tell('Choose your project, name and mode.');
  }catch(error){tell(error.message,true);}
}
function paintRecentProjects(){
  $('recent').replaceChildren();
    home.recent.forEach(project=>{
      const button=document.createElement('button'),title=document.createElement('strong'),path=document.createElement('small');
      button.className='recent';title.textContent=project.title;path.textContent=project.path;button.append(title,path);
      button.onclick=()=>openProject(project.path);$('recent').append(button);
    });
}
function populateWelcome(){
  $('selected-project').textContent=data?data.manifest.title:'Choose a project folder';
  $('selected-path').textContent=data?(home?.last_project || ''):'';
  $('welcome-reviewer').value=data?(preferences().reviewer || home?.reviewer || ''):(home?.reviewer || '');
  $('welcome-mode').value=data?(preferences().mode || 'simple'):'simple';
  $('start').textContent=data && Object.keys(data.progress.reviews).length?'Continue reviewing':'Start reviewing';
  updateWelcome();
}
function updateWelcome(){$('start').disabled=!data || !$('welcome-reviewer').value.trim();}
async function startProject(){
  if(!data || closed || closing || opening)return;
  const name=$('welcome-reviewer').value.trim();if(!name){tell('Enter your annotator name first.',true);return;}
  $('reviewer').value=name;$('mode').value=$('welcome-mode').value;
  persistPreferences();
  try{await flush();render();}catch(error){tell(error.message,true);}
}
$('welcome-reviewer').oninput=updateWelcome;
$('welcome-mode').onchange=updateWelcome;
$('start').onclick=startProject;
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
    detachMatching();clearMedia();$('home').hidden=true;$('review').hidden=true;$('closed').hidden=false;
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
$('reviewer').onchange=async()=>{
  try{await flush();updateReviewerControls();persistPreferences();await chain;if(blocked)throw Error('Settings were not saved. Keep this page open.');if(frameActive){detachMatching();render();}}
  catch(error){tell(error.message,true);}
};
$('mode').onchange=async()=>{
  if(!data || closed || closing || opening)return;
  try{await flush();persistPreferences();await chain;if(blocked)throw Error('Settings were not saved. Keep this page open.');render();tell($('mode').value==='advanced'?'Advanced matching workspace.':'Simple: review one comparison at a time.');}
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
$('home-button').onclick=showHome;
$('continue').onclick=async()=>{
  if(!data)await openProject(home.last_project);
  if(data && $('welcome-reviewer').value.trim())await startProject();
  else $('welcome-reviewer').focus();
};
$('open').onclick=()=>openProject(null);$('open-path').onclick=()=>openProject($('project-path').value);
$('workspace-export').onclick=()=>$('export').onclick();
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
