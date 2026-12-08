'use strict';
const $=id=>document.getElementById(id);
const pathname=window.location.pathname;
let fleet={accounts:[],max_assets:100},viewKey='';
try{viewKey=localStorage.getItem('bina.viewAccount')||''}catch{}
let loaded=false,busy=false,refreshing=false,state=null,profile=null,strategyCatalog=null,libraryBusy=false,aiBusy=false,aiFormRevision=0;
const form=$('limitsForm');
let limitsMode=null,limitsAccount='';
const money=n=>n==null?'—':Number(n).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});
const date=n=>new Date(n*1000).toLocaleString('pt-BR',{timeZone:'America/Bahia',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
let toastTimer;function toast(message){const box=$('toast');if(!box.hidden&&box.textContent===message)return;clearTimeout(toastTimer);box.textContent=message;box.hidden=false;toastTimer=setTimeout(()=>{box.hidden=true},5000)}
async function api(path,method='GET',body){
 const headers={'X-Robot-Request':'1'};
 if(body&&!(body instanceof FormData))headers['Content-Type']='application/json';
 if(viewKey&&!path.includes('account_key=')&&['status','analytics','orders','export','limits','backtest','report'].includes(path.split('?')[0]))path+=(path.includes('?')?'&':'?')+'account_key='+viewKey;
 const r=await fetch('/api/'+path,{method,headers,body:body instanceof FormData?body:body?JSON.stringify(body):undefined});
 if(r.status===401){window.location.assign('/login');throw Error('Sessão encerrada.')}
 const d=await r.json();if(!r.ok){const error=Error(typeof d.detail==='string'?d.detail:'Confira os campos informados.');error.fields=d.field_errors||[];throw error}return d;
}
function clearFormError(id,form){if($(id)){$(id).hidden=true;$(id).textContent=''}for(const f of form?.querySelectorAll('[name]')||[])f.setAttribute('aria-invalid','false')}
function showFormError(id,error,form){if($(id)){$(id).textContent=error.message;$(id).hidden=false}let first=null;for(const f of form?.querySelectorAll('[name]')||[])if(error.fields?.some(e=>e.field===f.name)){f.setAttribute('aria-invalid','true');first=first||f}const details=first?.closest?.('details');if(details)details.open=true;first?.focus();toast(error.message)}
function cell(row,text,cls){const c=document.createElement('td');c.textContent=text;if(cls)c.className=cls;row.append(c)}
function line(id,values){
 const svg=$(id);if(!svg)return;svg.replaceChildren();if(!values.length)return;
 const ns='http://www.w3.org/2000/svg',min=Math.min(...values),max=Math.max(...values),span=max-min||1;
 for(let i=0;i<4;i++){const l=document.createElementNS(ns,'line');for(const[k,v]of Object.entries({x1:0,x2:700,y1:30+i*55,y2:30+i*55,stroke:'#edf0e7'}))l.setAttribute(k,v);svg.append(l)}
 const path=document.createElementNS(ns,'polyline');path.setAttribute('points',values.map((v,i)=>`${values.length===1?350:i/(values.length-1)*700},${200-(v-min)/span*160}`).join(' '));
 path.setAttribute('fill','none');path.setAttribute('stroke','#0c806b');path.setAttribute('stroke-width','2.5');svg.append(path);
 if(values.length===1){const dot=document.createElementNS(ns,'circle');dot.setAttribute('cx',350);dot.setAttribute('cy',200);dot.setAttribute('r',5);dot.setAttribute('fill','#0c806b');svg.append(dot)}
}
function report(r){
 const box=$('report');if(!box)return;box.replaceChildren();if(!r){box.textContent='Nenhum teste realizado. Não há resultado de rentabilidade para apresentar.';return}
 const intro=document.createElement('p');intro.textContent=(r.strategy_info?r.strategy_info.name+' · v'+r.strategy_info.version+' · ':'')+'Avaliação simplificada · rentabilidade não comprovada';box.append(intro);
 const grid=document.createElement('div');grid.className='report-grid';
 for(const[label,value]of [['Operações',r.trades],['Acertos',r.win_rate+'%'],['Equilíbrio',r.break_even+'%'],['Resultado',money(r.pnl)],['Queda máxima',money(r.max_drawdown)]]){const d=document.createElement('div');d.textContent=label;const strong=document.createElement('strong');strong.textContent=value;d.append(strong);grid.append(d)}
 if(r.symbol){const pair=document.createElement('p');pair.textContent='Par avaliado: '+r.symbol;box.append(pair)}
 box.append(grid);const note=document.createElement('p');note.textContent=r.model+' '+r.confidence_note;box.append(note);
}
function renderAnalytics(a){
 if($('counterNotice'))$('counterNotice').hidden=!a.counters_reset_at;
 if($('pnl')){
  for(const[id,key]of [['pnl','pnl'],['staked','staked'],['gains','gross_gain'],['loss','gross_loss'],['returned','returned']])$(id).textContent=money(a[key]);
  $('pnl').className=a.pnl<0?'negative':'positive';$('outcomes').textContent=`${a.wins} / ${a.losses} / ${a.ties}`;
  $('count').textContent=a.trades+' operações liquidadas';$('roi').textContent=a.roi+'%';$('drawdown').textContent='Queda máxima: '+money(a.max_drawdown);
 }
 if($('equityChart')){line('equityChart',a.daily.map(d=>d.equity));$('equityEmpty').hidden=!!a.daily.length}
 if($('pairPerformance')){$('pairPerformance').replaceChildren();for(const p of a.by_symbol||[]){const tr=document.createElement('tr');cell(tr,p.symbol);cell(tr,p.trades);cell(tr,`${p.wins} / ${p.losses} / ${p.ties}`);cell(tr,money(p.staked));cell(tr,money(p.pnl),p.pnl<0?'negative':'positive');cell(tr,p.roi+'%');$('pairPerformance').append(tr)}}
 if(!$('hourGrid'))return;
 $('bestHour').textContent=a.best_hour?`${String(a.best_hour.hour).padStart(2,'0')}h–${String(a.best_hour.hour+1).padStart(2,'0')}h · melhor ROI observado`:'Sem faixa positiva com amostra suficiente';
 $('hourNote').textContent=a.note;$('hourGrid').replaceChildren();$('hourRows').replaceChildren();
 for(const h of a.hours){
  const item=document.createElement('div');item.className='hour '+(!h.trades?'neutral':h.pnl>0?'good':h.pnl<0?'bad':'neutral');
  item.textContent=String(h.hour).padStart(2,'0')+'h';item.title=`${h.trades} operações · resultado ${money(h.pnl)} · ROI ${h.roi}%`;$('hourGrid').append(item);
  if(!h.trades)continue;const tr=document.createElement('tr');cell(tr,`${h.hour}h–${h.hour+1}h`);cell(tr,h.trades);cell(tr,`${h.wins} / ${h.losses} / ${h.ties}`);cell(tr,money(h.pnl),h.pnl<0?'negative':'positive');cell(tr,h.roi+'%');cell(tr,h.eligible?'20 ou mais':'Menos de 20');$('hourRows').append(tr);
 }
}
function renderStatus(s){
 if($('derivAuthNotice'))$('derivAuthNotice').hidden=!s.auth_expired;
 const modeChanged=state&&state.mode!==s.mode;if(modeChanged)loaded=false;state=s;
 if($('balance')){$('balance').textContent=money(s.balance);$('currency').textContent=s.currency?`${s.currency} · ${s.account}`:'Moeda ainda não consultada'}
 if($('balanceAge'))$('balanceAge').textContent=s.last_balance_at?'Saldo consultado '+date(s.last_balance_at):'Saldo ainda não consultado';
 const locked=s.running||s.evaluating||s.unresolved>0;
 if($('limitsFields'))$('limitsFields').disabled=profile?.role!=='admin'||locked;
 if($('strategiesPage'))updateLibraryLock(s);if($('consensusPage'))updateConsensusControls();
 if(form&&!loaded){for(const[key,value]of Object.entries(s.config)){const el=form.elements.namedItem(key);if(!el)continue;if(el.type==='checkbox')el.checked=value;else el.value=key==='min_payout'?value*100:key==='allowed_hours'?value.join(','):value}limitsMode=s.mode;limitsAccount=s.account;loaded=true}
 if($('trades')&&!$('historyFilters')){const statuses={pending:'Confirmação pendente',open:'Aberta',uncertain:'Conferência necessária',rejected:'Rejeitada',settled:'Liquidada'};$('trades').replaceChildren();for(const t of s.trades){const tr=document.createElement('tr');cell(tr,t.id);cell(tr,date(t.created));cell(tr,t.symbol);cell(tr,t.direction==='CALL'?'Alta':'Baixa');cell(tr,(t.strategy_name||'EMA + RSI integrada')+' · v'+(t.strategy_version||'1'));if(t.consensus_available){const key=viewKey,button=document.createElement('button');button.type='button';button.className='text-link';button.textContent='Conferir votos';button.addEventListener('click',()=>showOrderConsensus(t.id,key));tr.children[4].append(button);}cell(tr,t.cycle_id||'Anterior');cell(tr,`${money(t.stake)} ${t.currency}`);cell(tr,statuses[t.status]||t.status);cell(tr,money(t.profit),t.profit<0?'negative':'positive');$('trades').append(tr)}$('noTrades').hidden=!!s.trades.length}
 if($('logs')){$('logs').replaceChildren();for(const l of s.logs){const d=document.createElement('div'),tm=document.createElement('time'),sp=document.createElement('span');tm.textContent=date(l.created);sp.textContent=l.message;d.append(tm,sp);$('logs').append(d)}}
 renderOperationalUI(s);report(s.report);
}
async function loadFleet(){
 fleet=await api('fleet');
 if(!fleet.accounts.some(c=>c.key===viewKey))viewKey=(fleet.accounts.find(c=>c.mode==='demo')||fleet.accounts[0])?.key||'';
 const select=$('viewAccount');
 if(select){const signature=JSON.stringify(fleet.accounts.map(c=>[c.key,c.currency]));if(select.dataset.signature!==signature){select.replaceChildren();for(const c of fleet.accounts)select.append(new Option(accountLabel(c),c.key));if(!fleet.accounts.length)select.append(new Option('Nenhuma conta vinculada',''));select.dataset.signature=signature}select.value=viewKey;}
 fillAIPreview();
 for(const a of document.querySelectorAll('a[data-account-export]'))a.href='/api/export'+(viewKey?'?account_key='+viewKey:'');
}
async function refresh(){
 if(refreshing)return;refreshing=true;
 try{await loadFleet();const s=pathname==='/market'||!fleet.accounts.length?await api('status'):fleet.accounts.find(c=>c.key===viewKey);renderStatus(s);
  if($('period')){const a=await api('analytics?days='+$('period').value+(pathname==='/'?'&display_counters=true':''));if(a.mode===s.mode&&a.account===s.account)renderAnalytics(a)}
  if($('historyFilters'))await loadDetailedHistory();if($('entryPage'))await loadEntryDetails();
  if($('performancePage'))await window.loadStrategyPerformance?.();
  if(pathname==='/telegram')await loadTelegram(false);if(pathname==='/market')renderEconomicCalendar(await api('calendar'));
 }catch(e){toast(e.message)}finally{refreshing=false}
}
$('viewAccount')?.addEventListener('change',async e=>{viewKey=e.target.value;loaded=false;try{localStorage.setItem('bina.viewAccount',viewKey)}catch{}await refresh()});
async function action(name){
 if(busy)return;
 if(name==='start'&&state?.mode==='real'&&!window.confirm(`Iniciar operações com DINHEIRO REAL? Pares: ${state.operations.filter(a=>a.enabled&&!a.cycle.stopped).map(a=>a.symbol+' ('+money(a.stake)+')').join(', ')}. Máximo simultâneo: ${state.config.max_open_trades} contratos e ${money(state.config.max_open_stake)} ${state.currency}. Metas e perdas individuais: ${state.operations.filter(a=>a.enabled&&!a.cycle.stopped).map(a=>a.symbol+' meta '+money(a.profit_target)+' / perda '+money(a.max_loss)).join('; ')}. A estratégia é experimental.`))return;
 busy=true;try{await api(name,'POST',name==='start'?{confirm_real:state?.mode==='real'}:undefined);toast(name==='start'?'Robô iniciado.':name==='stop'?'Novas entradas interrompidas.':'Conta conectada.')}catch(e){toast(e.message)}finally{busy=false;await refresh()}
}
for(const name of ['connect','start','stop'])$(name)?.addEventListener('click',()=>action(name));
$('period')?.addEventListener('change',refresh);
form?.addEventListener('submit',async e=>{e.preventDefault();clearFormError('limitsError',form);const data={};for(const el of form.elements){if(!el.name)continue;data[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?Number(el.value):el.value}try{await api('limits?mode='+limitsMode+'&account='+encodeURIComponent(limitsAccount),'PUT',data);toast('Limites salvos.');await refresh()}catch(err){showFormError('limitsError',err,form)}});
$('backtest')?.addEventListener('submit',async e=>{e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;const body=new FormData(e.target);body.set('payout',Number(body.get('payout'))/100);try{report(await api('backtest','POST',body));toast('Avaliação concluída. É uma aproximação histórica.')}catch(err){toast(err.message)}finally{button.disabled=false}});
for(const[mode,id]of [['demo','accountDemo'],['real','accountReal']])$(id)?.addEventListener('submit',async e=>{e.preventDefault();try{await api('accounts/'+mode,'PUT',Object.fromEntries(new FormData(e.target)));e.target.elements.token.value='';await loadAccounts();toast('Conta salva. O robô permanece parado.');await refresh()}catch(err){toast(err.message)}});
async function loadAccounts(){
 await loadFleet();const host=$('savedDerivAccounts');host.replaceChildren();
 for(const c of fleet.accounts){
  const box=document.createElement('article');box.className='account-row';const icon=document.createElement('span');icon.className='provider-avatar';icon.textContent=(c.provider||'deriv').slice(0,1).toUpperCase();
  const content=document.createElement('div'),title=document.createElement('strong'),info=document.createElement('p'),expiry=document.createElement('small');title.textContent=providerName(c)+' · '+c.account;info.textContent=(c.mode==='real'?'Conta real':'Demonstração')+' · '+(c.currency||'Moeda a consultar')+' · '+(c.auth_type==='oauth'?'OAuth 2.0':'PAT');
  expiry.textContent=c.auth_expired?'Autorização expirada. Conecte novamente.':c.connected?'Conexão verificada':c.auth_type==='oauth'?'Autorizada até '+date(c.auth_expires_at):'Credencial salva';content.append(title,info,expiry);
  const verify=document.createElement('button');verify.type='button';verify.className='secondary compact';verify.textContent='Verificar';verify.addEventListener('click',async()=>{verify.disabled=true;try{const r=await api('fleet/'+c.key+'/check','POST');expiry.textContent=r.message;toast(r.message)}catch(err){expiry.textContent=err.message;expiry.className='negative';toast(err.message)}finally{verify.disabled=false}});
  const status=document.createElement('span');status.className='pill '+(c.mode==='real'?'status-warning':'');status.textContent=c.mode==='real'?'Real':'Demo';box.append(icon,content,status,verify);host.append(box);
 }
 if(!fleet.accounts.length){const p=document.createElement('p');p.className='empty';p.textContent='Nenhuma conta vinculada. Use Conectar conta para começar.';host.append(p)}
}
$('showAccountLink')?.addEventListener('click',()=>$('accountDialog').showModal());
$('closeAccountLink')?.addEventListener('click',()=>$('accountDialog').close());
function renderDerivLink(data){
 $('linkResults').hidden=!data.message&&!data.accounts.length;$('linkMessage').textContent=data.message||'';
 $('derivAccountChoices').replaceChildren();
 if(data.accounts.length&&!data.accounts.some(a=>a.mode==='real'))$('linkMessage').textContent+=' A Deriv não retornou conta real de opções nesta autorização. Confira no site dela se esse produto está habilitado; o BINA não ativa uma conta real.';
 for(const account of data.accounts){
  const box=document.createElement('article'),text=document.createElement('p'),button=document.createElement('button');
  text.textContent=`${account.mode==='demo'?'Demonstração':'DINHEIRO REAL'} · ${account.account_id} · ${account.currency||'moeda a consultar'}`;
  button.type='button';button.textContent=account.mode==='demo'?'Vincular conta demo':'Vincular conta real';
  button.addEventListener('click',async()=>{
   if(account.mode==='real'&&!window.confirm(`Vincular a conta REAL ${account.account_id}? Isso salva a autorização, sem iniciar entradas.`))return;
   button.disabled=true;
   try{await api('deriv/select','POST',{ticket:data.ticket,account_id:account.account_id,mode:account.mode});await loadAccounts();await refresh();toast('Conta vinculada. Abra Operações e use Iniciar na moeda desejada.')}catch(err){toast(err.message)}finally{button.disabled=false}
  });
  box.append(text,button);$('derivAccountChoices').append(box);
 }
}
async function loadDerivLink(){
 const data=await api('deriv/link'),f=$('oauthConfigForm');
 const callback=window.location.origin+'/deriv/callback';
 f.elements.client_id.value=data.config.client_id||'';f.elements.redirect_uri.value=data.config.redirect_uri||callback;
 $('oauthCallbackHint').textContent='Cadastre exatamente esta URL: '+callback;
 $('oauthAuthorize').disabled=!data.config.client_id;$('oauthSetup').open=!data.config.client_id;$('oauthSetupState').textContent=data.config.client_id?'Aplicativo configurado. Sua senha é informada apenas na Deriv.':'Antes de continuar, configure o aplicativo OAuth abaixo.';renderDerivLink(data);
 if(window.location.search?.includes('deriv=failed'))toast(data.message||'Autorização não concluída ou expirada. Tente novamente no mesmo navegador.');
}
$('patLinkForm')?.addEventListener('submit',async e=>{
 e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;
 try{renderDerivLink(await api('deriv/pat','POST',Object.fromEntries(new FormData(e.target))));e.target.elements.token.value='';$('accountDialog').close()}catch(err){toast(err.message)}finally{button.disabled=false}
});
$('oauthConfigForm')?.addEventListener('submit',async e=>{
 e.preventDefault();try{await api('deriv/oauth','PUT',Object.fromEntries(new FormData(e.target)));await loadDerivLink();toast('OAuth configurado. Clique em Conectar com a Deriv para autorizar.')}catch(err){toast(err.message)}
});
$('oauthAuthorize')?.addEventListener('click',async e=>{
 e.target.disabled=true;try{const data=await api('deriv/oauth/start','POST');window.location.assign(data.url)}catch(err){toast(err.message);e.target.disabled=false}
});
$('passwordForm')?.addEventListener('submit',async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));if(d.new_password!==d.repeat_password){toast('As senhas novas não coincidem.');return}delete d.repeat_password;try{await api('auth/password','PUT',d);window.location.assign('/login')}catch(err){toast(err.message)}});
async function loadTelegram(fill){const c=await api('telegram');if(fill)for(const el of $('telegramForm').elements){if(!el.name||el.name==='token')continue;if(el.type==='checkbox')el.checked=c[el.name]??(el.name!=='enabled');else el.value=c[el.name]||''}$('telegramToken').textContent=c.token_configured?'Token salvo e oculto.':'Nenhum token cadastrado.';$('telegramStatus').textContent=c.last_error||`${c.queue} mensagens aguardando envio.`;$('telegramRows').replaceChildren();for(const n of c.recent){const tr=document.createElement('tr');cell(tr,date(n.created));cell(tr,n.category);cell(tr,({queued:'Na fila',sent:'Enviada',failed:'Falhou',cancelled:'Cancelada'})[n.status]||n.status);cell(tr,n.attempts);$('telegramRows').append(tr)}}
async function saveTelegramForm(){
 const f=$('telegramForm'),data={};for(const el of f.elements)if(el.name)data[el.name]=el.type==='checkbox'?el.checked:el.value;
 await api('telegram','PUT',data);f.elements.token.value='';await loadTelegram(true);return data;
}
$('telegramForm')?.addEventListener('submit',async e=>{e.preventDefault();clearFormError('telegramError',e.target);try{await saveTelegramForm();toast('Configuração do Telegram salva.')}catch(err){showFormError('telegramError',err,e.target)}});
for(const[id,method]of [['telegramTest','test'],['telegramCheck','check']])$(id)?.addEventListener('click',async e=>{
 e.target.disabled=true;clearFormError('telegramError',$('telegramForm'));
 try{const config=await saveTelegramForm(),result=await api('telegram/'+method,'POST');toast(method==='check'?result.message:'Mensagem de teste enviada.'+(config.enabled?'':' Alertas automáticos continuam desligados; marque Ativar alertas para recebê-los.'))}
 catch(err){showFormError('telegramError',err,$('telegramForm'))}finally{e.target.disabled=false;await loadTelegram(false)}
});
$('logout')?.addEventListener('click',async()=>{try{await api('auth/logout','POST');window.location.assign('/login')}catch(err){toast(err.message)}});
$('menu')?.addEventListener('click',()=>{const open=$('sidebar').classList.toggle('open');$('menu').setAttribute('aria-expanded',String(open))});
async function initialize(){
 try{
  profile=await api('auth/me');
  const isAdmin=profile.role==='admin';
  $('user').textContent=profile.username+' · '+(isAdmin?'Administrador':'Operador');
  for(const el of document.querySelectorAll('[data-admin]'))el.hidden=!isAdmin;
  if($('operationsPermission'))$('operationsPermission').hidden=isAdmin;
  if($('limitsPermission'))$('limitsPermission').hidden=isAdmin;
  await loadFleet();
  if(pathname==='/ai'&&isAdmin)await loadAI();
  if(pathname==='/settings'&&isAdmin){await loadAccounts();await loadDerivLink()}
  if(pathname==='/telegram'&&isAdmin)await loadTelegram(true);
  if(pathname==='/users'&&isAdmin)await loadUsers();
  if(pathname==='/strategies'&&isAdmin)await loadStrategies();
  if(pathname==='/consensus'&&isAdmin)await loadConsensus();
  if(pathname==='/operations')await loadOperationEditor();
  await refresh();setInterval(refresh,5000);
 }catch(err){toast(err.message)}
}
document.addEventListener('DOMContentLoaded',initialize,{once:true});

async function loadUsers(){
 const users=await api('users');$('userRows').replaceChildren();$('usersCount').textContent=users.length+' usuários';
 for(const u of users){
  const tr=document.createElement('tr');cell(tr,u.username+(u.id===profile.id?' (você)':''));
  const roleCell=document.createElement('td'),select=document.createElement('select');select.className='user-role';select.setAttribute('aria-label','Perfil de '+u.username);
  select.append(new Option('Operador','operator'),new Option('Administrador','admin'));select.value=u.role;select.disabled=u.id===profile.id;roleCell.append(select);tr.append(roleCell);
  cell(tr,u.active?'Ativo':'Desativado',u.active?'positive':'negative');cell(tr,date(u.created));
  const actions=document.createElement('td'),wrap=document.createElement('div');wrap.className='user-actions';
  const save=document.createElement('button');save.type='button';save.className='secondary compact';save.textContent='Salvar perfil';save.disabled=u.id===profile.id;
  save.addEventListener('click',async()=>{save.disabled=true;try{await api('users/'+u.id,'PUT',{role:select.value,active:!!u.active});toast('Perfil atualizado.');await loadUsers()}catch(err){toast(err.message);save.disabled=false}});
  const toggle=document.createElement('button');toggle.type='button';toggle.className='secondary compact';toggle.textContent=u.active?'Desativar':'Reativar';toggle.disabled=u.id===profile.id;
  toggle.addEventListener('click',async()=>{toggle.disabled=true;try{await api('users/'+u.id,'PUT',{role:u.role,active:!u.active});toast(u.active?'Acesso desativado.':'Acesso reativado.');await loadUsers()}catch(err){toast(err.message);toggle.disabled=false}});
  const reset=document.createElement('button');reset.type='button';reset.className='secondary compact';reset.textContent='Redefinir senha';reset.disabled=u.id===profile.id;
  reset.addEventListener('click',()=>{$('resetUserForm').reset();$('resetUserForm').dataset.userId=u.id;$('resetUserTitle').textContent='Nova senha de '+u.username;$('resetUserCard').hidden=false;$('resetUserCard').scrollIntoView({behavior:'smooth',block:'center'});$('resetUserForm').elements.new_password.focus({preventScroll:true})});
  wrap.append(save,toggle,reset);actions.append(wrap);tr.append(actions);$('userRows').append(tr);
 }
}
$('createUserForm')?.addEventListener('submit',async e=>{
 e.preventDefault();const data=Object.fromEntries(new FormData(e.target));if(data.password!==data.repeat_password){toast('As senhas não coincidem.');return}delete data.repeat_password;
 const button=e.target.querySelector('button[type=submit]');button.disabled=true;
 try{await api('users','POST',data);e.target.reset();toast('Usuário criado.');await loadUsers()}catch(err){toast(err.message)}finally{button.disabled=false}
});
$('resetUserForm')?.addEventListener('submit',async e=>{
 e.preventDefault();const data=Object.fromEntries(new FormData(e.target));if(data.new_password!==data.repeat_password){toast('As senhas não coincidem.');return}delete data.repeat_password;
 const button=e.target.querySelector('button[type=submit]');button.disabled=true;
 try{await api('users/'+e.target.dataset.userId+'/password','PUT',data);e.target.reset();$('resetUserCard').hidden=true;toast('Senha redefinida e sessões anteriores encerradas.')}catch(err){toast(err.message)}finally{button.disabled=false}
});
$('cancelResetUser')?.addEventListener('click',()=>{$('resetUserForm').reset();$('resetUserCard').hidden=true});

document.addEventListener('keydown',e=>{if(e.key==='Escape'){$('sidebar').classList.remove('open');$('menu').setAttribute('aria-expanded','false')}});
document.addEventListener('click',e=>{if(!$('sidebar').contains(e.target)&&!$('menu').contains(e.target)){$('sidebar').classList.remove('open');$('menu').setAttribute('aria-expanded','false')}});
$('closeMenu').addEventListener('click',()=>{$('sidebar').classList.remove('open');$('menu').setAttribute('aria-expanded','false');$('menu').focus()});

function libraryLocked(s=state){return !!(s&&(s.running||s.evaluating||s.unresolved))||fleet.accounts.some(c=>c.running||c.evaluating||c.unresolved)||!!fleet.orphan_orders?.length}
function updateLibraryLock(s=state){
 const locked=libraryLocked(s);if(!$('strategiesPage'))return;$('strategyLockHint').hidden=!locked;
 for(const button of document.querySelectorAll('#strategiesPage [data-strategy-mutation]'))button.disabled=libraryBusy||button.dataset.inUse==='true';
 $('importStrategy').disabled=libraryBusy||locked;$('validateStrategy').disabled=libraryBusy;
}
async function loadStrategies(){strategyCatalog=await api('strategies');renderStrategies()}
function strategyVisibilityButton(item,reload){
 const button=document.createElement('button');button.type='button';button.className='secondary compact visibility-button';button.textContent=item.hidden?'Mostrar':'Ocultar';button.title=item.hidden?'Mostrar no seletor de novas operações':'Ocultar somente do seletor; operações vinculadas continuam';
 button.addEventListener('click',async()=>{button.disabled=true;try{const result=await api('strategies/'+encodeURIComponent(item.id)+'/visibility','PUT',{hidden:!item.hidden});item.hidden=result.hidden;await reload();toast(result.hidden?'Oculta nas novas operações. Vínculos existentes continuam.':'Disponível novamente nas novas operações.')}catch(err){toast(err.message)}finally{button.disabled=false}});
 return button;
}
function renderStrategies(){
 if(!strategyCatalog)return;const query=($('strategySearch').value||'').trim().toLocaleLowerCase('pt-BR'),type=$('strategyType').value;
 const visibility=$('strategyVisibility')?.value||'all';
 const items=strategyCatalog.items.filter(i=>(type==='all'||i.format===type)&&(visibility==='all'||visibility==='hidden'&&i.hidden||visibility==='visible'&&!i.hidden)&&(i.name+' '+i.description).toLocaleLowerCase('pt-BR').includes(query));
 $('strategyCount').textContent=strategyCatalog.items.length+' estratégias';$('strategyRows').replaceChildren();$('strategyEmpty').hidden=!!items.length;
 for(const item of items){
  const card=document.createElement('article');card.className='strategy-tile'+(item.hidden?' strategy-hidden':'');card.dataset.strategyId=item.id;
  const head=document.createElement('div');head.className='strategy-tile-head';const format=document.createElement('span');format.className='format-tag format-'+item.format;format.textContent=({builtin:'INTEGRADA',json:'JSON',python:'PYTHON',ai:'IA',consensus:'CONSENSO'})[item.format]||item.format;
  const version=document.createElement('span');version.className='strategy-tile-version';version.textContent='v'+item.version;head.append(format,version);
  if(!item.builtin){
   const menu=document.createElement('details');menu.className='row-menu';const summary=document.createElement('summary');summary.textContent='•••';summary.setAttribute('aria-label','Opções de '+item.name);const options=document.createElement('div');options.className='row-menu-options';
   const download=document.createElement('a');download.className='strategy-menu-link';download.href='/api/strategies/'+encodeURIComponent(item.id)+'/source';download.textContent='Baixar '+(item.format==='python'?'Python':'JSON');
   const remove=document.createElement('button');remove.type='button';remove.textContent='Remover versão';remove.dataset.strategyMutation='true';remove.dataset.inUse=String(!!item.used_by.length);remove.title=item.used_by.length?'Esta versão está associada a operações.':'';
   remove.addEventListener('click',async()=>{if(!window.confirm('Remover '+item.name+' v'+item.version+'? O histórico será preservado.'))return;libraryBusy=true;updateLibraryLock();try{await api('strategies/'+encodeURIComponent(item.id),'DELETE');await loadStrategies();toast('Versão removida.')}catch(err){toast(err.message)}finally{libraryBusy=false;updateLibraryLock();await refresh()}});
   options.append(download);menu.append(summary,options);head.append(menu);remove.className="secondary compact";head.append(remove);
  }
  const title=document.createElement('h3'),description=document.createElement('p');title.textContent=item.name;description.className='strategy-description';description.textContent=item.description;
  const bottom=document.createElement('div');bottom.className='strategy-tile-bottom';const usage=document.createElement('span');usage.className='strategy-use'+(item.used_by.length?' in-use':'');usage.textContent=item.used_by.length?'Vinculada a '+item.used_by.length+' '+(item.used_by.length===1?'ativo':'ativos'):'Disponível';bottom.append(usage);
  if(item.format==='ai'){const link=document.createElement('a');link.href='/ai';link.textContent='Configurar IA ↗';bottom.append(link)}else{const candles=document.createElement('span');candles.className='subtle';candles.textContent=item.required_candles+' velas';bottom.append(candles)}
  bottom.classList.add('has-visibility');bottom.append(strategyVisibilityButton(item,loadStrategies));
  if(item.hidden){const hidden=document.createElement('span');hidden.className='visibility-tag';hidden.textContent='Oculta no seletor';head.append(hidden)}
  if(item.format==='consensus'){const edit=document.createElement('a');edit.href='/consensus?edit='+encodeURIComponent(item.id);edit.textContent='Editar consenso ↗';edit.className='strategy-editor-link';bottom.append(edit)}
  const details=document.createElement('details');details.className='strategy-info';const summary=document.createElement('summary');summary.textContent='Ver detalhes';const full=document.createElement('p');full.textContent=item.description;const minimum=document.createElement('p');const requirements=item.data_requirements||{timeframe_seconds:60,contexts:{},volume_required:'none'};minimum.textContent='Histórico mínimo: '+item.required_candles+' velas fechadas de '+(requirements.timeframe_seconds/60)+' min.'+(Object.keys(requirements.contexts||{}).length?' Contextos: '+Object.entries(requirements.contexts).map(([tf,n])=>tf/60+' min ('+n+' velas)').join(', ')+'.':'')+(requirements.volume_required!=='none'?' Exige volume '+requirements.volume_required+'; fonte sem esse dado bloqueia o início.':'');details.append(summary,full,minimum);
  if(item.used_by.length){const list=document.createElement('ul');for(const u of item.used_by){const li=document.createElement('li');li.textContent=(u.mode==='real'?'Real':'Demo')+(u.account?' · '+u.account:'')+' · '+u.symbol;list.append(li)}const note=document.createElement('p');note.textContent='Para excluir, troque a estratégia dessas operações primeiro, inclusive as paradas.';details.append(list,note)}
  if(!item.builtin){const hash=document.createElement('code');hash.textContent='SHA-256: '+item.sha256;details.append(hash)}
  card.append(head,title,description,bottom,details);$('strategyRows').append(card);
 }
 updateLibraryLock();
}
$('strategyVisibility')?.addEventListener('change',renderStrategies);
function openStrategyUpload(){const form=$('strategyUpload');form.reset();$('strategyValidation').hidden=true;$('strategyFileName').textContent='Nenhum arquivo selecionado.';updateLibraryLock();$('strategyDialog').showModal()}
$('openStrategyUpload')?.addEventListener('click',openStrategyUpload);$('closeStrategyUpload')?.addEventListener('click',()=>$('strategyDialog').close());
$('strategySearch')?.addEventListener('input',renderStrategies);$('strategyType')?.addEventListener('change',renderStrategies);
$('strategyUpload')?.addEventListener('change',()=>{const f=$('strategyUpload').elements.file.files[0];$('strategyFileName').textContent=f?f.name+' · '+Math.ceil(f.size/1024)+' KB':'Nenhum arquivo selecionado.';$('strategyValidation').hidden=true});
async function sendStrategy(validate){
 const form=$('strategyUpload');if(libraryBusy||!form.reportValidity())return;
 const file=form.elements.file.files[0];if(file.size>48000){toast('O script deve ter até 48 KB.');return}
 libraryBusy=true;updateLibraryLock();$('strategyValidation').hidden=true;
 try{
  const result=await api(validate?'strategies/validate':'strategies','POST',new FormData(form));
  $('strategyValidation').hidden=false;$('strategyValidation').textContent=(validate?'Arquivo válido: ':'Importada: ')+result.name+' · v'+result.version+'. Validação técnica não comprova rentabilidade.';
  if(!validate){form.reset();$('strategyDialog').close();await loadStrategies();toast('Estratégia importada. Escolha-a no cadastro da operação.')}
 }catch(err){$('strategyValidation').hidden=false;$('strategyValidation').textContent=err.message;toast(err.message)}finally{libraryBusy=false;updateLibraryLock();await refresh()}
}
$('strategyUpload')?.addEventListener('submit',e=>{e.preventDefault();sendStrategy(false)});$('validateStrategy')?.addEventListener('click',()=>sendStrategy(true));
const aiProviders={
 gemini:{name:'Gemini',model:'gemini-3.5-flash-lite',link:'https://aistudio.google.com/apikey',label:'Criar chave no Google AI Studio ↗',note:'Gemini oferece cota gratuita em projetos elegíveis. A cota pode acabar; o BINA pausa e não troca para outro provedor. Dados da cota gratuita podem ser usados pelo Google para melhorar produtos.'},
 groq:{name:'Groq',model:'openai/gpt-oss-20b',link:'https://console.groq.com/keys',label:'Criar chave no Groq ↗',note:'Groq oferece plano gratuito com limites de requisições e tokens. Confira seu plano no console. O BINA não contrata um plano nem troca automaticamente de provedor. Modelo padrão com resposta estruturada: openai/gpt-oss-20b.'},
 openai:{name:'OpenAI',model:'gpt-6.2-sol',link:'https://platform.openai.com/api-keys',label:'Gerenciar chave da API OpenAI ↗',note:'A API OpenAI é cobrada separadamente do ChatGPT, conforme seu plano/créditos de API. O BINA não inclui uma assinatura de IA.'}
};
function aiProviderNote(){const p=aiProviders[$('aiProvider').value];$('aiKeyLink').href=p.link;$('aiKeyLink').textContent=p.label;$('aiProviderNote').textContent=p.note;}
$('aiProvider')?.addEventListener('change',()=>{$('aiForm').elements.model.value=aiProviders[$('aiProvider').value].model;$('aiForm').elements.api_key.value='';$('aiKeyState').textContent='Informe a chave deste provedor, ou deixe vazio se já a cadastrou anteriormente.';aiProviderNote()});
function fillAIPreview(){const select=$('aiPreviewAsset');if(!select)return;const old=select.value;const options=fleet.accounts.flatMap(c=>c.operations.map(a=>[JSON.stringify([c.key,a.symbol]),accountLabel(c)+' · '+a.symbol]));const signature=JSON.stringify(options);if(select.dataset.signature===signature)return;select.dataset.signature=signature;select.replaceChildren(new Option(options.length?'Selecione uma operação':'Cadastre uma operação primeiro',''));for(const [value,label]of options)select.append(new Option(label,value));if(options.some(o=>o[0]===old))select.value=old;}
async function loadAI(){const c=await api('ai');for(const f of $('aiForm').elements){if(!f.name||f.name==='api_key')continue;if(f.type==='checkbox')f.checked=!!c[f.name];else f.value=c[f.name]??''}$('aiKeyState').textContent=c.key_configured?'Chave salva e oculta.':'Nenhuma chave cadastrada.';$('aiStatus').textContent=c.last_error||c.calls_today+' / '+c.max_calls_day+' chamadas realizadas hoje. Nenhuma consulta é enviada ao abrir esta página.';aiProviderNote();}
function aiDraft(){const data={};for(const f of $('aiForm').elements)if(f.name)data[f.name]=f.type==='checkbox'?f.checked:f.type==='number'?Number(f.value):f.value;return data}
function aiControls(busy){aiBusy=busy;for(const b of $('aiPage').querySelectorAll('button'))b.disabled=busy}
function showAITest(title,message,details='',failed=false){$('aiTestResult').hidden=false;$('aiTestResult').classList.toggle('failed',failed);$('aiTestTitle').textContent=title;$('aiTestMessage').textContent=message;$('aiTestDetails').textContent=details}
$('aiForm')?.addEventListener('input',()=>{aiFormRevision++;if(!aiBusy&&!$('aiTestResult').hidden)showAITest('Configuração alterada','Teste novamente para verificar os campos atuais.')});
$('aiForm')?.addEventListener('change',()=>{aiFormRevision++});
$('aiForm')?.addEventListener('submit',async e=>{e.preventDefault();if(aiBusy)return;clearFormError('aiError',e.target);aiControls(true);try{await api('ai','PUT',aiDraft());e.target.elements.api_key.value='';await loadAI();toast('Configuração da IA salva. Escolha a estratégia no par em Operações.')}catch(err){showFormError('aiError',err,e.target)}finally{aiControls(false)}});
$('testAI')?.addEventListener('click',async()=>{
 const form=$('aiForm');if(aiBusy||!form.reportValidity())return;const revision=aiFormRevision;clearFormError('aiError',form);aiControls(true);$('testAI').textContent='Testando…';showAITest('Verificando a IA','Enviando uma consulta com velas de exemplo. Aguarde…');
 try{const r=await api('ai/test','POST',aiDraft());if(revision===aiFormRevision)showAITest('IA funcionando',r.message,aiProviders[r.provider].name+' · '+r.model+' · '+r.latency_ms+' ms. '+r.note);else showAITest('Teste concluído para a configuração anterior','Os campos mudaram durante o teste. Teste novamente antes de usar a configuração atual.');$('aiStatus').textContent=r.calls_today+' / '+r.max_calls_day+' chamadas hoje. O teste conta na cota.';}
 catch(err){showAITest('Não foi possível validar a IA',err.message,'Nenhuma entrada foi enviada. Confira os campos e tente novamente.',true)}
 finally{aiControls(false);$('testAI').textContent='Testar IA'}
});

// Native OHLC chart. Missing OHLC in a legacy response stays a close line;
// it is never converted into invented candles or volume.
function drawMarketChart(analysis){
 const svg=$('chart');if(!svg)return;const bars=analysis.candles||[];
 if(!bars.length){svg.replaceChildren();return}
 if(!bars.every(c=>['epoch','open','high','low','close'].every(k=>Number.isFinite(c[k])))){line('chart',bars.map(c=>c.close));return}
 svg.replaceChildren();const ns='http://www.w3.org/2000/svg',palette=['#2772ce','#d8891b','#8b5ab1','#087f70'];
 const index=new Map(bars.map((c,i)=>[c.epoch,i])),series=(analysis.indicators||[]).filter(s=>Array.isArray(s.points)).slice(0,4);
 const values=bars.flatMap(c=>[c.low,c.high]);for(const s of series)for(const p of s.points)if(index.has(p.epoch)&&Number.isFinite(p.value))values.push(p.value);
 const low=Math.min(...values),high=Math.max(...values),range=high-low||Math.max(Math.abs(high)*.001,.00001),step=660/bars.length;
 const y=v=>205-(v-low)/range*170,x=i=>25+(i+.5)*step;
 function shape(tag,attrs,title){const n=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))n.setAttribute(k,String(v));if(title){const t=document.createElementNS(ns,'title');t.textContent=title;n.append(t)}svg.append(n);return n}
 for(let i=0;i<4;i++)shape('line',{x1:20,x2:690,y1:35+i*57,y2:35+i*57,stroke:'#edf0e7'});
 bars.forEach((c,i)=>{const color=c.close>=c.open?'#087f70':'#c25454';shape('line',{x1:x(i),x2:x(i),y1:y(c.high),y2:y(c.low),stroke:color,'stroke-width':1});shape('rect',{x:x(i)-Math.max(1,step*.3),y:Math.min(y(c.open),y(c.close)),width:Math.max(1,step*.6),height:Math.max(1,Math.abs(y(c.open)-y(c.close))),fill:color},date(c.epoch)+' · O '+c.open+' H '+c.high+' L '+c.low+' C '+c.close)});
 series.forEach((s,j)=>{const points=s.points.filter(p=>index.has(p.epoch)&&Number.isFinite(p.value));shape('polyline',{points:points.map(p=>x(index.get(p.epoch))+','+y(p.value)).join(' '),fill:'none',stroke:palette[j],'stroke-width':1.8},s.name);const label=shape('text',{x:24+j*155,y:17,fill:palette[j],'font-size':10});label.textContent=s.name});
 for(const m of analysis.signals||[]){if(!index.has(m.epoch)||!['CALL','PUT'].includes(m.direction))continue;const i=index.get(m.epoch),buy=m.direction==='CALL',position=y(buy?bars[i].low:bars[i].high)+(buy?9:-9);shape('polygon',{points:buy?`${x(i)},${position-4} ${x(i)-4},${position+3} ${x(i)+4},${position+3}`:`${x(i)},${position+4} ${x(i)-4},${position-3} ${x(i)+4},${position-3}`,fill:buy?'#087f70':'#c25454'},'Sinal confirmado '+m.direction+' · '+date(m.epoch))}
}

$('aiPreviewAsset')?.addEventListener('change',()=>{aiFormRevision++;if(!$('aiTestResult').hidden)showAITest('Ativo alterado','Solicite outra análise para conferir o ativo escolhido.');});
$('previewAI')?.addEventListener('click',async()=>{
 const form=$('aiForm'),selection=$('aiPreviewAsset').value;if(aiBusy||!form.reportValidity())return;if(!selection){toast('Selecione uma operação de uma conta conectada.');return}
 const [key,symbol]=JSON.parse(selection),revision=aiFormRevision;aiControls(true);showAITest('Analisando sem operar','Consultando 100 candles M1 fechados e enviando ao provedor escolhido…');
 try{const r=await api('ai/preview?account_key='+encodeURIComponent(key)+'&symbol='+encodeURIComponent(symbol),'POST',aiDraft());if(revision===aiFormRevision){const direction={CALL:'Alta (CALL)',PUT:'Baixa (PUT)',NONE:'Aguardar (NONE)'}[r.direction];showAITest('Análise recebida · '+direction,r.reason,aiProviders[r.provider].name+' · '+r.model+' · '+r.market.symbol+' · '+r.market.candle_count+' candles M1 · fechamento '+date(r.market.closed_at)+' · '+r.latency_ms+' ms. '+r.note);}else showAITest('Análise da seleção anterior','Os campos ou o ativo mudaram durante a consulta. Solicite outra análise para conferir a seleção atual.');$('aiStatus').textContent=r.calls_today+' / '+r.max_calls_day+' chamadas hoje. A prévia conta na cota.';}
 catch(err){showAITest('Não foi possível analisar',err.message,'Nenhuma entrada foi enviada. Confira a chave, a conexão da conta e os limites do provedor.',true)}finally{aiControls(false)}
});

async function showOrderConsensus(id,key){
 try{const data=await api('orders/'+id+'/consensus?account_key='+encodeURIComponent(key)),dialog=$('orderConsensusDialog'),host=$('orderConsensusBody');host.replaceChildren();const heading=document.createElement('p');heading.textContent='Ordem '+data.order_id+' · '+data.strategy+' · v'+data.version;const reason=document.createElement('p');reason.textContent=data.analysis.reason;const list=document.createElement('ul');list.className='consensus-votes';for(const vote of data.analysis.votes){const li=document.createElement('li');li.textContent=(vote.name||vote.rule)+' · '+(vote.direction==='CALL'?'Alta':vote.direction==='PUT'?'Baixa':'Aguardar');list.append(li)}const note=document.createElement('small');note.textContent='Snapshot persistido antes da compra. Fechamento da vela: '+date(data.analysis.candle+data.analysis.timeframe_seconds)+'. Hash da estratégia: '+data.sha256;host.append(heading,reason,list,note);dialog.showModal()}catch(err){toast(err.message)}
}
$('closeOrderConsensus')?.addEventListener('click',()=>$('orderConsensusDialog').close());
