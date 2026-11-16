'use strict';
// Minimal event-driven DOM integration harness. It exercises actual viewer
// initialization, per-video controls, autosave, search and reviewer persistence.
// It supplements, and does not replace, a real browser smoke test.
async function collaborationTests() {
  const source=typeof require==='function'?require('fs').readFileSync(__dirname+'/../viewer.js','utf8'):VIEWER_SOURCE;
  const html=typeof require==='function'?require('fs').readFileSync(__dirname+'/../viewer.html','utf8'):HTML_SOURCE;
  const demo={capabilities:['clip-merge-v1','backup-restore-v1'],schema:'signcorra-catalog-v1',catalog_sha256:'test',sampling:'one_per_signer',resources:{source01:{name:'Source 01'},source02:{name:'Source 02'}},reference_groups:{'source02::alpha':{resource:'source02',label:'alpha'}},reference_bank:{'source02::alpha':[{clip_id:'source02::a',speaker:'A'},{clip_id:'source02::b',speaker:'B'}]},batches:{'0001':[{clip_id:'source01::x',translation_raw:['alpha','alternative'],candidate_labels:['source02::alpha'],assigned_label:null},{clip_id:'source01::y',translation_raw:['beta'],candidate_labels:['source02::alpha'],assigned_label:null}]}};
  const run=new Function('SOURCE','HTML','DEMO',`
    const byId=new Map(),roots=[],storage=new Map();
    const matches=(node,selector)=>selector==='video'?node.tag==='video':selector==='button'?node.tag==='button':selector.startsWith('[data-')?Object.hasOwn(node.dataset,selector.slice(6,-1).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())):false;
    class Element {
      constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.classes=new Set();this.parent=null;this.root=false;this.value='';this.hidden=false;this.readyState=0;this.networkState=0;this.currentTime=0;this.seeking=false;this.handlers={};this.classList={toggle:(k,on)=>{if(on===undefined)on=!this.classes.has(k);on?this.classes.add(k):this.classes.delete(k);},add:k=>this.classes.add(k),remove:k=>this.classes.delete(k)};}
      set id(value){this._id=value;byId.set(value,this);}get id(){return this._id;}
      get isConnected(){return this.root || !!this.parent?.isConnected;}
      set textContent(value){this._text=value;}get textContent(){return this._text || '';}
      get options(){return this.children;}get tagName(){return this.tag.toUpperCase();}get offsetWidth(){return 1;}
      append(...nodes){nodes.forEach(node=>{if(typeof node==='string')return;node.parent=this;this.children.push(node);});}
      replaceChildren(...nodes){this.children.forEach(node=>node.parent=null);this.children=[];this.append(...nodes);}
      descendants(){return this.children.flatMap(node=>[node,...node.descendants()]);}
      querySelector(selector){return this.descendants().find(node=>matches(node,selector));}
      setAttribute(key,value){this[key]=value;}
      addEventListener(key,fn){this.handlers[key]=fn;}removeEventListener(key){delete this.handlers[key];}
      load(){this.networkState=1;this.readyState=4;Promise.resolve().then(()=>{this.handlers.loadeddata?.();this.handlers.canplaythrough?.();});}
      pause(){this.paused=true;}play(){this.paused=false;return Promise.resolve();}
    }
    for(const match of HTML.matchAll(/id="([^"]+)"/g)){const node=new Element(match[1]==='batch'?'select':'div');node.id=match[1];node.root=true;roots.push(node);}
    byId.get('speed').value='1';byId.get('loop').checked=true;
    const document={getElementById:id=>byId.get(id),createElement:tag=>new Element(tag),createTextNode:text=>{const n=new Element('text');n.textContent=text;return n;},querySelectorAll:selector=>roots.flatMap(root=>[root,...root.descendants()]).filter(node=>matches(node,selector))};
    const localStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k),get length(){return storage.size;},key:i=>[...storage.keys()][i]};

    const window={addEventListener(){}};let saved={revision:0,reviewer:'',states:{}},injectConflict=false;
    const uploads=[],previews=new Map(),requests=[];let previewNumber=0,delayNext=false,releaseSave;
    const copy=value=>JSON.parse(JSON.stringify(value));
    async function fetch(path,options){
      let value;
      if(path==='/api/catalog')value=DEMO;
      else if(path==='/api/recovery/pending')value=uploads;
      else if(path==='/api/recovery/preview'){
        const request=JSON.parse(options.body),backup=request.backup_text?JSON.parse(request.backup_text):uploads.find(v=>v.sha256===request.upload_sha256).backup;
        const rows=Object.entries(backup.states).map(([clip_id,incoming])=>({clip_id,incoming,server:copy(saved.states[clip_id] || {}),base:{},base_available:true,action:JSON.stringify(incoming)===JSON.stringify(saved.states[clip_id])?'same':'conflict'}));
        value={token:'test-'+(++previewNumber),batch:'0001',rows,upload_sha256:'upload',target_revision:saved.revision};
        previews.set(value.token,value);
      }else if(path==='/api/recovery/commit'){
        const request=JSON.parse(options.body),preview=previews.get(request.token);
        if(preview.target_revision!==saved.revision)return {ok:false,status:409,json:async()=>({kind:'preview_stale',error:'Preview changed; refresh preview'})};
        for(const row of preview.rows){const resolution=request.resolutions[row.clip_id];
          if(resolution.choice==='incoming')saved.states[row.clip_id]=copy(row.incoming);
          if(resolution.choice==='manual')saved.states[row.clip_id]={...copy(resolution.state),reviewed:false,reviewed_at:null};
        }
        saved.revision++;value={...copy(saved),batch:'0001',restored_clips:preview.rows.map(r=>r.clip_id),deferred:[]};
      }else if(options?.method==='POST'){
        const request=JSON.parse(options.body);requests.push(copy(request));const conflicts=[];
        for(const [id,state] of Object.entries(request.states)){
          if(injectConflict && id==='source01::x')conflicts.push(id);else saved.states[id]=copy(state);
        }
        injectConflict=false;saved.revision++;saved.saved_at='test';saved.reviewer=request.reviewer;
        value={...copy(saved),conflicts,recovery_upload:conflicts.length?'conflict-upload':null};
        if(conflicts.length)uploads.push({sha256:'conflict-upload',batch:'0001',reviewer:request.reviewer,backup:request});
        if(delayNext){delayNext=false;await new Promise(resolve=>releaseSave=resolve);}
      }else value=copy(saved);
      return {ok:true,json:async()=>value};
    }
    function check(value,message){if(!value)throw Error(message);}
    return (async()=>{

      function boot(){
        return new Function('document','window','localStorage','fetch',SOURCE+';return {save,startPreview,applyRecovery,showRecoverySources,pendingBackup,stop:()=>{clearTimeout(timer);clearTimeout(retryTimer);clearTimeout(warningTimer);}};')(document,window,localStorage,fetch);
      }
      let control=boot();for(let i=0;i<40;i++)await Promise.resolve();
      byId.get('reviewer').oninput({target:{value:'Reviewer'}});
      let cards=document.querySelectorAll('[data-number]');
      cards[0].querySelector('[data-match]').onclick();await control.save();
      check(requests[0].merge===true && requests[0].base_revisions['source01::x']===0,'Dirty patch includes original base');
      injectConflict=true;cards[1].querySelector('[data-partial]').onclick();await control.save();
      check(byId.get('save-indicator').textContent.includes('conflict'),'Same-clip conflict stays visible');
      check([...storage.keys()].some(k=>k.startsWith('signcorra-pending-')),'Conflicted local work survives in recovery checkpoint');
      byId.get('clips').children[1].onclick();cards=document.querySelectorAll('[data-number]');
      cards[0].querySelector('[data-match]').onclick();await control.save();
      check(Object.keys(requests.at(-1).states).join()==='source01::y','Blocked clip excluded while independent clip saves');
      check(saved.states['source01::y'].matches[0]==='1','Other clip was saved');
      const opening=control.startPreview({backup_text:JSON.stringify(control.pendingBackup())},{kind:'current'});
      byId.get('clips').children[0].onclick();
      document.querySelectorAll('[data-number]')[1].querySelector('[data-partial]').onclick();
      await opening;
      let resolution=byId.get('recovery-body').descendants().find(n=>n.tag==='select');
      resolution.value='incoming';resolution.onchange();
      let protectedNewEdit=false;try{await control.applyRecovery();}catch(error){protectedNewEdit=error.message.includes('Local edits changed');}
      check(protectedNewEdit,'A preview opened before a newer local edit cannot overwrite that edit');
      document.querySelectorAll('[data-number]')[1].querySelector('[data-partial]').onclick();
      await byId.get('refresh-recovery').onclick();
      resolution=byId.get('recovery-body').descendants().find(n=>n.tag==='select');
      resolution.value='incoming';resolution.onchange();await control.applyRecovery();
      check(saved.states['source01::x'].partial_matches==='2','Current conflict restored by explicit preview choice');
      const imported={schema:'SignCorra-pending-browser-backup-v2',catalog_sha256:'test',revision:0,batch:'0001',reviewer:'Original',
        states:{'source01::x':{matches:{0:'1-2'},flags:[],notes:'from uploaded backup',reviewed:true,reviewed_by:'Original',reviewed_at:'test'}}};
      await byId.get('backup-file').onchange({target:{files:[{text:async()=>JSON.stringify(imported)}],value:'file'}});
      check(saved.states['source01::x'].notes!=='from uploaded backup','Import preview never writes before Apply');
      resolution=byId.get('recovery-body').descendants().find(n=>n.tag==='select');
      resolution.value='incoming';resolution.onchange();await control.applyRecovery();
      check(saved.states['source01::x'].notes==='from uploaded backup','Uploaded legacy pending backup restored');
      check(saved.states['source01::x'].reviewed_by==='Original','Import preserves original reviewer attribution');
      const manualFile={...imported,states:{'source01::x':{...imported.states['source01::x'],notes:'another backup'}}};
      await control.startPreview({backup_text:JSON.stringify(manualFile)},{kind:'file'});
      resolution=byId.get('recovery-body').descendants().find(n=>n.tag==='select');
      resolution.value='manual';resolution.onchange();
      const manualPanel=byId.get('recovery-body').descendants().find(n=>n.className==='recovery-manual');
      const choices=manualPanel.descendants().filter(n=>n.tag==='select');
      choices[0].value='partial';choices[0].onchange();choices[1].value='match';choices[1].onchange();
      const notes=manualPanel.descendants().find(n=>n.tag==='textarea');notes.value='manually resolved';notes.oninput();
      await control.applyRecovery();
      check(saved.states['source01::x'].partial_matches==='1' && saved.states['source01::x'].matches[0]==='2','Manual per-video full/partial decisions');
      check(saved.states['source01::x'].reviewed===false,'Manually merged evidence must be reviewed again');
      document.querySelectorAll('button').find(n=>n.textContent==='Match all shown signers').onclick();await control.save();
      cards=document.querySelectorAll('[data-number]');
      delayNext=true;cards[0].querySelector('[data-match]').onclick();const saving=control.save();
      for(let i=0;i<10;i++)await Promise.resolve();
      cards[1].querySelector('[data-match]').onclick();releaseSave();await saving;
      check(saved.states['source01::x'].matches[0]==='','Edits during an in-flight acknowledgement are not overwritten');
      check(requests.at(-1).base_revisions['source01::x']===saved.revision-1,'Newer same-clip edit rebases onto its acknowledged snapshot');
      cards[0].querySelector('[data-match]').onclick();control.stop();
      const oldKey=[...storage.keys()].find(k=>k.startsWith('signcorra-pending-'));
      check(!!oldKey,'Pending work checkpoint exists before refresh');
      control=boot();for(let i=0;i<40;i++)await Promise.resolve();
      check(byId.get('recover-drafts').textContent.includes('('),'Refresh offers recoverable browser drafts');
      cards=document.querySelectorAll('[data-number]');cards[1].querySelector('[data-partial]').onclick();
      check(storage.has(oldKey),'New editing session cannot overwrite the older unsaved checkpoint');
      control.stop();
      return 'PASS: dirty-clip autosave, partial conflict isolation, import preview/commit, reviewer attribution, in-flight edits and refresh recovery';
    })();
  `);
  return await run(source,html,demo);
}
if(typeof module!=='undefined' && module.exports){collaborationTests().then(console.log).catch(error=>{console.error(error);process.exitCode=1;});}
