'use strict';
/** Local review workspace. YES/NO records one assigned source/reference pair.
 * Rendering/mode changes never infer decisions. Saves are serialized, and each
 * queued edit captures its own pair and reviewer; an acknowledgement cannot
 * overwrite a later local edit. Unacknowledged edits are journaled per tab and
 * project, with explicit recovery rather than silently replacing saved work.
 */
const $=id=>document.getElementById(id);
let data=null,home=null,position=0,chain=Promise.resolve(),pending=0,blocked=false;
const tabId=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
let journal={},journalKey='',commentTimer=null;
function tell(message,error=false){$('status').textContent=message;$('status').classList.toggle('error',error);}
async function api(path,body){const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};const r=await fetch(path,options),v=await r.json();if(!r.ok)throw Error(v.error || 'Request failed');return v;}
function pair(){return data.manifest.pairs[position];}
function review(identity=pair().id){return data.progress.reviews[identity] || {decision:null,comment:''};}
function preferences(){return data.progress.preferences;}
function saveJournal(){try{if(Object.keys(journal).length)localStorage.setItem(journalKey,JSON.stringify({project_id:data.manifest.project_id,edits:journal}));else localStorage.removeItem(journalKey);}catch(_){tell('Browser recovery storage is unavailable. Keep this page open until Saved is shown.',true);}}
function enqueue(body){
  if(blocked)return Promise.reject(Error('Saving is paused after an error. Download the unsent backup before reopening this project.'));
  pending++;tell('Saving…');
  const operation=chain.then(async()=>{
    if(blocked)throw Error('Saving is paused; preserve the unsent backup before reopening.');
    const result=await api('/api/save',{...body,revision:data.progress.revision});
    data.progress.revision=result.revision;
    if(body.pair && JSON.stringify(journal[body.pair])===JSON.stringify(body)){delete journal[body.pair];saveJournal();}
  });
  chain=operation.catch(error=>{blocked=true;tell('UNSAVED: '+error.message,true);});
  return operation.finally(()=>{pending--;if(!pending && !blocked)tell('Saved on this computer.');});
}
function captureEdit(){
  const id=pair().id,old=review(id),name=$('reviewer').value.trim();
  const body={pair:id,decision:old.decision,comment:$('comment').value,pair_reviewer:name};
  data.progress.reviews[id]={decision:body.decision,comment:body.comment,reviewer:name,reviewed_at:old.reviewed_at};
  journal[id]=body;saveJournal();return body;
}
async function flush(){if(commentTimer){clearTimeout(commentTimer);commentTimer=null;await enqueue(captureEdit());}await chain;if(blocked)throw Error('Some edits are not saved. Download the unsent backup and keep this page open.');}
function persistPreferences(){if(!data)return;const prefs={reviewer:$('reviewer').value,mode:$('mode').value,position,speed:Number($('speed').value),loop:$('loop').checked};Object.assign(preferences(),prefs);enqueue({preferences:prefs}).catch(()=>{});}
function makeVideo(identity){const video=document.createElement('video');video.src='/media?id='+encodeURIComponent(identity);video.controls=true;video.preload='auto';video.muted=true;video.playsInline=true;video.loop=$('loop').checked;
 const speed=()=>{video.defaultPlaybackRate=Number($('speed').value);video.playbackRate=Number($('speed').value);};speed();video.addEventListener('loadedmetadata',speed);video.addEventListener('play',speed);video.onerror=()=>tell('Video unavailable or changed. Keep the project folder complete and contact your coordinator.',true);return video;}
function drawProgress(){const rows=data.manifest.pairs,done=rows.filter(p=>['yes','no'].includes(review(p.id).decision)).length;$('progress').textContent='Reviewed '+done+' / '+rows.length+' · Remaining '+(rows.length-done);$('progress-bar').max=rows.length;$('progress-bar').value=done;
 $('queue').replaceChildren();rows.forEach((p,i)=>{const b=document.createElement('button'),v=review(p.id).decision;b.className=(v || 'pending')+(i===position?' current':'');b.textContent=(i+1)+(v==='yes'?' ✓':v==='no'?' ×':'');b.title=p.source_labels.join(' / ')+' · '+p.reference_label;b.onclick=()=>navigate(i);$('queue').append(b);});}
function drawDecision(){const r=review();$('yes').classList.toggle('selected',r.decision==='yes');$('no').classList.toggle('selected',r.decision==='no');$('yes').setAttribute('aria-pressed',String(r.decision==='yes'));$('no').setAttribute('aria-pressed',String(r.decision==='no'));$('pair-status').textContent=r.decision==='yes'?'Matched':r.decision==='no'?'Not matched':'Awaiting your decision';drawProgress();}
function render(){const p=pair();$('home').hidden=true;$('review').hidden=false;$('project-title').textContent=data.manifest.title;$('position').textContent='Comparison '+(position+1)+' / '+data.manifest.pairs.length;$('previous').disabled=position===0;$('next').disabled=position===data.manifest.pairs.length-1;
 $('advanced').hidden=$('mode').value!=='advanced';$('identities').textContent=p.source+' ↔ '+p.reference+' · original reference #'+p.number;
 $('source-label').textContent='Source · '+p.source_labels.join(' / ');$('reference-label').textContent='Reference · '+p.reference_label+' · '+p.speaker;
 document.querySelectorAll('video').forEach(v=>v.pause());$('source-video').replaceChildren(makeVideo(p.source));$('reference-video').replaceChildren(makeVideo(p.reference));$('comment').value=review().comment || '';$('source-comment').textContent=p.source_comment || 'No original comment.';drawDecision();}
async function navigate(index){try{await flush();position=Math.max(0,Math.min(index,data.manifest.pairs.length-1));persistPreferences();render();}catch(e){tell(e.message,true);}}
function journalEntries(){const result=[];for(let i=0;i<localStorage.length;i++){const key=localStorage.key(i);if(key?.startsWith('SignCorra-portable-'+data.manifest.project_id+'-') && key!==journalKey){try{const v=JSON.parse(localStorage.getItem(key));if(v.project_id===data.manifest.project_id && Object.keys(v.edits || {}).length)result.push({key,value:v});}catch(_){}}}return result;}
async function openProject(path){try{await flush();data=await api('/api/open',{path});position=data.progress.preferences.position || 0;blocked=false;chain=Promise.resolve();journal={};journalKey='SignCorra-portable-'+data.manifest.project_id+'-'+tabId;
 $('reviewer').value=preferences().reviewer || home.reviewer || '';$('mode').value=preferences().mode || 'simple';$('speed').value=String(preferences().speed || 1);$('loop').checked=preferences().loop!==false;
 $('recovery').hidden=!journalEntries().length;render();tell($('reviewer').value?'Project opened. Work saves on this computer.':'Enter your annotator name to start reviewing.');}catch(e){tell(e.message,true);}}
async function showHome(){try{await flush();home=await api('/api/home');$('version').textContent='v'+home.version;document.querySelectorAll('video').forEach(v=>v.pause());$('home').hidden=false;$('review').hidden=true;$('continue').disabled=!home.last_project;$('recent').replaceChildren();home.recent.forEach(p=>{const b=document.createElement('button');b.className='recent';const title=document.createElement('strong'),path=document.createElement('small');title.textContent=p.title;path.textContent=p.path;b.append(title,path);b.onclick=()=>openProject(p.path);$('recent').append(b);});tell('Choose a project. Passwords are never stored.');}catch(e){tell(e.message,true);}}
function download(value,name){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
$('yes').onclick=()=>choose('yes');$('no').onclick=()=>choose('no');
function choose(decision){if(!$('reviewer').value.trim()){tell('Enter your annotator name first.',true);$('reviewer').focus();return;}if(commentTimer){clearTimeout(commentTimer);commentTimer=null;}const old=review();data.progress.reviews[pair().id]={...old,decision};const body=captureEdit();enqueue(body).catch(()=>{});drawDecision();}
$('comment').oninput=()=>{captureEdit();clearTimeout(commentTimer);commentTimer=setTimeout(()=>{commentTimer=null;enqueue(captureEdit()).catch(()=>{});},500);};
$('previous').onclick=()=>navigate(position-1);$('next').onclick=()=>navigate(position+1);$('next-pending').onclick=()=>{const rows=data.manifest.pairs;for(let offset=1;offset<=rows.length;offset++){const n=(position+offset)%rows.length;if(!review(rows[n].id).decision){navigate(n);return;}}tell('Every comparison has a YES/NO decision. You can export the results.');};
$('reviewer').onchange=persistPreferences;$('mode').onchange=()=>{persistPreferences();$('advanced').hidden=$('mode').value!=='advanced';};
$('speed').onchange=()=>{document.querySelectorAll('video').forEach(v=>{v.defaultPlaybackRate=Number($('speed').value);v.playbackRate=Number($('speed').value);});persistPreferences();};$('loop').onchange=()=>{document.querySelectorAll('video').forEach(v=>v.loop=$('loop').checked);persistPreferences();};
$('play').onclick=async()=>{try{await Promise.all([...document.querySelectorAll('video')].map(v=>{v.defaultPlaybackRate=Number($('speed').value);v.playbackRate=Number($('speed').value);return v.play();}));}catch(e){tell('Playback could not start: '+e.message,true);}};
$('pause').onclick=()=>document.querySelectorAll('video').forEach(v=>v.pause());$('reset').onclick=()=>document.querySelectorAll('video').forEach(v=>{v.pause();v.currentTime=0;});
$('home-button').onclick=showHome;$('continue').onclick=()=>openProject(home.last_project);$('open').onclick=()=>openProject(null);$('open-path').onclick=()=>openProject($('project-path').value);
$('export').onclick=async()=>{try{await flush();const value=await api('/api/results');download(value,'SignCorra-results-'+data.manifest.project_id.slice(0,8)+'.json');tell('Results exported. Send the JSON file to your coordinator and keep it outside this review folder.');}catch(e){tell(e.message,true);}};
$('download-draft').onclick=()=>download({project_id:data.manifest.project_id,edits:journal,previous:journalEntries()},'SignCorra-unsent-backup.json');
$('recover').onclick=async()=>{try{await flush();for(const entry of journalEntries()){
 for(const body of Object.values(entry.value.edits)){if(!data.manifest.pairs.some(p=>p.id===body.pair))throw Error('Unsent edit belongs to an unknown comparison');const current=data.progress.reviews[body.pair];if(current && !confirm('An unsent edit differs from saved work. Restore it for comparison '+(data.manifest.pairs.findIndex(p=>p.id===body.pair)+1)+'?'))continue;await enqueue(body);data.progress.reviews[body.pair]={decision:body.decision,comment:body.comment,reviewer:body.pair_reviewer};}
 localStorage.removeItem(entry.key);
 }$('recovery').hidden=true;render();}catch(e){tell(e.message,true);}};
$('exit').onclick=async()=>{try{await flush();await api('/api/shutdown',{});tell('SignCorra is closed. You can close this browser tab.');}catch(e){tell(e.message,true);}};
window.addEventListener('beforeunload',event=>{if(pending || commentTimer || Object.keys(journal).length){event.preventDefault();event.returnValue='Some edits are not saved yet';}});
(async()=>{try{const token=location.hash.slice(1);if(token){await api('/api/session',{token});history.replaceState(null,'',location.pathname);}await showHome();try{const active=await api('/api/project');if(active.manifest){await openProject(home.last_project);}}catch(_){/* No automatic project is configured. */}}catch(e){tell(e.message,true);}})();
