/** Same-origin desktop view of the original matching page. The shell owns tab
 * presence; this frame owns a separate, durable unsent checkpoint. Desktop-only
 * compact layout moves diagnostic controls into Tools without forking the grid.
 */
'use strict';
const workspaceParams=new URLSearchParams(location.search);
let advancedDraft=null,viewSaves=Promise.resolve();
window.SIGNCORRA_WORKSPACE={
  id:workspaceParams.get('project_id'),
  url(path){return '/matching-api/'+encodeURIComponent(this.id)+path;},
  checkpoint(backup){
    if(!advancedDraft)advancedDraft=new window.SignCorraDrafts('advanced-'+pageId,'advanced');
    advancedDraft.update(this.id,backup);
    return {browser_client_id:advancedDraft.clientId,checkpoint_sequence:advancedDraft.sequence};
  },
  leave(){advancedDraft?.leave();},
  ready(){this.compact();parent.postMessage({type:'signcorra:ready',project_id:this.id},location.origin);},
  compact(){
    window.SignCorraLayout.install(catalog.view_preferences || {},settings=>{
      viewSaves=viewSaves.then(()=>api('/api/view-settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(settings)})).catch(error=>tell('Panel preference was not saved: '+error.message,true));
    });
    this.layout();
  },
  layout(){
    window.SignCorraLayout.update();
  }
};
window.addEventListener('message',async event=>{
  if(event.source!==parent || event.origin!==location.origin || event.data?.project_id!==window.SIGNCORRA_WORKSPACE.id)return;
  if(event.data.type==='signcorra:navigate'){if(!restoreContext && [-1,1].includes(event.data.direction))$(event.data.direction<0?'previous':'next').click();return;}
  if(event.data.type!=='signcorra:flush')return;
  const message=event.data;
  if(message.project_id!==window.SIGNCORRA_WORKSPACE.id)return;
  try{
    await save();await viewSaves;
    if(Object.keys(dirtyClips).length || restoreContext?.edited)throw Error('Advanced has unsaved work. Download a batch backup and resolve it before leaving.');
    const settings=await api('/api/settings');
    const previous=settings.progress.preferences.position;
    const index=settings.manifest.pairs[previous]?.source===item().clip_id?previous:settings.manifest.pairs.findIndex(pair=>pair.source===item().clip_id);
    await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
      preferences:{reviewer,position:Math.max(0,index),speed:Number($('speed').value),loop:$('loop').checked}
    })});
    parent.postMessage({type:'signcorra:flushed',request_id:message.request_id,project_id:message.project_id},location.origin);
  }catch(error){
    parent.postMessage({type:'signcorra:flushed',request_id:message.request_id,project_id:message.project_id,error:error.message},location.origin);
  }
});
