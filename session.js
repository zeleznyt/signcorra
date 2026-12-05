/** Root-tab lifetime and durable unsent checkpoints for the local desktop app.
 * An event stream avoids background-tab timer throttling. Pagehide releases only
 * this lease; refresh/BF-cache return starts a new lease so a delayed old leave
 * cannot close it. Checkpoints never silently change accepted annotations.
 */
'use strict';
window.SignCorraDrafts=class {
  constructor(clientId,kind){this.clientId=clientId;this.kind=kind;this.sequence=0;this.last=null;this.serial='';}
  update(projectId,content){
    const value={project_id:projectId,client_id:this.clientId,kind:this.kind,content};
    const serial=JSON.stringify(value);
    if(serial===this.serial)return;
    this.serial=serial;this.sequence++;
    this.last={...value,sequence:this.sequence};
    const raw=JSON.stringify(this.last);
    fetch('/api/checkpoint',{method:'POST',headers:{'Content-Type':'application/json'},body:raw,keepalive:new Blob([raw]).size<60000}).catch(()=>{});
  }
  leave(){
    if(!this.last)return;
    const blob=new Blob([JSON.stringify(this.last)],{type:'application/json'});
    try{navigator.sendBeacon('/api/checkpoint',blob);}catch(_){}
  }
};
window.SignCorraSession=class {
  constructor(tabId){this.tab=tabId;this.source=null;this.lease=null;this.stopped=false;}
  start(){
    if(this.stopped || this.source)return;
    this.lease=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
    this.source=new EventSource('/api/presence?tab='+encodeURIComponent(this.tab)+'&lease='+encodeURIComponent(this.lease));
  }
  leave(){
    const lease=this.lease;
    if(this.source){this.source.close();this.source=null;}
    if(lease){
      this.lease=null;
      try{navigator.sendBeacon('/api/leave',new Blob([JSON.stringify({tab:this.tab,lease})],{type:'application/json'}));}catch(_){}
    }
  }
  stop(){this.stopped=true;this.leave();}
};
