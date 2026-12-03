'use strict';
const $=id=>document.getElementById(id);
const pathname=window.location.pathname;
let loaded=false,busy=false,refreshing=false,state=null,profile=null,strategyCatalog=null;
const form=$('settings');
const money=n=>n==null?'—':Number(n).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});
const date=n=>new Date(n*1000).toLocaleString('pt-BR',{timeZone:'America/Bahia',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
function toast(message){$('toast').textContent=message;$('toast').hidden=false;setTimeout(()=>{$('toast').hidden=true},7000)}
async function api(path,method='GET',body){
 const headers={'X-Robot-Request':'1'};
 if(body&&!(body instanceof FormData))headers['Content-Type']='application/json';
 const r=await fetch('/api/'+path,{method,headers,body:body instanceof FormData?body:body?JSON.stringify(body):undefined});
 if(r.status===401){window.location.assign('/login');throw Error('Sessão encerrada.')}
 const d=await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Confira os campos informados.');return d;
}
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
 box.append(grid);const note=document.createElement('p');note.textContent=r.model+' '+r.confidence_note;box.append(note);
}
function renderAnalytics(a){
 if($('pnl')){
  for(const[id,key]of [['pnl','pnl'],['staked','staked'],['gains','gross_gain'],['loss','gross_loss'],['returned','returned']])$(id).textContent=money(a[key]);
  $('pnl').className=a.pnl<0?'negative':'positive';$('outcomes').textContent=`${a.wins} / ${a.losses} / ${a.ties}`;
  $('count').textContent=a.trades+' operações liquidadas';$('roi').textContent=a.roi+'%';$('drawdown').textContent='Queda máxima: '+money(a.max_drawdown);
 }
 if($('equityChart')){line('equityChart',a.daily.map(d=>d.equity));$('equityEmpty').hidden=!!a.daily.length}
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
 const modeChanged=state&&state.mode!==s.mode;if(modeChanged)loaded=false;state=s;
 $('mode').value=s.mode;$('modeBadge').textContent=s.mode==='real'?'CONTA REAL':'DEMONSTRAÇÃO';$('modeBadge').classList.toggle('real',s.mode==='real');$('sideMode').textContent=s.mode==='real'?'Conta real':'Conta de demonstração';
 $('mode').disabled=busy||s.running||s.unresolved>0;
 if($('selectedStrategy'))$('selectedStrategy').textContent='Estratégia: '+s.strategy_info.name+' · v'+s.strategy_info.version;
 if($('strategiesPage')){for(const button of document.querySelectorAll('#strategiesPage button'))button.disabled=s.running||s.evaluating||s.unresolved>0||button.dataset.inUse==='true';}
 if($('state')){
  $('state').textContent=s.running?'Analisando o mercado':s.connected?'Robô parado':'Conecte sua conta '+s.mode;
  $('reason').textContent=s.reason;$('setupHint').hidden=s.configured||profile?.role!=='admin';$('connection').textContent=s.connected?'Conectado':s.reconnecting?'Reconectando…':'Desconectado';$('connectionDot').classList.toggle('connected',s.connected);
  $('balance').textContent=money(s.balance);$('currency').textContent=s.currency?`${s.currency} · ${s.account}`:'Moeda da conta ainda não consultada';
  $('balanceAge').textContent=s.last_balance_at?'Saldo consultado '+date(s.last_balance_at):'Saldo ainda não consultado';
  $('start').disabled=busy||s.running||s.evaluating||!s.connected||s.unresolved>0;$('connect').disabled=busy||s.running;$('stop').disabled=busy;
  $('start').textContent=s.mode==='real'?'Iniciar robô REAL':'Iniciar robô demo';
  $('lossProgress').value=Math.min(100,100*s.metrics.gross_loss/s.config.daily_loss_limit);$('riskText').textContent=`${money(s.metrics.gross_loss)} de ${money(s.config.daily_loss_limit)} ${s.currency||''} em perdas brutas hoje`;
  $('todayTrades').textContent=`${s.metrics.trades} de ${s.config.max_trades} entradas hoje · ${s.metrics.consecutive_losses} perdas seguidas · meta ${money(s.config.daily_profit_limit)}`;
 }
 if($('chart')){
  $('chartTitle').textContent=s.config.symbol+' · 1 minuto';line('chart',s.candles.map(c=>c.close));$('chartEmpty').hidden=!!s.candles.length;
  $('signalText').textContent=s.signal?`Última análise: ${date(s.signal.candle+60)} · ${s.signal.direction==='CALL'?'sinal de alta':s.signal.direction==='PUT'?'sinal de baixa':'sem entrada'} · ${s.signal.strategy_name||s.strategy_info.name} experimental.`:s.strategy_info.name+' · experimental, sem rentabilidade comprovada.';
  $('calendar').textContent=!s.config.news_filter?'Filtro desativado.':s.calendar.error||(!s.calendar.configured?'Fonte não configurada.':`${s.calendar.events} eventos · atualizado ${s.calendar.updated_at?date(s.calendar.updated_at):'—'}`);
 }
 if(form&&!loaded){for(const[key,value]of Object.entries(s.config)){const el=form.elements.namedItem(key);if(!el)continue;if(el.type==='checkbox')el.checked=value;else el.value=key==='min_payout'?value*100:key==='allowed_hours'?value.join(','):value}loaded=true}
 if($('trades')){
  const statuses={pending:'Confirmação pendente',open:'Aberta',uncertain:'Conferência necessária',rejected:'Rejeitada',settled:'Liquidada'};
  $('trades').replaceChildren();for(const t of s.trades){const tr=document.createElement('tr');cell(tr,t.id);cell(tr,date(t.created));cell(tr,t.symbol);cell(tr,t.direction==='CALL'?'Alta':'Baixa');cell(tr,(t.strategy_name||'EMA + RSI integrada')+' · v'+(t.strategy_version||'1'));cell(tr,`${money(t.stake)} ${t.currency}`);cell(tr,statuses[t.status]||t.status);cell(tr,money(t.profit),t.profit<0?'negative':'positive');$('trades').append(tr)}$('noTrades').hidden=!!s.trades.length;
 }
 if($('logs')){$('logs').replaceChildren();for(const l of s.logs){const d=document.createElement('div'),tm=document.createElement('time'),sp=document.createElement('span');tm.textContent=date(l.created);sp.textContent=l.message;d.append(tm,sp);$('logs').append(d)}}
 report(s.report);
}
async function refresh(){
 if(refreshing)return;refreshing=true;
 try{const s=await api('status');renderStatus(s);if($('period')){const a=await api('analytics?days='+$('period').value);if(a.mode===s.mode&&a.account===s.account)renderAnalytics(a)}if(pathname==='/telegram')await loadTelegram(false)}catch(e){toast(e.message)}finally{refreshing=false}
}
async function action(name){
 if(busy)return;
 if(name==='start'&&state?.mode==='real'&&!window.confirm(`Iniciar operações com DINHEIRO REAL? Entrada: ${money(state.config.stake)} ${state.currency}. Limite diário de perdas: ${money(state.config.daily_loss_limit)}. A estratégia é experimental.`))return;
 busy=true;try{await api(name,'POST',name==='start'?{confirm_real:state?.mode==='real'}:undefined);toast(name==='start'?'Robô iniciado.':name==='stop'?'Novas entradas interrompidas.':'Conta conectada.')}catch(e){toast(e.message)}finally{busy=false;await refresh()}
}
for(const name of ['connect','start','stop'])$(name)?.addEventListener('click',()=>action(name));
$('mode')?.addEventListener('change',async e=>{try{await api('mode','POST',{mode:e.target.value});loaded=false;await refresh()}catch(err){toast(err.message);if(state)$('mode').value=state.mode}});
$('period')?.addEventListener('change',refresh);
form?.addEventListener('submit',async e=>{e.preventDefault();const data={};for(const el of form.elements){if(!el.name)continue;data[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?Number(el.value):el.value}data.min_payout/=100;data.allowed_hours=data.allowed_hours.split(',').map(x=>Number(x.trim()));try{await api('settings','PUT',data);toast('Parâmetros salvos.');await refresh()}catch(err){toast(err.message)}});
$('loadSymbols')?.addEventListener('click',async()=>{try{const rows=await api('symbols');const select=$('symbols');select.replaceChildren(new Option('Escolha um ativo',''));for(const row of rows.filter(x=>!x.suspended&&x.symbol))select.append(new Option(`${row.name} (${row.symbol})`,row.symbol));select.hidden=false;toast('Confirme a disponibilidade do contrato na sua conta.')}catch(e){toast(e.message)}});
$('symbols')?.addEventListener('change',e=>{if(e.target.value)form.elements.symbol.value=e.target.value});
$('backtest')?.addEventListener('submit',async e=>{e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;const body=new FormData(e.target);body.set('payout',Number(body.get('payout'))/100);try{report(await api('backtest','POST',body));toast('Avaliação concluída. É uma aproximação histórica.')}catch(err){toast(err.message)}finally{button.disabled=false}});
for(const[mode,id]of [['demo','accountDemo'],['real','accountReal']])$(id)?.addEventListener('submit',async e=>{e.preventDefault();try{await api('accounts/'+mode,'PUT',Object.fromEntries(new FormData(e.target)));e.target.elements.token.value='';await loadAccounts();toast('Conta salva. O robô permanece parado.');await refresh()}catch(err){toast(err.message)}});
async function loadAccounts(){const accounts=await api('accounts');for(const[mode,id]of [['demo','accountDemo'],['real','accountReal']]){const f=$(id),c=accounts[mode];f.elements.app_id.value=c.app_id||'';f.elements.account_id.value=c.account_id||'';$(mode+'Token').textContent=c.token_configured?'Token salvo e oculto. Deixe vazio para preservar.':'Nenhum token cadastrado.'}}
$('passwordForm')?.addEventListener('submit',async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));if(d.new_password!==d.repeat_password){toast('As senhas novas não coincidem.');return}delete d.repeat_password;try{await api('auth/password','PUT',d);window.location.assign('/login')}catch(err){toast(err.message)}});
async function loadTelegram(fill){const c=await api('telegram');if(fill)for(const el of $('telegramForm').elements){if(!el.name||el.name==='token')continue;if(el.type==='checkbox')el.checked=c[el.name]??(el.name!=='enabled');else el.value=c[el.name]||''}$('telegramToken').textContent=c.token_configured?'Token salvo e oculto.':'Nenhum token cadastrado.';$('telegramStatus').textContent=c.last_error||`${c.queue} mensagens aguardando envio.`;$('telegramRows').replaceChildren();for(const n of c.recent){const tr=document.createElement('tr');cell(tr,date(n.created));cell(tr,n.category);cell(tr,({queued:'Na fila',sent:'Enviada',failed:'Falhou',cancelled:'Cancelada'})[n.status]||n.status);cell(tr,n.attempts);$('telegramRows').append(tr)}}
$('telegramForm')?.addEventListener('submit',async e=>{e.preventDefault();const data={};for(const el of e.target.elements){if(el.name)data[el.name]=el.type==='checkbox'?el.checked:el.value}try{await api('telegram','PUT',data);e.target.elements.token.value='';await loadTelegram(true);toast('Configuração do Telegram salva.')}catch(err){toast(err.message)}});
$('telegramTest')?.addEventListener('click',async e=>{e.target.disabled=true;try{await api('telegram/test','POST');toast('Mensagem de teste enviada.')}catch(err){toast(err.message)}finally{e.target.disabled=false;loadTelegram(false)}});
$('logout')?.addEventListener('click',async()=>{try{await api('auth/logout','POST');window.location.assign('/login')}catch(err){toast(err.message)}});
$('menu')?.addEventListener('click',()=>{const open=$('sidebar').classList.toggle('open');$('menu').setAttribute('aria-expanded',String(open))});
async function initialize(){
 try{
  profile=await api('auth/me');
  const isAdmin=profile.role==='admin';
  $('user').textContent=profile.username+' · '+(isAdmin?'Administrador':'Operador');
  if($('strategyFields'))$('strategyFields').disabled=!isAdmin;
  if($('strategyPermission'))$('strategyPermission').hidden=isAdmin;
  if(pathname==='/settings'&&isAdmin)await loadAccounts();
  if(pathname==='/telegram'&&isAdmin)await loadTelegram(true);
  if(pathname==='/users'&&isAdmin)await loadUsers();
  if(pathname==='/strategies'&&isAdmin)await loadStrategies();
  await refresh();setInterval(refresh,5000);
 }catch(err){toast(err.message)}
}
initialize();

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
 const choice=$('strategyChoice');choice.replaceChildren();
 for(const item of strategyCatalog.items)choice.append(new Option(item.name+' · v'+item.version,item.id));
 fillStrategySelection();$('strategyRows').replaceChildren();$('strategyCount').textContent=strategyCatalog.items.length+' estratégias';
 for(const item of strategyCatalog.items){
  const tr=document.createElement('tr'),name=document.createElement('td'),title=document.createElement('strong'),description=document.createElement('p');title.textContent=item.name;description.textContent=item.description;description.className='subtle';name.append(title,description);tr.append(name);cell(tr,item.version);cell(tr,item.required_candles+' velas');
  const modes=Object.entries(strategyCatalog.selected).filter(([,id])=>id===item.id).map(([mode])=>mode==='real'?'Real':'Demo');cell(tr,modes.join(' / ')||'Não selecionada');
  const td=document.createElement('td');
  if(item.builtin)td.textContent='Integrada ao sistema';
  else{
   const download=document.createElement('a');download.className='text-link';download.href='/api/strategies/'+encodeURIComponent(item.id)+'/source';download.textContent='Baixar JSON';
   const remove=document.createElement('button');remove.type='button';remove.className='secondary compact';remove.textContent='Remover';remove.disabled=!!modes.length;remove.dataset.inUse=String(!!modes.length);
   remove.addEventListener('click',async()=>{if(!window.confirm('Remover a versão '+item.name+'? Ordens e relatórios serão preservados.'))return;remove.disabled=true;try{await api('strategies/'+encodeURIComponent(item.id),'DELETE');await loadStrategies();toast('Versão removida.')}catch(err){toast(err.message)}finally{await refresh()}});
   td.append(download,remove);
  }
  tr.append(td);$('strategyRows').append(tr);
 }
}
function fillStrategySelection(){
 if(!strategyCatalog)return;
 const mode=$('strategyMode').value,id=strategyCatalog.selected[mode];$('strategyChoice').value=id;
 $('strategySelectionNote').textContent=(mode==='real'?'Conta real':'Demonstração')+': '+(strategyCatalog.items.find(item=>item.id===id)?.name||'Seleção inválida')+'. Alterar a seleção não inicia o robô.';
}
$('strategyMode')?.addEventListener('change',fillStrategySelection);
$('strategySelection')?.addEventListener('submit',async e=>{
 e.preventDefault();const data=Object.fromEntries(new FormData(e.target));
 if(data.mode==='real'&&!window.confirm('Alterar a estratégia da conta REAL? As regras ainda precisam ser validadas em demo. O robô permanecerá parado.'))return;
 const button=e.target.querySelector('button');button.disabled=true;
 try{await api('strategies/selection/'+data.mode,'PUT',{strategy_id:data.strategy_id});await loadStrategies();toast('Estratégia selecionada. O robô permanece parado.')}catch(err){toast(err.message)}finally{await refresh()}
});
async function sendStrategy(validate){
 const form=$('strategyUpload');if(!form.reportValidity())return;
 const file=form.elements.file.files[0];if(file.size>48000){toast('O script deve ter até 48 KB.');return}
 const buttons=form.querySelectorAll('button');for(const button of buttons)button.disabled=true;
 try{
  const result=await api(validate?'strategies/validate':'strategies','POST',new FormData(form));
  $('strategyValidation').textContent=(validate?'Arquivo válido: ':'Cadastrada: ')+result.name+' · v'+result.version+' · '+result.required_candles+' velas de histórico. Isso não comprova rentabilidade.';
  if(!validate){form.reset();await loadStrategies();toast('Script cadastrado. Escolha o modo e selecione para usar.')}
 }catch(err){$('strategyValidation').textContent=err.message;toast(err.message)}finally{for(const button of buttons)button.disabled=false;await refresh()}
}
$('strategyUpload')?.addEventListener('submit',e=>{e.preventDefault();sendStrategy(false)});
$('validateStrategy')?.addEventListener('click',()=>sendStrategy(true));
