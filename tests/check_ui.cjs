'use strict';
// Native browser, deterministic API fixtures. No external requests, orders or alerts.
const {chromium}=require('playwright'),{spawnSync}=require('node:child_process'),fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const result=spawnSync(process.env.PYTHON||'python',['tests/ui_fixtures.py'],{encoding:'utf8',maxBuffer:12*1024*1024});if(result.status!==0)throw Error(result.stderr);
const fixtures=JSON.parse(result.stdout);
const callback=fs.readFileSync('app/static/deriv-return.js','utf8');
for(const target of ['/settings?deriv=authorized','/settings?deriv=failed','https://attacker.example']){let destination='',history='';vm.runInNewContext(callback,{document:{getElementById:()=>({getAttribute:()=>target})},window:{history:{replaceState:(_,__,p)=>history=p},location:{replace:u=>destination=u}}});assert.equal(history,'/deriv/callback');assert.equal(destination,target.startsWith('/settings?')?target:'/settings')}
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{})});
 try{for(const fixture of fixtures.pages){
 const context=await browser.newContext({viewport:{width:1440,height:1080}}),page=await context.newPage(),errors=[],calls=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>d.accept());
 let status=structuredClone(fixtures.status),catalog=structuredClone(fixtures.catalog),link={config:{},accounts:[],ticket:'',message:''},ai={provider:'gemini',enabled:false,model:'gemini-3.5-flash-lite',prompt:'Aguardar quando houver dúvida',max_calls_day:50,calls_today:0},telegram={enabled:false,recent:[],queue:0};
 const demo={key:'demo-key',provider:'deriv',...status},real={key:'real-key',provider:'deriv',...structuredClone(status),mode:'real',account:'REAL123',operations:[],balance:50};
 const accounts=[demo,real];let consensus=structuredClone(fixtures.consensus),consensusSources={};consensus.profiles=[];
 await page.route('**/*',async route=>{
  const request=route.request(),u=new URL(request.url()),path=u.pathname,method=request.method();let data;
  if(u.origin!=='http://bina.test')return route.abort();
  if(path.startsWith('/static/')){const file='app'+path;if(!fs.existsSync(file))return route.fulfill({status:404,body:''});return route.fulfill({contentType:path.endsWith('.css')?'text/css':path.endsWith('.svg')?'image/svg+xml':'text/javascript',body:fs.readFileSync(file,'utf8')})}
  if(!path.startsWith('/api/'))return route.fulfill({contentType:'text/html',body:fixture.html});
  calls.push({path,query:u.search,method});const body=request.headers()['content-type']?.includes('application/json')?request.postDataJSON():null,account=accounts.find(c=>c.key===u.searchParams.get('account_key'))||demo;
  if(path==='/api/auth/me')data={id:1,username:'test',role:fixture.role};
  else if(path==='/api/fleet')data={accounts,max_assets:100};
  else if(path==='/api/brokers')data={accounts,providers:fixtures.brokers,browser:{available:true,active:0,max_active:2},browser_profiles:{}};
  else if(path==='/api/brokers/casatrade/browser'){assert.ok(!body.new_profile);data={ok:true,id:'a'.repeat(32),profile:{label:'CasaTrade · perfil de teste'},width:1280,height:800};}
  else if(path==='/api/broker-browser/'+'a'.repeat(32)+'/frame')return route.fulfill({contentType:'image/svg+xml',headers:{'X-Frame-Id':'1'},body:'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="800"><rect width="1280" height="800" fill="#fff"/></svg>'});
  else if(path==='/api/broker-browser/'+'a'.repeat(32)+'/input'){assert.ok(body.event_id);assert.equal(body.frame_id,1);assert.ok(['text','key'].includes(body.kind));data={ok:true};}
  else if(path==='/api/broker-browser/'+'a'.repeat(32)&&method==='DELETE')data={ok:true};
  else if(path==='/api/consensus'&&method==='GET')data=consensus;
  else if(path==='/api/consensus'&&method==='POST'){assert.equal(body.engine,'alexis-consensus');assert.equal(body.quorum,4);assert.equal(body.history,2000);assert.equal(body.rules.length,20);assert.equal(body.engine_revision,'upstream-a3c79c4');assert.equal(body.parameters.sma_slow,200);const id='script:consensus-ui';consensusSources[id]=structuredClone(body);const item={id,name:body.name,version:body.version,description:body.description,format:'consensus',required_candles:body.history,data_requirements:{timeframe_seconds:body.timeframe_seconds},used_by:[]};consensus.profiles.push(item);data=item;}
  else if(path.startsWith('/api/consensus/')&&path.endsWith('/statistics')){assert.equal(u.searchParams.get('account_key'),'demo-key');data={orders:0,note:'Dados de teste da interface, sem amostra de resultados.',rules:consensus.rules.map(r=>({rule:r.id,samples:0,wins:0,losses:0,ties:0,score:.5}))};}
  else if(path.startsWith('/api/consensus/'))data=consensusSources[decodeURIComponent(path.split('/').pop())];
  else if(path.startsWith('/api/orders/')&&path.endsWith('/consensus'))data={order_id:1,strategy:'Perfil de teste',version:'1.0.0',sha256:'fixture-only',analysis:{reason:'Snapshot de teste da interface',candle:1796303940,timeframe_seconds:60,votes:[{name:'EMA + ADX',direction:'CALL',rule:'trend_follow'}]}};
  else if(path==='/api/history')data={items:account.trades,total:account.trades.length};
  else if(path.startsWith('/api/orders/'))data={id:1,symbol:'frxEURUSD',account:'D',mode:'demo',currency:'USD',direction:'CALL',stake:2,status:'settled',profit:-2,created:1796304000,strategy_name:'Perfil de teste',strategy_version:'1.0.0',execution_details:{martingale_enabled:true,martingale_step:1,martingale_multiplier:2,base_stake:1},consensus:null};
  else if(path==='/api/status')data=account;
  else if(path==='/api/analytics')data={...fixtures.analytics,mode:account.mode,account:account.account};
  else if(path==='/api/strategies'&&method==='GET')data=catalog;
  else if(path==='/api/strategies/validate')data={name:'Estratégia da interface',version:'2.0.0',required_candles:100};
  else if(path==='/api/strategies'&&method==='POST'){const item={...structuredClone(catalog.items.find(i=>!i.builtin&&i.format==='json')),id:'script:browser-test',name:'Estratégia da interface',version:'2.0.0',used_by:[]};catalog.items.push(item);data=item;}
  else if(path==='/api/ai/test'){if(body.api_key==='bad-key')return route.fulfill({status:400,json:{detail:'IA: chave de API recusada. Confira a chave.'}});data={ok:true,provider:body.provider,model:body.model,latency_ms:123,calls_today:1,max_calls_day:50,message:'Conexão e resposta verificadas com dados de exemplo.',note:'Teste técnico não comprova rentabilidade.'};}

  else if(path==='/api/ai/preview'){assert.equal(u.searchParams.get('account_key'),'demo-key');assert.equal(body.provider,'groq');assert.equal(body.model,'openai/gpt-oss-20b');data={ok:true,provider:'groq',model:body.model,latency_ms:125,calls_today:2,max_calls_day:50,direction:'NONE',reason:'Aguardar: leitura de teste da interface.',market:{provider:'deriv',symbol:u.searchParams.get('symbol'),candle_count:100,closed_at:1796304000,timeframe_seconds:60},note:'Prévia de teste, nenhuma entrada enviada.'};}
  else if(path==='/api/symbols')data=['frxEURUSD','frxGBPUSD','frxUSDJPY','frxAUDUSD','frxEURJPY','frxNZDUSD'].map(symbol=>({symbol,name:symbol.slice(3,6)+'/'+symbol.slice(6),market:'forex',suspended:false}));
  else if(path.startsWith('/api/operations/asset')){
   assert.ok(u.searchParams.has('account_key'));assert.equal(u.searchParams.get('mode'),account.mode);assert.equal(u.searchParams.get('account'),account.account);
   if(method==='DELETE'){const symbol=decodeURIComponent(path.split('/').pop());account.operations=account.operations.filter(a=>a.symbol!==symbol);data={ok:true}}
   else{if(body.stake>body.max_loss)return route.fulfill({status:422,json:{detail:'A entrada supera a perda máxima. Reduza o valor ou ajuste a perda.',field_errors:[{field:'stake'}]}});
    const asset={...body,active:false,strategy:catalog.items.find(i=>i.id===body.strategy_id),cycle:structuredClone(fixtures.status.operations[0].cycle),analysis:{reason:'Aguardando início'}};
    if(method==='POST')account.operations.push(asset);else account.operations=account.operations.map(a=>a.symbol===body.symbol?asset:a);data={ok:true};}
  }
  else if(path==='/api/operations/batch'){for(const t of body.targets){const c=accounts.find(c=>c.key===t.account_key),a=c.operations.find(a=>a.symbol===t.symbol);a.active=body.action==='start'}data={ok:true,succeeded:body.targets.length,failed:0,results:body.targets.map(t=>({...t,ok:true}))};}
  else if(path.startsWith('/api/operations/')){const parts=path.split('/'),asset=account.operations.find(a=>a.symbol===parts[3]);assert.ok(asset);if(parts[4]==='start')asset.active=true;else if(parts[4]==='stop')asset.active=false;else throw Error(path);data={ok:true}}
  else if(path==='/api/limits'){Object.assign(account.config,body);data=body;}
  else if(path==='/api/reconnection'){account.reconnection={...body,waiting:[]};data=account.reconnection;}
  else if(path==='/api/ai'){if(method==='PUT'){Object.assign(ai,body);delete ai.api_key;ai.key_configured=true;}data=ai;}
  else if(path==='/api/deriv/link')data=link;
  else if(path==='/api/deriv/oauth'){link.config=body;data={ok:true};}
  else if(path==='/api/deriv/oauth/start')data={url:'http://bina.test/settings?authorized=1'};
  else if(path==='/api/deriv/pat'){link={...link,ticket:'test-ticket',message:'Selecione',accounts:[{account_id:'D',mode:'demo',currency:'USD'},{account_id:'REAL123',mode:'real',currency:'USD'}]};data=link;}
  else if(path==='/api/deriv/select')data={ok:true};
  else if(path.endsWith('/check')&&path.startsWith('/api/fleet/'))data={ok:true,message:'Conta verificada. Nenhuma entrada iniciada.'};
  else if(path==='/api/calendar')data={source:'Calendário de teste',events:1,items:[{at:1796304000,currency:'USD',impact:'High',title:'Evento de teste'}],updated_at:1796304000,note:'Teste sem rede',error:''};
  else if(path==='/api/users')data=[{id:1,username:'admin',role:'admin',active:1,created:1}];
  else if(path==='/api/telegram'){if(method==='PUT'){Object.assign(telegram,body);delete telegram.token;telegram.token_configured=true}data=telegram;}
  else if(path==='/api/telegram/check')data={ok:true,message:'Token validado e destino localizado.'};
  else if(path==='/api/telegram/test')data={ok:true};
  else throw Error('API inesperada: '+path);
  return route.fulfill({json:data});
 });
 await page.goto('http://bina.test'+fixture.path+(fixture.path==='/entry'?'?order_id=1&account_key=demo-key':''));await page.waitForFunction(()=>document.getElementById('user').textContent.startsWith('test'));
 await page.waitForTimeout(120);assert.deepEqual(errors,[],fixture.path);assert.equal(await page.locator('#mode').count(),0,'no global account switch');
 if(fixture.path==='/operations'){
  await page.waitForSelector('.operation-row');assert.equal(await page.locator('.operation-row').count(),2);assert.equal(await page.locator('#assetDialog').isVisible(),false);
  await page.locator('.operation-row').first().getByRole('button',{name:'Iniciar',exact:true}).click();await page.waitForFunction(()=>document.querySelector('.operation-row button[data-action=stop]'));
  assert.ok(demo.operations[0].active);
  if(fixture.role==='admin'){
   const updatedAI=catalog.items.find(s=>s.format==='ai');Object.assign(updatedAI,{name:'Análise por IA · Groq · openai/gpt-oss-20b',provider:'groq',provider_name:'Groq',enabled:true,key_configured:true});
   await page.locator('#addAsset').click();await page.locator('[name=strategy_id]').selectOption('builtin:ai');assert.ok((await page.locator('[name=strategy_id] option:checked').textContent()).includes('Groq'));assert.ok((await page.locator('#assetAIHint').textContent()).includes('Usa Groq'));assert.equal(await page.locator('#assetAIHint a').getAttribute('href'),'/ai');await page.locator('#assetAccount').selectOption('real-key');await page.locator('[name=symbol]').selectOption('frxUSDJPY');await page.locator('[name=strategy_id]').selectOption('builtin:ema-rsi');
   await page.locator('[name=stake]').fill('10');await page.locator('#saveAsset').click();await page.waitForSelector('#assetError:not([hidden])');assert.equal(await page.locator('[name=stake]').inputValue(),'10');assert.equal(await page.locator('[name=stake]').getAttribute('aria-invalid'),'true');
   await page.locator('[name=stake]').fill('1');await page.locator('[name=profit_target]').fill('50');await page.locator('#saveAsset').click();await page.waitForFunction(()=>!document.getElementById('assetDialog').open);assert.equal(real.operations.length,1);assert.ok(demo.operations[0].active);
   await page.locator('#addAsset').click();assert.equal(await page.locator('[name=symbol]').inputValue(),'');assert.equal(await page.locator('[name=strategy_id]').inputValue(),'');assert.equal(await page.locator('#assetAccount').inputValue(),'');await page.locator('#cancelAsset').click();
   const second=page.locator('.operation-row').nth(1);await second.locator('.row-menu>summary').click();await second.getByRole('button',{name:'Editar',exact:true}).click();await page.waitForFunction(()=>document.getElementById('assetDialog').open&&document.querySelector('[name=symbol]').value==='frxGBPUSD');assert.equal(await page.locator('[name=symbol]').inputValue(),'frxGBPUSD');await page.locator('[name=stake]').fill('2');await page.getByText('Martingale após perda · opcional',{exact:true}).click();await page.locator('[name=martingale_enabled]').check();await page.locator('[name=martingale_steps]').fill('3');await page.locator('#saveAsset').click();await page.waitForFunction(()=>!document.getElementById('assetDialog').open);assert.equal(demo.operations[1].stake,2);assert.equal(demo.operations[1].martingale_enabled,true);assert.equal(demo.operations[1].martingale_steps,3);
   if(process.env.UI_EMIT_PREVIEW){console.log('BINA_PREVIEW:operations-desktop:'+(await page.screenshot({type:'jpeg',quality:65})).toString('base64'));await page.setViewportSize({width:390,height:844});console.log('BINA_PREVIEW:operations-mobile:'+(await page.screenshot({type:'jpeg',quality:65})).toString('base64'));await page.setViewportSize({width:1440,height:1080});}
   if(process.env.UI_SCREENSHOT_DIR){await page.screenshot({path:process.env.UI_SCREENSHOT_DIR+'/operations-desktop.png'});await page.setViewportSize({width:390,height:844});await page.screenshot({path:process.env.UI_SCREENSHOT_DIR+'/operations-mobile.png'});}
  }
  await page.locator('.operation-row').first().getByRole('button',{name:'Pausar',exact:true}).click();await page.waitForFunction(()=>!document.querySelector('.operation-row button[data-action=stop]'));assert.equal(demo.operations[0].active,false);
  await page.locator('.operation-select').nth(1).check();await page.locator('#bulkScope').selectOption('selected');await page.locator('#startOperations').click();await page.waitForFunction(()=>document.getElementById('bulkResult').textContent.includes('iniciada'));assert.equal(demo.operations[1].active,true);assert.equal(demo.operations[0].active,false);await page.locator('#bulkScope').selectOption('all');await page.locator('#stopOperations').click();await page.waitForFunction(()=>document.getElementById('bulkResult').textContent.includes('parada'));assert.equal(accounts.some(c=>c.operations.some(a=>a.active)),false);
 }
 if(fixture.path==='/brokers'){
  await page.waitForSelector('.broker-card');assert.equal(await page.locator('.broker-card').count(),10);assert.equal(await page.locator('.broker-card.executable').count(),1);
  await page.locator('#brokerSearch').fill('CasaTrade');assert.equal(await page.locator('.broker-card').count(),1);await page.getByRole('button',{name:'Abrir navegador',exact:true}).click();await page.locator('#brokerFrame').waitFor({state:'visible'});assert.equal(await page.locator('#browserTextForm').isVisible(),false);
  await page.locator('#allowBrowserInput').click();await page.locator('#browserText').fill('fixture-text');await page.getByRole('button',{name:'Enviar texto',exact:true}).click();await page.waitForFunction(()=>document.getElementById('browserText').value===''&&!document.getElementById('browserEnter').disabled);assert.equal(await page.locator('#browserTextForm').isVisible(),true);await page.locator('#browserEnter').click();await page.locator('#endBrowserSession').click();await page.waitForFunction(()=>!document.getElementById('brokerBrowser').open);assert.ok(calls.some(c=>c.path.endsWith('/input')));assert.ok(calls.some(c=>c.path==='/api/broker-browser/'+'a'.repeat(32)&&c.method==='DELETE'));
  await page.locator('#brokerSearch').fill('');await page.locator('.broker-card.executable').getByRole('button',{name:'Testar conexão',exact:true}).first().click();assert.ok(calls.some(c=>c.path==='/api/fleet/demo-key/check'));await page.waitForFunction(()=>!document.querySelector('.broker-card.executable button').disabled);
  if(process.env.UI_EMIT_PREVIEW)console.log('BINA_PREVIEW:brokers-desktop:'+(await page.screenshot({type:'jpeg',quality:65})).toString('base64'));
 }
 if(fixture.path==='/market'){
  const analysis=demo.operations[0].analysis;analysis.timeframe_seconds=900;
  analysis.candles=Array.from({length:100},(_,i)=>({epoch:1796304000+i*900,open:1+i*.001,high:1.02+i*.001,low:.98+i*.001,close:1.01+i*.001}));
  analysis.indicators=[20,99].map(n=>({name:'SMA '+n,points:analysis.candles.map(c=>({epoch:c.epoch,value:c.close-.005}))}));analysis.signals=[{epoch:analysis.candles[99].epoch,direction:'CALL'}];await page.evaluate(()=>refresh());
  await page.waitForFunction(()=>document.querySelectorAll('#chart rect').length===100);assert.equal(await page.locator('#chart polyline').count(),2);assert.equal(await page.locator('#chart polygon').count(),1);assert.ok((await page.locator('#chartTitle').textContent()).includes('15 min'));assert.ok((await page.locator('#chart').textContent()).includes('SMA 99'));
 }
 if(fixture.path==='/settings'){
  assert.equal(await page.locator('.account-row').count(),2);await page.locator('.account-row').nth(1).getByRole('button',{name:'Verificar'}).click();await page.getByText('Conta verificada. Nenhuma entrada iniciada.',{exact:true}).first().waitFor();
  await page.locator('#showAccountLink').click();await page.locator('#oauthSetup').waitFor();assert.equal(await page.locator('#oauthSetup').getAttribute('open'),'');await page.locator('#oauthConfigForm [name=client_id]').fill('oauth-app');await page.locator('#oauthConfigForm button').click();await page.waitForFunction(()=>!document.getElementById('oauthAuthorize').disabled);
  await page.locator('summary',{hasText:'Conexão avançada com Token PAT'}).click();await page.locator('#patLinkForm [name=app_id]').fill('test-app');await page.locator('#patLinkForm [name=token]').fill('test-token');await page.locator('#patLinkForm button').click();await page.waitForSelector('#linkResults:not([hidden])');assert.equal(await page.locator('#accountDialog').isVisible(),false);await page.locator('#derivAccountChoices button').last().click();assert.ok(calls.some(c=>c.path==='/api/deriv/select'));
 }
 if(fixture.path==='/ai'){
  await page.locator('[name=prompt]').fill('Orientação alterada durante as análises');await page.locator('[name=api_key]').fill('draft-ai-key');await page.locator('#testAI').click();await page.waitForFunction(()=>document.getElementById('aiTestTitle').textContent==='IA funcionando');
  assert.ok(calls.some(c=>c.path==='/api/ai/test'));assert.ok(!calls.some(c=>c.path==='/api/ai'&&c.method==='PUT'));assert.equal(ai.prompt,'Aguardar quando houver dúvida');assert.equal(await page.locator('[name=enabled]').isChecked(),false);assert.equal(await page.locator('[name=api_key]').inputValue(),'draft-ai-key');
  await page.locator('[name=api_key]').fill('bad-key');await page.locator('#testAI').click();await page.waitForFunction(()=>document.getElementById('aiTestResult').classList.contains('failed'));assert.ok((await page.locator('#aiTestMessage').textContent()).includes('chave de API recusada'));
  await page.locator('[name=api_key]').fill('valid-fake-key');await page.locator('#aiForm button[type=submit]').click();await page.waitForFunction(()=>document.getElementById('toast').textContent.includes('salva'));assert.equal(ai.prompt,'Orientação alterada durante as análises');assert.equal(ai.provider,'gemini');
  await page.locator('#aiProvider').selectOption('groq');assert.equal(await page.locator('[name=model]').inputValue(),'openai/gpt-oss-20b');assert.equal(await page.locator('[name=api_key]').inputValue(),'');assert.equal(await page.locator('#aiKeyLink').getAttribute('href'),'https://console.groq.com/keys');await page.locator('[name=api_key]').fill('groq-fixture-key');await page.locator('#testAI').click();await page.waitForFunction(()=>document.getElementById('aiTestTitle').textContent==='IA funcionando');assert.ok((await page.locator('#aiTestDetails').textContent()).includes('Groq'));
  await page.locator('#aiPreviewPanel summary').click();const option=await page.locator('#aiPreviewAsset option').nth(1).getAttribute('value');await page.locator('#aiPreviewAsset').selectOption(option);const starts=calls.filter(c=>c.path.endsWith('/start')).length;await page.locator('#previewAI').click();await page.waitForFunction(()=>document.getElementById('aiTestTitle').textContent.includes('Aguardar (NONE)'));assert.ok((await page.locator('#aiTestMessage').textContent()).includes('leitura de teste'));assert.equal(calls.filter(c=>c.path.endsWith('/start')).length,starts);assert.equal(ai.provider,'gemini');

 }
 if(fixture.path==='/consensus'){
  await page.locator('#consensusEmpty').waitFor();await page.locator('#newConsensus').click();await page.locator('#consensusDialog').waitFor();assert.equal(await page.locator('[data-consensus-rule]').count(),20);assert.equal(await page.locator('[data-consensus-rule]:checked').count(),20);assert.equal(await page.locator('#consensusForm [name=quorum]').isDisabled(),true);assert.equal(await page.locator('#consensusVolumeNote').isVisible(),false);await page.locator('#consensusForm [name=name]').fill('Consenso configurado pelo site');if(process.env.UI_EMIT_PREVIEW){console.log('BINA_PREVIEW:consensus-editor-desktop:'+(await page.screenshot({type:'jpeg',quality:65})).toString('base64'));await page.setViewportSize({width:390,height:844});console.log('BINA_PREVIEW:consensus-editor-mobile:'+(await page.screenshot({type:'jpeg',quality:65})).toString('base64'));await page.setViewportSize({width:1440,height:1080});}const starts=calls.filter(c=>c.path.endsWith('/start')).length;await page.locator('#saveConsensus').click();await page.waitForFunction(()=>!document.getElementById('consensusDialog').open);assert.equal(consensus.profiles.length,1);assert.equal(calls.filter(c=>c.path.endsWith('/start')).length,starts);
  await page.locator('#consensusProfiles button').click();await page.locator('#consensusDialog').waitFor({state:'visible'});assert.equal(await page.locator('#consensusForm [name=version]').inputValue(),'1.0.1');await page.locator('#consensusRevision').selectOption('1.0.0');await page.locator('[data-consensus-rule][value=multi_confirm]').check();await page.locator('#consensusVolumeNote').waitFor();await page.locator('#consensusRuleSearch').fill('VWAP');assert.equal(await page.locator('.consensus-rule:visible').count(),2);await page.locator('#closeConsensus').click();
  await page.locator('summary',{hasText:'Histórico das regras participantes'}).click();await page.locator('#consensusStatsProfile').selectOption('script:consensus-ui');await page.locator('#consensusStatsAccount').selectOption('demo-key');await page.locator('#loadConsensusStats').click();await page.waitForFunction(()=>document.querySelectorAll('#consensusStatsRows tr').length===20);assert.ok((await page.locator('#consensusStatsRows').textContent()).includes('Sem amostra'));
  if(process.env.UI_EMIT_PREVIEW)console.log('BINA_PREVIEW:consensus-desktop:'+(await page.screenshot({type:'jpeg',quality:65})).toString('base64'));
 }
 if(fixture.path==='/history'){
  demo.trades=[{id:1,created:1796304000,symbol:'frxEURUSD',direction:'CALL',strategy_name:'Perfil de teste',strategy_version:'1.0.0',cycle_id:1,stake:1,currency:'USD',status:'settled',profit:.8,consensus_available:true}];await page.evaluate(()=>refresh());await page.getByRole('button',{name:'Conferir votos',exact:true}).click();await page.locator('#orderConsensusDialog').waitFor();assert.ok((await page.locator('#orderConsensusBody').textContent()).includes('EMA + ADX'));await page.locator('#closeOrderConsensus').click();
 }
 if(fixture.path==='/entry'){await page.locator('#entryFacts').waitFor();await page.waitForFunction(()=>document.getElementById('entryFacts').textContent.includes('Ativo · nível 1'));assert.ok((await page.locator('#entryFacts').textContent()).includes('Não registrado'));}
 if(fixture.path==='/strategies'){
  await page.waitForSelector('.strategy-tile');const count=catalog.items.length;assert.equal(await page.locator('.strategy-tile').count(),count);assert.equal(await page.locator('#strategyDialog').isVisible(),false);
  await page.locator('#strategyType').selectOption('python');assert.equal(await page.locator('.strategy-tile').count(),catalog.items.filter(i=>i.format==='python').length);await page.locator('#strategyType').selectOption('all');await page.locator('#strategySearch').fill('nome inexistente');await page.locator('#strategyEmpty').waitFor();assert.equal(await page.locator('.strategy-tile').count(),0);await page.locator('#strategySearch').fill('');
  real.running=true;await page.evaluate(()=>refresh());await page.locator('#strategyLockHint:not([hidden])').waitFor();assert.equal(await page.locator('#openStrategyUpload').isDisabled(),false);await page.locator('#openStrategyUpload').click();assert.equal(await page.locator('#importStrategy').isDisabled(),true);assert.equal(await page.locator('#validateStrategy').isDisabled(),false);
  await page.locator('[name=file]').setInputFiles({name:'nova-estrategia.json',mimeType:'application/json',buffer:fs.readFileSync('app/strategy_examples/estrategia_base.json')});await page.locator('#validateStrategy').click();await page.waitForFunction(()=>document.getElementById('strategyValidation').textContent.includes('Arquivo válido'));assert.equal(catalog.items.length,count);
  real.running=false;await page.evaluate(()=>refresh());await page.locator('#importStrategy').waitFor({state:'visible'});await page.waitForFunction(()=>!document.getElementById('importStrategy').disabled);await page.locator('#importStrategy').click();await page.waitForFunction(()=>!document.getElementById('strategyDialog').open);await page.waitForFunction(n=>document.querySelectorAll('.strategy-tile').length===n,count+1);
  assert.ok(calls.some(c=>c.path==='/api/strategies/validate'));assert.ok(calls.some(c=>c.path==='/api/strategies'&&c.method==='POST'));await page.locator('#openStrategyUpload').click();assert.equal(await page.locator('[name=file]').inputValue(),'');await page.locator('#closeStrategyUpload').click();
 }
 if(fixture.path==='/telegram'){await page.locator('[name=chat_id]').fill('1234');await page.locator('[name=token]').fill('123456:'+'a'.repeat(30));await page.locator('#telegramCheck').click();await page.waitForFunction(()=>document.getElementById('toast').textContent.includes('Token validado'));assert.ok(calls.findIndex(c=>c.path==='/api/telegram'&&c.method==='PUT')<calls.findIndex(c=>c.path==='/api/telegram/check'));assert.ok(!calls.some(c=>c.path==='/api/telegram/test'));}
 if(fixture.path==='/'&&fixture.role==='admin'&&process.env.UI_EMIT_PREVIEW){console.log('BINA_PREVIEW:dashboard-desktop:'+(await page.screenshot({type:'jpeg',quality:65})).toString('base64'));}
 if(fixture.path==='/'&&fixture.role==='admin'&&process.env.UI_SCREENSHOT_DIR){await page.screenshot({path:process.env.UI_SCREENSHOT_DIR+'/dashboard-desktop.png'});await page.setViewportSize({width:390,height:844});await page.screenshot({path:process.env.UI_SCREENSHOT_DIR+'/dashboard-mobile.png'});}
 for(const width of [1440,390]){await page.setViewportSize({width,height:900});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),fixture.path+' overflow at '+width)}
 assert.deepEqual(errors,[],fixture.path);await context.close();
 }
 console.log(`Browser checks passed: ${fixtures.pages.length} page/role combinations, desktop/mobile, account-scoped operations, dialogs, OAuth, prompt editing, Telegram and no external requests.`);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
