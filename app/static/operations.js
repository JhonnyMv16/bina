"use strict";
let operationsDirty=false,operationDraftMode=null,operationDraftAccount='',operationChoices=[],operationSymbols=[],editingSymbol=null,editingKey='';
const pairRequests=new Set();
let assetEditorLoading=false;
let currencyRevision=0,currencyCatalogKey='';
function populateSymbols(select,current=''){
 select.replaceChildren();select.append(new Option('Escolha uma moeda',''));
 for(const item of operationSymbols)select.append(new Option((item.name||item.symbol)+(item.open===false?' · fechado':''),item.symbol));
 if(current&&!operationSymbols.some(s=>s.symbol===current))select.append(new Option(current+' · fora do catálogo',current));select.value=current;
}
function providerName(c){return fleet.providers?.find(p=>p.id===c.provider)?.name||(c.provider==='deriv'?'Deriv':c.provider||'Corretora')}
function accountLabel(c){return providerName(c)+' · '+(c.mode==='real'?'Real':'Demo')+' · '+c.account+' · '+(c.currency||'moeda a consultar')}
function fillAccountSelect(id,blank=false){
 const select=$(id);if(!select)return;const value=select.value;select.replaceChildren();
 if(blank)select.append(new Option('Escolha onde operar',''));
 for(const c of fleet.accounts)select.append(new Option(accountLabel(c),c.key));
 if(fleet.accounts.some(c=>c.key===value))select.value=value;else if(blank)select.value='';
}
async function loadCurrencies(key=draftAccount()?.key||viewKey){
 const revision=++currencyRevision;currencyCatalogKey='';operationSymbols=[];
 try{const symbols=await api('symbols'+(key?'?account_key='+encodeURIComponent(key):''));if(revision!==currencyRevision)return;operationSymbols=symbols.filter(s=>!s.suspended);currencyCatalogKey=key;const closed=operationSymbols.filter(s=>s.open===false).length;if($('currencyLoadNote'))$('currencyLoadNote').textContent=operationSymbols.length+' ativos no catálogo'+(closed?' · '+closed+' fechados agora. O BINA aguarda a abertura antes de operar.':'. Contratos dependem da conta.');}
 catch(err){operationSymbols=[];if($('currencyLoadNote'))$('currencyLoadNote').textContent='Catálogo indisponível. Recarregue para tentar novamente.';toast(err.message)}
 const select=$('assetsEditor')?.querySelector('select');if(select)populateSymbols(select,select.value);updateOperationControls();
}
async function loadOperationEditor(){
 operationChoices=profile.role==='admin'?(await api('strategies')).items:fleet.accounts.flatMap(c=>c.operations.map(a=>a.strategy));
 await loadCurrencies();fillAccountSelect('assetAccount',true);fillAccountSelect('resumeAccount');
}
function draftAccount(){return fleet.accounts.find(c=>c.key===$('assetAccount')?.value)}
async function openAssetEditor(asset=null,account=null){
 if(assetEditorLoading)return;assetEditorLoading=true;
 try{if(profile.role==='admin')operationChoices=(await api('strategies')).items;
 clearFormError('assetError',$('operationPlanForm'));editingSymbol=asset?.symbol||null;editingKey=account?.key||'';
 $('assetEditorTitle').textContent=asset?'Editar operação':'Nova operação';$('saveAsset').textContent=asset?'Salvar alterações':'Adicionar operação';
 fillAccountSelect('assetAccount',true);$('assetAccount').value=editingKey;$('assetAccount').disabled=!!asset;
 $('assetsEditor').replaceChildren();appendAsset(asset||{});operationsDirty=false;updateDraftNote();$('assetDialog').showModal();if(account)loadCurrencies(account.key);
 }catch(err){toast(err.message)}finally{assetEditorLoading=false}
}
function updateDraftNote(){
 if(!$('assetsEditor'))return;const c=draftAccount();operationDraftMode=c?.mode;operationDraftAccount=c?.account||'';
 if($('assetBudgetHint'))$('assetBudgetHint').textContent=c?'Limite total aguardando resultado: '+money(c.config.max_open_stake)+' '+(c.currency||'')+' e '+c.config.max_open_trades+' entradas. Entrada e perda máxima são individuais. A meta não aumenta a capacidade.':'Escolha uma conta para consultar sua capacidade.';
 updateOperationControls();
}
function updateOperationControls(){
 if(!$('operationFields'))return;const c=draftAccount(),target=c?.operations.find(a=>a.symbol===editingSymbol);
 $('operationFields').disabled=profile?.role!=='admin';
 $('saveAsset').disabled=!c||(!editingSymbol&&currencyCatalogKey!==c.key)||c.evaluating||c.exposure.uncertain||!!target?.active||!!target?.cycle.open_count||(!editingSymbol&&c.operations.length>=fleet.max_assets);
}
const selectedOperations=new Set();let bulkStarting=false;
function draftChanged(){operationsDirty=true;updateDraftNote()}
function appendAsset(asset={}){
 const card=document.createElement('article');card.className='asset-config';const grid=document.createElement('div');grid.className='asset-grid';
 function field(title,name,type,value){const label=document.createElement('label');label.textContent=title;const input=document.createElement('input');input.name=name;input.type=type;input.value=value;input.required=true;label.append(input);return{label,input}}
 const symbolLabel=document.createElement('label');symbolLabel.textContent='Moeda na corretora';const symbolSelect=document.createElement('select');symbolSelect.name='symbol';symbolSelect.required=true;populateSymbols(symbolSelect,asset.symbol||'');symbolSelect.disabled=!!editingSymbol;symbolLabel.append(symbolSelect);grid.append(symbolLabel);
 const label=document.createElement('label');label.textContent='Estratégia deste par';const choice=document.createElement('select');choice.name='strategy_id';choice.required=true;choice.append(new Option('Escolha uma estratégia',''));for(const item of operationChoices.filter(i=>!i.hidden||(editingSymbol&&i.id===asset.strategy_id)))choice.append(new Option(item.name+' · v'+item.version+(item.hidden?' · oculta, já vinculada':''),item.id));choice.value=asset.strategy_id||'';label.append(choice);grid.append(label);
 const aiHint=document.createElement('p');aiHint.className='subtle';aiHint.id='assetAIHint';choice.setAttribute('aria-describedby',aiHint.id);
 function updateAIHint(){const selected=operationChoices.find(i=>i.id===choice.value);aiHint.hidden=selected?.format!=='ai';if(aiHint.hidden)return;const configured=selected.provider_name||selected.provider||'o provedor salvo';aiHint.replaceChildren(document.createTextNode('Usa '+configured+' configurado em Inteligência artificial. '+(selected.enabled&&selected.key_configured?'':'Salve a chave e habilite a IA antes de iniciar. ')));const link=document.createElement('a');link.href='/ai';link.textContent='Configurar IA';aiHint.append(link);}
 choice.addEventListener('change',updateAIHint);updateAIHint();

 const stake=field('Valor por entrada','stake','number',asset.stake??1);stake.input.min='.35';stake.input.max='100';stake.input.step='.01';grid.append(stake.label);
 const duration=field('Vencimento (minutos)','duration_minutes','number',asset.duration_minutes??15);duration.input.min='1';duration.input.max='60';grid.append(duration.label);
 const target=field('Meta de lucro deste par','profit_target','number',asset.profit_target??5);target.input.min='.01';target.input.max='10000';target.input.step='.01';grid.append(target.label);
 const loss=field('Perda máxima líquida deste par','max_loss','number',asset.max_loss??5);loss.input.min='.35';loss.input.max='10000';loss.input.step='.01';grid.append(loss.label);card.append(grid,aiHint);
 const mg=document.createElement('details'),mgTitle=document.createElement('summary');mgTitle.textContent='Martingale após perda · opcional';mg.append(mgTitle);const mgLabel=document.createElement('label');mgLabel.className='check';const mgEnabled=document.createElement('input');mgEnabled.type='checkbox';mgEnabled.name='martingale_enabled';mgEnabled.checked=asset.martingale_enabled??false;mgLabel.append(mgEnabled,document.createTextNode('Ativar aumento da entrada após perda'));mg.append(mgLabel);
 const multiplier=field('Multiplicador','martingale_multiplier','number',asset.martingale_multiplier??2),steps=field('Máximo de níveis','martingale_steps','number',asset.martingale_steps??2);multiplier.input.min='1.01';multiplier.input.max='5';multiplier.input.step='.01';steps.input.min='1';steps.input.max='5';const mgGrid=document.createElement('div');mgGrid.className='asset-grid';mgGrid.append(multiplier.label,steps.label);const mgNote=document.createElement('p');mgNote.className='subtle';mg.append(mgGrid,mgNote);function mgPreview(){mgGrid.hidden=!mgEnabled.checked;mgNote.textContent=mgEnabled.checked?'Sequência: '+Array.from({length:Math.min(5,Number(steps.input.value))+1},(_,i)=>money(Number(stake.input.value)*Number(multiplier.input.value)**i)).join(' → ')+'. Após o último nível, mantém o valor. Ganho ou empate reinicia. Não garante recuperação; os limites continuam bloqueando entradas.':'Desativado: todas as entradas usam o valor base.'}for(const el of [mgEnabled,multiplier.input,steps.input,stake.input])el.addEventListener('input',mgPreview);mgPreview();card.append(mg);

 const advanced=document.createElement('details'),summary=document.createElement('summary');summary.textContent='Ajustes da estratégia EMA integrada';advanced.append(summary);const fast=field('EMA rápida','fast','number',asset.fast??9),slow=field('EMA lenta','slow','number',asset.slow??21);fast.input.min='2';fast.input.max='50';slow.input.min='3';slow.input.max='100';advanced.append(fast.label,slow.label);advanced.hidden=choice.value!=='builtin:ema-rsi';choice.addEventListener('change',()=>{advanced.hidden=choice.value!=='builtin:ema-rsi'});
 const risk=document.createElement('details'),riskTitle=document.createElement('summary');riskTitle.textContent='Configurações avançadas';risk.append(riskTitle);const riskGrid=document.createElement('div');riskGrid.className='asset-grid';
 for(const[title,name,value,min,max,step]of [['Máximo de entradas no ciclo','max_trades',asset.max_trades??10,1,500,1],['Máximo de perdas seguidas','max_consecutive_losses',asset.max_consecutive_losses??3,1,20,1],['Pagamento líquido mínimo (%)','min_payout',(asset.min_payout??.8)*100,10,200,1],['Intervalo entre entradas (segundos)','cooldown_seconds',asset.cooldown_seconds??60,0,86400,1]]){const f=field(title,name,'number',value);f.input.min=min;f.input.max=max;f.input.step=step;riskGrid.append(f.label)}
 const hours=field('Horas permitidas (Bahia, 0–23)','allowed_hours','text',(asset.allowed_hours??Array.from({length:24},(_,i)=>i)).join(','));riskGrid.append(hours.label);risk.append(advanced,riskGrid);
 const newsLabel=document.createElement('label');newsLabel.className='check';const news=document.createElement('input');news.type='checkbox';news.name='news_filter';news.checked=asset.news_filter??false;newsLabel.append(news,document.createTextNode('Usar bloqueio por calendário neste par'));risk.append(newsLabel);card.append(risk);
 const footer=document.createElement('div');footer.className='asset-footer';const enabled=document.createElement('input');enabled.name='enabled';enabled.type='checkbox';enabled.checked=asset.enabled??true;const enabledLabel=document.createElement('label');enabledLabel.className='check';enabledLabel.append(enabled,document.createTextNode('Habilitado para início manual'));
 footer.append(enabledLabel);risk.append(footer);$('assetsEditor').append(card);
}
function fillPairSelector(id,assets,placeholder){
 const select=$(id),current=select.value,signature=JSON.stringify(assets.map(a=>[a.symbol,a.strategy_id,a.strategy.version]));if(select.dataset.signature===signature)return;
 select.dataset.signature=signature;select.replaceChildren();if(placeholder)select.append(new Option('Selecione um par cadastrado',''));for(const a of assets)select.append(new Option(a.symbol+' · '+a.strategy.name+' v'+a.strategy.version,a.symbol));select.value=assets.some(a=>a.symbol===current)?current:placeholder?'':assets[0]?.symbol||'';
}
function renderBacktestChoice(){const a=state?.operations.find(a=>a.symbol===$('backtestSymbol').value);$('selectedStrategy').textContent=a?a.symbol+' → '+a.strategy.name+' · v'+a.strategy.version+' · entrada '+money(a.stake)+' · '+a.duration_minutes+' min':'Escolha o par cujas regras serão avaliadas. Cadastre pares em Operações.'}

function operationPath(symbol,action,c){return 'operations/'+encodeURIComponent(symbol)+'/'+action+'?mode='+c.mode+'&account='+encodeURIComponent(c.account)+'&account_key='+c.key}
async function pairAction(a,action,c){
 const key=c.key+':'+a.symbol;if(pairRequests.has(key))return;
 if(action==='start'&&c.mode==='real'&&!window.confirm('Iniciar '+a.symbol+' na conta REAL '+c.account+'? Entrada '+money(a.stake)+', meta '+money(a.profit_target)+', perda máxima '+money(a.max_loss)+'. Estratégia experimental.'+(c.reconnection?.auto_resume?' Pode retomar após reconexão temporária.':'')))return;
 if(action==='restart'&&!window.confirm('Criar novo ciclo de '+a.symbol+' na conta '+c.account+(c.mode==='real'?' REAL':' demo')+'? Preserva o histórico e zera os contadores deste par.'))return;
 pairRequests.add(key);
 try{if(action==='restart')await api(operationPath(a.symbol,'stop',c),'POST');await api(operationPath(a.symbol,action,c),'POST',action==='start'||action==='restart'?{confirm_real:c.mode==='real'}:undefined);toast(action==='start'?'Análise iniciada.':action==='stop'?'Análise parada. Contratos existentes continuam.':'Novo ciclo criado. Use Iniciar para analisar.');}
 catch(err){toast(err.message)}finally{pairRequests.delete(key);await refresh()}
}
function renderSavedOperations(){
 const host=$('analysisCards'),expanded=new Map([...host.querySelectorAll('.operation-row')].map(row=>[row.dataset.operationKey,{menu:!!row.querySelector('.row-menu')?.open,detail:!!row.querySelector('.operation-detail')?.open}]));host.replaceChildren();let count=0;
 const query=($('operationSearch')?.value||'').toLowerCase();
 for(const c of fleet.accounts)for(const a of c.operations){
  const name=operationSymbols.find(i=>i.symbol===a.symbol)?.name||a.symbol;
  if(!(name+' '+a.symbol+' '+c.account+' '+c.mode).toLowerCase().includes(query))continue;count++;
  const row=document.createElement('article');row.className='operation-row';row.dataset.operationKey=c.key+':'+a.symbol;const previous=expanded.get(row.dataset.operationKey);
  const primary=document.createElement('div');primary.className='operation-identity';
  const icon=document.createElement('span');icon.className='asset-avatar';icon.textContent=name.replace('/','').slice(0,2);
  const titles=document.createElement('div'),title=document.createElement('strong'),info=document.createElement('small');title.textContent=name;info.textContent=(c.mode==='real'?'Real':'Demo')+' · '+c.account;info.className=c.mode==='real'?'account-real':'';titles.append(title,info);const select=document.createElement('input');select.type='checkbox';select.className='operation-select';select.setAttribute('aria-label','Selecionar '+name+' na conta '+c.account);select.checked=selectedOperations.has(row.dataset.operationKey);select.addEventListener('change',()=>{if(select.checked)selectedOperations.add(row.dataset.operationKey);else selectedOperations.delete(row.dataset.operationKey);updateBulkCount()});primary.append(select,icon,titles);
  const strategy=document.createElement('div');strategy.className='operation-strategy';const strategyName=document.createElement('strong'),terms=document.createElement('small');strategyName.textContent=a.strategy.name;terms.textContent=money(a.stake)+' '+(c.currency||'')+' / entrada · '+a.duration_minutes+' min';if(a.martingale_enabled)terms.textContent+=' · MG '+(a.cycle.martingale_step??0)+' · próxima '+money(a.cycle.next_stake??a.stake);strategy.append(strategyName,terms);
  const result=document.createElement('div');result.className='operation-result';const pnl=document.createElement('strong'),progress=document.createElement('small'),display=a.history?.cleared?a.history:a.cycle;pnl.textContent=(display.pnl>0?'+':'')+money(display.pnl)+' '+(c.currency||'');pnl.className=display.pnl<0?'negative':'positive';progress.textContent=display.trades+(a.history?.cleared?' no histórico · meta ':' entradas · meta ')+money(a.profit_target);result.append(pnl,progress);
  const status=document.createElement('span');status.className='pill '+(a.active&&a.analysis.market_closed?'status-warning':a.active?'status-active':a.cycle.stopped?'status-warning':'');status.textContent=a.active&&a.analysis.market_closed?({suspended:'Mercado suspenso',closed:'Mercado fechado'}[a.analysis.market_state]||'Aguardando mercado'):a.active?'Analisando':a.cycle.stopped?'Limite atingido':'Parada';
  const controls=document.createElement('div');controls.className='operation-controls';
  const pending=pairRequests.has(c.key+':'+a.symbol),blocked=c.evaluating||c.exposure.uncertain||pending;
  const start=document.createElement('button');start.type='button';start.className=a.active?'secondary compact':'compact';start.textContent=a.active?'Pausar':'Iniciar';start.dataset.action=a.active?'stop':'start';start.disabled=pending||(!a.active&&(blocked||a.cycle.stopped||!a.enabled||!c.configured||c.auth_expired));start.addEventListener('click',()=>pairAction(a,a.active?'stop':'start',c));controls.append(start);
  const menu=document.createElement('details');menu.className='row-menu';menu.open=!!previous?.menu;const summary=document.createElement('summary');summary.textContent='•••';summary.setAttribute('aria-label','Opções de '+name+' na conta '+c.account);menu.append(summary);const options=document.createElement('div');options.className='row-menu-options';
  function item(text,action,disabled,fn){const b=document.createElement('button');b.type='button';b.textContent=text;b.dataset.action=action;b.disabled=!!disabled;b.addEventListener('click',async()=>{menu.open=false;await fn()});options.append(b)}
  if(profile.role==='admin'){
   item(a.active?'Pausar e editar':'Editar','edit',blocked||a.cycle.open_count,async()=>{
    try{if(a.active)await api(operationPath(a.symbol,'stop',c),'POST');await refresh();const account=fleet.accounts.find(x=>x.key===c.key),asset=account.operations.find(x=>x.symbol===a.symbol);if(asset.cycle.open_count)throw Error('Aguarde o contrato desta moeda liquidar.');openAssetEditor(asset,account)}catch(err){toast(err.message)}
   });
   if(a.cycle.stopped)item('Novo ciclo','restart',blocked||a.cycle.open_count,()=>pairAction(a,'restart',c));
   item('Limpar histórico do par','clear-history',false,async()=>{if(!window.confirm('Limpar o histórico exibido de '+name+'? Metas, limites e contratos pendentes serão preservados.'))return;try{const result=await api('history/clear?account_key='+encodeURIComponent(c.key)+'&symbol='+encodeURIComponent(a.symbol),'POST');if(result.history)a.history=result.history;renderSavedOperations();toast(result.cleared?result.cleared+' registro(s) removido(s) do histórico exibido. Limites do ciclo preservados.':'Nenhum registro finalizado para limpar. Contratos pendentes continuam visíveis.');await refresh()}catch(err){toast(err.message)}});
   item('Remover','remove',blocked||a.active||a.cycle.open_count,async()=>{if(!window.confirm('Remover '+name+' da conta '+c.account+'? O histórico será preservado.'))return;try{await api('operations/asset/'+encodeURIComponent(a.symbol)+'?mode='+c.mode+'&account='+encodeURIComponent(c.account)+'&account_key='+c.key,'DELETE');await refresh()}catch(err){toast(err.message)}});
  }
  const detail=document.createElement('details');detail.className='operation-detail';detail.open=!!previous?.detail;const detailTitle=document.createElement('summary');detailTitle.textContent=a.cycle.stopped?a.cycle.stop_reason:a.analysis.reason||'Aguardando início';detail.append(detailTitle);const notes=document.createElement('p');notes.textContent='Limites do ciclo (preservados após limpar histórico): '+a.cycle.wins+' ganhos, '+a.cycle.losses+' perdas. Perda máxima: '+money(a.max_loss)+'. Meta: '+money(a.profit_target)+'. '+(a.analysis.ai_reason||'');detail.append(notes);
  if(a.analysis.consensus){const result=a.analysis.consensus;const summary=document.createElement('p');summary.textContent='Consenso: '+result.call_count+' altas · '+result.put_count+' baixas · mínimo '+result.quorum+' votos. Concordância não é probabilidade de acerto.';detail.append(summary);const votes=document.createElement('details'),title=document.createElement('summary'),list=document.createElement('ul');title.textContent='Conferir votos das regras';list.className='consensus-votes';for(const vote of result.votes){const item=document.createElement('li');item.textContent=(vote.name||vote.rule)+' · '+(vote.direction==='CALL'?'Alta':vote.direction==='PUT'?'Baixa':'Aguardar')+(vote.note?' · '+vote.note:'');list.append(item)}votes.append(title,list);detail.append(votes)}
  const refusal=c.rejections?.find(r=>r.symbol===a.symbol);if(refusal){const note=document.createElement('p');note.className='negative';note.textContent='Última recusa · '+date(refusal.created)+' · '+refusal.reason;detail.append(note)}
  if(options.children.length){menu.append(options);controls.append(menu)}
  row.append(primary,strategy,result,status,controls,detail);host.append(row);
 }
 updateBulkCount();
 if(!count){const empty=document.createElement('div');empty.className='empty-state';const title=document.createElement('h3'),note=document.createElement('p');title.textContent=query?'Nenhuma operação encontrada':'Seu centro de operações está pronto';note.textContent=fleet.accounts.length?'Adicione uma moeda, escolha a conta e a estratégia. Você inicia quando quiser.':'Conecte uma conta em Multicontas para cadastrar sua primeira operação.';empty.append(title,note);host.append(empty)}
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
  const rows=fleet.accounts.flatMap(c=>c.operations),orders=[...fleet.accounts.flatMap(c=>c.open_orders),...(fleet.orphan_orders||[])],rejections=fleet.accounts.flatMap(c=>c.rejections||[]).sort((a,b)=>b.created-a.created).slice(0,50);
  $('orphanNotice').hidden=!fleet.orphan_orders?.length;$('orphanNotice').textContent='Há contratos sem conta vinculada. Restaure a autorização da conta original em Multicontas para conferir. Novas entradas bloqueadas.';
  $('operationTotal').textContent=rows.length;const analyzing=rows.filter(a=>a.active&&!a.analysis.market_closed).length,waiting=rows.filter(a=>a.active&&a.analysis.market_closed).length;$('analysisCount').textContent=analyzing+' analisando'+(waiting?' · '+waiting+' aguardando mercado':'');$('activeTotal').textContent=analyzing;$('openCount').textContent=orders.length;$('rejectedTotal').textContent=rejections.length;
  renderSavedOperations();updateOperationControls();$('openRows').replaceChildren();
  for(const o of orders){const tr=document.createElement('tr');cell(tr,o.account+' · '+o.symbol);cell(tr,o.direction==='CALL'?'Alta':'Baixa');cell(tr,money(o.stake)+' '+o.currency);cell(tr,o.strategy_name);cell(tr,o.contract_id||'Sem confirmação');cell(tr,o.status==='open'?'Aberta':'Conferência necessária');const timer=document.createElement('td');timer.append(window.contractCountdown.node(o.timing));tr.append(timer);$('openRows').append(tr)}$('noOpenOrders').hidden=!!orders.length;
  const signature=orders.map(o=>o.id+':'+o.contract_id).join(',');if($('openContracts')&&orders.length&&$('openContracts').dataset.orders!==signature)$('openContracts').open=true;if($('openContracts'))$('openContracts').dataset.orders=signature;window.contractCountdown.tick();
  $('rejectionList').replaceChildren();for(const r of rejections){const p=document.createElement('p');p.className='rejection-event';p.textContent=date(r.created)+' · '+r.account+' · '+r.symbol+' · '+(r.stage==='proposal'?'Proposta':'Compra')+' · '+r.reason;$('rejectionList').append(p)}
  if(!rejections.length)$('rejectionList').textContent='Nenhum sinal recusado registrado nesta versão.';
  const c=fleet.accounts.find(x=>x.key===$('resumeAccount').value);if(c&&$('reconnectionForm').dataset.dirty!=='true')$('autoResume').checked=c.reconnection.auto_resume;
 }
 if($('marketSymbol')){fillPairSelector('marketSymbol',s.operations,false);const a=s.operations.find(a=>a.symbol===$('marketSymbol').value),analysis=a?.analysis||{};$('chartTitle').textContent=a?a.symbol+' · '+((analysis.timeframe_seconds||60)>=3600?(analysis.timeframe_seconds/3600)+' h':((analysis.timeframe_seconds||60)/60)+' min'):'Nenhum par cadastrado';drawMarketChart(analysis);$('chartEmpty').hidden=!!analysis.candles?.length;$('signalText').textContent=a?a.strategy.name+' · '+(analysis.reason||'Aguardando análise'):'Configure os pares em Operações.';$('calendarFilter').textContent=a?.news_filter?'Filtro de notícias deste par ativado.':'Filtro de notícias deste par desativado.';}
 if($('backtestSymbol')){fillPairSelector('backtestSymbol',s.operations,true);renderBacktestChoice()}
}
$('marketSymbol')?.addEventListener('change',()=>{if(state)renderOperationalUI(state)});$('backtestSymbol')?.addEventListener('change',renderBacktestChoice);
$('addAsset')?.addEventListener('click',()=>openAssetEditor());
function closeAsset(){if(!operationsDirty||window.confirm('Descartar as alterações não salvas?')){$('assetDialog').close();operationsDirty=false}}
$('closeAsset')?.addEventListener('click',closeAsset);$('cancelAsset')?.addEventListener('click',closeAsset);
$('assetDialog')?.addEventListener('cancel',e=>{e.preventDefault();closeAsset()});
$('operationPlanForm')?.addEventListener('input',draftChanged);$('operationPlanForm')?.addEventListener('change',draftChanged);
$('operationPlanForm')?.addEventListener('submit',async e=>{
 e.preventDefault();const c=draftAccount();if(!c)return;const asset={};for(const el of $('assetsEditor').querySelectorAll('[name]'))asset[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?Number(el.value):el.value;
 asset.allowed_hours=asset.allowed_hours.split(',').map(x=>Number(x.trim()));asset.min_payout/=100;
 const path='operations/asset'+(editingSymbol?'/'+encodeURIComponent(editingSymbol):'')+'?mode='+c.mode+'&account='+encodeURIComponent(c.account)+'&account_key='+c.key;
 $('saveAsset').disabled=true;clearFormError('assetError',e.target);
 try{await api(path,editingSymbol?'PUT':'POST',asset);operationsDirty=false;$('assetsEditor').replaceChildren();$('assetDialog').close();await refresh();toast('Operação salva. Use Iniciar na moeda desejada.')}catch(err){showFormError('assetError',err,e.target)}finally{updateOperationControls()}
});
$('loadCurrencySymbols')?.addEventListener('click',loadCurrencies);$('operationSearch')?.addEventListener('input',renderSavedOperations);
$('resumeAccount')?.addEventListener('change',()=>{$('reconnectionForm').dataset.dirty='false';if(state)renderOperationalUI(state)});
$('reconnectionForm')?.addEventListener('change',()=>{$('reconnectionForm').dataset.dirty='true'});
$('reconnectionForm')?.addEventListener('submit',async e=>{e.preventDefault();const c=fleet.accounts.find(x=>x.key===$('resumeAccount').value);if(!c)return;try{await api('reconnection?account_key='+c.key,'PUT',{auto_resume:$('autoResume').checked});$('reconnectionForm').dataset.dirty='false';toast('Preferência salva.');await refresh()}catch(err){toast(err.message)}});

$('assetAccount')?.addEventListener('change',()=>{currencyCatalogKey='';operationSymbols=[];const select=$('assetsEditor')?.querySelector('select');if(select)populateSymbols(select);updateOperationControls();if(draftAccount())loadCurrencies(draftAccount().key)});

function updateBulkCount(){const valid=new Set(fleet.accounts.flatMap(c=>c.operations.map(a=>c.key+':'+a.symbol)));for(const key of selectedOperations)if(!valid.has(key))selectedOperations.delete(key);if($('deleteOperations'))$('deleteOperations').disabled=!selectedOperations.size;if($('bulkCount'))$('bulkCount').textContent=selectedOperations.size+' selecionadas';}
$('selectOperations')?.addEventListener('change',e=>{for(const row of document.querySelectorAll('.operation-row')){if(e.target.checked)selectedOperations.add(row.dataset.operationKey);else selectedOperations.delete(row.dataset.operationKey)}renderSavedOperations()});
async function bulkAction(action){
 if(action==='start'&&bulkStarting)return;
 const onlySelected=action==='delete'||$('bulkScope').value==='selected',targets=fleet.accounts.flatMap(c=>c.operations.filter(a=>!onlySelected||selectedOperations.has(c.key+':'+a.symbol)).map(a=>({account_key:c.key,mode:c.mode,account:c.account,symbol:a.symbol})));
 if(!targets.length){toast('Selecione pelo menos uma operação.');return}
 if(action==='delete'&&!window.confirm('Remover '+targets.length+' operação(ões) selecionada(s)? O histórico será preservado. Operações ativas ou com contratos pendentes não serão removidas.'))return;
 const real=targets.some(t=>t.mode==='real');if(action==='start'&&real&&!window.confirm('Iniciar as operações selecionadas, incluindo contas REAIS? Cada moeda mantém seus valores, martingale e limites.'))return;
 if(action==='start'){bulkStarting=true;$('startOperations').disabled=true}
 try{const result=await api('operations/batch','POST',{action,targets,confirm_real:real});$('bulkResult').textContent=result.succeeded+' operação(ões) '+(action==='start'?'iniciada(s)':action==='delete'?'removida(s)':'parada(s)')+'. '+result.results.filter(r=>!r.ok).map(r=>r.symbol+': '+r.message).join(' · ');toast(result.failed?'Algumas operações foram bloqueadas. Confira o resumo.':'Comando concluído.');}
 catch(err){$('bulkResult').textContent=err.message}finally{if(action==='start'){bulkStarting=false;$('startOperations').disabled=false}await refresh()}
}
$('startOperations')?.addEventListener('click',()=>bulkAction('start'));$('stopOperations')?.addEventListener('click',()=>bulkAction('stop'));

$('deleteOperations')?.addEventListener('click',()=>bulkAction('delete'));
