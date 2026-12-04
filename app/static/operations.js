'use strict';
let operationsDirty=false,operationDraftMode=null,operationDraftAccount='',operationChoices=[],operationSymbols=[],editingSymbol=null;
const pairRequests=new Set();
function populateSymbols(select,current=''){
 select.replaceChildren();select.append(new Option('Escolha uma moeda',''));
 for(const item of operationSymbols)select.append(new Option(item.name||item.symbol,item.symbol));
 if(current&&!operationSymbols.some(s=>s.symbol===current))select.append(new Option(current+' · indisponível no catálogo',current));
 select.value=current;
}
async function loadCurrencies(){
 try{operationSymbols=(await api('symbols')).filter(s=>!s.suspended&&(s.market==='forex'||s.symbol?.startsWith('frx')));$('currencyLoadNote').textContent=operationSymbols.length+' pares carregados da Deriv. A disponibilidade de contratos depende da conta.';}
 catch(err){operationSymbols=[];$('currencyLoadNote').textContent='Não foi possível carregar as moedas. Use Recarregar moedas para tentar novamente.';toast(err.message)}
 const select=$('assetsEditor').querySelector('select');if(select)populateSymbols(select,select.value);
}
async function loadOperationEditor(){
 const data=await api('operations');operationDraftMode=data.mode;operationDraftAccount=data.account;
 operationChoices=profile.role==='admin'?(await api('strategies')).items:data.assets.map(a=>a.strategy);
 await loadCurrencies();openAssetEditor();
}
function openAssetEditor(asset=null){
 clearFormError('assetError',$('operationPlanForm'));
 editingSymbol=asset?.symbol||null;$('assetEditorTitle').textContent=asset?'Editar '+asset.symbol:'Adicionar moeda';
 $('saveAsset').textContent=asset?'Salvar alterações':'Adicionar moeda à lista';
 $('assetsEditor').replaceChildren();appendAsset(asset||{});operationsDirty=false;updateDraftNote();
}
function updateDraftNote(){
 if(!$('assetsEditor'))return;
 const count=state?.operations.length||0;
 $('operationDraftNote').textContent=(editingSymbol?'Editando '+editingSymbol+'. ':'Novo cadastro. ')+(operationsDirty?'Alterações não salvas. ':'')+count+' / 5 moedas cadastradas.';
 if(state)updateOperationControls(state);
 if(state&&$('assetBudgetHint')){
  const fields=[...$('assetsEditor').querySelectorAll('[name]')],stake=Number(fields.find(f=>f.name==='stake')?.value),loss=Number(fields.find(f=>f.name==='max_loss')?.value),cap=state.config.max_open_stake;
  $('assetBudgetHint').textContent=`Na moeda da conta (${state.currency||'a confirmar'}): entrada ${money(stake)}; perda máxima deste par ${money(loss)}; capacidade total em aberto da conta ${money(cap)}. A entrada precisa caber nos dois limites. Meta de lucro é independente e não aumenta a capacidade.`;
 }
}
function draftChanged(){operationsDirty=true;updateDraftNote()}
function appendAsset(asset={}){
 const card=document.createElement('article');card.className='asset-config';const grid=document.createElement('div');grid.className='asset-grid';
 function field(title,name,type,value){const label=document.createElement('label');label.textContent=title;const input=document.createElement('input');input.name=name;input.type=type;input.value=value;input.required=true;label.append(input);return{label,input}}
 const symbolLabel=document.createElement('label');symbolLabel.textContent='Moeda na Deriv';const symbolSelect=document.createElement('select');symbolSelect.name='symbol';symbolSelect.required=true;populateSymbols(symbolSelect,asset.symbol||'');symbolSelect.disabled=!!editingSymbol;symbolLabel.append(symbolSelect);grid.append(symbolLabel);
 const label=document.createElement('label');label.textContent='Estratégia deste par';const choice=document.createElement('select');choice.name='strategy_id';choice.required=true;choice.append(new Option('Escolha uma estratégia',''));for(const item of operationChoices)choice.append(new Option(item.name+' · v'+item.version,item.id));choice.value=asset.strategy_id||'';label.append(choice);grid.append(label);
 const stake=field('Valor por entrada','stake','number',asset.stake??1);stake.input.min='.35';stake.input.max='100';stake.input.step='.01';grid.append(stake.label);
 const duration=field('Vencimento (minutos)','duration_minutes','number',asset.duration_minutes??15);duration.input.min='1';duration.input.max='60';grid.append(duration.label);
 const target=field('Meta de lucro deste par','profit_target','number',asset.profit_target??5);target.input.min='.01';target.input.max='10000';target.input.step='.01';grid.append(target.label);
 const loss=field('Perda máxima líquida deste par','max_loss','number',asset.max_loss??5);loss.input.min='.35';loss.input.max='10000';loss.input.step='.01';grid.append(loss.label);card.append(grid);
 const cycleNote=document.createElement('p');cycleNote.className='subtle';cycleNote.textContent='Valores na moeda da conta, por ciclo deste par. Meta/perda atingida interrompe novas entradas só neste par. O bloqueio persiste até você iniciar Novo ciclo.';card.append(cycleNote);
 const advanced=document.createElement('details'),summary=document.createElement('summary');summary.textContent='Ajustes da estratégia EMA integrada';advanced.append(summary);const fast=field('EMA rápida','fast','number',asset.fast??9),slow=field('EMA lenta','slow','number',asset.slow??21);fast.input.min='2';fast.input.max='50';slow.input.min='3';slow.input.max='100';advanced.append(fast.label,slow.label);advanced.hidden=choice.value!=='builtin:ema-rsi';card.append(advanced);choice.addEventListener('change',()=>{advanced.hidden=choice.value!=='builtin:ema-rsi'});
 const risk=document.createElement('details'),riskTitle=document.createElement('summary');riskTitle.textContent='Outros limites individuais deste par';risk.append(riskTitle);const riskGrid=document.createElement('div');riskGrid.className='asset-grid';
 for(const[title,name,value,min,max,step]of [['Máximo de entradas no ciclo','max_trades',asset.max_trades??10,1,500,1],['Máximo de perdas seguidas','max_consecutive_losses',asset.max_consecutive_losses??3,1,20,1],['Pagamento líquido mínimo (%)','min_payout',(asset.min_payout??.8)*100,10,200,1],['Intervalo entre entradas (segundos)','cooldown_seconds',asset.cooldown_seconds??60,0,86400,1]]){const f=field(title,name,'number',value);f.input.min=min;f.input.max=max;f.input.step=step;riskGrid.append(f.label)}
 const hours=field('Horas permitidas (Bahia, 0–23)','allowed_hours','text',(asset.allowed_hours??Array.from({length:24},(_,i)=>i)).join(','));riskGrid.append(hours.label);risk.append(riskGrid);
 const newsLabel=document.createElement('label');newsLabel.className='check';const news=document.createElement('input');news.type='checkbox';news.name='news_filter';news.checked=asset.news_filter??false;newsLabel.append(news,document.createTextNode('Usar bloqueio por calendário neste par'));risk.append(newsLabel);card.append(risk);
 const footer=document.createElement('div');footer.className='asset-footer';const enabled=document.createElement('input');enabled.name='enabled';enabled.type='checkbox';enabled.checked=asset.enabled??true;const enabledLabel=document.createElement('label');enabledLabel.className='check';enabledLabel.append(enabled,document.createTextNode('Habilitado para início manual'));
 footer.append(enabledLabel);card.append(footer);$('assetsEditor').append(card);
}
function updateOperationControls(s){
 const target=s.operations.find(a=>a.symbol===editingSymbol);
 $('operationFields').disabled=profile?.role!=='admin'||s.evaluating||s.exposure.uncertain||operationDraftMode!==s.mode||operationDraftAccount!==s.account||!!target?.active||!!target?.cycle.open_count||!editingSymbol&&s.operations.length>=5;
 $('addAsset').hidden=profile?.role!=='admin';
}
function fillPairSelector(id,assets,placeholder){
 const select=$(id),current=select.value,signature=JSON.stringify(assets.map(a=>[a.symbol,a.strategy_id,a.strategy.version]));if(select.dataset.signature===signature)return;
 select.dataset.signature=signature;select.replaceChildren();if(placeholder)select.append(new Option('Selecione um par cadastrado',''));for(const a of assets)select.append(new Option(a.symbol+' · '+a.strategy.name+' v'+a.strategy.version,a.symbol));select.value=assets.some(a=>a.symbol===current)?current:placeholder?'':assets[0]?.symbol||'';
}
function renderBacktestChoice(){const a=state?.operations.find(a=>a.symbol===$('backtestSymbol').value);$('selectedStrategy').textContent=a?a.symbol+' → '+a.strategy.name+' · v'+a.strategy.version+' · entrada '+money(a.stake)+' · '+a.duration_minutes+' min':'Escolha o par cujas regras serão avaliadas. Cadastre pares em Operações.'}
function operationPath(symbol,action,s=state){return 'operations/'+encodeURIComponent(symbol)+'/'+action+'?mode='+s.mode+'&account='+encodeURIComponent(s.account)}
async function pairAction(asset,action,s){
 if(pairRequests.has(asset.symbol))return;
 if(action==='start'&&s.mode==='real'&&!window.confirm('Iniciar '+asset.symbol+' com DINHEIRO REAL? Entrada '+money(asset.stake)+', meta '+money(asset.profit_target)+', perda máxima '+money(asset.max_loss)+'. Estratégia experimental.'+(s.reconnection?.auto_resume?' A retomada automática após falha de conexão está ativada.':'')))return;
 if(action==='restart'&&!window.confirm('Criar novo ciclo de '+asset.symbol+(s.mode==='real'?' com DINHEIRO REAL':'')+'? Zera contadores deste par e preserva histórico. Depois será necessário clicar em Iniciar.'))return;
 pairRequests.add(asset.symbol);
 try{
  if(action==='restart')await api(operationPath(asset.symbol,'stop',s),'POST');
  await api(operationPath(asset.symbol,action,s),'POST',action==='start'||action==='restart'?{confirm_real:s.mode==='real'}:undefined);
  toast(action==='start'?'Análise e entradas iniciadas somente em '+asset.symbol+'.':action==='stop'?'Análise parada neste par. Contratos existentes continuam.':'Novo ciclo criado. Use Iniciar nesta moeda para analisar.');
 }catch(err){toast(err.message)}finally{pairRequests.delete(asset.symbol);await refresh()}
}
function renderSavedOperations(s){
 $('analysisCards').replaceChildren();
 for(const a of s.operations){
  const card=document.createElement('article');card.className='analysis-card';
  const title=document.createElement('h3'),info=document.createElement('p'),reason=document.createElement('p'),result=document.createElement('p');
  const name=operationSymbols.find(i=>i.symbol===a.symbol)?.name||a.symbol;
  title.textContent=name+' · '+(a.active?'Analisando':a.cycle.stopped?'Limite atingido / parado':'Parado');
  info.textContent=a.strategy.name+' · v'+a.strategy.version+' · entrada '+money(a.stake)+' · '+a.duration_minutes+' min';
  reason.textContent=a.cycle.stopped?a.cycle.stop_reason:a.analysis.reason||'Pronto para iniciar individualmente.';
  result.textContent='Resultado do ciclo: '+money(a.cycle.pnl)+' '+(s.currency||'')+' · entradas '+a.cycle.trades+' / '+a.max_trades+' · ganhos '+a.cycle.wins+' / perdas '+a.cycle.losses;
  card.append(title,info,reason,result);if(a.analysis.ai_reason){const note=document.createElement('p');note.textContent='Leitura da IA: '+a.analysis.ai_reason;card.append(note)}
  for(const[label,max,value]of [['Meta',a.profit_target,Math.max(0,a.cycle.pnl)],['Perda máxima',a.max_loss,Math.max(0,-a.cycle.pnl)]]){const note=document.createElement('small'),progress=document.createElement('progress');note.textContent=label+': '+money(value)+' / '+money(max);progress.max=max;progress.value=Math.min(max,value);progress.setAttribute('aria-label',label);card.append(note,progress)}
  const controls=document.createElement('div');controls.className='actions';
  const blocked=s.evaluating||s.exposure.uncertain||pairRequests.has(a.symbol);
  function button(label,action,disabled,handler){const b=document.createElement('button');b.type='button';b.textContent=label;b.dataset.action=action;b.disabled=!!disabled;b.className=action==='stop'?'danger':'secondary compact';b.addEventListener('click',handler);controls.append(b)}
  button(a.active?'Analisando…':'Iniciar análise e entradas','start',blocked||a.active||a.cycle.stopped||!a.enabled||!s.configured||s.auth_expired,()=>pairAction(a,'start',s));
  button('Parar este par','stop',pairRequests.has(a.symbol)||(!a.active&&!s.reconnection?.waiting?.includes(a.symbol)),()=>pairAction(a,'stop',s));
  if(profile?.role==='admin'){
   button(a.active?'Parar e editar':'Editar','edit',blocked||a.cycle.open_count>0,async()=>{
    if(operationsDirty&&!window.confirm('Descartar o cadastro não salvo para editar esta moeda?'))return;
    try{if(a.active)await api(operationPath(a.symbol,'stop',s),'POST');await refresh();const latest=state.operations.find(row=>row.symbol===a.symbol);if(latest?.cycle.open_count)throw Error('Aguarde a liquidação deste par antes de editar.');openAssetEditor(latest);$('assetEditorTitle').scrollIntoView({behavior:'smooth'})}catch(err){toast(err.message)}
   });
   button('Remover','remove',blocked||a.active||a.cycle.open_count>0,async()=>{if(!window.confirm('Remover '+a.symbol+' da lista? O histórico será preservado.'))return;try{await api('operations/asset/'+encodeURIComponent(a.symbol)+'?mode='+s.mode+'&account='+encodeURIComponent(s.account),'DELETE');await refresh();if(editingSymbol===a.symbol)openAssetEditor()}catch(err){toast(err.message)}});
   if(a.cycle.stopped)button('Novo ciclo','restart',blocked||a.cycle.open_count>0,()=>pairAction(a,'restart',s));
  }
  card.append(controls);$('analysisCards').append(card);
 }
 if(!s.operations.length){const empty=document.createElement('p');empty.textContent='Nenhuma moeda cadastrada. Adicione uma moeda no formulário acima.';$('analysisCards').append(empty)}
}
function renderEconomicCalendar(data){
 if(!$('calendarRows'))return;
 $('calendar').textContent=data.error||data.source+' · '+data.events+' eventos · '+(data.updated_at?'consultado '+date(data.updated_at):'aguardando primeira consulta');
 $('calendarNote').textContent=data.note||'';$('calendarRows').replaceChildren();
 for(const e of data.items||[]){const row=document.createElement('tr');cell(row,date(e.at));cell(row,e.currency||'Pares definidos');cell(row,({High:'Alto',Medium:'Médio'})[e.impact]||e.impact||'—');cell(row,e.title);cell(row,e.forecast||'—');cell(row,e.previous||'—');$('calendarRows').append(row)}
 $('calendarEmpty').hidden=!!data.items?.length;
}
function renderOperationalUI(s){
 if($('operationsPage')){
  updateDraftNote();if($('autoResume')&&$('reconnectionForm').dataset.dirty!=='true')$('autoResume').checked=!!s.reconnection?.auto_resume;if($('resumeWaiting'))$('resumeWaiting').textContent=s.reconnection?.waiting?.length?'Aguardando reconexão para: '+s.reconnection.waiting.join(', '):'';$('reason').textContent=s.reason;$('setupHint').hidden=s.configured||profile?.role!=='admin';$('connection').textContent=s.connected?'Conta conectada':s.reconnecting?'Reconectando…':'A conta será conectada ao iniciar uma moeda';$('connectionDot').classList.toggle('connected',s.connected);
  $('analysisCount').textContent=s.operations.filter(a=>a.active).length+' / 5';$('openCount').textContent=s.exposure.count+' / '+s.config.max_open_trades;$('openStake').textContent=money(s.exposure.stake)+' / '+money(s.config.max_open_stake)+' '+(s.currency||'');renderSavedOperations(s);
  $('openRows').replaceChildren();for(const o of s.open_orders){const tr=document.createElement('tr');cell(tr,o.account+' · '+o.symbol);cell(tr,o.direction==='CALL'?'Alta':'Baixa');cell(tr,money(o.stake)+' '+o.currency);cell(tr,o.strategy_name+' · v'+o.strategy_version);cell(tr,o.contract_id||'Sem confirmação');cell(tr,o.status==='open'?'Aberta':o.status==='uncertain'?'Conferência necessária':'Confirmação pendente');$('openRows').append(tr)}$('noOpenOrders').hidden=!!s.open_orders.length;
 }
 if($('marketSymbol')){
  fillPairSelector('marketSymbol',s.operations,false);const a=s.operations.find(a=>a.symbol===$('marketSymbol').value),analysis=a?.analysis||{};$('chartTitle').textContent=a?a.symbol+' · 1 minuto':'Nenhum par cadastrado';line('chart',(analysis.candles||[]).map(c=>c.close));$('chartEmpty').hidden=!!analysis.candles?.length;$('signalText').textContent=a?a.strategy.name+' · '+(analysis.reason||'Aguardando análise'):'Configure os pares em Operações.';
  $('calendarFilter').textContent=a?.news_filter?'Filtro deste par ativado: eventos relevantes bloqueiam entradas.':'Filtro deste par desativado. O calendário continua visível.';
 }
 if($('backtestSymbol')){fillPairSelector('backtestSymbol',s.operations,true);renderBacktestChoice()}
}
$('marketSymbol')?.addEventListener('change',()=>{if(state)renderOperationalUI(state)});
$('backtestSymbol')?.addEventListener('change',renderBacktestChoice);
$('addAsset')?.addEventListener('click',()=>{if(!operationsDirty||window.confirm('Limpar os campos não salvos?'))openAssetEditor()});
$('operationPlanForm')?.addEventListener('input',draftChanged);$('operationPlanForm')?.addEventListener('change',draftChanged);
$('operationPlanForm')?.addEventListener('submit',async e=>{
 e.preventDefault();const asset={};for(const el of $('assetsEditor').querySelectorAll('[name]'))asset[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?Number(el.value):el.value;
 asset.allowed_hours=asset.allowed_hours.split(',').map(x=>Number(x.trim()));asset.min_payout/=100;
 const path='operations/asset'+(editingSymbol?'/'+encodeURIComponent(editingSymbol):'')+'?mode='+operationDraftMode+'&account='+encodeURIComponent(operationDraftAccount);
 $('saveAsset').disabled=true;clearFormError('assetError',e.target);
 try{await api(path,editingSymbol?'PUT':'POST',asset);await refresh();openAssetEditor();toast('Moeda salva na lista. Campos limpos para adicionar outra; use Iniciar no par desejado.')}catch(err){showFormError('assetError',err,e.target)}finally{$('saveAsset').disabled=false}
});
$('loadCurrencySymbols')?.addEventListener('click',loadCurrencies);

$('reconnectionForm')?.addEventListener('submit',async e=>{e.preventDefault();try{await api('reconnection','PUT',{auto_resume:$('autoResume').checked});$('reconnectionForm').dataset.dirty='false';toast('Preferência de reconexão salva.');await refresh()}catch(err){toast(err.message)}});
$('reconnectionForm')?.addEventListener('change',()=>{$('reconnectionForm').dataset.dirty='true'});
