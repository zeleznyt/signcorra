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
  get('remote-key-help').onclick=()=>{get('ssh-key-tools').open=true;get('ssh-key-tools').scrollIntoView({block:'start'});get('ssh-inspect').focus({preventScroll:true});};
  window.guideRemoteFailure=text=>{
    const help=get('remote-action-help');help.hidden=false;help.classList.toggle('error',true);get('remote-key-help').hidden=true;
    if(get('remote-type').value==='direct' && get('remote-auth').value==='password'){help.textContent='Connection error — see details below. Password login was rejected. Check your username, complete the password prompt in the console, and confirm the server permits password login. Alternatively choose an authorized key.';}else if(/Permission denied|Authentication was rejected/i.test(text)){
      help.textContent='Connection error — see details below. SSH rejected the selected identity. Open Find, reuse or create an SSH key below: choose the correct Native/WSL environment, find and select an existing key, or create one; then authorize its public key for this project. Save setup and retry Connect from the welcome screen.';
      get('ssh-key-tools').open=true;get('remote-key-help').hidden=false;
    }else help.textContent='Connection error — see details below. Check the SSH error below, correct the connection settings, save setup and retry Connect from the welcome screen.';
    help.scrollIntoView({block:'nearest'});
  };
  get('remote-open').onclick=()=>{setup.showModal();window.updateRemoteSetup();};
  get('remote-setup-close').onclick=()=>setup.close();
  get('remote-guide-open').onclick=()=>{get('remote-guide-frame').src='/remote-setup';guide.showModal();};
  get('remote-guide-close').onclick=()=>guide.close();
  get('remote-type').onchange=window.updateRemoteSetup;
  get('remote-transport').onchange=()=>{get('ssh-key-list').replaceChildren();get('remote-key').value='';get('ssh-public').value='';get('ssh-confirm').checked=false;message('SSH environment changed. Inspect keys in this environment before selecting one.');window.updateRemoteSetup();};
  async function inspect(){
    get('ssh-inspect-message').textContent='Inspecting public identities in the selected SSH environment…';
    try{
      const p=profile();const value=await api('/api/ssh/inspect',{transport:p.transport,...(p.host && p.username?{host:p.host,username:p.username}:{})});
      get('ssh-key-list').replaceChildren();get('ssh-new-path').value=value.default_path;
      for(const key of value.keys){
        const button=document.createElement('button');button.textContent='Select key: '+(key.source==='agent'?'Key available through SSH agent':key.path)+' · '+key.fingerprint+(key.usable?'':' · public file only');button.disabled=!key.usable;button.setAttribute('aria-pressed','false');
        button.onclick=()=>{get('ssh-key-list').querySelectorAll('button').forEach(item=>{item.setAttribute('aria-pressed',String(item===button));item.textContent=item.textContent.replace(/^Selected key: /,'Select key: ');});button.textContent=button.textContent.replace(/^Select key: /,'Selected key: ');get('ssh-inspect-message').textContent='Key selected. Save setup when ready; authorize its public key first if this project does not know it yet.';get('remote-key').value=key.path;get('remote-auth').value=key.source==='agent'?'auto':'key';get('ssh-public').value=key.public_key || '';get('ssh-confirm').checked=false;message('Identity selected. If it is not authorized for this server/project yet, authorize its public key below.');};get('ssh-key-list').append(button);
      }
      const notice=get('ssh-inspect-message');notice.textContent=value.keys.length?'Click Select key below to use one of your existing SSH keys. A background SSH agent is optional; a key file works without it.':'No public identities found in this environment. Browse your existing private-key file, switch to WSL if your key is there, or create a new key below and authorize it.';notice.classList.toggle('error',!value.keys.some(key=>key.usable));notice.scrollIntoView({block:'nearest'});
    }catch(error){get('ssh-inspect-message').textContent=error.message;get('ssh-inspect-message').classList.toggle('error',true);}
  }
  get('ssh-inspect').onclick=inspect;
  get('ssh-browse').onclick=async()=>{try{const result=await api('/api/ssh/browse',{});if(result.path){get('remote-key').value=result.path;get('remote-auth').value='key';get('ssh-public').value='';get('ssh-confirm').checked=false;message('Existing key selected. Show its public key to inspect/export it.');}}catch(error){message(error.message,true);}};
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
  get('ssh-copy').onclick=async()=>{try{if(!get('ssh-public').value)throw Error('Select or read a public key first.');await navigator.clipboard.writeText(get('ssh-public').value);message('Public key copied to clipboard. Never send private-key contents.');}catch(error){message(error.message,true);}};
  get('ssh-export').onclick=()=>{if(!get('ssh-public').value){message('Select or read a public key first.',true);return;}const url=URL.createObjectURL(new Blob([get('ssh-public').value+'\n'],{type:'text/plain'})),link=document.createElement('a');link.href=url;link.download='signcorra_ed25519.pub';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
  window.updateRemoteSetup();
})();
