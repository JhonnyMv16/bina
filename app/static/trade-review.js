'use strict';
(()=>{
 function remainingText(seconds){const n=Math.max(0,Math.ceil(seconds));return n>=3600?`${Math.floor(n/3600)}:${String(Math.floor(n/60)%60).padStart(2,'0')}:${String(n%60).padStart(2,'0')}`:`${String(Math.floor(n/60)).padStart(2,'0')}:${String(n%60).padStart(2,'0')}`}
 function tick(){for(const n of document.querySelectorAll('[data-countdown-expiry]')){const elapsed=(performance.now()-Number(n.dataset.synced))/1000,left=Number(n.dataset.countdownExpiry)-Number(n.dataset.serverNow)-elapsed;const estimated=n.dataset.source==='estimated';n.textContent=left<=0?'Aguardando resultado':(estimated?'≈ ':'')+remainingText(left);n.classList.toggle('ending',left>0&&left<=60);n.title=(estimated?'Vencimento estimado pelo horário de confirmação e duração configurada.':'Vencimento informado pela corretora.')+(elapsed>30?' A tela está sem atualização recente; o resultado ainda precisa ser confirmado.':'')}}
 function node(timing){const n=document.createElement('span');n.className='contract-countdown';if(!timing||!Number.isFinite(timing.expires_at)||!Number.isFinite(timing.server_now)){n.textContent=timing?.state==='unconfirmed'?'Conferir confirmação':'Vencimento não informado';return n}n.dataset.countdownExpiry=timing.expires_at;n.dataset.serverNow=timing.server_now;n.dataset.synced=performance.now();n.dataset.source=timing.source;const left=timing.expires_at-timing.server_now;n.textContent=left<=0?'Aguardando resultado':(timing.source==='estimated'?'≈ ':'')+remainingText(left);n.setAttribute('aria-label','Tempo restante do contrato');return n}
 window.contractCountdown={node,tick,remainingText};setInterval(tick,1000);
 const el=id=>document.getElementById(id),make=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
 function svgElement(tag,attrs){const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const[k,v]of Object.entries(attrs))n.setAttribute(k,v);return n}
 function chart(bars){
  const svg=svgElement('svg',{viewBox:'0 0 720 240',role:'img','aria-label':'Candles fechados registrados antes da entrada'});const rows=bars.slice(-80).filter(r=>[r.epoch,r.open,r.high,r.low,r.close].every(Number.isFinite));if(!rows.length)return svg;
  const low=Math.min(...rows.map(r=>r.low)),high=Math.max(...rows.map(r=>r.high)),span=high-low||1,y=v=>210-(v-low)/span*180,w=680/rows.length;
  rows.forEach((r,i)=>{const x=20+i*w+w/2,color=r.close>=r.open?'#21816b':'#bd5757',wick=svgElement('line',{x1:x,x2:x,y1:y(r.high),y2:y(r.low),stroke:color}),body=svgElement('rect',{x:x-Math.max(1,w*.3),y:Math.min(y(r.open),y(r.close)),width:Math.max(2,w*.6),height:Math.max(1,Math.abs(y(r.open)-y(r.close))),fill:color}),title=svgElement('title',{});title.textContent=`${fullDate(r.epoch)} · O ${r.open} H ${r.high} L ${r.low} C ${r.close}`;body.append(title);svg.append(wick,body)});return svg;
 }
 function pricePath(samples,entry,exit){
  const values=samples.slice(-500).filter(s=>Number.isFinite(s.spot)).map(s=>s.spot),svg=svgElement('svg',{viewBox:'0 0 720 220',role:'img','aria-label':'Amostras de preços recebidas nas consultas do contrato'});
  const all=[...values,...[entry,exit].filter(Number.isFinite)];if(!all.length)return svg;const low=Math.min(...all),high=Math.max(...all),span=high-low||1,y=v=>190-(v-low)/span*160;
  if(Number.isFinite(entry))svg.append(svgElement('line',{x1:20,x2:700,y1:y(entry),y2:y(entry),stroke:'#7e8c9a','stroke-dasharray':'5 4'}));
  if(values.length)svg.append(svgElement('polyline',{points:values.map((v,i)=>`${20+(values.length===1?340:i*680/(values.length-1))},${y(v)}`).join(' '),stroke:'#16816b','stroke-width':2,fill:'none'}));
  samples.slice(-500).filter(s=>Number.isFinite(s.spot)).forEach((s,i)=>{const dot=svgElement('circle',{cx:20+(values.length===1?340:i*680/(values.length-1)),cy:y(s.spot),r:2.5,fill:'#16816b'}),title=svgElement('title',{});title.textContent=`Recebido ${fullDate(s.received_at)} · preço ${s.spot}`;dot.append(title);svg.append(dot)});return svg;
 }
 window.renderLossReview=o=>{
  const section=el('lossReview');if(!section)return;const r=o.loss_review;section.hidden=!(o.status==='settled'&&o.profit<0);if(section.hidden)return;
  const host=el('lossReviewBody');host.replaceChildren();host.append(make('p',r?.summary||'Não há revisão disponível para esta perda. Dados antigos podem estar incompletos.','loss-summary'));
  if(!r||r.status==='unavailable')return;
  const list=make('div',null,'loss-findings');for(const f of r.findings||[]){const box=make('article');box.append(make('strong',f.title),make('p',f.text));list.append(box)}host.append(list);
  const recommendations=make('div',null,'loss-recommendations');recommendations.append(make('h3','Recomendações para revisar'));const ul=make('ul');for(const s of r.recommendations||[])ul.append(make('li',s));recommendations.append(ul);host.append(recommendations);
  if(r.limitations?.length){const d=make('details');d.append(make('summary','Limitações dos dados'));const ul=make('ul');for(const s of r.limitations)ul.append(make('li',s));d.append(ul);host.append(d)}
  const evidence=make('details');evidence.append(make('summary','Gráfico e indicadores registrados'));
  if(r.bars?.length){evidence.append(make('p',`Últimas velas fechadas anteriores à entrada · ${r.timeframe_seconds/60} min. O gráfico não inclui candles posteriores inventados.`,'subtle'),chart(r.bars));}
  if(r.samples?.length){evidence.append(make('h3','Preços recebidos no acompanhamento'),pricePath(r.samples,r.entry_price,r.exit_price),make('p','Linha tracejada: preço de entrada. Pontos: cotações recebidas nas consultas do contrato, não todos os ticks. Passe sobre um ponto para ver o horário de recebimento.','subtle'));}
  if(Object.keys(r.observations||{}).length){evidence.append(make('p','Valores do candle efetivamente avaliado: '+fullDate(r.indicator_epoch),'subtle'));const wrap=make('div',null,'table-scroll'),table=make('table'),head=make('thead'),hr=make('tr');for(const s of ['Indicador','Valor','Anterior'])hr.append(make('th',s));head.append(hr);const body=make('tbody');for(const[k,v]of Object.entries(r.observations)){const tr=make('tr');cell(tr,k);cell(tr,v.value);cell(tr,v.previous??'Não registrado');body.append(tr)}table.append(head,body);wrap.append(table);evidence.append(wrap)}else evidence.append(make('p','Indicadores da decisão não disponíveis nesta entrada.','subtle'));
  host.append(evidence);const criteria=make('details');criteria.append(make('summary','Perfil e critérios no momento da entrada'));
  if(r.profile&&Object.keys(r.profile).length){const p=r.profile;criteria.append(make('p',`${r.profile_name} · mínimo ${p.quorum??'não registrado'} votos · conflito: ${p.conflict??'não registrado'}`));const pre=make('pre',JSON.stringify({revisao:p.engine_revision,regras:p.rules,parametros:p.parameters},null,2),'loss-profile');criteria.append(pre)}else criteria.append(make('p','A configuração completa desta revisão não foi registrada; consulte os votos e o hash da ordem.','subtle'));
  criteria.append(make('small','SHA da entrada: '+o.strategy_sha256));host.append(criteria,make('p',r.note,'subtle'));
 };
})();
