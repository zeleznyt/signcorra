/* Local onboarding overlays. Passwords and passphrases belong to OpenSSH's
 * terminal; only nonsecret profiles and PUBLIC identities cross these APIs.
 * Generating a key and authorizing it are deliberately separate operations.
 * No setup step submits jobs, installs software or stops a shared service. */
(()=>{
  const get=id=>document.getElementById(id),setup=get('connection-settings'),guide=get('remote-guide');
  let keyTimer=null,busy=false;
  function setBusy(value){busy=value;get('remote-transport').disabled=value;get('ssh-create').disabled=value;get('ssh-read').disabled=value;get('ssh-authorize').disabled=value;}
  const profile=()=>({transport:get('remote-transport').value,host:get('remote-host').value.trim(),username:get('remote-user').value.trim(),endpoint:get('remote-endpoint').value.trim(),key_path:get('remote-key').value.trim(),connection_type:get('remote-type').value,auth_method:get('remote-auth').value,ssh_port:get('remote-ssh-port').value || '22'});
  function message(text,error=false){get('ssh-message').textContent=text;get('ssh-message').classList.toggle('error',error);}
  window.updateRemoteSetup=()=>{
    const direct=get('remote-type').value==='direct';get('bridge-fields').hidden=direct;get('direct-fields').hidden=!direct;
    const password=get('remote-auth').querySelector('option[value="password"]');password.disabled=!direct;
    if(!direct && get('remote-auth').value==='password')get('remote-auth').value='auto';
    get('remote-auth-help').textContent=direct?'Use your own SSH account. Password-only works if that server permits it; enter the password in the SSH console. It is never saved.':'Frontend login may use a password, but the private bridge requires your authorized key or agent. Password-only cannot be used for this service hop.';
    get('ssh-browse').disabled=get('remote-transport').value==='wsl';
  };
  get('remote-open').onclick=()=>{setup.showModal();window.updateRemoteSetup();};
  get('remote-setup-close').onclick=()=>setup.close();
  get('remote-guide-open').onclick=()=>{get('remote-guide-frame').src='/remote-setup';guide.showModal();};
  get('remote-guide-close').onclick=()=>guide.close();
  get('remote-type').onchange=window.updateRemoteSetup;
  get('remote-transport').onchange=()=>{get('ssh-key-list').replaceChildren();get('remote-key').value='';get('ssh-public').value='';get('ssh-confirm').checked=false;message('SSH environment changed. Inspect keys in this environment before selecting one.');window.updateRemoteSetup();};
  async function inspect(){
    message('Inspecting public identities in the selected SSH environment…');
    try{
      const p=profile();const value=await api('/api/ssh/inspect',{transport:p.transport,...(p.host && p.username?{host:p.host,username:p.username}:{})});
      get('ssh-key-list').replaceChildren();get('ssh-new-path').value=value.default_path;
      for(const key of value.keys){
        const button=document.createElement('button');button.textContent=(key.source==='agent'?'SSH agent':key.path)+' · '+key.fingerprint+(key.usable?'':' · public file only');button.disabled=!key.usable;
        button.onclick=()=>{get('remote-key').value=key.path;get('remote-auth').value=key.source==='agent'?'auto':'key';get('ssh-public').value=key.public_key || '';get('ssh-confirm').checked=false;message('Identity selected. If it is not authorized for this server/project yet, authorize its public key below.');};get('ssh-key-list').append(button);
      }
      message(value.keys.length?'Select an existing identity, or create a separate app key. Agent: '+value.agent+'.':'No public identities found here. Browse an existing private-key path, use your existing WSL environment, or create a new key.');
    }catch(error){message(error.message,true);}
  }
  get('ssh-inspect').onclick=inspect;
  get('ssh-browse').onclick=async()=>{try{const result=await api('/api/ssh/browse',{});if(result.path){get('remote-key').value=result.path;get('remote-auth').value='key';get('ssh-public').value='';get('ssh-confirm').checked=false;message('Existing key selected. Read its public key to inspect/export it.');}}catch(error){message(error.message,true);}};
  async function poll(){
    try{
      const result=await api('/api/ssh/status');message(result.message || result.phase,result.phase==='failed');
      if(['complete','failed','idle'].includes(result.phase)){
        clearInterval(keyTimer);keyTimer=null;setBusy(false);
        if(result.public_key){get('ssh-public').value=result.public_key;get('ssh-confirm').checked=false;}
        if(result.path){get('remote-key').value=result.path;get('remote-auth').value='key';}
      }
    }catch(error){clearInterval(keyTimer);keyTimer=null;setBusy(false);message(error.message,true);}
  }
  async function job(action){
    if(busy)return;setBusy(true);
    try{
      const p=profile();
      if(action==='create_key')p.key_path=get('ssh-new-path').value.trim();
      if(action==='authorize_key'){
        if(!get('ssh-confirm').checked)throw Error('Confirm public-key authorization first.');
        p.public_key=get('ssh-public').value.trim();if(!p.public_key)throw Error('Find/select or read a public key first.');p.confirmed=true;
        // Enrollment authenticates with existing account credentials. Do not
        // force the newly created (not yet authorized) key for this first hop.
        p.auth_method='auto';p.key_path='';
      }
      await api('/api/ssh/job',{action,profile:p});message('Complete prompts in the setup console. Passwords and passphrases are not stored.');keyTimer=setInterval(poll,700);await poll();
    }catch(error){setBusy(false);message(error.message,true);}
  }
  get('ssh-create').onclick=()=>job('create_key');get('ssh-read').onclick=()=>job('read_public');get('ssh-authorize').onclick=()=>job('authorize_key');
  get('ssh-copy').onclick=async()=>{try{if(!get('ssh-public').value)throw Error('Select or read a public key first.');await navigator.clipboard.writeText(get('ssh-public').value);message('Public key copied. Never send private-key contents.');}catch(error){message(error.message,true);}};
  get('ssh-export').onclick=()=>{if(!get('ssh-public').value){message('Select or read a public key first.',true);return;}const url=URL.createObjectURL(new Blob([get('ssh-public').value+'\n'],{type:'text/plain'})),link=document.createElement('a');link.href=url;link.download='signcorra_ed25519.pub';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
  window.updateRemoteSetup();
})();
