/** Same-origin bridge for the original matching page inside the desktop shell.
 * It carries no credentials: the launcher capability cookie already authorizes
 * this origin. Every API/media URL pins the immutable active project ID.
 * Leaving the frame requires an explicit save acknowledgement; an unsaved or
 * conflicted frame must remain mounted so the person can recover their work.
 */
'use strict';
window.SIGNCORRA_WORKSPACE={
  id:new URLSearchParams(location.search).get('project_id'),
  url(path){return '/matching-api/'+encodeURIComponent(this.id)+path;},
  ready(){parent.postMessage({type:'signcorra:ready',project_id:this.id},location.origin);}
};
window.addEventListener('message',async event=>{
  if(event.source!==parent || event.origin!==location.origin || event.data?.type!=='signcorra:flush')return;
  const message=event.data;
  if(message.project_id!==window.SIGNCORRA_WORKSPACE.id)return;
  try{
    await save();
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
