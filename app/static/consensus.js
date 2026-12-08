'use strict';
let consensusCatalog=null,consensusBusy=false,editingConsensusId=null,editingConsensusSha=null;
function consensusTimeframe(seconds){return seconds<3600?seconds/60+' min':seconds/3600+' h'}
function updateConsensusControls(){if(!$('consensusPage'))return;$('consensusLock').hidden=false;$('saveConsensus').disabled=consensusBusy;fillAccountSelect('consensusStatsAccount',true);$('consensusStatsAccount').options[0].textContent='Escolha uma conta';}
async function loadConsensus(){consensusCatalog=await api('consensus');renderConsensus();updateConsensusControls();}
function renderConsensus(){
 const host=$('consensusProfiles'),stats=$('consensusStatsProfile'),previous=stats.value;host.replaceChildren();stats.replaceChildren(new Option('Escolha um perfil',''));
 $('consensusEmpty').hidden=!!consensusCatalog.profiles.length;
 for(const item of consensusCatalog.profiles){
  stats.append(new Option(item.name+' · v'+item.version,item.id));
  const visibility=$('consensusVisibility')?.value||'all';if(visibility==='hidden'&&!item.hidden||visibility==='visible'&&item.hidden)continue;
  const card=document.createElement('article');card.className='strategy-tile'+(item.hidden?' strategy-hidden':'');card.dataset.strategyId=item.id;
  const tag=document.createElement('span');tag.className='format-tag format-consensus';tag.textContent='CONSENSO · v'+item.version;
  if(item.hidden){const hidden=document.createElement('span');hidden.className='visibility-tag';hidden.textContent='Oculta no seletor';card.append(hidden)}
  const name=document.createElement('h3');name.textContent=item.name;const description=document.createElement('p');description.className='strategy-description';description.textContent=item.description;
  const info=document.createElement('p');info.className='subtle';info.textContent=consensusTimeframe(item.data_requirements.timeframe_seconds)+' · '+item.required_candles+' velas · '+(item.used_by.length?'Em uso em '+item.used_by.length+' operação(ões)':'Disponível');
  const controls=document.createElement('div');controls.className='strategy-tile-bottom has-visibility';controls.append(strategyVisibilityButton(item,loadConsensus));const edit=document.createElement('button');edit.type='button';edit.className='secondary compact';edit.textContent='Editar';edit.title='Editar este perfil sem duplicar na lista.';edit.addEventListener('click',async()=>{edit.disabled=true;try{const result=await api('consensus/'+encodeURIComponent(item.id)+'?include_metadata=true');openConsensus(result.config,item.id,result.sha256)}catch(err){toast(err.message)}finally{edit.disabled=false}});
  const download=document.createElement('a');download.href='/api/strategies/'+encodeURIComponent(item.id)+'/source';download.textContent='Baixar JSON';const remove=document.createElement('button');remove.type='button';remove.className='secondary compact';remove.textContent='Excluir';remove.disabled=!!item.used_by.length;remove.title=item.used_by.length?'Troque o perfil das operações vinculadas antes de excluir.':'Excluir este perfil sem alterar o histórico';remove.addEventListener('click',async()=>{if(!window.confirm('Excluir '+item.name+' v'+item.version+'? O histórico será preservado.'))return;remove.disabled=true;try{await api('strategies/'+encodeURIComponent(item.id),'DELETE');await loadConsensus();$('consensusStatsRows').replaceChildren();$('consensusStatsNote').textContent='';toast('Perfil excluído.')}catch(err){toast(err.message);remove.disabled=!!item.used_by.length}});controls.append(edit,remove,download);if(item.used_by.length){const note=document.createElement('p');note.className='subtle';note.textContent='Para excluir, troque o perfil em: '+item.used_by.map(u=>u.symbol+(u.account?' · '+u.account:'')).join(', ')+'.';card.append(note)}card.append(tag,name,description,info,controls);host.append(card);
 }
 $('consensusEmpty').hidden=!!host.children.length;
 if(consensusCatalog.profiles.some(p=>p.id===previous))stats.value=previous;
}
$('consensusVisibility')?.addEventListener('change',renderConsensus);
document.addEventListener('DOMContentLoaded',async()=>{
 if(!$('consensusPage'))return;const id=new URLSearchParams(window.location.search).get('edit');if(!id)return;
 try{if(!consensusCatalog)await loadConsensus();const r=await api('consensus/'+encodeURIComponent(id)+'?include_metadata=true');openConsensus(r.config,id,r.sha256);window.history.replaceState(null,'','/consensus')}catch(err){toast(err.message)}
},{once:true});
function updateConsensusRules(){const chosen=[...document.querySelectorAll('[data-consensus-rule]:checked')].map(i=>i.value);$('consensusRuleCount').textContent=chosen.length+' selecionadas';$('consensusVolumeNote').hidden=$('consensusRevision').value==='upstream-a3c79c4'||!consensusCatalog.rules.some(r=>r.requires_volume&&chosen.includes(r.id));}
function openConsensus(config=consensusCatalog.original_defaults||consensusCatalog.defaults,identifier=null,sha=null){
 editingConsensusId=identifier;editingConsensusSha=sha;
 const form=$('consensusForm');clearFormError('consensusError',form);form.reset();$('consensusRuleSearch').value='';
 const tf=form.elements.timeframe_seconds;tf.replaceChildren();for(const seconds of consensusCatalog.timeframes)tf.append(new Option(consensusTimeframe(seconds),seconds));
 for(const field of form.elements){if(!field.name||field.dataset.parameter)continue;if(config[field.name]!==undefined)field.value=config[field.name]}
 const host=$('consensusRuleChoices');host.replaceChildren();
 for(const rule of consensusCatalog.rules){const label=document.createElement('label');label.className='consensus-rule';label.dataset.search=(rule.name+' '+rule.description).toLocaleLowerCase('pt-BR');const input=document.createElement('input');input.type='checkbox';input.dataset.consensusRule='true';input.value=rule.id;input.checked=config.rules.includes(rule.id);input.addEventListener('change',updateConsensusRules);const body=document.createElement('span'),name=document.createElement('strong'),note=document.createElement('small');name.textContent=rule.name;note.textContent=rule.description+(rule.requires_volume?' · EXIGE VOLUME':'');body.append(name,note);label.append(input,body);host.append(label);}
 const parameters=$('consensusParameters');parameters.replaceChildren();
 for(const [key,schema]of Object.entries(consensusCatalog.parameters)){const label=document.createElement('label');label.textContent=schema.title;const input=document.createElement('input');input.type='number';input.dataset.parameter=key;input.name='parameter_'+key;input.required=true;input.step=schema.type==='integer'?'1':'any';if(schema.minimum!==undefined)input.min=schema.minimum;if(schema.maximum!==undefined)input.max=schema.maximum;if(schema.exclusiveMinimum!==undefined)input.min=schema.exclusiveMinimum===0?Number.MIN_VALUE:schema.exclusiveMinimum+Number.EPSILON;input.value=config.parameters[key];label.append(input);parameters.append(label);}
 applyConsensusRevision(false);updateConsensusRules();updateConsensusControls();$('consensusDialogTitle').textContent=editingConsensusId?'Editar consenso':'Novo consenso';$('saveConsensus').textContent=editingConsensusId?'Salvar alterações':'Criar perfil';$('consensusDialog').showModal();
}
$('newConsensus')?.addEventListener('click',()=>{if(consensusCatalog)openConsensus()});
$('closeConsensus')?.addEventListener('click',()=>{if(!consensusBusy)$('consensusDialog').close()});
$('consensusDialog')?.addEventListener('cancel',e=>{if(consensusBusy)e.preventDefault()});
$('consensusRuleSearch')?.addEventListener('input',e=>{const query=e.target.value.toLocaleLowerCase('pt-BR');for(const rule of document.querySelectorAll('.consensus-rule'))rule.hidden=!rule.dataset.search.includes(query)});
$('consensusForm')?.addEventListener('submit',async e=>{
 e.preventDefault();if(consensusBusy||!e.target.reportValidity())return;clearFormError('consensusError',e.target);
 const data=structuredClone(consensusCatalog.defaults);for(const field of e.target.elements){if(field.dataset.parameter)data.parameters[field.dataset.parameter]=Number(field.value);else if(field.name)data[field.name]=field.type==='number'||field.name==='timeframe_seconds'?Number(field.value):field.value}
 data.rules=[...document.querySelectorAll('[data-consensus-rule]:checked')].map(i=>i.value);consensusBusy=true;updateConsensusControls();
 try{const editing=!!editingConsensusId;const item=await api(editing?'consensus/'+encodeURIComponent(editingConsensusId)+'?expected_sha256='+encodeURIComponent(editingConsensusSha):'consensus',editing?'PUT':'POST',data);$('consensusDialog').close();await loadConsensus();toast(editing?'Consenso atualizado. Vínculos preservados.':'Perfil '+item.name+' criado. Escolha-o no ativo em Operações.');}
 catch(err){showFormError('consensusError',err,e.target)}finally{consensusBusy=false;updateConsensusControls()}
});
$('loadConsensusStats')?.addEventListener('click',async e=>{
 const id=$('consensusStatsProfile').value,key=$('consensusStatsAccount').value;if(!id||!key){toast('Escolha o perfil e a conta.');return}
 e.target.disabled=true;const note=$('consensusStatsNote');note.textContent='Consultando resultados registrados…';$('consensusStatsRows').replaceChildren();
 try{const result=await api('consensus/'+encodeURIComponent(id)+'/statistics?account_key='+encodeURIComponent(key));if(id!==$('consensusStatsProfile').value||key!==$('consensusStatsAccount').value)return;note.textContent=result.orders+' contratos liquidados na amostra. '+result.note;for(const row of result.rules){const tr=document.createElement('tr');cell(tr,consensusCatalog.rules.find(r=>r.id===row.rule)?.name||row.rule);cell(tr,row.samples);cell(tr,row.wins);cell(tr,row.losses);cell(tr,row.ties);cell(tr,row.samples?money(row.score*100)+' / 100':'Sem amostra');$('consensusStatsRows').append(tr)}}catch(err){note.textContent=err.message}finally{e.target.disabled=false}
});
for(const id of ['consensusStatsProfile','consensusStatsAccount'])$(id)?.addEventListener('change',()=>{$('consensusStatsRows').replaceChildren();$('consensusStatsNote').textContent='Clique em Consultar histórico para esta seleção.'});

function applyConsensusRevision(reset){
 const form=$('consensusForm'),original=form.elements.engine_revision.value==='upstream-a3c79c4',base=original?consensusCatalog.original_defaults:consensusCatalog.defaults;
 $('consensusOriginalNote').hidden=!original;
 for(const name of ['history','quorum','conflict','min_agreement_percent']){const el=form.elements[name];if(reset)el.value=base[name];el.disabled=original}
 for(const el of document.querySelectorAll('[data-consensus-rule]')){if(reset)el.checked=base.rules.includes(el.value);el.disabled=original}
 for(const el of document.querySelectorAll('[data-parameter]')){if(reset)el.value=base.parameters[el.dataset.parameter];el.disabled=original}
 form.elements.conflict.querySelector('[value="origin_first"]').hidden=!original;updateConsensusRules();
}
$('consensusRevision')?.addEventListener('change',()=>applyConsensusRevision(true));
