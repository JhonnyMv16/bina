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
 const duration=field('Vencimento (minutos)','duration_minutes','number',asset.duration_minutes??5);duration.input.min='1';duration.input.max='60';grid.append(duration.label);
 const target=field('Meta de lucro deste par','profit_target','number',asset.profit_target??5);target.input.min='.01';target.input.max='10000';target.input.step='.01';grid.append(target.label);
 const loss=field('Perda máxima líquida deste par','max_loss','number',asset.max_loss??5);loss.input.min='.35';loss.input.max='10000';loss.input.step='.01';grid.append(loss.label);card.append(grid);
 const cycleNote=document.createElement('p');cycleNote.className='subtle';cycleNote.textContent='Valores na moeda da conta, por ciclo deste par. Meta/perda atingida interrompe novas entradas só neste par. O bloqueio persiste até você iniciar Novo ciclo.';card.append(cycleNote);
 const advanced=document.createElement('details'),summary=document.createElement('summary');summary.textContent='Ajustes da estratégia EMA integrada';advanced.append(summary);const fast=field('EMA rápida','fast','number',asset.fast??9),slow=field('EMA lenta','slow','number',asset.slow??21);fast.input.min='2';fast.input.max='50';slow.input.min='3';slow.input.max='100';advanced.append(fast.label,slow.label);advanced.hidden=choice.value!=='builtin:ema-rsi';card.append(advanced);choice.addEventListener('change',()=>{advanced.hidden=choice.value!=='builtin:ema-rsi'});
 const risk=document.createElement('details'),riskTitle=document.createElement('summary');riskTitle.textContent='Outros limites individuais deste par';risk.append(riskTitle);const riskGrid=document.createElement('div');riskGrid.className='asset-grid';
 for(const[title,name,value,min,max,step]of [['Máximo de entradas no ciclo','max_trades',asset.max_trades??10,1,500,1],['Máximo de perdas seguidas','max_consecutive_losses',asset.max_consecutive_losses??3,1,20,1],['Pagamento líquido mínimo (%)','min_payout',(asset.min_payout??.8)*100,10,200,1],['Intervalo entre entradas (segundos)','cooldown_seconds',asset.cooldown_seconds??60,0,86400,1]]){const f=field(title,name,'number',value);f.input.min=min;f.input.max=max;f.input.step=step;riskGrid.append(f.label)}
 const hours=field('Horas permitidas (Bahia, 0–23)','allowed_hours','text',(asset.allowed_hours??Array.from({length:24},(_,i)=>i)).join(','));riskGrid.append(hours.label);risk.append(riskGrid);
 const newsLabel=document.createElement('label');newsLabel.className='check';const news=document.createElement('input');news.type='checkbox';news.name='news_filter';news.checked=asset.news_filter??false;newsLabel.append(news,document.createTextNode('Usar bloqueio por calendário neste par'));risk.append(newsLabel);card.append(risk);
 const footer=document.createElement('div');footer.className='asset-footer';const enabled=document.createElement('input');enabled.name='enabled';enabled.type='checkbox';enabled.checked=asset.enabled??true;const enabledLabel=document.createElement('label');enabledLabel.className='check';enabledLabel.append(enabled,document.createTextNode('Analisar e operar este par'));
 const remove=document.createElement('button');remove.type='button';remove.className='secondary compact';remove.textContent='Remover par';remove.addEventListener('click',()=>{card.remove();draftChanged()});footer.append(enabledLabel,remove);card.append(footer);$('assetsEditor').append(card);
}
function updateOperationControls(s){
 $('operationFields').disabled=profile?.role!=='admin'||s.running||s.evaluating||s.unresolved>0||operationDraftMode!==s.mode||operationDraftAccount!==s.account;
 $('start').disabled=busy||s.running||s.evaluating||!s.connected||s.auth_expired||s.exposure.uncertain||operationsDirty||!s.operations.some(a=>a.enabled&&!a.cycle.stopped);
 $('connect').hidden=s.connected;$('connect').disabled=busy||s.running||s.evaluating||s.connected||!s.configured||s.reconnecting;$('stop').disabled=busy;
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
  $('analysisCount').textContent=s.operations.filter(a=>a.enabled&&!a.cycle.stopped).length+' / 5';$('openCount').textContent=s.exposure.count+' / '+s.config.max_open_trades;$('openStake').textContent=money(s.exposure.stake)+' / '+money(s.config.max_open_stake)+' '+(s.currency||'');$('analysisCards').replaceChildren();
  for(const a of s.operations){
   const card=document.createElement('article');card.className='analysis-card';const title=document.createElement('h3'),strategy=document.createElement('p'),reason=document.createElement('p'),time=document.createElement('small'),result=document.createElement('p');
   title.textContent=a.symbol+(a.enabled?'':' · desativado')+(a.cycle.stopped?' · parado':'');strategy.textContent=a.strategy.name+' · v'+a.strategy.version+' · entrada '+money(a.stake)+' · '+a.duration_minutes+' min';reason.textContent=a.analysis.reason||'Aguardando análise.';time.textContent=a.analysis.analyzed_at?'Última consulta: '+date(a.analysis.analyzed_at):'Ainda não analisado';result.textContent='Ciclo '+a.cycle.id+' · Resultado líquido: '+money(a.cycle.pnl)+' '+(s.currency||'')+' · Meta: '+money(a.profit_target)+' · Perda máxima: '+money(a.max_loss);result.className=a.cycle.pnl<0?'negative':'positive';
   card.append(title,strategy,reason,result);
   for(const[label,max,value]of [['Progresso até a meta de lucro',a.profit_target,Math.max(0,a.cycle.pnl)],['Prejuízo líquido do ciclo',a.max_loss,Math.max(0,-a.cycle.pnl)]]){const text=document.createElement('small'),progress=document.createElement('progress');text.textContent=label+': '+money(value)+' / '+money(max);progress.max=max;progress.value=Math.min(max,value);progress.setAttribute('aria-label',label);card.append(text,progress)}
   if(a.cycle.stopped){const stopped=document.createElement('p');stopped.className='notice';stopped.textContent=a.cycle.stop_reason+' Parado desde '+date(a.cycle.stopped_at)+'. Os outros pares seguem seus próprios limites.';card.append(stopped)}
   card.append(time);const controls=document.createElement('div');controls.className='actions';
   if(!a.cycle.stopped){const pause=document.createElement('button');pause.type='button';pause.className='secondary compact';pause.textContent='Parar este par';pause.addEventListener('click',async()=>{pause.disabled=true;try{await api('operations/'+encodeURIComponent(a.symbol)+'/pause?mode='+s.mode+'&account='+encodeURIComponent(s.account),'POST');toast('Novas entradas deste par interrompidas. Contratos abertos continuam.')}catch(err){toast(err.message)}finally{await refresh()}});controls.append(pause)}
   if(profile?.role==='admin'){const restart=document.createElement('button');restart.type='button';restart.className='secondary compact';restart.textContent='Novo ciclo';restart.disabled=s.evaluating||s.exposure.uncertain||a.cycle.open_count>0;restart.addEventListener('click',async()=>{const question='Iniciar novo ciclo de '+a.symbol+(s.mode==='real'?' com DINHEIRO REAL':'')+'? Os contadores deste par começam do zero. Meta '+money(a.profit_target)+', perda máxima '+money(a.max_loss)+'. '+(s.running?'O motor está ativo e o par poderá voltar a entrar.':'O motor continuará parado até você iniciá-lo.');if(!window.confirm(question))return;restart.disabled=true;try{await api('operations/'+encodeURIComponent(a.symbol)+'/restart?mode='+s.mode+'&account='+encodeURIComponent(s.account),'POST',{confirm_real:s.mode==='real'});toast('Novo ciclo criado. Histórico anterior preservado.')}catch(err){toast(err.message)}finally{await refresh()}});controls.append(restart)}
   card.append(controls);$('analysisCards').append(card);
  }
  if(!s.operations.length){const note=document.createElement('p');note.textContent='Cadastre pares e escolha uma estratégia para cada um.';$('analysisCards').append(note)}
  $('openRows').replaceChildren();for(const o of s.open_orders){const tr=document.createElement('tr');cell(tr,o.account+' · '+o.symbol);cell(tr,o.direction==='CALL'?'Alta':'Baixa');cell(tr,money(o.stake)+' '+o.currency);cell(tr,o.strategy_name+' · v'+o.strategy_version);cell(tr,o.contract_id||'Sem confirmação');cell(tr,o.status==='open'?'Aberta':o.status==='uncertain'?'Conferência necessária':'Confirmação pendente');$('openRows').append(tr)}$('noOpenOrders').hidden=!!s.open_orders.length;
 }
 if($('marketSymbol')){
  fillPairSelector('marketSymbol',s.operations,false);const a=s.operations.find(a=>a.symbol===$('marketSymbol').value),analysis=a?.analysis||{};$('chartTitle').textContent=a?a.symbol+' · 1 minuto':'Nenhum par cadastrado';line('chart',(analysis.candles||[]).map(c=>c.close));$('chartEmpty').hidden=!!analysis.candles?.length;$('signalText').textContent=a?a.strategy.name+' · '+(analysis.reason||'Aguardando análise'):'Configure os pares em Operações.';$('calendar').textContent=!a?.news_filter?'Filtro desativado.':s.calendar.error||(!s.calendar.configured?'Fonte não configurada.':s.calendar.events+' eventos.');
 }
 if($('backtestSymbol')){fillPairSelector('backtestSymbol',s.operations,true);renderBacktestChoice()}
}
$('marketSymbol')?.addEventListener('change',()=>{if(state)renderOperationalUI(state)});
$('backtestSymbol')?.addEventListener('change',renderBacktestChoice);
$('addAsset')?.addEventListener('click',()=>{if($('assetsEditor').children.length>=5)return;appendAsset();draftChanged()});
$('operationPlanForm')?.addEventListener('input',draftChanged);$('operationPlanForm')?.addEventListener('change',draftChanged);
$('operationPlanForm')?.addEventListener('submit',async e=>{
 e.preventDefault();const assets=[];for(const card of $('assetsEditor').children){const asset={};for(const el of card.querySelectorAll('[name]'))asset[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?Number(el.value):el.value;asset.allowed_hours=asset.allowed_hours.split(',').map(x=>Number(x.trim()));asset.min_payout/=100;assets.push(asset)}
 const button=e.target.querySelector('button[type=submit]');button.disabled=true;try{await api('operations?mode='+operationDraftMode+'&account='+encodeURIComponent(operationDraftAccount),'PUT',{assets});await loadOperationEditor();toast('Pares e estratégias salvos. Robô permanece parado.')}catch(err){toast(err.message)}finally{button.disabled=false;await refresh()}
});
$('loadCurrencySymbols')?.addEventListener('click',async e=>{
 e.target.disabled=true;
 try{
  const symbols=(await api('symbols')).filter(s=>!s.suspended&&(s.market==='forex'||s.symbol?.startsWith('frx')));
  $('currencyOptions').replaceChildren();for(const s of symbols)$('currencyOptions').append(new Option(s.name+' · '+s.symbol,s.symbol));
  const corrections=[];
  for(const input of $('assetsEditor').querySelectorAll('[name]')){
   if(input.name!=='symbol'||symbols.some(s=>s.symbol===input.value))continue;
   const alias=input.value.replace(/[^A-Za-z0-9_]/g,'').toLowerCase();if(!alias)continue;
   const matches=symbols.filter(s=>s.symbol.toLowerCase()===alias||s.symbol.replace(/^frx/,'').toLowerCase()===alias);
   if(matches.length===1){corrections.push(input.value+' → '+matches[0].symbol);input.value=matches[0].symbol}
  }
  if(corrections.length)draftChanged();
  toast(corrections.length?'Códigos oficiais encontrados: '+corrections.join(', ')+'. Salve o plano antes de iniciar.':'Pares carregados. Use o código oficial exibido, por exemplo frxEURUSD.');
 }catch(err){toast(err.message)}finally{e.target.disabled=false}
});
