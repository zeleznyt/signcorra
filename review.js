'use strict';
/** Prepared datasets share one decision store across both views.
 * Simple displays one supplied pair. Advanced groups all supplied references for
 * the source; it cannot broaden manifest scope or restore excluded recordings.
 * Simple source context is read-only; its one writable comment belongs to the
 * comparison. Advanced can edit matching source notes; expert baselines stay frozen.
 * Root tabs own presence leases; frames own their own unsent checkpoints.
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
const session=window.SignCorraSession?new window.SignCorraSession(tabId):null;
const checkpoints=window.SignCorraDrafts?new window.SignCorraDrafts('simple-'+tabId,'simple'):null;
let recovering=false;
let remoteTimer=null,remoteActive=false,remoteProfileId='',remoteGeneration=0,remoteAttaching=false,remoteSessionId='',remoteLeaveError='';
function tell(message,error=false){
  if(closed)return;
  $('status').textContent=message;
  $('status').classList.toggle('error',error);$('status').hidden=!error;
  if($('save-status'))$('save-status').textContent=error?'Needs attention':/^Saving/.test(message)?'Saving…':/^Saved|All work saved/.test(message)?'Saved':'';
}
async function api(path,body){
  if(closed)throw Error('SignCorra is closed. Relaunch the app to continue.');
  const controller=new AbortController();
  const timeout=['/api/save','/api/project'].includes(path)?setTimeout(()=>controller.abort(),15000):null;
  try{
    // Keepalive is reserved for pagehide. Ordinary saves can otherwise fail
    // when several requests share the browser's outstanding keepalive budget.
    const options={signal:controller.signal};
    if(body!==undefined)Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const response=await fetch(path,options),value=await response.json();
    if(closed)throw Error('SignCorra is closed.');
    if(!response.ok)throw Error(value.error || 'Request failed');
    return value;
  }catch(error){
    if(controller.signal.aborted)throw Error('SignCorra did not respond within 15 seconds.');
    throw error;
  }finally{clearTimeout(timeout);}
}
function pair(){return data.manifest.pairs[position];}
function review(identity=pair().id){return data.progress.reviews[identity] || {decision:null,comment:''};}
function preferences(){return data.progress.preferences;}
function saveJournal(){
  checkpoints?.update(data.manifest.project_id,Object.keys(journal).length?{edits:journal,revision:data.progress.revision}:null);
  try{
    if(Object.keys(journal).length)localStorage.setItem(journalKey,JSON.stringify({project_id:data.manifest.project_id,edits:journal,sequence:checkpoints?.sequence || 0,client_id:checkpoints?.clientId}));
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
    const key=body.pair || (body.source?'source:'+body.source:null);
    if(JSON.stringify(journal[key])===JSON.stringify(body)){
      delete journal[key];
      if(body.source && result.sources?.[body.source])data.progress.sources=result.sources;
      saveJournal();
    }
  });
  chain=operation.catch(error=>{
    if(blocked)return;
    blocked=true;
    $('recovery').hidden=!Object.keys(journal).length;
    tell('UNSAVED: '+error.message+' Use Review and restore unsent edits to retry without restarting.',true);
  });
  return operation.finally(()=>{pending--;if(!pending && !blocked)tell('Saved on this computer.');});
}
function captureEdit(identity,decision,comment){
  const old=review(identity), name=$('reviewer').value.trim();
  const body={pair:identity,decision,comment,pair_reviewer:name};
  data.progress.reviews[identity]={decision,comment,reviewer:name,reviewed_at:old.reviewed_at};
  journal[identity]=body;saveJournal();
  if(blocked)$('recovery').hidden=false;
  return body;
}
function sourceInfo(source){
  return data.progress.sources?.[source] || data.sources?.[source] || {comment:pair().source_comment || '',flags:data.manifest.baselines?.[source]?.state?.flags || []};
}
function stageSourceComment(){
  if(closed || closing || opening || recovering)return;
  const source=pair().source,info=sourceInfo(source),key='source:'+source;
  const body={source,source_comment:$('source-editor').value,source_flags:info.flags || [],source_reviewer:$('reviewer').value.trim()};
  data.progress.sources ||= {};data.progress.sources[source]={...info,comment:body.source_comment};
  journal[key]=body;saveJournal();clearCommentTimer(key);
  commentTimers.set(key,setTimeout(()=>{commentTimers.delete(key);enqueue(body).catch(()=>{});},500));
}
$('source-editor').oninput=stageSourceComment;
function clearCommentTimer(identity){
  if(commentTimers.has(identity)){clearTimeout(commentTimers.get(identity));commentTimers.delete(identity);}
}
function stageComment(identity,comment){
  if(closed || closing || opening || recovering)return;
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
  if(blocked)throw Error('Some edits are not saved. Use Review and restore unsent edits or download the unsent backup.');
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
function updateSimplePlaybackToggle(){
  const playing=videos().some(video=>!video.paused && !video.ended);
  $('play').textContent=playing?'Pause together':'Resume together';$('play').setAttribute('aria-pressed',String(playing));
}
function makeVideo(identity){
  const video=document.createElement('video');
  video.src='/media?id='+encodeURIComponent(identity);video.controls=true;video.preload='auto';
  video.muted=true;video.playsInline=true;video.loop=$('loop').checked;
  const speed=()=>{video.defaultPlaybackRate=Number($('speed').value);video.playbackRate=Number($('speed').value);};
  speed();video.addEventListener('loadedmetadata',speed);video.addEventListener('play',speed);
  for(const event of ['play','pause','ended'])video.addEventListener(event,updateSimplePlaybackToggle);
  video.onerror=()=>tell('Video unavailable or changed. Keep the project folder complete and contact your coordinator.',true);
  return video;
}
function drawProgress(){
  const rows=data.manifest.pairs, done=rows.filter(p=>(data.manifest.purpose==='matching'?['yes','no','partial']:['yes','no']).includes(review(p.id).decision)).length;
  $('progress').textContent='Reviewed '+done+' / '+rows.length+' · Remaining '+(rows.length-done);
  $('progress-bar').max=rows.length;$('progress-bar').value=done;

}
function decisionText(decision){return decision==='yes'?'Matched':decision==='no'?'Not matched':decision==='partial'?'Partial match':'Awaiting your decision';}
function updateReviewerControls(){
  const disabled=!$('reviewer').value.trim() || closed || closing || opening;
  for(const id of ['yes','no','comment','source-editor'])$(id).disabled=disabled;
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
  if(closed || closing || opening || recovering)return;
  if(!$('reviewer').value.trim()){tell('Enter your annotator name first.',true);$('reviewer').focus();return;}
  clearCommentTimer(identity);
  enqueue(captureEdit(identity,decision,comment)).catch(()=>{});
  drawDecision();
}
function updateNavigation(){
  $('jump-number').max=data.manifest.pairs.length;
  $('position').textContent='Comparison '+(position+1)+' / '+data.manifest.pairs.length;
  const current=pair(),location=$('sample-location');
  const parts=[];
  if(current.batch)parts.push('Batch '+current.batch);
  if(current.sample_number)parts.push('Sample '+current.sample_number);
  else if(current.source)parts.push('Sample ID '+current.source);
  if(current.number)parts.push('Reference '+current.number);
  location.textContent=parts.join(' · ');location.hidden=!parts.length;
  $('previous').disabled=position===0;$('next').disabled=position===data.manifest.pairs.length-1;
}
function navigateNeighbor(direction){return navigate(position+direction);}
function render(){
  if(closed)return;
  const current=pair(), advanced=$('mode').value==='advanced';
  $('active-project').hidden=false;$('active-project').textContent=data.manifest.title;
  $('home').hidden=true;$('session-controls').hidden=false;$('home-button').hidden=false;$('import-progress').hidden=false;
  $('workspace-export').hidden=!advanced;
  if(advanced){
    clearMedia();$('review').hidden=true;$('matching-panel').hidden=false;
    if(!frameActive){
      frameActive=true;frameReady=new Promise(resolve=>{resolveFrame=resolve;});
      $('matching-frame').src='/matching/?project_id='+encodeURIComponent(data.manifest.project_id)+'&tab='+encodeURIComponent(tabId);
    }
    tell('');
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
    const source=sourceInfo(current.source),editable=data.manifest.purpose==='matching';
    const flags=source.flags || [];
    const priorReference=data.manifest.baselines?.[current.source]?.state?.pair_comments?.[String(current.number)] || '';
    const context=[source.comment,priorReference && priorReference!==source.comment?priorReference:''].filter(Boolean).join('\n\n');
    $('source-comment').textContent=context;$('source-comment').hidden=false;
    $('source-editor').value=source.comment || '';$('source-editor').hidden=true;
    $('source-flags').textContent=flags.length?'· '+flags.map(flag=>({uncertain:'uncertain',partial_group:'some signers match',multiple_labels:'several labels',unusable:'unusable',no_match:'no match',other:'other issue'}[flag] || flag)).join(', '):'';
    $('context').hidden=!context;
    $('context').open=!!(source.comment || flags.length);
    $('comment-block').open=!!review().comment;
    $('comment-indicator').textContent=review().comment?'· added':'';
  }
  drawDecision();updateSimplePlaybackToggle();
}
async function navigate(index){
  if(closed || closing || opening || recovering)return;
  try{await flush();if(closed || closing || opening || recovering)return;position=Math.max(0,Math.min(index,data.manifest.pairs.length-1));persistPreferences();render();}
  catch(error){tell(error.message,true);}
}
function journalEntries(){
  const result=[];
  for(let i=0;i<localStorage.length;i++){
    const key=localStorage.key(i);
    if(key?.startsWith('SignCorra-portable-'+data.manifest.project_id+'-') && key!==journalKey){
      try{
        const value=JSON.parse(localStorage.getItem(key));
        if(value.project_id!==data.manifest.project_id || !Object.keys(value.edits || {}).length)continue;
        if(Object.values(value.edits).every(body=>sameSaved(body))){localStorage.removeItem(key);continue;}
        result.push({key,value});
      }catch(_){}
    }
  }
  for(const record of data.drafts || []){
    if(record.kind!=='simple' || !record.content)continue;
    const duplicate=result.findIndex(entry=>entry.value.client_id===record.client_id);
    if(duplicate>=0 && result[duplicate].value.sequence>record.sequence)continue;
    if(duplicate>=0)result.splice(duplicate,1);
    result.push({server:record,value:record.content});
  }
  return result;
}
function sameSaved(body){
  if(body.pair){const old=data.progress.reviews[body.pair] || {};return old.decision===body.decision && (old.comment || '')===(body.comment || '');}
  if(body.source){const old=sourceInfo(body.source);return old.comment===body.source_comment && JSON.stringify([...(old.flags || [])].sort())===JSON.stringify([...(body.source_flags || [])].sort());}
  return false;
}
async function openProject(path){
  if(closed || closing || opening || recovering)return;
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
  if(closed || closing || opening || recovering)return;
  try{
    await flush();home=await api('/api/home');$('version').textContent='v'+home.version;
    detachMatching();clearMedia();$('home').hidden=false;$('review').hidden=true;$('session-controls').hidden=true;$('home-button').hidden=true;$('recent').replaceChildren();
    paintRecentProjects();
    populateWelcome();tell('Choose your project, name and mode.');
  }catch(error){tell(error.message,true);}
}
function remoteSelection(){return (home?.connections || []).find(profile=>profile.id===home?.selected_remote);}
async function selectRemoteProject(identity){
  if(opening || closing || recovering || remoteActive)return;
  opening=true;disableInputs(true);
  try{
    await flush();await api('/api/remote/select',{id:identity});home=await api('/api/home');
    paintRecentProjects();populateWelcome();tell('Remote project selected. Choose your name and mode, then Connect.');
  }catch(error){tell(error.message,true);}
  finally{opening=false;disableInputs(false);updateWelcome();}
}
function paintRecentProjects(){
  $('recent').replaceChildren();
  const projects=[...(home.projects || home.recent),...(home.connections || []).map(profile=>({remote:profile.id,title:profile.name || profile.username+'@'+profile.host,path:profile.username+'@'+profile.host+' · '+profile.endpoint,opened_at:home.remote_opened?.[profile.id]}))];
  projects.sort((a,b)=>(b.opened_at || '').localeCompare(a.opened_at || '') || a.title.localeCompare(b.title)).forEach(project=>{
    const button=document.createElement('button'),title=document.createElement('strong'),path=document.createElement('small'),date=document.createElement('small');date.className='recent-date';path.className='recent-path';
    const selected=project.remote?project.remote===home.selected_remote:!home.selected_remote && project.path===(home.selected_project || home.last_project);
    button.className='recent';button.classList.toggle('current',selected);button.setAttribute('aria-current',selected?'true':'false');
    title.textContent=(project.remote?'Remote · ':'Local · ')+project.title;path.textContent=project.path;
    const stamp=new Date(project.opened_at);date.textContent=project.opened_at && !Number.isNaN(stamp.getTime())?'Last opened: '+stamp.toLocaleString():'Not opened on this device yet';button.append(title,date,path);
    button.onclick=()=>project.remote?selectRemoteProject(project.remote):openProject(project.path);$('recent').append(button);
  });
}
function populateWelcome(){
  renderRemoteProfiles();
  $('active-project').hidden=!data;$('active-project').textContent=data?.manifest.title || '';
  $('open-path-controls').hidden=!!home?.native_dialogs;
  $('open').hidden=home?.native_dialogs===false;
  $('selected-project').textContent=data?data.manifest.title:'Choose a project folder';
  $('selected-path').textContent=data?(home?.selected_project || home?.last_project || ''):'';
  $('welcome-reviewer').value=data?(preferences().reviewer || home?.reviewer || ''):(home?.reviewer || '');
  $('welcome-mode').value=data?(preferences().mode || 'simple'):'simple';
  const remote=remoteSelection();
  $('remote-home-connect').hidden=!remote;$('remote-home-connect').textContent=remote?'Connect: '+(remote.name || remote.username+'@'+remote.host):'Connect';
  $('local-welcome-settings').hidden=false;$('remote-resume-help').hidden=!remote;
  if(remote){
    $('selected-project').textContent=remote.name || remote.username+'@'+remote.host;
    $('selected-path').textContent=remote.username+'@'+remote.host+' · '+remote.endpoint;
    $('remote-saved').value=remote.id;$('remote-saved').onchange();
    const prefs=home.remote_preferences?.[remote.id] || {};
    $('welcome-reviewer').value=prefs.reviewer ?? home.reviewer ?? '';$('welcome-mode').value=prefs.mode || 'advanced';
    $('start').textContent='Connect';
  }else $('start').textContent=data && Object.keys(data.progress.reviews).length?'Continue reviewing':'Start reviewing';
  updateWelcome();
}
function updateWelcome(){$('remote-name-required').hidden=!remoteSelection() || !!$('welcome-reviewer').value.trim();$('start').hidden=!!remoteSelection();$('start').disabled=remoteSelection()?!!remoteTimer || remoteActive || !$('welcome-reviewer').value.trim():!data || !$('welcome-reviewer').value.trim();$('remote-home-connect').disabled=!!remoteTimer || remoteActive || !$('welcome-reviewer').value.trim();}
async function startProject(){
  if(remoteSelection()){await $('remote-connect').onclick();return;}
  if(!data || closed || closing || opening)return;
  const name=$('welcome-reviewer').value.trim();if(!name){tell('Enter your annotator name first.',true);return;}
  $('reviewer').value=name;$('mode').value=$('welcome-mode').value;
  persistPreferences();
  try{await flush();await api('/api/start-review',{project_id:data.manifest.project_id});render();}catch(error){tell(error.message,true);}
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
  if(closed || closing || opening || recovering)return;
  closing=true;disableInputs(true);
  try{
    if(remoteActive && !await leaveRemoteFrame())throw Error('Remote workspace is still open; save its pending work before exiting.');
    await flush();if(remoteActive)$('remote-frame').src='about:blank';if(remoteTimer){clearInterval(remoteTimer);remoteTimer=null;}session?.stop();const result=await api('/api/close-tab',{tab:tabId});
    $('remote-panel').hidden=true;detachMatching();clearMedia();$('home').hidden=true;$('review').hidden=true;$('closed').hidden=false;
    tell(result.other_tabs?'This tab is closed. SignCorra remains open in other tabs.':remoteActive?'The connection view is closed. The shared server remains running.':'All work saved. SignCorra has stopped. You can close this browser tab.');
    closed=true;
  }catch(error){
    closing=false;disableInputs(false);if(data && !$('review').hidden)render();tell(error.message,true);
  }
}
$('yes').onclick=()=>choosePair(pair().id,'yes',$('comment').value);
$('no').onclick=()=>choosePair(pair().id,'no',$('comment').value);
$('save-now').onclick=async()=>{
  if(!data || closed || closing || opening || recovering)return;
  const button=$('save-now');
  button.disabled=true;
  try{
    await flush();
    tell('Saved on this computer.');
  }catch(error){
    $('recovery').hidden=false;
    tell(error.message,true);
  }finally{button.disabled=false;}
};
$('comment').oninput=()=>stageComment(pair().id,$('comment').value);
$('jump-form').onsubmit=event=>{
  event.preventDefault();
  const input=$('jump-number'),number=Number(input.value);
  if(!data || !Number.isInteger(number) || number<1 || number>data.manifest.pairs.length)return;
  $('review').focus({preventScroll:true});
  return navigate(number-1);
};
for(const [id,direction] of [['previous',-1],['next',1]]){
  $(id).onclick=()=>{ $('review').focus({preventScroll:true});return navigateNeighbor(direction); };
}
$('next-pending').onclick=()=>{
  if(closed || closing || opening || recovering)return;
  const rows=data.manifest.pairs;
  for(let offset=1;offset<=rows.length;offset++){const next=(position+offset)%rows.length;if(!review(rows[next].id).decision){$('review').focus({preventScroll:true});navigate(next);return;}}
  tell(data.manifest.purpose==='matching'?'Every comparison has a decision. You can export the results.':'Every comparison has a YES/NO decision. You can export the results.');
};
$('reviewer').oninput=updateReviewerControls;
$('reviewer').onchange=async()=>{
  if(remoteActive){if(!await leaveRemoteFrame({reviewer:$('reviewer').value.trim(),mode:$('mode').value}))tell(remoteLeaveError,true);return;}
  try{await flush();updateReviewerControls();persistPreferences();await chain;if(blocked)throw Error('Settings were not saved. Keep this page open.');if(frameActive){detachMatching();render();}}
  catch(error){tell(error.message,true);}
};
$('mode').onchange=async()=>{
  if(remoteActive){if(!await leaveRemoteFrame({reviewer:$('reviewer').value.trim(),mode:$('mode').value}))tell(remoteLeaveError,true);else {$('mode').blur?.();$('remote-frame').focus?.();}return;}
  if(!data || closed || closing || opening)return;
  try{await flush();persistPreferences();await chain;if(blocked)throw Error('Settings were not saved. Keep this page open.');render();$('mode').blur?.();if(frameActive)$('matching-frame').focus?.();tell('');}
  catch(error){$('mode').value=preferences().mode;tell(error.message,true);}
};
$('speed').onchange=()=>{
  videos().forEach(video=>{video.defaultPlaybackRate=Number($('speed').value);video.playbackRate=Number($('speed').value);});persistPreferences();
};
$('loop').onchange=()=>{videos().forEach(video=>video.loop=$('loop').checked);persistPreferences();};
$('play').onclick=async()=>{
  if(closed || closing || opening || recovering)return;
  if(videos().some(video=>!video.paused && !video.ended)){videos().forEach(video=>video.pause());updateSimplePlaybackToggle();return;}
  try{await Promise.all(videos().map(video=>{video.defaultPlaybackRate=Number($('speed').value);video.playbackRate=Number($('speed').value);return video.play();}));}
  catch(error){tell('Playback could not start: '+error.message,true);}finally{updateSimplePlaybackToggle();}
};
$('pause').onclick=()=>videos().forEach(video=>video.pause());
$('reset').onclick=()=>videos().forEach(video=>{video.pause();video.currentTime=0;});
$('home-button').onclick=()=>remoteActive?disconnectRemote().catch(error=>tell(error.message,true)):showHome();
$('open').onclick=()=>openProject(null);$('open-path').onclick=()=>{const path=$('project-path').value.trim();if(path)return openProject(path);tell('Enter a project folder path.',true);};
$('workspace-export').onclick=()=>$('export').onclick();
$('export').onclick=async()=>{
  if(closed || closing || opening || recovering)return;
  try{await flush();const value=await api('/api/results?allow_incomplete=1');download(value,(value.final?'SignCorra-results-':'SignCorra-progress-')+data.manifest.project_id.slice(0,8)+'.json');tell(value.final?'Final results exported. Keep the JSON outside this review folder.':'Progress exported with unanswered comparisons. This is not a finished expert result.');}
  catch(error){tell(error.message,true);}
};
$('download-draft').onclick=()=>download({project_id:data.manifest.project_id,edits:journal,previous:journalEntries()},'SignCorra-unsent-backup.json');
$('recover').onclick=async()=>{
  if(closed || closing || opening || recovering)return;
  recovering=true;disableInputs(true);
  try{
    if(!blocked)await flush();
    const entries=journalEntries();
    if(Object.keys(journal).length)entries.push({key:journalKey,value:{edits:JSON.parse(JSON.stringify(journal))}});
    const fresh=await api('/api/project');data=fresh;
    blocked=false;chain=Promise.resolve();journal={};
    for(const identity of [...commentTimers.keys()])clearCommentTimer(identity);
    for(const entry of entries){
      let deferred=false;
      for(const body of Object.values(entry.value.edits)){
        if(body.pair && !data.manifest.pairs.some(pair=>pair.id===body.pair))throw Error('An unsent comparison is outside this project');
        if(body.source && !data.manifest.baselines[body.source])throw Error('An unsent source is outside this project');
        if(sameSaved(body))continue;
        const existing=body.pair?data.progress.reviews[body.pair]:sourceInfo(body.source);
        if(existing && !confirm('Restore this unsent comment/decision instead of the currently saved version?')){deferred=true;continue;}
        await enqueue(body);
      }
      if(!deferred && entry.key)localStorage.removeItem(entry.key);
      if(!deferred && entry.server)await api('/api/clear-checkpoint',{project_id:data.manifest.project_id,client_id:entry.server.client_id,sequence:entry.server.sequence});
    }
    data=await api('/api/project');saveJournal();
    $('recovery').hidden=!journalEntries().length;render();tell('Unsent work recovered.');
  }catch(error){tell(error.message,true);}
  finally{recovering=false;disableInputs(false);updateReviewerControls();}
};
$('exit').onclick=exitWorkspace;
window.addEventListener('beforeunload',event=>{
  if(pending || commentTimers.size || Object.keys(journal).length){event.preventDefault();event.returnValue='Some edits are not saved yet';}
});
(async()=>{
  try{
    const token=location.hash.slice(1);
    if(token){await api('/api/session',{token});history.replaceState(null,'',location.pathname);}
    session?.start();
    await showHome();
    try{const active=await api('/api/project');if(active.manifest && !home.selected_remote)await openProject(home.selected_project || home.last_project);}catch(_){}
    try{
      const remote=await api('/api/remote/status');
      if(['starting','authenticating','connected','forwarding'].includes(remote.phase)){
        $('remote-saved').value=remote.profile_id;$('remote-saved').onchange();$('remote-connect').disabled=true;$('remote-cancel').hidden=false;
        remoteTimer=setInterval(()=>pollRemote(),1000);updateWelcome();await pollRemote();
      }
    }catch(_){}
  }catch(error){tell(error.message,true);}
})();

window.addEventListener('pagehide',()=>{
  checkpoints?.leave();
  if(data && !frameActive && Object.keys(journal).length){
    const raw=JSON.stringify({project_id:data.manifest.project_id,revision:data.progress.revision,edits:journal});
    if(new Blob([raw]).size<60000)fetch('/api/flush-close',{method:'POST',headers:{'Content-Type':'application/json'},body:raw,keepalive:true}).catch(()=>{});
  }
  session?.leave();
});
window.addEventListener('pageshow',()=>{if(!closed)session?.start();});

// Use plain arrows only in the review workspace; typing, media seeking, native
// form selection, modifiers, key repeats and import dialogs keep their own keys.
window.addEventListener('keydown',event=>{
  if(event.key!==' ' || event.repeat || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey)return;
  if(event.target?.closest?.('button,input,textarea,select,summary,a,video,[contenteditable],dialog') || document.querySelector?.('dialog[open]'))return;
  if($('mode').value!=='simple' || closed || closing || opening || recovering || !$('home').hidden)return;
  if(remoteActive){
    event.preventDefault();
    $('remote-frame').contentWindow.postMessage({type:'signcorra:remote-play',session:remoteSessionId},location.origin);
  }else if(data && !frameActive && !$('review').hidden){
    event.preventDefault();$('play').click();
  }
});
window.addEventListener('keydown',event=>{
  if(!['ArrowLeft','ArrowRight'].includes(event.key) || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.repeat)return;
  if(event.target?.closest?.('input,textarea,select,video,[contenteditable],[role="textbox"],[role="slider"],dialog'))return;
  if(remoteActive && !$('remote-panel').hidden && !document.querySelector?.('dialog[open]')){event.preventDefault();$('remote-frame').contentWindow.postMessage({type:'signcorra:remote-navigate',session:remoteSessionId,direction:event.key==='ArrowLeft'?-1:1},location.origin);return;}
  if(remoteActive || closed || closing || opening || recovering || !data || !$('home').hidden || document.querySelector?.('dialog[open]'))return;
  event.preventDefault();const direction=event.key==='ArrowLeft'?-1:1;
  if(frameActive)$('matching-frame').contentWindow.postMessage({type:'signcorra:navigate',direction,project_id:data.manifest.project_id},location.origin);
  else navigateNeighbor(direction);
});

let progressImportPlan=null,progressImportBusy=false,progressImportApplying=false;
const progressDialog=$('progress-import-dialog');
function importMessage(text,error=false){$('progress-import-message').textContent=text;$('progress-import-message').classList.toggle('error',error);}
function showProgressPlan(plan){
  progressImportPlan=plan;$('progress-import-rows').replaceChildren();
  const changed=plan.rows.filter(row=>row.action!=='same');
  $('progress-import-summary').textContent=changed.length+' differences · '+plan.rows.filter(row=>row.action==='conflict').length+' conflicts · saved revision '+plan.target_revision;
  for(const row of changed){
    const section=document.createElement('section'),title=document.createElement('h3'),columns=document.createElement('div');
    title.textContent=row.label;columns.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:1rem';section.style.cssText='border-top:1px solid #bdcdd3;padding:.7rem 0';
    for(const [caption,record] of [['Saved',row.saved],['Imported',row.incoming]]){
      const block=document.createElement('div'),heading=document.createElement('strong'),text=document.createElement('p');heading.textContent=caption;
      text.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;background:#eef2f3;padding:.6rem';
      text.textContent=(row.kind==='pair'?decisionText(record.decision):'Source comments / issues')+'\n'+(record.comment || '(no comment)')+(row.kind==='source'?'\nIssues: '+(record.flags || []).join(', '):'')+'\nAnnotator: '+(record.reviewer || '(not recorded)')+'\nTime: '+(record.reviewed_at || record.updated_at || '(not recorded)');block.append(heading,text);columns.append(block);
    }
    const label=document.createElement('label'),select=document.createElement('select');label.textContent='Resolution ';select.dataset.progressKey=row.key;select.className='progress-resolution';
    for(const [value,text] of [['','Choose a resolution'],['saved','Keep saved'],['incoming','Use imported'],['defer','Defer']]){const option=document.createElement('option');option.value=value;option.textContent=text;select.append(option);}
    select.value=row.action==='restore'?'incoming':row.action==='keep'?'saved':'';label.append(select);section.append(title);
    if(row.kind==='pair'){
      const pairInfo=data.manifest.pairs.find(pair=>pair.id===row.identity),ids=document.createElement('small');ids.style.cssText='display:block;overflow-wrap:anywhere;color:#526a74';
      ids.textContent=pairInfo?pairInfo.source+' → '+pairInfo.reference:row.identity;section.append(ids);
    }
    section.append(columns,label);$('progress-import-rows').append(section);
  }
  $('apply-progress-import').disabled=!changed.length;$('import-all-progress').disabled=!changed.length;$('refresh-progress-preview').disabled=false;importMessage(changed.length?'Review the differences, then apply your choices.':'The imported evidence is already saved.');
}
async function previewProgress(body){
  if(progressImportBusy)return;progressImportBusy=true;if(body.progress_text!==undefined)progressImportPlan=null;$('import-all-progress').disabled=true;$('apply-progress-import').disabled=true;$('refresh-progress-preview').disabled=true;
  if(!progressDialog.open)progressDialog.showModal();
  progressDialog.scrollTop=0;importMessage('Saving current work and preparing the preview…');
  try{await flush();const plan=await api('/api/progress-import/preview',{...body,project_id:data.manifest.project_id,reviewer:$('reviewer').value.trim()});showProgressPlan(plan);}
  catch(error){importMessage(error.message,true);}
  finally{progressImportBusy=false;}
}
$('import-progress').onclick=()=>{if(closed || progressImportBusy)return;if(!$('reviewer').value.trim()){tell('Enter your annotator name before importing.',true);$('reviewer').focus();return;}$('progress-file').click();};
$('progress-file').onchange=async()=>{
  const file=$('progress-file').files?.[0];if(!file)return;
  try{if(file.size>20000000)throw Error('Choose an export JSON smaller than 20 MB');await previewProgress({progress_text:await file.text()});}
  catch(error){tell(error.message,true);}finally{$('progress-file').value='';}
};
function closeProgressImport(){
  if(!progressImportApplying)progressDialog.close();
}
$('cancel-progress-import').onclick=closeProgressImport;
$('close-progress-import').onclick=closeProgressImport;
progressDialog.addEventListener('cancel',event=>{
  if(progressImportApplying)event.preventDefault();
});
$('import-all-progress').onclick=()=>{
  if(progressImportBusy || !progressImportPlan)return;
  const choices=[...$('progress-import-rows').querySelectorAll('.progress-resolution')];
  for(const select of choices)select.value='incoming';
  importMessage('Selected imported values for '+choices.length+' differences. Apply selected changes to save.');
};
$('refresh-progress-preview').onclick=()=>{if(progressImportPlan)previewProgress({upload_sha256:progressImportPlan.upload_sha256});};
$('apply-progress-import').onclick=async()=>{
  if(progressImportBusy || !progressImportPlan)return;
  const choices=[...document.querySelectorAll('.progress-resolution')];
  const unresolved=choices.filter(select=>!select.value);
  if(unresolved.length){
    importMessage(unresolved.length+' conflict(s) need a choice. Select Keep saved, Use imported or Defer.',true);
    unresolved[0].focus();
    return;
  }
  progressImportBusy=progressImportApplying=true;
  const controls=['apply-progress-import','import-all-progress','refresh-progress-preview','cancel-progress-import','close-progress-import'];
  for(const id of controls)$(id).disabled=true;
  importMessage('Applying selected changes…');
  try{
    const resolutions=Object.fromEntries(choices.map(select=>[select.dataset.progressKey,select.value]));
    const result=await api('/api/progress-import/commit',{project_id:data.manifest.project_id,token:progressImportPlan.token,resolutions,reviewer:$('reviewer').value.trim()});
    detachMatching();data=await api('/api/project');position=preferences().position;render();progressDialog.close();
    tell('Progress imported.'+(result.deferred?.length?' Deferred rows are unchanged; the upload is preserved.':''));$('save-status').textContent=result.deferred?.length?'Imported · some rows deferred':'Progress imported';
  }catch(error){importMessage(error.message+' Refresh the preview if saved work changed.',true);}
  finally{progressImportBusy=progressImportApplying=false;for(const id of controls)$(id).disabled=false;}
};

function remoteFormProfile(){return {id:remoteProfileId || 'connection-'+Date.now().toString(36),name:$('remote-name').value.trim(),host:$('remote-host').value.trim(),username:$('remote-user').value.trim(),endpoint:$('remote-endpoint').value.trim(),key_path:$('remote-key').value.trim(),transport:$('remote-transport').value,connection_type:$('remote-type').value,auth_method:$('remote-auth').value,ssh_port:$('remote-ssh-port').value || '22',http_port:$('remote-http-port').value || '8787'};}
async function saveRemoteSetup(){
  if(remoteTimer || remoteActive)throw Error('Cancel the pending connection or disconnect before changing its saved setup.');
  const profile=remoteFormProfile(),name=$('welcome-reviewer').value.trim(),mode=$('welcome-mode').value;await api('/api/connection',profile);await api('/api/remote/preferences',{id:profile.id,preferences:{...(name?{reviewer:name}:{}),mode}});await api('/api/remote/select',{id:profile.id});remoteProfileId=profile.id;home=await api('/api/home');paintRecentProjects();populateWelcome();$('connection-settings').close?.();tell('Remote setup saved. Choose your annotator name and mode, then Connect.');
}
$('remote-save').onclick=()=>saveRemoteSetup().catch(error=>{$('remote-message').textContent=error.message;$('remote-message').classList.toggle('error',true);});
$('remote-home-connect').onclick=()=>startProject();
$('remote-remove').onclick=async()=>{
  const id=$('remote-saved').value;if(!id || remoteActive || remoteTimer)return;
  const selected=(home.connections || []).find(profile=>profile.id===id);
  const name=selected?.name || selected?.username+'@'+selected?.host || id;
  if(!confirm('Remove saved connection “'+name+'”? Annotations, SSH keys and recovery copies are retained.'))return;
  try{await api('/api/connection/remove',{id});remoteProfileId='';$('remote-saved').value='';home=await api('/api/home');paintRecentProjects();populateWelcome();$('remote-saved').onchange();tell('Saved connection removed. Shared annotations and keys were kept.');}catch(error){$('remote-message').textContent=error.message;}
};
function renderRemoteProfiles(){
  const select=$('remote-saved'),chosen=select.value;select.replaceChildren();
  const empty=document.createElement('option');empty.value='';empty.textContent='New connection';select.append(empty);
  for(const profile of home?.connections || []){const option=document.createElement('option');option.value=profile.id;option.textContent=profile.name || profile.username+'@'+profile.host;select.append(option);}
  select.value=chosen;
}
$('remote-saved').onchange=()=>{
  const profile=(home.connections || []).find(profile=>profile.id===$('remote-saved').value) || {};
  remoteProfileId=profile.id || '';
  for(const [id,key] of [['remote-name','name'],['remote-host','host'],['remote-user','username'],['remote-endpoint','endpoint'],['remote-key','key_path'],['remote-transport','transport'],['remote-type','connection_type'],['remote-auth','auth_method'],['remote-ssh-port','ssh_port'],['remote-http-port','http_port']])$(id).value=profile[key] || ({transport:'native',connection_type:'bridge',auth_method:'auto',ssh_port:'22',http_port:'8787'}[key] || '');
  $('remote-remove').disabled=!remoteProfileId || remoteActive || !!remoteTimer;window.updateRemoteSetup?.();
};
async function pollRemote(){
  const request=remoteGeneration;
  try{
    const status=await api('/api/remote/status');if(request!==remoteGeneration)return;$('remote-message').textContent=status.message || status.phase;
    if(status.phase==='connected' && !remoteActive && !remoteAttaching){
      remoteAttaching=true;
      remoteAttaching=false;if(request!==remoteGeneration)return;
      $('connection-settings').close?.();$('remote-cancel').hidden=true;remoteActive=true;clearMedia();detachMatching();$('home').hidden=true;$('review').hidden=true;$('session-controls').hidden=true;$('home-button').hidden=false;
      $('session-controls').hidden=false;$('reviewer').value=$('welcome-reviewer').value;$('mode').value=$('welcome-mode').value;$('import-progress').hidden=true;$('workspace-export').hidden=true;
      $('remote-workspace-message').textContent='';$('remote-panel').hidden=false;$('remote-title').textContent=status.name || status.host || $('remote-host').value;$('save-status').textContent='SSH connected';
      remoteSessionId=status.session_id;
      $('remote-frame').src='/remote-workspace/'+encodeURIComponent(remoteSessionId)+'/?session='+encodeURIComponent(remoteSessionId)+'&profile='+encodeURIComponent(status.profile_id);$('active-project').textContent=$('remote-title').textContent;$('active-project').hidden=false;
    }
    if(['closed','failed'].includes(status.phase)){
      clearInterval(remoteTimer);remoteTimer=null;$('remote-connect').disabled=false;$('remote-cancel').hidden=true;updateWelcome();
      $('remote-message').classList.toggle('error',status.phase==='failed');
      if(!remoteActive){await api('/api/remote/disconnect',{});$('connection-settings').showModal?.();window.guideRemoteFailure?.(status.message || '');}
      if(remoteActive){$('save-status').textContent='Connection closed';$('remote-workspace-message').textContent=(status.message || 'Remote connection lost.')+' Preserve any unsent batch backup before disconnecting. The loaded workspace remains available.';}
    }
  }catch(error){remoteAttaching=false;$('remote-message').textContent=error.message;}
}
$('remote-connect').onclick=async()=>{
  if(remoteTimer || remoteActive)return;
  remoteGeneration++;
  $('connection-settings').showModal?.();
  try{
    await flush();
    const profile=remoteFormProfile();
    $('remote-message').classList.toggle('error',false);$('remote-action-help').hidden=true;$('remote-connect').disabled=true;$('remote-message').textContent='Opening SSH console. Complete prompts there…';
    const name=$('welcome-reviewer').value.trim();if(!name){$('connection-settings').close?.();$('welcome-reviewer').focus();throw Error('Enter your annotator name, then choose Connect on the welcome screen.');}
    await api('/api/connection',profile);await api('/api/remote/preferences',{id:profile.id,preferences:{reviewer:name,mode:$('welcome-mode').value}});
    await api('/api/remote/connect',profile);await api('/api/remote/select',{id:profile.id});remoteProfileId=profile.id;home=await api('/api/home');renderRemoteProfiles();$('remote-saved').value=profile.id;$('remote-cancel').hidden=false;
    remoteTimer=setInterval(()=>pollRemote(),1000);updateWelcome();await pollRemote();
  }catch(error){window.guideRemoteFailure?.(error.message);$('remote-connect').disabled=false;$('remote-cancel').hidden=true;$('remote-message').textContent=error.message;$('remote-message').classList.toggle('error',true);tell(error.message,true);updateWelcome();}
};
async function leaveRemoteFrame(settings=null){
  if(!remoteActive)return true;
  remoteLeaveError='';
  // The local view flushes through its pinned data session before disconnect.
  return new Promise(resolve=>{
    const frame=$('remote-frame'),request=crypto.randomUUID();let timer;
    const done=value=>{clearTimeout(timer);window.removeEventListener('message',received);resolve(value);};
    const received=event=>{
      if(event.origin!==location.origin || event.source!==frame.contentWindow || event.data?.type!=='signcorra:remote-flushed' || event.data.session!==remoteSessionId || event.data.request!==request)return;
      if(event.data.mode)$('mode').value=event.data.mode;if(typeof event.data.reviewer==='string')$('reviewer').value=event.data.reviewer;
      if(event.data.error){remoteLeaveError='Cannot disconnect: '+event.data.error+' Workspace remains open; preserve a batch backup if needed.';done(false);}else done(true);
    };
    window.addEventListener('message',received);timer=setTimeout(()=>done(false),15000);
    frame.contentWindow.postMessage({type:settings?'signcorra:remote-settings':'signcorra:remote-flush',session:remoteSessionId,request,...(settings || {})},location.origin);
  });
}

async function disconnectRemote(){
  if(!await leaveRemoteFrame()){$('remote-workspace-message').textContent=remoteLeaveError || 'The workspace has not confirmed that pending work is saved. It remains open with its SSH connection.';return;}
  remoteGeneration++;
  if(remoteTimer){clearInterval(remoteTimer);remoteTimer=null;}
  $('remote-frame').src='about:blank';await api('/api/remote/disconnect',{});$('remote-panel').hidden=true;remoteActive=false;remoteSessionId='';
  $('remote-connect').disabled=false;$('remote-cancel').hidden=true;await showHome();
}
$('remote-cancel').onclick=()=>disconnectRemote().catch(error=>tell(error.message,true));


// An SSH-ready endpoint is not yet a successfully opened catalog. Timestamp the
// personal remote entry only after the locally served view finishes loading it.
window.addEventListener('message',event=>{
  if(!remoteActive || event.origin!==location.origin || event.source!==$('remote-frame').contentWindow || !['signcorra:remote-ready','signcorra:remote-status'].includes(event.data?.type) || event.data.session!==remoteSessionId)return;
  if(event.data.type==='signcorra:remote-status'){$('save-status').textContent=event.data.text;return;}
  $('reviewer').value=event.data.reviewer || '';$('mode').value=event.data.mode || 'advanced';
  api('/api/remote/opened',{id:remoteProfileId}).catch(error=>{$('remote-workspace-message').textContent='Workspace loaded, but its last-opened date could not be saved: '+error.message;});
});
