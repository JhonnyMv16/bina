'use strict';
(()=>{
 const choices={history:['Limpar histórico','Remove da lista as entradas finalizadas. Contadores, operações abertas e limites continuam.'],counters:['Zerar contadores visuais','Zera resultados, ganhos, perdas, empates e entradas exibidos no Dashboard e nos cartões. Histórico e limites financeiros continuam. Contratos abertos serão contados quando liquidarem.'],cycle:['Reiniciar ciclo','Reinicia meta, perda máxima, quantidade de entradas e sequência do martingale deste par. Exige par pausado e sem contratos pendentes. Não limpa o histórico nem inicia entradas.']};
 let pending=false;
 function update(){
  const c=fleet.accounts.find(x=>x.key===$('cleanupAccount').value),action=$('cleanupAction').value,symbol=$('cleanupSymbol').value;
  $('cleanupDescription').textContent=choices[action][1];$('pauseCleanupPair').hidden=action!=='cycle'||!symbol;$('cleanupReal').hidden=action!=='cycle'||c?.mode!=='real';
  $('applyCleanup').textContent=choices[action][0];$('applyCleanup').disabled=pending||!c||(action==='cycle'&&!symbol);
  $('cleanupScopeNote').textContent=action==='cycle'&&!symbol?'Escolha um par: o reinício de limites é individual.':symbol?'Somente este par da conta selecionada.':'Todos os pares da conta selecionada. Outras contas não serão alteradas.';
 }
 function symbols(preferred=''){
  const c=fleet.accounts.find(x=>x.key===$('cleanupAccount').value),select=$('cleanupSymbol');select.replaceChildren(new Option('Todos os pares desta conta',''));
  for(const symbol of new Set([...(c?.operations||[]).map(a=>a.symbol),...(c?.trades||[]).map(t=>t.symbol)]))select.append(new Option(symbol,symbol));if([...select.options].some(o=>o.value===preferred))select.value=preferred;
  $('cleanupConfirmReal').checked=false;update();
 }
 window.openCleanup=(key=viewKey,symbol='',action='history')=>{
  if(profile?.role!=='admin')return;
  $('cleanupAccount').replaceChildren(...fleet.accounts.map(c=>new Option(accountLabel(c),c.key)));if(fleet.accounts.some(c=>c.key===key))$('cleanupAccount').value=key;
  $('cleanupAction').value=action;$('cleanupError').hidden=true;$('cleanupResult').textContent='';symbols(symbol);$('cleanupDialog').showModal();
 };
 $('openCleanup')?.addEventListener('click',()=>window.openCleanup());$('clearHistory')?.addEventListener('click',()=>window.openCleanup());
 $('cleanupAccount')?.addEventListener('change',()=>symbols());$('cleanupSymbol')?.addEventListener('change',()=>{$('cleanupConfirmReal').checked=false;update()});$('cleanupAction')?.addEventListener('change',()=>{$('cleanupConfirmReal').checked=false;update()});$('closeCleanup')?.addEventListener('click',()=>{if(!pending)$('cleanupDialog').close()});
 $('cleanupDialog')?.addEventListener('cancel',event=>{if(pending)event.preventDefault()});
 $('pauseCleanupPair')?.addEventListener('click',async()=>{
  if(pending)return;const c=fleet.accounts.find(x=>x.key===$('cleanupAccount').value),symbol=$('cleanupSymbol').value;if(!c||!symbol)return;
  pending=true;$('cleanupFields').disabled=true;$('closeCleanup').disabled=true;update();
  try{await api('operations/'+encodeURIComponent(symbol)+'/stop?'+new URLSearchParams({account_key:c.key,mode:c.mode,account:c.account}),'POST');await refresh();$('cleanupResult').textContent='Par pausado. Confira os contratos pendentes antes de reiniciar o ciclo.';}
  catch(err){$('cleanupError').textContent=err.message;$('cleanupError').hidden=false;}
  finally{pending=false;$('cleanupFields').disabled=false;$('closeCleanup').disabled=false;update()}
 });
 $('cleanupForm')?.addEventListener('submit',async event=>{
  event.preventDefault();if(pending)return;const c=fleet.accounts.find(x=>x.key===$('cleanupAccount').value);if(!c)return;
  const action=$('cleanupAction').value,symbol=$('cleanupSymbol').value||null,asset=c.operations.find(a=>a.symbol===symbol),body={action,symbol};
  $('cleanupError').hidden=true;
  if(action==='cycle'){
   body.expected_cycle_id=asset?.cycle.id;body.confirm_real=$('cleanupConfirmReal').checked;
   if(c.mode==='real'&&!body.confirm_real){$('cleanupError').textContent='Marque a confirmação dos novos limites em conta real.';$('cleanupError').hidden=false;return;}
  }
  const scope=symbol||'todos os pares',label=choices[action][0];
  if(!window.confirm(label+' em '+scope+' · '+c.account+' · '+c.mode+'? '+choices[action][1]))return;
  pending=true;$('cleanupFields').disabled=true;$('closeCleanup').disabled=true;update();
  try{
   const result=await api('cleanup?'+new URLSearchParams({account_key:c.key,mode:c.mode,account:c.account,currency:c.currency||''}),'POST',body);
   $('cleanupResult').textContent=c.account+' · '+(symbol||'Todos os pares')+': '+result.message;toast(result.message);if(typeof historyOffset!=='undefined')historyOffset=0;await refresh();
  }catch(err){$('cleanupError').textContent=err.message;$('cleanupError').hidden=false;}
  finally{pending=false;$('cleanupFields').disabled=false;$('closeCleanup').disabled=false;update()}
 });
})();
