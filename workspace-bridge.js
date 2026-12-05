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
    document.body.classList.add('desktop-workspace');
    const style=document.createElement('style');
    style.textContent=[
      'body.desktop-workspace{font-size:15px}',
      '.desktop-workspace>header,.desktop-workspace>#backup-help,.desktop-workspace>#overall-progress{display:none!important}',
      '.desktop-workspace>.batch-overview{display:none}',
      '.desktop-workspace>#status:not(.error){display:none}',
      '.desktop-workspace main{padding:.4rem .8rem;gap:.7rem}',
      '.desktop-workspace main h1{font-size:1rem;margin:.2rem 0}',
      '.desktop-workspace #clip-id,.desktop-workspace #clip-result,.desktop-workspace .sticky>p.hint,.desktop-workspace #assigned,.desktop-workspace #selection-guide{display:none!important}',
      '.desktop-workspace #source-labels{font-size:1.15rem;margin:.3rem 0}',
      '.desktop-workspace video{max-height:34vh}',
      '.desktop-workspace #source video{max-height:38vh}',
      '.desktop-workspace .controls{gap:.3rem}',
      '.desktop-workspace #reference-summary{font-size:1.15rem;padding:.4rem .6rem;margin:.3rem 0}',
      '.desktop-workspace #playback-status{font-size:.8rem;margin:.3rem 0}',
      '.desktop-workspace nav{padding:.3rem .8rem}',
      '.desktop-workspace #groups h3{margin:.35rem 0}',
      '.desktop-workspace [data-number]>small{display:none}',
      '.desktop-workspace [data-number] textarea,.desktop-workspace #notes{min-height:4rem;height:5rem}',
      '.desktop-workspace .video-actions{gap:.2rem}',
      '.desktop-workspace .video-actions button{padding:.35rem .45rem;font-size:.85rem}',
      '.desktop-workspace .video-actions button{min-height:3rem}',
      '.desktop-workspace details{margin:.35rem 0}',
      '.desktop-workspace summary{cursor:pointer;font-size:.9rem}',
      '.desktop-workspace #desktop-tools{margin:.2rem .8rem}',
      '.desktop-workspace #desktop-tools header{display:flex;position:static;background:white;color:#18333c;padding:.4rem;flex-wrap:wrap}',
      '.desktop-workspace #desktop-tools header .brand{display:none}',
      '.desktop-workspace #initial-flags{font-size:.8rem;margin:.3rem 0}'
    ].join('\n');
    document.head.append(style);
    const tools=document.createElement('details'),summary=document.createElement('summary');
    tools.id='desktop-tools';summary.textContent='Tools · search / progress / backups';
    tools.append(summary,document.querySelector('header'),$('overall-progress'),document.querySelector('.batch-overview'));
    document.body.insertBefore(tools,document.body.firstChild);
    const overview=document.querySelector('.batch-overview');
    const remember=(panel,key)=>{
      panel.open=!!catalog.view_preferences?.[key];
      panel.ontoggle=()=>{
        const settings={[key]:panel.open};
        viewSaves=viewSaves.then(()=>api('/api/view-settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(settings)})).catch(error=>tell('Panel preference was not saved: '+error.message,true));
      };
    };
    remember(tools,'tools_open');remember(overview,'batch_progress_open');
    const sourceComments=document.createElement('section'),caption=document.createElement('h2');
    sourceComments.id='source-comments';caption.textContent='Comments · source';
    const flags=document.createElement('p');flags.id='initial-flags';
    const oldLabel=$('notes').parentElement;$('notes').setAttribute('aria-label','Comments · source');
    sourceComments.append(caption,flags,$('notes'));oldLabel.remove();
    document.querySelector('.sticky').append(sourceComments);
    const review=document.createElement('section'),reviewCaption=document.createElement('h2');
    review.id='source-review';
    reviewCaption.textContent='Source review / issues';review.append(reviewCaption,$('outcomes'),$('flags'));
    review.hidden=catalog.review_mode==='expert';document.querySelector('.sticky').append(review);
    this.layout();
  },
  layout(){
    const comments=$('source-comments');if(!comments)return;
    const flags=state().source_editable?state().flags:state().initial_flags || [];
    $('initial-flags').textContent=flags.length?'Review flags: '+flags.map(flag=>({...OUTCOME_LABELS,...FLAG_LABELS}[flag] || flag)).join(' · '):'';
    $('initial-flags').hidden=!flags.length;
    comments.querySelector('h2').textContent='Comments · source'+(state().notes?' · added':'');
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
