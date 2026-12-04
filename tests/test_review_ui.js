'use strict';
// Minimal DOM/HTTP harness; does not claim native browser codec/dialog coverage.
async function reviewWorkspaceTests(){
 const source=typeof require==='function'?require('fs').readFileSync(__dirname+'/../review.js','utf8'):REVIEW_SOURCE;
 const html=typeof require==='function'?require('fs').readFileSync(__dirname+'/../review.html','utf8'):REVIEW_HTML;
 const manifest={project_id:'project-one',title:'Synthetic review',pairs:[
  {id:'pair1',source:'source01::x',reference:'source02::a',source_labels:['alpha'],reference_label:'alpha',speaker:'A',number:3},
  {id:'pair2',source:'source01::x',reference:'source02::b',source_labels:['alpha'],reference_label:'alpha',speaker:'B',number:5}]};
 return await new Function('SOURCE','HTML','MANIFEST',`
 return (async()=>{
 const elements=new Map(),storage=new Map(),windowHandlers={};let downloaded=null,selected='one',conflict=false;
 class Element{
  constructor(tag){this.tag=tag;this.children=[];this.value='';this.checked=false;this.hidden=false;this.classes=new Set();this.handlers={};this.classList={toggle:(key,on)=>on?this.classes.add(key):this.classes.delete(key)};}
  set id(v){this._id=v;elements.set(v,this)}get id(){return this._id}
  append(...nodes){this.children.push(...nodes)}replaceChildren(...nodes){this.children=[...nodes]}
  setAttribute(k,v){this[k]=v}focus(){}pause(){this.paused=true}play(){this.paused=false;this.handlers.play?.();return Promise.resolve()}
  addEventListener(k,f){this.handlers[k]=f}click(){if(this.tag==='a')downloaded=this.download;else this.onclick?.()}
  descendants(){return this.children.flatMap(n=>[n,...(n.descendants?.() || [])])}
 }
 for(const match of HTML.matchAll(/id="([^"]+)"/g)){const e=new Element('div');e.id=match[1]}
 const document={getElementById:id=>elements.get(id),createElement:tag=>new Element(tag),querySelectorAll:s=>s==='video'?[...elements.values()].flatMap(e=>e.descendants()).filter(e=>e.tag==='video'):[]};
 const localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k),get length(){return storage.size},key:i=>[...storage.keys()][i]};
 const window={addEventListener:(k,f)=>windowHandlers[k]=f},location={hash:'#token',pathname:'/'},history={replaceState(){}};
 const clone=v=>JSON.parse(JSON.stringify(v));
 const projects={one:{manifest:MANIFEST,progress:{revision:0,reviews:{},preferences:{reviewer:'',mode:'simple',position:0,speed:1,loop:true}}},two:{manifest:{...MANIFEST,project_id:'project-two',title:'Second project'},progress:{revision:0,reviews:{},preferences:{reviewer:'Second expert',mode:'simple',position:0,speed:1,loop:true}}}};
 async function fetch(path,options){let result,status=200;const body=options?.body?JSON.parse(options.body):null;
  if(path==='/api/session')result={ready:true};
  else if(path==='/api/home')result={version:'test',reviewer:'',last_project:selected,recent:Object.keys(projects).map(path=>({path,title:projects[path].manifest.title}))};
  else if(path==='/api/open'){selected=body.path;result=clone(projects[selected]);}
  else if(path==='/api/project')result=clone(projects[selected]);
  else if(path==='/api/save'){
   const p=projects[selected].progress;
   if(conflict || body.revision!==p.revision){status=409;result={error:'Another tab saved this project'};}
   else{Object.assign(p.preferences,body.preferences || {});if(body.pair)p.reviews[body.pair]={decision:body.decision,comment:body.comment,reviewer:body.pair_reviewer || p.preferences.reviewer};p.revision++;result=clone(p)}
  }else if(path==='/api/results')result={final:true,reviews:clone(projects[selected].progress.reviews)};
  else result={};return {ok:status===200,status,json:async()=>result};
 }
 const Blob=class{},URL={createObjectURL:()=>'/download',revokeObjectURL(){}};
 const check=(v,m)=>{if(!v)throw Error(m)},tick=async()=>{for(let i=0;i<60;i++)await Promise.resolve()};
 new Function('document','window','localStorage','fetch','location','history','confirm','Blob','URL',SOURCE)(document,window,localStorage,fetch,location,history,()=>true,Blob,URL);
 await tick();
 check(elements.get('review').hidden===false,'Prepared project opens automatically');
 elements.get('reviewer').value='Expert';elements.get('reviewer').onchange();await tick();
 elements.get('yes').onclick();await tick();
 check(projects.one.progress.reviews.pair1.decision==='yes','YES autosaves exact pair');
 elements.get('comment').value='Movement variant';elements.get('comment').oninput();await elements.get('next').onclick();await tick();
 check(projects.one.progress.reviews.pair1.comment==='Movement variant','Navigating flushes the current pair comment');
 elements.get('no').onclick();await tick();
 check(elements.get('progress').textContent==='Reviewed 2 / 2 · Remaining 0','Progress counts assigned decisions');
 elements.get('mode').value='advanced';elements.get('mode').onchange();await tick();
 check(!elements.get('advanced').hidden && projects.one.progress.reviews.pair1.decision==='yes','Mode switch preserves answers');
 elements.get('speed').value='0.5';elements.get('speed').onchange();await tick();await elements.get('previous').onclick();await tick();
 check(document.querySelectorAll('video').every(v=>v.playbackRate===0.5 && v.defaultPlaybackRate===0.5),'New comparison keeps speed');
 await elements.get('export').onclick();check(downloaded?.startsWith('SignCorra-results-'),'One results JSON downloads');
 await elements.get('home-button').onclick();elements.get('project-path').value='two';await elements.get('open-path').onclick();await tick();
 check(elements.get('reviewer').value==='Second expert','Project switch restores separate name');
 await elements.get('home-button').onclick();elements.get('project-path').value='one';await elements.get('open-path').onclick();await tick();
 check(elements.get('reviewer').value==='Expert' && elements.get('mode').value==='advanced' && elements.get('speed').value==='0.5','Continue restores per-project settings');
 conflict=true;elements.get('no').onclick();await tick();check(elements.get('status').textContent.startsWith('UNSAVED:'),'Save conflict stays visible');
 let warned=false;windowHandlers.beforeunload({preventDefault(){warned=true}});check(warned,'Unsent work warns before closing');
 check([...storage.keys()].some(k=>k.startsWith('SignCorra-portable-')),'Unsent work remains in browser journal');
 return 'PASS: offline YES/NO/comment autosave, previous/next, mode/name/project persistence, speed, export and unsaved recovery';
 })();
 `)(source,html,manifest);
}
if(typeof module!=='undefined' && module.exports)reviewWorkspaceTests().then(console.log).catch(e=>{console.error(e);process.exitCode=1});
