'use strict';
// Minimal DOM/HTTP harness; does not claim native browser codec/dialog coverage.
async function reviewWorkspaceTests(testExit=false){
 const source=typeof require==='function'?require('fs').readFileSync(__dirname+'/../review.js','utf8'):REVIEW_SOURCE;
 const html=typeof require==='function'?require('fs').readFileSync(__dirname+'/../review.html','utf8'):REVIEW_HTML;
 const manifest={project_id:'project-one',title:'Synthetic review',pairs:[
  {id:'pair1',source:'source01::x',reference:'source02::a',source_labels:['alpha'],reference_label:'alpha',speaker:'A',number:3},
  {id:'pair2',source:'source01::x',reference:'source02::b',source_labels:['alpha'],reference_label:'alpha',speaker:'B',number:5}]};
 return await new Function('SOURCE','HTML','MANIFEST','TEST_EXIT',`
 return (async()=>{
 const elements=new Map(),storage=new Map(),windowHandlers={};let downloaded=null,selected='one',conflict=false,shutdowns=0,saveCalls=0,pickerCalls=0;
 class Element{
  constructor(tag){this.tag=tag;this.children=[];this.value='';this.checked=false;this.hidden=false;this.classes=new Set();this.handlers={};this.classList={toggle:(key,on)=>on?this.classes.add(key):this.classes.delete(key)};}
  set id(v){this._id=v;elements.set(v,this)}get id(){return this._id}
  append(...nodes){this.children.push(...nodes)}replaceChildren(...nodes){this.children=[...nodes]}
  removeAttribute(k){delete this[k]}load(){this.paused=true}
  setAttribute(k,v){this[k]=v}focus(){}pause(){this.paused=true}play(){this.paused=false;this.handlers.play?.();return Promise.resolve()}
  addEventListener(k,f){this.handlers[k]=f}click(){if(this.tag==='a')downloaded=this.download;else this.onclick?.()}
  descendants(){return this.children.flatMap(n=>[n,...(n.descendants?.() || [])])}
 }
 for(const match of HTML.matchAll(/<([a-z]+)[^>]*id="([^"]+)"[^>]*>/g)){const e=new Element(match[1]);e.id=match[2];e.hidden=match[0].includes(' hidden')}
 const document={getElementById:id=>elements.get(id),createElement:tag=>new Element(tag),querySelectorAll:s=>[...new Set([...elements.values()].flatMap(e=>[e,...e.descendants()]))].filter(e=>s.split(',').includes(e.tag))};
 const localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k),get length(){return storage.size},key:i=>[...storage.keys()][i]};
 const window={addEventListener:(k,f)=>windowHandlers[k]=f},location={hash:'#token',pathname:'/'},history={replaceState(){}};
 const clone=v=>JSON.parse(JSON.stringify(v));
 const projects={one:{manifest:MANIFEST,progress:{revision:0,reviews:{},preferences:{reviewer:'',mode:'simple',position:0,speed:1,loop:true}}},two:{manifest:{...MANIFEST,project_id:'project-two',title:'Second project'},progress:{revision:0,reviews:{},preferences:{reviewer:'Second expert',mode:'simple',position:0,speed:1,loop:true}}}};
 async function fetch(path,options){let result,status=200;const body=options?.body?JSON.parse(options.body):null;
  if(path==='/api/session')result={ready:true};
  else if(path==='/api/home')result={version:'test',reviewer:'',last_project:selected,recent:Object.keys(projects).map(path=>({path,title:projects[path].manifest.title}))};
  else if(path==='/api/open'){if(!body.path)pickerCalls++;selected=body.path || 'one';result=clone(projects[selected]);}
  else if(path==='/api/project')result=clone(projects[selected]);
  else if(path==='/api/save'){
   saveCalls++;const p=projects[selected].progress;
   if(conflict || body.revision!==p.revision){status=409;result={error:'Another tab saved this project'};}
   else{Object.assign(p.preferences,body.preferences || {});if(body.pair)p.reviews[body.pair]={decision:body.decision,comment:body.comment,reviewer:body.pair_reviewer || p.preferences.reviewer};p.revision++;result=clone(p)}
  }else if(path==='/api/shutdown'){shutdowns++;result={stopping:true};}
  else if(path==='/api/results')result={final:true,reviews:clone(projects[selected].progress.reviews)};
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
 check(!elements.get('advanced').hidden && elements.get('simple-comparison').hidden && !elements.get('advanced-comparison').hidden,'Mode switch visibly changes the review layout');
 check(elements.get('next').disabled && elements.get('position').textContent==='Source 1 / 1','Advanced navigation counts sources instead of repeating the same reference group');
 const descendants=elements.get('reference-groups').descendants();
 const advancedComments=descendants.filter(e=>e.tag==='textarea');
 check(advancedComments.length===2 && document.querySelectorAll('video').length===3,'Advanced shows source once and both assigned reference videos');
 const advancedButtons=descendants.filter(e=>e.tag==='button');
 advancedButtons[1].onclick();await tick();
 check(projects.one.progress.reviews.pair1.decision==='no' && projects.one.progress.reviews.pair2.decision==='no','Advanced edits the exact card without changing its sibling');
 advancedComments[0].value='Expert comment one';advancedComments[0].oninput();
 advancedComments[1].value='Expert comment two';advancedComments[1].oninput();
 elements.get('mode').value='simple';await elements.get('mode').onchange();await tick();
 check(projects.one.progress.reviews.pair1.comment==='Expert comment one' && projects.one.progress.reviews.pair2.comment==='Expert comment two','Mode switching flushes comments from multiple cards');
 check(document.querySelectorAll('video').length===2 && !elements.get('simple-comparison').hidden,'Simple restores one pair without hidden media');
 elements.get('mode').value='advanced';await elements.get('mode').onchange();await tick();
 elements.get('speed').value='0.5';elements.get('speed').onchange();await tick();await elements.get('previous').onclick();await tick();
 check(document.querySelectorAll('video').every(v=>v.playbackRate===0.5 && v.defaultPlaybackRate===0.5),'New comparison keeps speed');
 await elements.get('export').onclick();check(downloaded?.startsWith('SignCorra-results-'),'One results JSON downloads');
 await elements.get('home-button').onclick();elements.get('project-path').value='two';await elements.get('open-path').onclick();await tick();
 check(elements.get('reviewer').value==='Second expert','Project switch restores separate name');
 await elements.get('home-button').onclick();elements.get('project-path').value='one';await elements.get('open-path').onclick();await tick();
 check(elements.get('reviewer').value==='Expert' && elements.get('mode').value==='advanced' && elements.get('speed').value==='0.5','Continue restores per-project settings');
 await elements.get('home-button').onclick();await elements.get('open').onclick();await tick();
 check(pickerCalls===1 && !elements.get('review').hidden,'Open folder invokes the native-picker API and returns to review');
 if(TEST_EXIT){
  await elements.get('exit').onclick();await tick();
  check(shutdowns===1 && elements.get('closed').hidden===false && elements.get('review').hidden && elements.get('home').hidden,'Exit replaces the workspace with a closed screen');
  check(document.querySelectorAll('video').length===0 && elements.get('mode').disabled,'Exit stops and removes media and disables controls');
  const saved=saveCalls;elements.get('yes').onclick();await elements.get('play').onclick();await elements.get('exit').onclick();await tick();
  check(saved===saveCalls && shutdowns===1,'Closed page cannot save, play or shut down twice');
  return 'PASS: shutdown flushes work, removes videos and makes the page inert';
 }
 conflict=true;elements.get('no').onclick();await tick();check(elements.get('status').textContent.startsWith('UNSAVED:'),'Save conflict stays visible');
 let warned=false;windowHandlers.beforeunload({preventDefault(){warned=true}});check(warned,'Unsent work warns before closing');
 check([...storage.keys()].some(k=>k.startsWith('SignCorra-portable-')),'Unsent work remains in browser journal');
 return 'PASS: offline YES/NO/comment autosave, previous/next, mode/name/project persistence, speed, export and unsaved recovery';
 })();
 `)(source,html,manifest,testExit);
}
if(typeof module!=='undefined' && module.exports)Promise.all([reviewWorkspaceTests(),reviewWorkspaceTests(true)]).then(results=>results.forEach(result=>console.log(result))).catch(e=>{console.error(e);process.exitCode=1});
