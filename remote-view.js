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
    const body={client:remoteDraftClients.get(batch),sequence:++remoteSequence,key,content};
    remoteCheckpointChain=remoteCheckpointChain.catch(()=>{}).then(()=>this.client('/checkpoint',body));
    remoteCheckpointChain.catch(()=>tell('Local draft copy could not be saved. Keep this tab open and download a batch backup.',true));
  },
  remember(){
    if(!catalog || !batch || !items?.length)return;
    const value={reviewer,batch,source:item().clip_id,speed:Number($('speed').value),loop:$('loop').checked};
    remotePrefsChain=remotePrefsChain.catch(()=>{}).then(()=>this.client('/preferences',value));
    remotePrefsChain.catch(()=>tell('Personal remote settings could not be saved on this computer.',true));
  },
  async restore(){
    const prefs=await this.client('/preferences');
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
    this.remember();
    $('reviewer').addEventListener('input',()=>this.remember());
    for(const id of ['reviewer','speed','loop'])$(id).addEventListener('change',()=>this.remember());
    const style=document.createElement('style');style.textContent='.brand{display:none!important}';document.head.append(style);
    parent.postMessage({type:'signcorra:remote-ready',session:this.id},location.origin);
  }
};
window.addEventListener('message',async event=>{
  const transport=window.SIGNCORRA_TRANSPORT,message=event.data;
  if(event.origin!==location.origin || event.source!==parent || message?.type!=='signcorra:remote-flush' || message.session!==transport.id)return;
  let saveError=null;
  try{clearTimeout(timer);await save();}catch(error){saveError=error;}
  try{
    // Even when the remote write fails, finish local recovery/preferences before
    // reporting that Disconnect was refused. A quick reload must retain them.
    await remoteCheckpointChain;transport.remember();await remotePrefsChain;
    if(saveError)throw saveError;
    if(Object.keys(dirtyClips).length || restoreContext?.edited)throw Error('Remote work is not saved. Preserve a batch backup and resolve pending edits before leaving.');
    parent.postMessage({type:'signcorra:remote-flushed',session:transport.id,request:message.request},location.origin);
  }catch(error){parent.postMessage({type:'signcorra:remote-flushed',session:transport.id,request:message.request,error:error.message},location.origin);}
});
