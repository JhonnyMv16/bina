'use strict';
let operationsDirty=false,operationDraftMode=null,operationDraftAccount='',operationChoices=[];
async function loadOperationEditor(){
 const data=await api('operations');operationDraftMode=data.mode;operationDraftAccount=data.account;
 operationChoices=profile.role==='admin'?(await api('strategies')).items:data.assets.map(a=>a.strategy);
 $('assetsEditor').replaceChildren();for(const asset of data.assets)appendAsset(asset);
 operationsDirty=false;updateDraftNote();
}
function updateDraftNote(){
 const count=$('assetsEditor').children.length;$('addAsset').disabled=count>=5;
 $('operationDraftNote').textContent=(operationsDirty?'Há alterações não salvas. Salve antes de iniciar. ':'Plano salvo. ')+count+' de 5 pares · '+(operationDraftMode==='real'?'conta real':'demonstração');
 if(state)updateOperationControls(state);
}
function draftChanged(){operationsDirty=true;updateDraftNote()}
function appendAsset(asset={}){
 const card=document.createElement('article');card.className='asset-config';const grid=document.createElement('div');grid.className='asset-grid';
 function field(title,name,type,value){const label=document.createElement('label');label.textContent=title;const input=document.createElement('input');input.name=name;input.type=type;input.value=value;input.required=true;label.append(input);return{label,input}}
 const symbol=field('Par de moedas','symbol','text',asset.symbol||'');symbol.input.setAttribute('list','currencyOptions');symbol.input.pattern='[A-Za-z0-9_]{2,30}';symbol.input.placeholder='Ex.: frxEURUSD';symbol.input.autocomplete='off';grid.append(symbol.label);
 const label=document.createElement('label');label.textContent='Estratégia deste par';const choice=document.createElement('select');choice.name='strategy_id';choice.required=true;choice.append(new Option('Escolha uma estratégia',''));for(const item of operationChoices)choice.append(new Option(item.name+' · v'+item.version,item.id));choice.value=asset.strategy_id||'';label.append(choice);grid.append(label);
 const stake=field('Valor por entrada','stake','number',asset.stake??1);stake.input.min='.35';stake.input.max='100';stake.input.step='.01';grid.append(stake.label);
 const duration=field('Vencimento (minutos)','duration_minutes','number',asset.duration_minutes??5);duration.input.min='1';duration.input.max='60';grid.append(duration.label);card.append(grid);
 const advanced=document.createElement('details'),summary=document.createElement('summary');summary.textContent='Ajustes da estratégia EMA integrada';advanced.append(summary);const fast=field('EMA rápida','fast','number',asset.fast??9),slow=field('EMA lenta','slow','number',asset.slow??21);fast.input.min='2';fast.input.max='50';slow.input.min='3';slow.input.max='100';advanced.append(fast.label,slow.label);advanced.hidden=choice.value!=='builtin:ema-rsi';card.append(advanced);choice.addEventListener('change',()=>{advanced.hidden=choice.value!=='builtin:ema-rsi'});
 const footer=document.createElement('div');footer.className='asset-footer';const enabled=document.createElement('input');enabled.name='enabled';enabled.type='checkbox';enabled.checked=asset.enabled??true;const enabledLabel=document.createElement('label');enabledLabel.className='check';enabledLabel.append(enabled,document.createTextNode('Analisar e operar este par'));
 const remove=document.createElement('button');remove.type='button';remove.className='secondary compact';remove.textContent='Remover par';remove.addEventListener('click',()=>{card.remove();draftChanged()});footer.append(enabledLabel,remove);card.append(footer);$('assetsEditor').append(card);
}
function updateOperationControls(s){
 $('operationFields').disabled=profile?.role!=='admin'||s.running||s.evaluating||s.unresolved>0||operationDraftMode!==s.mode||operationDraftAccount!==s.account;
 $('start').disabled=busy||s.running||s.evaluating||!s.connected||s.exposure.uncertain||operationsDirty||!s.operations.some(a=>a.enabled);$('connect').disabled=busy||s.running;$('stop').disabled=busy;
 $('start').textContent=s.mode==='real'?'Iniciar operações REAIS':'Iniciar análise e entradas demo';
}
function fillPairSelector(id,assets,placeholder){
 const select=$(id),current=select.value,signature=JSON.stringify(assets.map(a=>[a.symbol,a.strategy_id,a.strategy.version]));if(select.dataset.signature===signature)return;
 select.dataset.signature=signature;select.replaceChildren();if(placeholder)select.append(new Option('Selecione um par cadastrado',''));for(const a of assets)select.append(new Option(a.symbol+' · '+a.strategy.name+' v'+a.strategy.version,a.symbol));select.value=assets.some(a=>a.symbol===current)?current:placeholder?'':assets[0]?.symbol||'';
}
function renderBacktestChoice(){const a=state?.operations.find(a=>a.symbol===$('backtestSymbol').value);$('selectedStrategy').textContent=a?a.symbol+' → '+a.strategy.name+' · v'+a.strategy.version+' · entrada '+money(a.stake)+' · '+a.duration_minutes+' min':'Escolha o par cujas regras serão avaliadas. Cadastre pares em Operações.'}
function renderOperationalUI(s){
 if($('state')){
  updateOperationControls(s);$('state').textContent=s.running?'Analisando os pares':s.connected?'Entradas paradas':'Conecte sua conta '+s.mode;$('reason').textContent=s.reason;$('setupHint').hidden=s.configured||profile?.role!=='admin';$('connection').textContent=s.connected?'Conectado':s.reconnecting?'Reconectando…':'Desconectado';$('connectionDot').classList.toggle('connected',s.connected);
  $('analysisCount').textContent=s.operations.filter(a=>a.enabled).length+' / 5';$('openCount').textContent=s.exposure.count+' / '+s.config.max_open_trades;$('openStake').textContent=money(s.exposure.stake)+' / '+money(s.config.max_open_stake)+' '+(s.currency||'');$('analysisCards').replaceChildren();
  for(const a of s.operations){const card=document.createElement('article');card.className='analysis-card';const title=document.createElement('h3'),strategy=document.createElement('p'),reason=document.createElement('p'),time=document.createElement('small');title.textContent=a.symbol+(a.enabled?'':' · desativado');strategy.textContent=a.strategy.name+' · v'+a.strategy.version+' · entrada '+money(a.stake)+' · '+a.duration_minutes+' min';reason.textContent=a.analysis.reason||'Aguardando análise.';time.textContent=a.analysis.analyzed_at?'Última consulta: '+date(a.analysis.analyzed_at):'Ainda não analisado';card.append(title,strategy,reason,time);$('analysisCards').append(card)}
  if(!s.operations.length){const note=document.createElement('p');note.textContent='Cadastre pares e escolha uma estratégia para cada um.';$('analysisCards').append(note)}
  $('openRows').replaceChildren();for(const o of s.open_orders){const tr=document.createElement('tr');cell(tr,o.account+' · '+o.symbol);cell(tr,o.direction==='CALL'?'Alta':'Baixa');cell(tr,money(o.stake)+' '+o.currency);cell(tr,o.strategy_name+' · v'+o.strategy_version);cell(tr,o.contract_id||'Sem confirmação');cell(tr,o.status==='open'?'Aberta':o.status==='uncertain'?'Conferência necessária':'Confirmação pendente');$('openRows').append(tr)}$('noOpenOrders').hidden=!!s.open_orders.length;
 }
 if($('marketSymbol')){
  fillPairSelector('marketSymbol',s.operations,false);const a=s.operations.find(a=>a.symbol===$('marketSymbol').value),analysis=a?.analysis||{};$('chartTitle').textContent=a?a.symbol+' · 1 minuto':'Nenhum par cadastrado';line('chart',(analysis.candles||[]).map(c=>c.close));$('chartEmpty').hidden=!!analysis.candles?.length;$('signalText').textContent=a?a.strategy.name+' · '+(analysis.reason||'Aguardando análise'):'Configure os pares em Operações.';$('calendar').textContent=!s.config.news_filter?'Filtro desativado.':s.calendar.error||(!s.calendar.configured?'Fonte não configurada.':s.calendar.events+' eventos.');
 }
 if($('backtestSymbol')){fillPairSelector('backtestSymbol',s.operations,true);renderBacktestChoice()}
}
$('marketSymbol')?.addEventListener('change',()=>{if(state)renderOperationalUI(state)});
$('backtestSymbol')?.addEventListener('change',renderBacktestChoice);
$('addAsset')?.addEventListener('click',()=>{if($('assetsEditor').children.length>=5)return;appendAsset();draftChanged()});
$('operationPlanForm')?.addEventListener('input',draftChanged);$('operationPlanForm')?.addEventListener('change',draftChanged);
$('operationPlanForm')?.addEventListener('submit',async e=>{
 e.preventDefault();const assets=[];for(const card of $('assetsEditor').children){const asset={};for(const el of card.querySelectorAll('[name]'))asset[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?Number(el.value):el.value;assets.push(asset)}
 const button=e.target.querySelector('button[type=submit]');button.disabled=true;try{await api('operations?mode='+operationDraftMode+'&account='+encodeURIComponent(operationDraftAccount),'PUT',{assets});await loadOperationEditor();toast('Pares e estratégias salvos. Robô permanece parado.')}catch(err){toast(err.message)}finally{button.disabled=false;await refresh()}
});
$('loadCurrencySymbols')?.addEventListener('click',async e=>{e.target.disabled=true;try{const symbols=await api('symbols');$('currencyOptions').replaceChildren();for(const s of symbols.filter(s=>!s.suspended&&(s.market==='forex'||s.symbol?.startsWith('frx'))))$('currencyOptions').append(new Option(s.name,s.symbol));toast('Pares carregados. Confira a disponibilidade do contrato na sua conta.')}catch(err){toast(err.message)}finally{e.target.disabled=false}});
