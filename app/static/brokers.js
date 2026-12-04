'use strict';
(()=>{
 if(!document.getElementById('brokersWorkspace'))return;
 const el=id=>document.getElementById(id),labels={available:'API disponível',permission_required:'Aguarda autorização',documentation_required:'Em investigação',restricted:'Automação restrita'};
 const kinds={transport:'Falha de transporte',recovered:'Conexão recuperada',reconnect_failed:'Tentativa sem sucesso',rate_limit:'Limite de chamadas',latency:'Latência elevada',authorization:'Autorização necessária',manual_disconnect:'Desconexão manual'};
 let data=null,loading=false,current=null,frameId=0,poll=null,viewing=false,controls=false,inputBusy=false,frameURL='';
 function node(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n}
 function button(label,fn,cls='secondary'){const b=node('button',label,cls);b.type='button';b.onclick=fn;return b}
 async function act(b,path){b.disabled=true;try{const r=await api(path,'POST',{});toast(r.message||'Concluído.');await load()}catch(e){toast(e.message)}finally{b.disabled=false}}
 function draw(){
  if(!data)return;const box=el('brokerCards');const opened=new Set([...box.querySelectorAll('details[open]')].map(x=>x.dataset.id));box.replaceChildren();const query=el('brokerSearch').value.toLocaleLowerCase('pt-BR');
  const providers=data.providers.filter(p=>p.name.toLocaleLowerCase('pt-BR').includes(query)).sort((a,b)=>Number(b.execution)-Number(a.execution));
  el('brokersOnline').textContent=data.accounts.filter(a=>a.connected).length;el('brokersExecutable').textContent=data.providers.filter(p=>p.execution).length;el('browserServiceState').textContent=data.browser.available?`${data.browser.active||0} de ${data.browser.max_active} ativos`:'Indisponível';
  for(const p of providers){
   const card=node('article',null,'broker-card'+(p.execution?' executable':'')),head=node('div',null,'broker-card-heading'),img=node('img');img.src=p.logo;img.alt='';img.width=44;img.height=44;head.append(img);const title=node('div');title.append(node('h2',p.name),node('span',p.execution?(({official_api:'API oficial',authorized_websocket:'WebSocket autorizado',authorized_browser:'Navegador autorizado'})[p.method]||'Adaptador autorizado')+(p.id==='deriv'?' · OAuth 2.0 / PAT':''):'Acesso manual disponível','subtle'));head.append(title);card.append(head,node('span',labels[p.state]||'Em investigação','broker-badge '+p.state),node('p',p.reason,'broker-description'));
   const accounts=data.accounts.filter(a=>a.provider===p.id),list=node('div',null,'broker-account-list');
   if(p.execution&&!accounts.length)list.append(node('p','Nenhuma conta vinculada. Autorize em Multicontas.','subtle'));
   for(const a of accounts){const row=node('div',null,'broker-account'),name=node('strong',a.account),meta=node('div',null,'subtle');meta.textContent=`${a.mode==='real'?'Real':'Demo'} · ${a.auth_expired?'Autorização expirada':a.reconnecting?'Reconectando':a.connected?'Conectada':'Desconectada'}`;row.append(name,meta);const balance=node('div',null,'broker-account-balance');balance.append(node('strong',`${money(a.balance)} ${a.currency||''}`),node('span',a.last_balance_at?'Saldo consultado '+date(a.last_balance_at):'Saldo ainda não consultado','subtle'));row.append(balance);
    row.append(node('p',a.connection?.latency_ms!=null?`Latência: ${a.connection.latency_ms} ms`:'Latência: não medida','subtle'));
    const actions=node('div',null,'broker-inline-actions');const check=button(a.connected?'Testar conexão':'Conectar',()=>act(check,`fleet/${a.key}/check`));actions.append(check);
    if(a.connected){const disconnect=button('Desconectar',()=>act(disconnect,`fleet/${a.key}/disconnect`));actions.append(disconnect)}row.append(actions);
    const history=node('details');history.dataset.id='account-'+a.key;if(opened.has(history.dataset.id))history.open=true;history.append(node('summary','Histórico de conexão'));const events=a.connection?.failures||[];if(!events.length)history.append(node('p','Nenhuma falha registrada nesta conta.','subtle'));for(const e of events){history.append(node('p',`${date(e.created)} · ${kinds[e.kind]||'Evento'} · ${e.phase}${e.attempt?' · tentativa '+e.attempt:''}`,'subtle'))}row.append(history);list.append(row)
   }card.append(list);
   const actions=node('div',null,'broker-card-actions');if(p.execution){const link=node('a','Vincular conta','button-link');link.href='/settings';actions.append(link)}const browser=button('Abrir navegador',()=>open(p.id));browser.disabled=!data.browser.available;actions.append(browser);card.append(actions);
   const detail=node('details');detail.dataset.id=p.id;if(opened.has(p.id))detail.open=true;detail.append(node('summary','Compatibilidade e perfis'));detail.append(node('p','Revisão: 04/12/2026 · '+(p.execution?'Execução implementada; confira em demo na sua conta.':'Sem leitura de mercado ou execução integrada.'),'subtle'));
   for(const [id,profile] of Object.entries(data.browser_profiles||{}).filter(([,v])=>v.provider===p.id)){const row=node('div',null,'broker-inline-actions');row.append(node('span',profile.label,'subtle'),button('Abrir',()=>open(p.id,false,id)),button('Encerrar',async()=>{try{await api(`broker-browser/${id}`,'DELETE');toast('Navegador encerrado; perfil preservado.');await load()}catch(e){toast(e.message)}}));detail.append(row)}
   for(const [i,url] of p.sources.entries()){const link=node('a','Fonte oficial '+(i+1),'broker-source');link.href=url;link.target='_blank';link.rel='noopener noreferrer';detail.append(link)}card.append(detail);box.append(card)
  }el('brokerEmpty').hidden=providers.length>0;
 }
 async function load(){if(loading)return;loading=true;try{data=await api('brokers');el('brokerLoadError').hidden=true;draw()}catch(e){el('brokerLoadError').textContent=e.message;el('brokerLoadError').hidden=false}finally{loading=false}}
 function setControls(value){controls=value;el('allowBrowserInput').textContent=value?'Desativar controle manual':'Ativar controle manual';el('browserTextForm').hidden=!value}
 function clearFrame(){if(frameURL)URL.revokeObjectURL(frameURL);frameURL='';frameId=0;el('brokerFrame').hidden=true}
 async function open(provider,newProfile=false,profileId=null){
  viewing=true;el('browserOrigin').textContent='Endereço do site: aguardando navegador';setControls(false);clearTimeout(poll);clearFrame();current=null;
  if(!el('brokerBrowser').open)el('brokerBrowser').showModal();el('browserMessage').textContent='Abrindo Chromium. Aguarde…';
  try{const r=await api(`brokers/${provider}/browser`,'POST',{new_profile:newProfile,mobile:window.innerWidth<650,...(profileId?{profile_id:profileId}:{})});current={...r,provider};el('browserTitle').textContent=data.providers.find(p=>p.id===provider).name;el('browserProfileLabel').textContent=r.profile.label;if(viewing)await frame()}catch(e){el('browserMessage').textContent=e.message}
 }
 async function frame(){
  if(!viewing||!current)return;const id=current.id;
  try{const r=await fetch(`/api/broker-browser/${id}/frame`,{headers:{'X-Robot-Request':'1'}});if(!r.ok){if(r.status===401){window.location.assign('/login');return}throw Error('Navegador interrompido. Reabra o perfil para recuperar a sessão; o site pode pedir login novamente.')}const origin=r.headers.get('X-Browser-Origin');const blob=await r.blob();if(!viewing||current?.id!==id)return;const url=URL.createObjectURL(blob),old=frameURL;frameURL=url;el('brokerFrame').src=url;el('browserOrigin').textContent='Endereço do site: '+(origin||'não informado');frameId=Number(r.headers.get('X-Frame-Id'));el('brokerFrame').hidden=false;if(old)URL.revokeObjectURL(old);el('browserMessage').textContent=controls?'Controle manual ativo. As ações vão diretamente ao site.':'Somente visualização. Ative o controle para fazer login.';poll=setTimeout(frame,1200)}catch(e){setControls(false);el('browserMessage').textContent=e.message}
 }
 async function input(body){if(!controls||!current||!frameId)return;if(inputBusy){el('browserMessage').textContent='Aguarde a confirmação da ação anterior.';return}inputBusy=true;for(const b of el('browserTextForm').querySelectorAll('button,input'))b.disabled=true;try{await api(`broker-browser/${current.id}/input`,'POST',{event_id:Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join(''),frame_id:frameId,...body})}catch(e){setControls(false);el('browserMessage').textContent=e.message}finally{inputBusy=false;for(const b of el('browserTextForm').querySelectorAll('button,input'))b.disabled=false}}
 el('brokerFrame').addEventListener('click',e=>{const r=e.currentTarget.getBoundingClientRect();input({kind:'click',x:(e.clientX-r.left)*current.width/r.width,y:(e.clientY-r.top)*current.height/r.height})});
 el('brokerFrame').addEventListener('wheel',e=>{if(controls){e.preventDefault();input({kind:'scroll',delta:Math.max(-1500,Math.min(1500,Math.round(e.deltaY)))})}},{passive:false});
 el('brokerFrame').addEventListener('keydown',e=>{if(['Enter','Tab','Backspace','Delete','Escape','ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Home','End','PageUp','PageDown'].includes(e.key)&&controls){e.preventDefault();input({kind:'key',key:e.shiftKey&&e.key==='Tab'?'Shift+Tab':e.key})}});
 el('browserTextForm').onsubmit=e=>{e.preventDefault();if(inputBusy||!controls)return;const text=el('browserText').value;el('browserText').value='';if(text)input({kind:'text',text})};el('browserEnter').onclick=()=>input({kind:'key',key:'Enter'});el('allowBrowserInput').onclick=()=>setControls(!controls);
 el('newBrowserProfile').onclick=()=>{if(current)open(current.provider,true)};
 el('endBrowserSession').onclick=async()=>{if(!current)return;try{await api(`broker-browser/${current.id}`,'DELETE');el('brokerBrowser').close();await load()}catch(e){el('browserMessage').textContent=e.message}};
 el('hideBrokerBrowser').onclick=()=>el('brokerBrowser').close();el('brokerBrowser').addEventListener('close',()=>{viewing=false;setControls(false);clearTimeout(poll);clearFrame();load()});
 el('brokerSearch').oninput=draw;el('refreshBrokers').onclick=load;load();setInterval(()=>{if(!document.hidden&&!viewing)load()},15000);
})();
