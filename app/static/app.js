'use strict';
const $=id=>document.getElementById(id);
const pathname=window.location.pathname;
let loaded=false,busy=false,refreshing=false,state=null,profile=null,strategyCatalog=null;
const form=$('limitsForm');
let limitsMode=null,limitsAccount='';
const money=n=>n==null?'—':Number(n).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});
const date=n=>new Date(n*1000).toLocaleString('pt-BR',{timeZone:'America/Bahia',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
function toast(message){$('toast').textContent=message;$('toast').hidden=false;setTimeout(()=>{$('toast').hidden=true},7000)}
async function api(path,method='GET',body){
 const headers={'X-Robot-Request':'1'};
 if(body&&!(body instanceof FormData))headers['Content-Type']='application/json';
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
 $('mode').value=s.mode;$('modeBadge').textContent=s.mode==='real'?'CONTA REAL':'DEMONSTRAÇÃO';$('modeBadge').classList.toggle('real',s.mode==='real');$('sideMode').textContent=s.mode==='real'?'Conta real':'Conta de demonstração';
 $('mode').disabled=busy||s.unresolved>0||s.evaluating;
 if($('accountModeHint'))$('accountModeHint').textContent=s.unresolved>0?'Troca de conta bloqueada até liquidar/conferir os contratos abertos.':s.running?'Ao trocar de conta, você deverá confirmar a parada das análises atuais.':s.available_modes&&!s.available_modes.real?'Conta real ainda não vinculada ao BINA. Autorize no OAuth e selecione uma conta real retornada pela Deriv.':'Demo e real têm contas, limites e histórico separados.';
 if($('balance')){$('balance').textContent=money(s.balance);$('currency').textContent=s.currency?`${s.currency} · ${s.account}`:'Moeda ainda não consultada'}
 if($('balanceAge'))$('balanceAge').textContent=s.last_balance_at?'Saldo consultado '+date(s.last_balance_at):'Saldo ainda não consultado';
 const locked=s.running||s.evaluating||s.unresolved>0;
 if($('limitsFields'))$('limitsFields').disabled=profile?.role!=='admin'||locked;
 if($('strategiesPage'))for(const button of document.querySelectorAll('#strategiesPage button'))button.disabled=locked||button.dataset.inUse==='true';
 if(form&&!loaded){for(const[key,value]of Object.entries(s.config)){const el=form.elements.namedItem(key);if(!el)continue;if(el.type==='checkbox')el.checked=value;else el.value=key==='min_payout'?value*100:key==='allowed_hours'?value.join(','):value}limitsMode=s.mode;limitsAccount=s.account;loaded=true}
 if($('trades')){const statuses={pending:'Confirmação pendente',open:'Aberta',uncertain:'Conferência necessária',rejected:'Rejeitada',settled:'Liquidada'};$('trades').replaceChildren();for(const t of s.trades){const tr=document.createElement('tr');cell(tr,t.id);cell(tr,date(t.created));cell(tr,t.symbol);cell(tr,t.direction==='CALL'?'Alta':'Baixa');cell(tr,(t.strategy_name||'EMA + RSI integrada')+' · v'+(t.strategy_version||'1'));cell(tr,t.cycle_id||'Anterior');cell(tr,`${money(t.stake)} ${t.currency}`);cell(tr,statuses[t.status]||t.status);cell(tr,money(t.profit),t.profit<0?'negative':'positive');$('trades').append(tr)}$('noTrades').hidden=!!s.trades.length}
 if($('logs')){$('logs').replaceChildren();for(const l of s.logs){const d=document.createElement('div'),tm=document.createElement('time'),sp=document.createElement('span');tm.textContent=date(l.created);sp.textContent=l.message;d.append(tm,sp);$('logs').append(d)}}
 renderOperationalUI(s);report(s.report);
}
async function refresh(){
 if(refreshing)return;refreshing=true;
 try{const s=await api('status');renderStatus(s);if($('period')){const a=await api('analytics?days='+$('period').value);if(a.mode===s.mode&&a.account===s.account)renderAnalytics(a)}if(pathname==='/telegram')await loadTelegram(false);if(pathname==='/market')renderEconomicCalendar(await api('calendar'))}catch(e){toast(e.message)}finally{refreshing=false}
}
async function action(name){
 if(busy)return;
 if(name==='start'&&state?.mode==='real'&&!window.confirm(`Iniciar operações com DINHEIRO REAL? Pares: ${state.operations.filter(a=>a.enabled&&!a.cycle.stopped).map(a=>a.symbol+' ('+money(a.stake)+')').join(', ')}. Máximo simultâneo: ${state.config.max_open_trades} contratos e ${money(state.config.max_open_stake)} ${state.currency}. Metas e perdas individuais: ${state.operations.filter(a=>a.enabled&&!a.cycle.stopped).map(a=>a.symbol+' meta '+money(a.profit_target)+' / perda '+money(a.max_loss)).join('; ')}. A estratégia é experimental.`))return;
 busy=true;try{await api(name,'POST',name==='start'?{confirm_real:state?.mode==='real'}:undefined);toast(name==='start'?'Robô iniciado.':name==='stop'?'Novas entradas interrompidas.':'Conta conectada.')}catch(e){toast(e.message)}finally{busy=false;await refresh()}
}
for(const name of ['connect','start','stop'])$(name)?.addEventListener('click',()=>action(name));
$('mode')?.addEventListener('change',async e=>{
 if(state?.available_modes&&!state.available_modes[e.target.value]){toast('Esta conta ainda não foi vinculada ao BINA. Abra Contas Deriv e selecione uma conta real/demo retornada pelo OAuth.');e.target.value=state.mode;return}
 if(operationsDirty&&!window.confirm('Descartar alterações não salvas dos pares para trocar a conta?')){e.target.value=state.mode;return}
 try{
  if(state?.running){if(!window.confirm('Parar as análises atuais para trocar de conta? Nenhuma análise será iniciada na outra conta automaticamente.')){e.target.value=state.mode;return}await api('stop','POST')}
  await api('mode','POST',{mode:e.target.value});loaded=false;operationsDirty=false;if($('assetsEditor'))await loadOperationEditor();await refresh()
 }catch(err){toast(err.message);if(state)$('mode').value=state.mode;await refresh()}
});
$('period')?.addEventListener('change',refresh);
form?.addEventListener('submit',async e=>{e.preventDefault();clearFormError('limitsError',form);const data={};for(const el of form.elements){if(!el.name)continue;data[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?Number(el.value):el.value}try{await api('limits?mode='+limitsMode+'&account='+encodeURIComponent(limitsAccount),'PUT',data);toast('Limites salvos.');await refresh()}catch(err){showFormError('limitsError',err,form)}});
$('backtest')?.addEventListener('submit',async e=>{e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;const body=new FormData(e.target);body.set('payout',Number(body.get('payout'))/100);try{report(await api('backtest','POST',body));toast('Avaliação concluída. É uma aproximação histórica.')}catch(err){toast(err.message)}finally{button.disabled=false}});
for(const[mode,id]of [['demo','accountDemo'],['real','accountReal']])$(id)?.addEventListener('submit',async e=>{e.preventDefault();try{await api('accounts/'+mode,'PUT',Object.fromEntries(new FormData(e.target)));e.target.elements.token.value='';await loadAccounts();toast('Conta salva. O robô permanece parado.');await refresh()}catch(err){toast(err.message)}});
async function loadAccounts(){
 const accounts=await api('accounts');$('savedDerivAccounts').replaceChildren();
 for(const[mode,id]of [['demo','accountDemo'],['real','accountReal']]){
  const f=$(id),c=accounts[mode],oauth=c.auth_type==='oauth';
  f.elements.app_id.value=oauth?'':c.app_id||'';f.elements.account_id.value=c.account_id||'';
  $(mode+'Token').textContent=oauth?'Conta vinculada por OAuth. Renove pelo botão OAuth acima.':c.token_configured?'PAT salvo e oculto. Deixe vazio para preservar.':'Nenhum PAT cadastrado.';
  const box=document.createElement('article'),title=document.createElement('strong'),info=document.createElement('p');
  title.textContent=mode==='demo'?'Demonstração':'Conta real';
  info.textContent=c.token_configured?`${c.account_id} · ${c.currency||'moeda a consultar'} · ${oauth?'OAuth 2.0':'Token PAT'}`:'Nenhuma conta vinculada.';
  box.append(title,info);
  if(oauth){const expiry=document.createElement('p');expiry.textContent=!c.expires_at||c.expires_at*1000<=Date.now()?'Autorização expirada. Autorize novamente.':'Autorização válida até '+date(c.expires_at);box.append(expiry)}
  $('savedDerivAccounts').append(box);
 }
}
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
 $('oauthAuthorize').disabled=!data.config.client_id;renderDerivLink(data);
 if(window.location.search?.includes('deriv=failed'))toast(data.message||'Autorização não concluída ou expirada. Tente novamente no mesmo navegador.');
}
$('patLinkForm')?.addEventListener('submit',async e=>{
 e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;
 try{renderDerivLink(await api('deriv/pat','POST',Object.fromEntries(new FormData(e.target))));e.target.elements.token.value=''}catch(err){toast(err.message)}finally{button.disabled=false}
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
  if(pathname==='/ai'&&isAdmin)await loadAI();
  if(pathname==='/settings'&&isAdmin){await loadAccounts();await loadDerivLink()}
  if(pathname==='/telegram'&&isAdmin)await loadTelegram(true);
  if(pathname==='/users'&&isAdmin)await loadUsers();
  if(pathname==='/strategies'&&isAdmin)await loadStrategies();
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

async function loadStrategies(){
 strategyCatalog=await api('strategies');
 $('strategyRows').replaceChildren();$('strategyCount').textContent=strategyCatalog.items.length+' estratégias';
 for(const item of strategyCatalog.items){
  const tr=document.createElement('tr'),name=document.createElement('td'),title=document.createElement('strong'),description=document.createElement('p');title.textContent=item.name;description.textContent=item.description;description.className='subtle';name.append(title,description);tr.append(name);cell(tr,item.version);cell(tr,item.required_candles+' velas');
  const modes=item.used_by.map(use=>(use.mode==='real'?'Real: ':'Demo: ')+use.symbol);cell(tr,modes.join(' / ')||'Não selecionada');
  const td=document.createElement('td');
  if(item.builtin)td.textContent='Integrada ao sistema';
  else{
   const download=document.createElement('a');download.className='text-link';download.href='/api/strategies/'+encodeURIComponent(item.id)+'/source';download.textContent=item.format==='python'?'Baixar Python':'Baixar JSON';
   const remove=document.createElement('button');remove.type='button';remove.className='secondary compact';remove.textContent='Remover';remove.disabled=!!modes.length;remove.dataset.inUse=String(!!modes.length);
   remove.addEventListener('click',async()=>{if(!window.confirm('Remover a versão '+item.name+'? Ordens e relatórios serão preservados.'))return;remove.disabled=true;try{await api('strategies/'+encodeURIComponent(item.id),'DELETE');await loadStrategies();toast('Versão removida.')}catch(err){toast(err.message)}finally{await refresh()}});
   td.append(download,remove);
  }
  tr.append(td);$('strategyRows').append(tr);
 }
}
async function sendStrategy(validate){
 const form=$('strategyUpload');if(!form.reportValidity())return;
 const file=form.elements.file.files[0];if(file.size>48000){toast('O script deve ter até 48 KB.');return}
 const buttons=form.querySelectorAll('button');for(const button of buttons)button.disabled=true;
 try{
  const result=await api(validate?'strategies/validate':'strategies','POST',new FormData(form));
  $('strategyValidation').textContent=(validate?'Arquivo válido: ':'Cadastrada: ')+result.name+' · v'+result.version+' · '+result.required_candles+' velas de histórico. Isso não comprova rentabilidade.';
  if(!validate){form.reset();await loadStrategies();toast('Script cadastrado. Vincule a estratégia a um par em Operações.')}
 }catch(err){$('strategyValidation').textContent=err.message;toast(err.message)}finally{for(const button of buttons)button.disabled=false;await refresh()}
}
$('strategyUpload')?.addEventListener('submit',e=>{e.preventDefault();sendStrategy(false)});
$('validateStrategy')?.addEventListener('click',()=>sendStrategy(true));
async function loadAI(){const c=await api('ai');for(const f of $('aiForm').elements){if(!f.name||f.name==='api_key')continue;if(f.type==='checkbox')f.checked=!!c[f.name];else f.value=c[f.name]??''}$('aiKeyState').textContent=c.key_configured?'Chave salva e oculta.':'Nenhuma chave cadastrada.';$('aiStatus').textContent=c.last_error||c.calls_today+' / '+c.max_calls_day+' chamadas realizadas hoje. Nenhuma consulta é enviada ao abrir esta página.';}
$('aiForm')?.addEventListener('submit',async e=>{e.preventDefault();clearFormError('aiError',e.target);const data={};for(const f of e.target.elements)if(f.name)data[f.name]=f.type==='checkbox'?f.checked:f.type==='number'?Number(f.value):f.value;try{await api('ai','PUT',data);e.target.elements.api_key.value='';await loadAI();toast('Configuração da IA salva. Escolha a estratégia no par em Operações.')}catch(err){showFormError('aiError',err,e.target)}});
