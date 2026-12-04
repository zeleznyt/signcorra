'use strict';
// Minimal event-driven DOM integration harness. It exercises actual viewer
// initialization, per-video controls, autosave, search and reviewer persistence.
// It supplements, and does not replace, a real browser smoke test.
async function browserTests() {
  const source=typeof require==='function'?require('fs').readFileSync(__dirname+'/../viewer.js','utf8'):VIEWER_SOURCE;
  const html=typeof require==='function'?require('fs').readFileSync(__dirname+'/../viewer.html','utf8'):HTML_SOURCE;
  const demo={capabilities:['clip-merge-v1','backup-restore-v1'],schema:'signcorra-catalog-v1',catalog_sha256:'test',sampling:'one_per_signer',resources:{source01:{name:'Source 01'},source02:{name:'Source 02'}},reference_groups:{'source02::alpha':{resource:'source02',label:'alpha'}},reference_bank:{'source02::alpha':[{clip_id:'source02::a',speaker:'A'},{clip_id:'source02::b',speaker:'B'}]},batches:{'0001':[{clip_id:'source01::x',translation_raw:['alpha','alternative'],candidate_labels:['source02::alpha'],assigned_label:null}]}};
  const run=new Function('SOURCE','HTML','DEMO',`
    const byId=new Map(),roots=[],storage=new Map();
    const matches=(node,selector)=>selector==='video'?node.tag==='video':selector==='button'?node.tag==='button':selector.startsWith('[data-')?Object.hasOwn(node.dataset,selector.slice(6,-1).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())):false;
    class Element {
      constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.classes=new Set();this.parent=null;this.root=false;this.value='';this.hidden=false;this.readyState=0;this.networkState=0;this.currentTime=0;this.seeking=false;this.handlers={};this.classList={toggle:(k,on)=>{if(on===undefined)on=!this.classes.has(k);on?this.classes.add(k):this.classes.delete(k);},add:k=>this.classes.add(k),remove:k=>this.classes.delete(k),contains:k=>this.classes.has(k)};}
      set id(value){this._id=value;byId.set(value,this);}get id(){return this._id;}
      get isConnected(){return this.root || !!this.parent?.isConnected;}
      set textContent(value){this._text=value;}get textContent(){return this._text || '';}
      get options(){return this.children;}get offsetWidth(){return 1;}
      append(...nodes){nodes.forEach(node=>{if(typeof node==='string')return;node.parent=this;this.children.push(node);});}
      replaceChildren(...nodes){this.children.forEach(node=>node.parent=null);this.children=[];this.append(...nodes);}
      descendants(){return this.children.flatMap(node=>[node,...node.descendants()]);}
      querySelector(selector){return this.descendants().find(node=>matches(node,selector));}
      setAttribute(key,value){this[key]=value;}
      getBoundingClientRect(){return {left:100,right:500,top:100,bottom:300};}
      addEventListener(key,fn){this.handlers[key]=fn;}removeEventListener(key){delete this.handlers[key];}
      load(){this.playbackRate=this.defaultPlaybackRate || 1;this.networkState=1;this.readyState=4;Promise.resolve().then(()=>{this.handlers.loadeddata?.();this.handlers.canplaythrough?.();});}
      pause(){this.paused=true;}play(){this.paused=false;return Promise.resolve();}
    }
    for(const match of HTML.matchAll(/id="([^"]+)"/g)){const node=new Element(match[1]==='batch'?'select':'div');node.id=match[1];node.root=true;roots.push(node);}
    byId.get('speed').value='1';byId.get('loop').checked=true;
    const document={getElementById:id=>byId.get(id),createElement:tag=>new Element(tag),createTextNode:text=>{const n=new Element('text');n.textContent=text;return n;},querySelectorAll:selector=>roots.flatMap(root=>[root,...root.descendants()]).filter(node=>matches(node,selector))};
    const localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k),get length(){return storage.size;},key:i=>[...storage.keys()][i]};
    const windowHandlers={};const window={addEventListener:(name,handler)=>windowHandlers[name]=handler};let saved={revision:0,reviewer:'',states:{}};
    async function fetch(path,options){let value;
      if(path==='/api/catalog')value=DEMO;
      else if(options?.method==='POST'){const request=JSON.parse(options.body);if(request.revision!==saved.revision)return {ok:false,status:409,json:async()=>({error:'stale revision'})};saved={...request,revision:saved.revision+1,saved_at:'test'};value=saved;}
      else value=JSON.parse(JSON.stringify(saved));
      return {ok:true,json:async()=>value};
    }
    function check(value,message){if(!value)throw Error(message);}
    return (async()=>{
      new Function('document','window','localStorage','fetch',SOURCE)(document,window,localStorage,fetch);
      for(let i=0;i<30;i++)await Promise.resolve();
      const cards=document.querySelectorAll('[data-number]');check(cards.length===2,'Render one card per signer');
      check(document.querySelectorAll('video').every(node=>node.paused && node.readyState===4),'Videos preload paused');
      byId.get('speed').value='0.5';byId.get('speed').onchange();
      check(document.querySelectorAll('video').every(node=>node.playbackRate===0.5 && node.defaultPlaybackRate===0.5),'Speed updates both current and default media rate');
      byId.get('reviewer').oninput({target:{value:'Reviewer'}});
      cards[0].querySelector('[data-match]').onclick();check(cards[0].classes.has('review-matched'),'Match highlights immediately');
      check(document.querySelectorAll('[data-item-flag]').find(input=>input.dataset.itemFlag==='partial_group').checked,'Existing subset outcome ticks automatically without reloading videos');
      cards[0].querySelector('[data-partial]').onclick();check(cards[0].classes.has('review-flagged') && !cards[0].classes.has('review-matched'),'Partial overrides full');
      check(!document.querySelectorAll('[data-item-flag]').find(input=>input.dataset.itemFlag==='partial_group').checked,'Automatic subset outcome clears when no full match remains');
      byId.get('mark').onclick();for(let i=0;i<30;i++)await Promise.resolve();
      check(saved.states['source01::x'].partial_matches==='1','Partial choice autosaves');
      byId.get('search-sign').value='alternative';byId.get('search-button').onclick();
      const result=document.querySelectorAll('[data-search-clip]')[0];check(result.classes.has('review-flagged'),'Search result has saved partial status');
      await result.onclick();check(byId.get('reviewer').value==='Reviewer','Search preserves active reviewer');
      check(document.querySelectorAll('video').every(node=>node.playbackRate===0.5),'Newly opened and preloaded videos keep half speed');
      const reloadedVideo=document.querySelectorAll('video')[0];reloadedVideo.playbackRate=1;reloadedVideo.handlers.loadedmetadata();
      check(reloadedVideo.playbackRate===0.5,'Metadata readiness reapplies the current speed setting');
      check(byId.get('source-labels').textContent==='alpha / alternative','Original alternatives appear together');
      saved.revision++; // Simulate another reviewer saving the same batch.
      document.querySelectorAll('[data-number]')[1].querySelector('[data-match]').onclick();
      await byId.get('retry').onclick();
      check(byId.get('status').textContent.includes('Download batch backup before refreshing'),'Conflict recovery instructions');
      check(byId.get('warning-overlay').classes.has('visible'),'Conflict overlay appears');
      windowHandlers.pointerdown({clientX:200,clientY:200});
      check(byId.get('warning-overlay').classes.has('visible'),'Clicking inside the warning preserves it');
      const saveStatus=byId.get('status').textContent;windowHandlers.pointerdown({clientX:0,clientY:0});
      check(!byId.get('warning-overlay').classes.has('visible'),'Clicking away immediately dismisses the overlay');
      check(byId.get('status').textContent===saveStatus,'Dismissing the overlay does not clear unsaved status');
      byId.get('warning-close').onclick();
      document.querySelectorAll('[data-number]')[1].querySelector('[data-partial]').onclick();
      check(byId.get('status').textContent.startsWith('UNSAVED:'),'Further editing cannot hide a save conflict');
      return 'PASS: viewer workflow and stale-save conflict recovery messaging';
    })();
  `);
  return await run(source,html,demo);
}
if(typeof module!=='undefined' && module.exports){browserTests().then(console.log).catch(error=>{console.error(error);process.exitCode=1;});}
