'use strict';
(()=>{
 if(!document.getElementById('performancePage'))return;
 let data=null,loading=false,acting=false,lastSignature='',lastLoad=0,limit=25,detailGeneration=0;
 const selected=new Set(),el=id=>document.getElementById(id);
 const signature=()=>JSON.stringify([viewKey,el('performanceDays').value,el('performanceMinimum').value,el('performanceCurrency').value]);
 const pct=n=>n==null?'—':money(n)+'%',cash=n=>money(n)+(data?.currency?' '+data.currency:'');
 const stamp=n=>new Date(n*1000).toLocaleString('pt-BR',{timeZone:'America/Bahia',day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'});
 const kind=g=>g.format==='consensus'?(g.engine_revision==='upstream-a3c79c4'?'Consenso original':g.engine_revision==='1.0.0'?'Consenso adaptado':'Consenso'):{python:'Script Python',json:'Script JSON',ai:'Inteligência artificial',builtin:'Integrada',historical:'Versão histórica'}[g.format]||'Estratégia';
 function clearVisual(){
  for(const id of ['performanceNet','performanceOutcomes','performanceROI','performanceDrawdown','performanceBestValue','performanceWorstValue'])el(id).textContent='—';
  for(const id of ['performanceTrades','performanceTies','performanceStake','performanceOpen','performanceSample','performanceBestNote','performanceWorstNote'])el(id).textContent='';
  el('performanceBestName').textContent=el('performanceWorstName').textContent='Aguardando resultados';el('performanceRows').replaceChildren();line('performanceEquity',[]);
 }
 function node(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n}
 function button(text,fn,cls='text-link'){const b=node('button',text,cls);b.type='button';b.onclick=fn;return b}
 function tone(n){return n<0?'negative':n>0?'positive':''}
 function current(){return data&&!loading&&signature()===lastSignature&&data.account_key===viewKey}
 function actionControls(){
  el('performancePauseSelected').disabled=acting||!current()||!data.pause_available||!data.strategies.some(g=>selected.has(g.key)&&g.active_count);
  const threshold=Number(el('performanceLossLimit').value);
  el('performancePauseLosses').disabled=acting||!current()||!data.pause_available||!Number.isFinite(threshold)||threshold<=0||!data.strategies.some(g=>g.eligible&&g.pnl<=-threshold&&g.active_count);
  el('performanceRefresh').disabled=loading||acting;
 }
 function leader(prefix,key){
  const g=data.strategies.find(g=>g.key===key);el(prefix+'Name').textContent=g?g.name:'Sem resultado com amostra suficiente';
  el(prefix+'Value').textContent=g?cash(g.pnl):'—';
  el(prefix+'Note').textContent=g?`${g.trades} entradas · ROI ${pct(g.roi)} · ${g.by_symbol.length} moedas`:`Mínimo de ${data.min_trades} entradas e resultado ${prefix.includes('Best')?'positivo':'negativo'}.`;
 }
 function filtered(){
  const q=el('performanceSearch').value.toLocaleLowerCase('pt-BR'),filter=el('performanceFilter').value;
  const rows=data.strategies.filter(g=>(g.name+' '+kind(g)+' '+g.by_symbol.map(p=>p.symbol).join(' ')).toLocaleLowerCase('pt-BR').includes(q)).filter(g=>filter==='all'||filter==='profit'&&g.pnl>0||filter==='loss'&&g.pnl<0||filter==='small'&&!g.eligible||filter==='active'&&g.active_count>0);
  const sort=el('performanceSort').value;rows.sort((a,b)=>(sort==='worst'?a.pnl-b.pnl:sort==='roi'?(b.roi??-Infinity)-(a.roi??-Infinity):sort==='trades'?b.trades-a.trades:b.pnl-a.pnl)||b.trades-a.trades||a.name.localeCompare(b.name));return rows;
 }
 function drawRows(){
  if(!data)return;const host=el('performanceRows');host.replaceChildren();const all=filtered(),rows=all.slice(0,limit);let rank=0;
  for(const g of rows){
   const tr=node('tr'),check=node('input');check.type='checkbox';check.setAttribute('aria-label','Selecionar '+g.name+' '+g.sha256.slice(0,8));check.checked=selected.has(g.key);check.disabled=!g.active_count||!data.pause_available||acting||loading;
   check.onchange=()=>{if(check.checked)selected.add(g.key);else selected.delete(g.key);actionControls();selectAllState(rows)};const td=node('td');td.append(check);tr.append(td);
   const name=node('td'),title=node('strong',g.name),sub=node('small',`${g.eligible?'#'+(++rank):'Amostra pequena'} · ${kind(g)} · v${g.version} · ${g.sha256.slice(0,8)}`);name.append(title,sub);tr.append(name);
   const entries=node('td');entries.append(node('strong',String(g.trades)),node('small',pct(g.win_rate)+' de acerto'));tr.append(entries);
   cell(tr,cash(g.pnl),tone(g.pnl));cell(tr,pct(g.roi),tone(g.roi));cell(tr,g.active_count+' / '+g.linked_count);
   const actions=node('td');actions.append(button('Ver detalhes',()=>showDetails(g)));tr.append(actions);host.append(tr);
  }
  el('performanceEmpty').hidden=!!rows.length;el('performanceMore').hidden=limit>=all.length;selectAllState(rows);actionControls();
 }
 function selectAllState(rows){const selectable=rows.filter(g=>g.active_count&&data.pause_available);const count=selectable.filter(g=>selected.has(g.key)).length;el('performanceSelectAll').disabled=!selectable.length||loading||acting;el('performanceSelectAll').checked=!!selectable.length&&count===selectable.length;el('performanceSelectAll').indeterminate=count>0&&count<selectable.length}
 function draw(){
  const s=data.summary;el('performanceNet').textContent=cash(s.pnl);el('performanceNet').className=tone(s.pnl);el('performanceTrades').textContent=s.trades+' entradas liquidadas';
  el('performanceOutcomes').textContent=s.wins+' / '+s.losses;el('performanceTies').textContent=s.ties+' empates · acerto '+pct(s.win_rate);
  el('performanceROI').textContent=pct(s.roi);el('performanceROI').className=tone(s.roi);el('performanceStake').textContent=cash(s.staked)+' apostados';
  el('performanceDrawdown').textContent=cash(s.max_drawdown);el('performanceOpen').textContent=s.open_count+' aguardando resultado'+(s.uncertain_count?' · '+s.uncertain_count+' sem confirmação':'');
  leader('performanceBest',data.best);leader('performanceWorst',data.worst);
  el('performanceSample').textContent=`${data.strategies.length} versões · ${data.small_sample_count||0} com menos de ${data.min_trades} entradas. Ranking por lucro líquido; consulte o ROI para comparar valores de aposta diferentes.`;
  el('performanceMethod').textContent=data.note;line('performanceEquity',[0,...s.daily.map(d=>d.equity)]);drawRows();
 }
 function query(){const p=new URLSearchParams({account_key:viewKey,days:el('performanceDays').value,min_trades:el('performanceMinimum').value});if(el('performanceCurrency').value!=='auto')p.set('currency',el('performanceCurrency').value);return p}
 async function load(force=false){
  if(loading)return;const sig=signature();if(!force&&sig===lastSignature&&Date.now()-lastLoad<15000)return;
  if(!viewKey){data=null;clearVisual();el('performanceUpdated').textContent='Vincule uma conta em Multicontas para consultar o desempenho.';el('performanceEmpty').hidden=false;actionControls();return}
  loading=true;actionControls();el('performancePage').setAttribute('aria-busy','true');el('performanceUpdated').textContent='Atualizando resultados…';
  try{
   const r=await api('performance?'+query());if(signature()!==sig)return;
   data=r;lastSignature=sig;lastLoad=Date.now();for(const key of selected)if(!r.strategies.some(g=>g.key===key&&g.active_count))selected.delete(key);
   const select=el('performanceCurrency'),value=select.value;select.replaceChildren(new Option('Moeda da conta'+(r.currency?' · '+r.currency:''),'auto'));for(const c of r.currencies)select.append(new Option(c||'Sem moeda registrada',c));select.value=value;el('performanceCurrencyLabel').hidden=r.currencies.length<=1&&!r.currency_required;
   el('performanceError').hidden=!(r.currency_required||r.binding_errors||r.invalid_rows);
   el('performanceError').textContent=r.currency_required?'Escolha uma moeda do histórico para comparar valores separados.':r.invalid_rows?`${r.invalid_rows} registros financeiros inválidos foram excluídos da comparação. Confira o livro de ordens.`:r.binding_errors?`${r.binding_errors} vínculos precisam de revisão na Biblioteca. O histórico continua disponível.`:'';
   el('performanceUpdated').textContent='Liquidações até '+stamp(r.end);if(r.currency_required)clearVisual();else draw();
  }catch(err){if(signature()===sig){data=null;lastSignature='';clearVisual();el('performanceError').textContent=err.message;el('performanceError').hidden=false;el('performanceUpdated').textContent='Não foi possível atualizar os resultados.'}}
  finally{loading=false;el('performancePage').setAttribute('aria-busy','false');if(data&&signature()===lastSignature)drawRows();else actionControls();if(signature()!==sig)setTimeout(()=>load(true),0)}
 }
 async function pause(groups,symbol=null){
  if(!current()||acting||!data.pause_available)return;const valid=groups.filter(g=>g.linked_count>0);if(!valid.length)return;
  const targets=valid.map(g=>({strategy_id:g.strategy_id,version:g.version,sha256:g.sha256,...(symbol?{symbols:[symbol]}:{})}));
  const count=symbol?1:valid.reduce((n,g)=>n+g.linked_count,0);
  if(!window.confirm(`Pausar novas entradas de ${count} pares na conta ${data.account} (${data.mode==='real'?'REAL':'demo'})?\n${valid.map(g=>g.name).join(', ')}${symbol?' · '+symbol:''}\nContratos existentes continuam. Histórico, metas e limites serão preservados.`))return;
  acting=true;actionControls();const context={account_key:data.account_key,account:data.account,mode:data.mode,currency:data.currency,targets};
  try{const r=await api('performance/stop','POST',context);toast(r.message);el('performanceDialog').close();detailGeneration++;selected.clear();await refresh()}
  catch(err){toast(err.message)}finally{acting=false;await load(true);actionControls()}
 }
 async function showDetails(g){
  if(!current()||acting)return;const token=++detailGeneration,sig=signature();el('performanceDetailTitle').textContent=g.name;el('performanceDetailSubtitle').textContent=kind(g)+' · v'+g.version;const body=el('performanceDetailBody');body.replaceChildren(node('p','Carregando detalhes…','subtle'));el('performanceDialog').showModal();
  try{
   const params=query();params.set('strategy_id',g.strategy_id);params.set('version',g.version);params.set('sha256',g.sha256);params.set('currency',data.currency??'');
   const r=await api('performance?'+params);if(token!==detailGeneration||sig!==signature())return;
   const detail=r.strategies[0];body.replaceChildren();const grid=node('div',null,'performance-detail-grid');
   for(const [title,value]of [['Resultado líquido',cash(detail.pnl)],['Ganhos / perdas / empates',`${detail.wins} / ${detail.losses} / ${detail.ties}`],['Total apostado',cash(detail.staked)],['Total retornado',cash(detail.returned)],['ROI',pct(detail.roi)],['Fator de lucro',detail.profit_factor==null?'— (sem perdas)':money(detail.profit_factor)],['Queda máxima',cash(detail.max_drawdown)],['Maior sequência de perdas',String(detail.max_loss_streak)],['Média por entrada',cash(detail.average_profit)],['Aguardando resultado',detail.open_count+' · '+cash(detail.open_stake)]]){const a=node('article');a.append(node('span',title),node('strong',value));grid.append(a)}body.append(grid);
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.id='performanceStrategyEquity';svg.setAttribute('viewBox','0 0 700 230');svg.setAttribute('role','img');svg.setAttribute('aria-label','Resultado acumulado desta versão');body.append(svg);line(svg.id,[0,...detail.daily.map(d=>d.equity)]);
   body.append(node('h3','Estratégia por moeda'));const scroll=node('div',null,'table-scroll'),table=node('table'),head=node('thead'),hr=node('tr');for(const title of ['Moeda','Entradas','G / P / E','Resultado','ROI','Queda máxima','Controle'])hr.append(node('th',title));head.append(hr);const rows=node('tbody');
   for(const p of detail.by_symbol){const tr=node('tr');cell(tr,p.symbol);cell(tr,p.trades);cell(tr,`${p.wins} / ${p.losses} / ${p.ties}`);cell(tr,cash(p.pnl),tone(p.pnl));cell(tr,pct(p.roi));cell(tr,cash(p.max_drawdown));const control=node('td');if((p.active||p.resuming)&&r.pause_available)control.append(button('Pausar par',()=>pause([detail],p.symbol)));else control.textContent=p.linked?'Parado':'Histórico';tr.append(control);rows.append(tr)}table.append(head,rows);scroll.append(table);body.append(scroll);
   body.append(node('p',`Primeira liquidação: ${detail.first_settled?stamp(detail.first_settled):'—'} · Última: ${detail.last_settled?stamp(detail.last_settled):'—'}`,'subtle'));
   const audit=node('details');audit.append(node('summary','Versão e critérios'),node('p','SHA: '+detail.sha256,'performance-hash'),node('p',r.note,'subtle'));body.append(audit);
   if(detail.linked_count&&r.pause_available){const stop=button('Pausar operações desta versão',()=>pause([detail]),'secondary compact');stop.disabled=!detail.active_count;body.append(stop)}
  }catch(err){if(token===detailGeneration)body.replaceChildren(node('p',err.message,'notice'))}
 }
 function invalidate(){data=null;lastSignature='';selected.clear();detailGeneration++;el('performanceDialog').close();clearVisual();limit=25;load(true)}
 for(const id of ['performanceDays','performanceMinimum','performanceCurrency'])el(id).addEventListener('change',invalidate);
 el('viewAccount').addEventListener('change',invalidate);
 for(const id of ['performanceSearch','performanceFilter','performanceSort'])el(id).addEventListener(id==='performanceSearch'?'input':'change',()=>{limit=25;drawRows()});
 el('performanceLossLimit').addEventListener('input',actionControls);el('performanceRefresh').onclick=()=>load(true);
 el('performancePauseSelected').onclick=()=>pause(data.strategies.filter(g=>selected.has(g.key)));
 el('performancePauseLosses').onclick=()=>pause(data.strategies.filter(g=>g.eligible&&g.pnl<=-Number(el('performanceLossLimit').value)&&g.active_count));
 el('performanceSelectAll').onchange=e=>{for(const g of filtered().slice(0,limit).filter(g=>g.active_count&&data.pause_available)){if(e.target.checked)selected.add(g.key);else selected.delete(g.key)}drawRows()};
 el('performanceMore').onclick=()=>{limit+=25;drawRows()};el('performanceClose').onclick=()=>el('performanceDialog').close();el('performanceDialog').addEventListener('close',()=>detailGeneration++);
 window.loadStrategyPerformance=load;
})();
