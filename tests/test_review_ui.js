'use strict';
// Welcome/autosave lifecycle; the real viewer iframe has separate browser checks.
async function reviewWorkspaceTests(testExit=false){
 const source=typeof require==='function'?require('fs').readFileSync(__dirname+'/../review.js','utf8'):REVIEW_SOURCE;
 const html=typeof require==='function'?require('fs').readFileSync(__dirname+'/../review.html','utf8'):REVIEW_HTML;
 return new Function('SOURCE','HTML','TEST_EXIT',`
 return (async()=>{
 const elements=new Map(),storage=new Map(),windowHandlers={};
 let downloaded=null,selected='one',conflict=false,shutdowns=0,saves=0,frameFlushes=0;
 const manifest={project_id:'project-one',title:'Synthetic one',pairs:[
  {id:'p1',source:'source01::x',reference:'source02::a',source_labels:['alpha'],reference_label:'alpha',speaker:'A',number:3},
  {id:'p2',source:'source01::x',reference:'source02::b',source_labels:['alpha'],reference_label:'alpha',speaker:'B',number:5}]};
 class Element{
  constructor(tag){
   this.tag=tag;this.children=[];this.value='';this.checked=false;this.hidden=false;this.classes=new Set();
   this.classList={toggle:(key,on)=>on?this.classes.add(key):this.classes.delete(key)};
   if(tag==='iframe')this.contentWindow={postMessage:message=>{
    frameFlushes++;Promise.resolve().then(()=>windowHandlers.message({origin:location.origin,source:this.contentWindow,data:{...message,type:'signcorra:flushed'}}));
   }};
  }
  set id(v){this._id=v;elements.set(v,this)}get id(){return this._id}
  set src(value){
   this._src=value;
   if(this.tag==='iframe' && value.startsWith('/matching/'))Promise.resolve().then(()=>windowHandlers.message({origin:location.origin,source:this.contentWindow,data:{type:'signcorra:ready',project_id:projects[selected].manifest.project_id}}));
  }
  get src(){return this._src}
  append(...nodes){this.children.push(...nodes)}replaceChildren(...nodes){this.children=[...nodes]}
  descendants(){return this.children.flatMap(n=>[n,...(n.descendants?.() || [])])}
  removeAttribute(k){delete this[k]}load(){this.paused=true}setAttribute(k,v){this[k]=v}focus(){}
  pause(){this.paused=true}play(){this.paused=false;return Promise.resolve()}
  addEventListener(){}click(){if(this.tag==='a')downloaded=this.download;else this.onclick?.()}
 }
 for(const match of HTML.matchAll(/<([a-z]+)[^>]*id="([^"]+)"[^>]*>/g)){const e=new Element(match[1]);e.id=match[2];e.hidden=match[0].includes(' hidden')}
 const document={getElementById:id=>elements.get(id),createElement:tag=>new Element(tag),querySelectorAll:s=>[...new Set([...elements.values()].flatMap(e=>[e,...e.descendants()]))].filter(e=>s.split(',').includes(e.tag))};
 const localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k),get length(){return storage.size},key:i=>[...storage.keys()][i]};
 const window={addEventListener:(k,f)=>{const previous=windowHandlers[k];windowHandlers[k]=event=>{previous?.(event);f(event);}}},location={hash:'#token',pathname:'/',origin:'http://local'},history={replaceState(){}};
 const clone=v=>JSON.parse(JSON.stringify(v));
 const projects={one:{manifest,progress:{revision:0,reviews:{},preferences:{reviewer:'',mode:'simple',position:0,speed:1,loop:true}}},
 two:{manifest:{...manifest,project_id:'project-two',title:'Synthetic two'},progress:{revision:0,reviews:{},preferences:{reviewer:'Second expert',mode:'simple',position:0,speed:1,loop:true}}}};
 async function fetch(path,options){
  let result,status=200;const body=options?.body?JSON.parse(options.body):null;
  if(path==='/api/session')result={ready:true};
  else if(path==='/api/home')result={version:'test',reviewer:'',last_project:selected,recent:Object.keys(projects).map(path=>({path,title:projects[path].manifest.title}))};
  else if(path==='/api/open'){selected=body.path || 'one';result=clone(projects[selected]);}
  else if(path==='/api/project')result=clone(projects[selected]);
  else if(path==='/api/save'){
   saves++;const p=projects[selected].progress;
   if(conflict || body.revision!==p.revision){status=409;result={error:'Another tab saved this project'};}
   else{Object.assign(p.preferences,body.preferences || {});if(body.pair)p.reviews[body.pair]={decision:body.decision,comment:body.comment,reviewer:body.pair_reviewer || p.preferences.reviewer};p.revision++;result=clone(p)}
  }else if(path==='/api/close-tab'){shutdowns++;result={stopping:true};}
  else if(path.startsWith('/api/results'))result={final:true,reviews:clone(projects[selected].progress.reviews)};
  else result={};
  return {ok:status===200,status,json:async()=>result};
 }
 const Blob=class{},URL={createObjectURL:()=>'/download',revokeObjectURL(){}};
 const check=(v,m)=>{if(!v)throw Error(m)},tick=async()=>{for(let i=0;i<100;i++)await Promise.resolve()};
 new Function('document','window','localStorage','fetch','location','history','confirm','Blob','URL',SOURCE)(document,window,localStorage,fetch,location,history,()=>true,Blob,URL);
 await tick();
 check(!elements.get('home').hidden && elements.get('review').hidden,'Launch opens welcome rather than jumping into review');
 check(elements.get('start').disabled,'Welcome requires an annotator name');
 elements.get('welcome-reviewer').value='Expert';elements.get('welcome-reviewer').oninput();
 check(!elements.get('start').disabled,'Name enables Start');
 await elements.get('start').onclick();await tick();
 check(!elements.get('review').hidden && projects.one.progress.preferences.reviewer==='Expert','Start saves chosen identity and opens Simple');
 elements.get('yes').onclick();await tick();
 elements.get('comment').value='Simple comment';elements.get('comment').oninput();
 await elements.get('save-now').onclick();
 check(projects.one.progress.reviews.p1.comment==='Simple comment','Save now flushes a comment without navigation');
 elements.get('comment').value='Simple comment with navigation';elements.get('comment').oninput();
 elements.get('jump-number').value='2';
 await elements.get('jump-form').onsubmit({preventDefault(){}});await tick();
 check(elements.get('position').textContent==='Comparison 2 / 2','Jump opens the selected comparison');
 elements.get('no').onclick();await tick();
 check(projects.one.progress.reviews.p1.comment==='Simple comment with navigation','Navigation flushes exact pair comment');
 elements.get('speed').value='0.5';elements.get('speed').onchange();await tick();
 elements.get('mode').value='advanced';await elements.get('mode').onchange();await tick();
 check(!elements.get('matching-panel').hidden && elements.get('review').hidden && elements.get('matching-frame').src.includes('project-one'),'Advanced mounts original matching page pinned to selected project');
 projects.one.progress.reviews.p2.comment='Advanced comment';
 elements.get('mode').value='simple';await elements.get('mode').onchange();await tick();
 check(frameFlushes===1 && elements.get('comment').value==='Advanced comment','Mode switch waits for Advanced save and rereads shared progress');
 check(document.querySelectorAll('video').every(v=>v.playbackRate===0.5),'Mode switch preserves playback speed');
 await elements.get('export').onclick();check(downloaded?.startsWith('SignCorra-results-'),'Final export downloads JSON');
 await elements.get('home-button').onclick();await tick();
 check(elements.get('welcome-reviewer').value==='Expert' && elements.get('welcome-mode').value==='simple','Projects returns to welcome with remembered settings');
 await elements.get('start').onclick();await tick();
 check(!elements.get('review').hidden && elements.get('reviewer').value==='Expert','Continue opens the selected project with remembered identity and mode');
 await elements.get('home-button').onclick();
 elements.get('project-path').value='two';await elements.get('open-path').onclick();await tick();
 check(elements.get('welcome-reviewer').value==='Second expert' && !elements.get('home').hidden,'Choosing another project restores welcome settings before review');
 await elements.get('start').onclick();await tick();await elements.get('home-button').onclick();
 elements.get('project-path').value='one';await elements.get('open-path').onclick();await tick();await elements.get('start').onclick();await tick();
 check(elements.get('comment').value==='Advanced comment' && elements.get('speed').value==='0.5','Returning to a project preserves position, comments and speed');
 if(TEST_EXIT){
  elements.get('mode').value='advanced';await elements.get('mode').onchange();await tick();
  await elements.get('exit').onclick();await tick();
  check(frameFlushes===2 && shutdowns===1 && !elements.get('closed').hidden && elements.get('matching-panel').hidden,'Exit confirms Advanced save before detaching page and stopping service');
  const before=saves;elements.get('yes').onclick();await elements.get('play').onclick();await tick();
  check(saves===before && document.querySelectorAll('video').length===0,'Closed page cannot save or play');
  return 'PASS: welcome and Advanced save-before-exit lifecycle';
 }
 conflict=true;elements.get('no').onclick();await tick();
 check(elements.get('status').textContent.startsWith('UNSAVED:'),'Save conflict stays visible');
 let warned=false;windowHandlers.beforeunload({preventDefault(){warned=true}});check(warned,'Unsent work warns before closing');
 return 'PASS: welcome, mode handoff, per-project settings, shared comments and unsent recovery';
 })();
 `)(source,html,testExit);
}
if(typeof module!=='undefined' && module.exports)Promise.all([reviewWorkspaceTests(),reviewWorkspaceTests(true)]).then(results=>results.forEach(result=>console.log(result))).catch(error=>{console.error(error);process.exitCode=1});
