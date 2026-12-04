'use strict';
const {spawnSync}=require('node:child_process'),fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const result=spawnSync(process.env.PYTHON||'python',['tests/ui_fixtures.py'],{encoding:'utf8',maxBuffer:10*1024*1024});if(result.status!==0)throw Error(result.stderr);
const fixtures=JSON.parse(result.stdout),source=fs.readFileSync('app/static/app.js','utf8'),operations=fs.readFileSync('app/static/operations.js','utf8');
const callback=fs.readFileSync('app/static/deriv-return.js','utf8');
for(const target of ['/settings?deriv=authorized','/settings?deriv=failed','https://attacker.example']){
 let history='',destination='';vm.runInNewContext(callback,{document:{getElementById:()=>({getAttribute:()=>target})},window:{history:{replaceState:(_,__,path)=>history=path},location:{replace:url=>destination=url}}});
 assert.equal(history,'/deriv/callback');assert.equal(destination,target.startsWith('/settings?')?target:'/settings');
}
(async()=>{
for(const fixture of fixtures.pages){
 const ids={},events={},calls=[];let intervals=0,redirect='';const status=structuredClone(fixtures.status),catalog=structuredClone(fixtures.catalog),accounts={demo:{},real:{}},link={config:{},accounts:[],ticket:'',message:''},telegram={enabled:false,recent:[],queue:0},ai={enabled:false,model:'gpt-6.2-sol',prompt:'Aguardar quando houver dúvida',max_calls_day:50,calls_today:0};
 class Element{
  constructor(tag='div',attrs={}){this.tag=tag;this.attrs=attrs;this.children=[];this.events={};this.dataset={};this.value=attrs.value||'';this.type=attrs.type||(tag==='button'?'submit':'text');this.name=attrs.name;this.hidden='hidden' in attrs;this.disabled='disabled' in attrs;this.checked='checked' in attrs;this.textContent='';this.files=[{name:'test.json',size:100}];const classes=new Set();this.classList={toggle:(k,on)=>{const v=on??!classes.has(k);v?classes.add(k):classes.delete(k);return v},remove:k=>classes.delete(k)};}
  append(...nodes){for(let n of nodes){if(typeof n!=='object'){const t=new Element('#text');t.textContent=String(n);n=t}n.parent=this;this.children.push(n)}}
  replaceChildren(...n){this.children=[];this.append(...n)}
  remove(){this.parent.children=this.parent.children.filter(n=>n!==this)}
  setAttribute(k,v){this.attrs[k]=v;this[k]=v}addEventListener(k,fn){this.events[k]=fn}focus(){}contains(n){return this===n||this.children.some(c=>c.contains(n))}scrollIntoView(){}reset(){}reportValidity(){return true}
  querySelectorAll(selector){const out=[];const match=n=>selector==='[name]'?!!n.name:selector==='[data-admin]'?'data-admin'in n.attrs:selector==='button[type=submit]'?n.tag==='button'&&n.type==='submit':n.tag===selector;const walk=n=>{for(const c of n.children){if(match(c))out.push(c);walk(c)}};walk(this);return out}
  querySelector(s){return this.querySelectorAll(s)[0]||null}
  get elements(){const out=[];const walk=n=>{for(const c of n.children){if(['input','select','textarea','button','fieldset'].includes(c.tag))out.push(c);walk(c)}};walk(this);for(const e of out)if(e.name)out[e.name]=e;out.namedItem=k=>out.find(e=>e.name===k);return out}
 }
 const build=n=>{const e=new Element(n.tag,n.attrs);if(n.attrs.id)ids[n.attrs.id]=e;for(const c of n.children)e.append(build(c));if(e.tag==='select')e.value=e.children.find(c=>'selected'in c.attrs)?.value||e.children[0]?.value||'';return e};const root=build(fixture.tree);
 class FormDataMock{constructor(form){this.map=new Map();for(const e of form.elements)if(e.name)this.map.set(e.name,e.type==='file'?e.files[0]:String(e.value))}get(k){return this.map.get(k)}set(k,v){this.map.set(k,v)}[Symbol.iterator](){return this.map[Symbol.iterator]()}}
 const ctx=vm.createContext({console,FormData:FormDataMock,Option:class extends Element{constructor(text,value){super('option',{value});this.textContent=text}},document:{getElementById:id=>ids[id]||null,createElement:tag=>new Element(tag),createTextNode:text=>{const e=new Element('#text');e.textContent=text;return e},createElementNS:(_,tag)=>new Element(tag),querySelectorAll:s=>s.startsWith('#')?(ids[s.split(' ')[0].slice(1)]?.querySelectorAll(s.split(' ')[1])||[]):root.querySelectorAll(s),addEventListener:(k,fn)=>events[k]=fn},window:{location:{pathname:fixture.path,origin:'https://bina.example',search:'',assign:url=>{redirect=url}},confirm:()=>true},setTimeout:()=>0,setInterval:()=>intervals++,fetch:async(url,opts)=>{
  calls.push({url,opts});let data;
  if(url==='/api/auth/me')data={id:1,username:'test',role:fixture.role};else if(url==='/api/status')data=status;
  else if(url==='/api/symbols')data=['frxEURUSD','frxGBPUSD','frxUSDJPY','frxAUDUSD','frxEURJPY'].map(symbol=>({symbol,name:symbol.slice(3,6)+'/'+symbol.slice(6),market:'forex',suspended:false}));
  else if(url==='/api/reconnection'){status.reconnection={auto_resume:JSON.parse(opts.body).auto_resume,waiting:[]};data=status.reconnection;}
  else if(url==='/api/ai'){if(opts.method==='PUT'){const body=JSON.parse(opts.body);Object.assign(ai,body);delete ai.api_key;ai.key_configured=true;}data=structuredClone(ai);}
  else if(url==='/api/calendar')data={source:'Fonte de teste',events:1,items:[{at:1796304000,currency:'USD',impact:'High',title:'Evento sintético de teste'}],updated_at:1796304000,note:'Teste sem rede',error:''};
  else if(url.startsWith('/api/analytics?'))data=fixtures.analytics;else if(url==='/api/strategies'&&opts.method==='GET')data=catalog;
  else if(url==='/api/operations')data={mode:'demo',account:'D',assets:status.operations};
  else if(url.startsWith('/api/operations/asset')&&['POST','PUT'].includes(opts.method)){
   const body=JSON.parse(opts.body);if(body.stake>body.max_loss)return{status:422,ok:false,json:async()=>({detail:'Valor por entrada (10,00) maior que Perda máxima líquida (5,00). Reduza a entrada.',field_errors:[{field:'stake',message:'Corrija a entrada'}]})};assert.equal(typeof body.profit_target,'number');assert.equal(typeof body.max_loss,'number');assert.ok(Array.isArray(body.allowed_hours));assert.ok(body.min_payout<=2);assert.ok(url.endsWith('?mode=demo&account=D'));
   const asset={...body,active:false,strategy:catalog.items.find(i=>i.id===body.strategy_id),cycle:structuredClone(fixtures.status.operations[0].cycle),analysis:{reason:'Pronto para iniciar',candles:[]}};
   if(opts.method==='POST')status.operations.push(asset);else status.operations=status.operations.map(a=>a.symbol===body.symbol?asset:a);data={ok:true};
  }
  else if(url.startsWith('/api/operations/')&&(url.includes('/start?')||url.includes('/stop?'))){const symbol=decodeURIComponent(url.split('/')[3]),asset=status.operations.find(a=>a.symbol===symbol);asset.active=url.includes('/start?');status.running=status.operations.some(a=>a.active);data={ok:true};}
  else if(url.startsWith('/api/limits?')&&opts.method==='PUT'){const b=JSON.parse(opts.body);assert.deepEqual(Object.keys(b).sort(),['max_open_stake','max_open_trades']);assert.equal(typeof b.max_open_stake,'number');assert.equal(typeof b.max_open_trades,'number');data={ok:true}}
  else if(url==='/api/deriv/link')data=structuredClone(link);
  else if(url==='/api/deriv/pat'){const b=JSON.parse(opts.body);assert.equal(b.token,'test-only-pat');link.ticket='test-ticket';link.message='Escolha';link.accounts=[{account_id:'D',mode:'demo',currency:'USD'},{account_id:'R',mode:'real',currency:'USD'}];data=structuredClone(link)}
  else if(url==='/api/deriv/select'){const b=JSON.parse(opts.body);assert.equal(b.mode,'demo');assert.equal(b.account_id,'D');assert.equal(b.ticket,link.ticket);accounts.demo={account_id:'D',token_configured:true,auth_type:'pat'};data={ok:true}}
  else if(url==='/api/deriv/oauth'&&opts.method==='PUT'){link.config=JSON.parse(opts.body);link.accounts=[];link.message='';data={ok:true}}
  else if(url==='/api/deriv/oauth/start')data={url:'https://auth.deriv.com/oauth2/auth?test-only=1'};
  else if(url==='/api/users')data=[{id:1,username:'admin',role:'admin',active:1,created:1}];else if(url==='/api/accounts')data=structuredClone(accounts);else if(url==='/api/telegram'){if(opts.method==='PUT'){const body=JSON.parse(opts.body);Object.assign(telegram,body);telegram.token_configured=true;delete telegram.token;}data=structuredClone(telegram);}
  else if(url==='/api/telegram/check')data={ok:true,message:'Token validado e destino localizado.'};
  else if(url==='/api/telegram/test')data={ok:true};
  else if(url==='/api/strategies/validate'||url==='/api/strategies'&&opts.method==='POST')data=catalog.items[1];
  else throw Error('Unexpected API '+url);
  return{status:200,ok:true,json:async()=>data};
 }});
 vm.runInContext(source,ctx);vm.runInContext(operations,ctx);await events.DOMContentLoaded();
 assert.equal(ids.toast.textContent,'',fixture.path+' '+ids.toast.textContent);assert.equal(intervals,1);assert.equal(calls.some(c=>c.url.startsWith('/api/analytics?')),!!ids.period);
 if(fixture.path==='/'){for(const id of ['start','stop','connect','operationPlanForm','limitsForm'])assert.equal(ids[id],undefined);assert.ok(ids.pairPerformance)}
 if(ids.limitsFields)assert.equal(ids.limitsFields.disabled,fixture.role!=='admin');
 if(ids.limitsForm&&fixture.role==='admin'){await ids.limitsForm.events.submit({preventDefault(){},target:ids.limitsForm});assert.ok(calls.some(c=>c.url.startsWith('/api/limits?mode=demo&account=D')))}
 if(ids.patLinkForm){
  assert.equal(ids.patLinkForm.parent.tag,'details');assert.equal('open' in ids.patLinkForm.parent.attrs,false,'PAT must be collapsed by default');
  assert.equal(ids.oauthConfigForm.elements.redirect_uri.value,'https://bina.example/deriv/callback');assert.equal(ids.oauthAuthorize.disabled,true);
  ids.patLinkForm.elements.app_id.value='pat-app';ids.patLinkForm.elements.token.value='test-only-pat';
  await ids.patLinkForm.events.submit({preventDefault(){},target:ids.patLinkForm});assert.equal(ids.patLinkForm.elements.token.value,'');assert.equal(ids.derivAccountChoices.children.length,2);
  await ids.derivAccountChoices.children[0].querySelector('button').events.click();assert.ok(calls.some(c=>c.url==='/api/deriv/select'));
  ids.oauthConfigForm.elements.client_id.value='oauth-app';await ids.oauthConfigForm.events.submit({preventDefault(){},target:ids.oauthConfigForm});assert.equal(ids.oauthAuthorize.disabled,false);
  await ids.oauthAuthorize.events.click({target:ids.oauthAuthorize});assert.ok(redirect.startsWith('https://auth.deriv.com/oauth2/auth?'));
 }
 if(ids.aiForm){ids.aiForm.elements.api_key.value='fake-ai-key';await ids.aiForm.events.submit({preventDefault(){},target:ids.aiForm});assert.equal(ids.aiForm.elements.api_key.value,'');assert.ok(calls.some(c=>c.url==='/api/ai'&&c.opts.method==='PUT'))}
 if(ids.telegramForm){ids.telegramForm.elements.chat_id.value='1234';ids.telegramForm.elements.token.value='123456:'+('a'.repeat(30));await ids.telegramCheck.events.click({target:ids.telegramCheck});assert.equal(ids.telegramForm.elements.token.value,'');const check=calls.findIndex(c=>c.url==='/api/telegram/check'),save=calls.findIndex(c=>c.url==='/api/telegram'&&c.opts.method==='PUT');assert.ok(check>save);assert.equal(calls.some(c=>c.url==='/api/telegram/test'),false);await ids.telegramTest.events.click({target:ids.telegramTest});assert.ok(calls.some(c=>c.url==='/api/telegram/test'))}
 if(ids.operationFields){
  assert.equal(ids.operationFields.disabled,fixture.role!=='admin');assert.equal(ids.assetsEditor.children.length,1);
  for(const id of ['start','stop','connect'])assert.equal(ids[id],undefined,'global controls must be absent');
  assert.ok(calls.some(c=>c.url==='/api/symbols'),'currency catalog loads automatically');
  assert.equal(ids.analysisCards.children.length,2);
  const findButton=(i,action)=>ids.analysisCards.children[i].querySelectorAll('button').find(b=>b.dataset.action===action);
  await findButton(0,'start').events.click();assert.equal(status.operations[0].active,true);assert.equal(status.operations[1].active,undefined);assert.equal(ids.mode.disabled,false);
  status.available_modes={demo:true,real:false};ids.mode.value='real';await ids.mode.events.change({target:ids.mode});assert.equal(ids.mode.value,'demo');assert.ok(ids.toast.textContent.includes('ainda não foi vinculada'));assert.equal(status.operations[0].active,true);
  if(fixture.role==='admin'){
   ids.autoResume.checked=true;await ids.reconnectionForm.events.submit({preventDefault(){},target:ids.reconnectionForm});assert.equal(status.reconnection.auto_resume,true);
   assert.equal(ids.operationFields.disabled,false,'adding must remain available while another pair analyzes');
   const fields=()=>ids.assetsEditor.querySelectorAll('[name]');
   const add=async(symbol)=>{const f=fields(),currency=f.find(e=>e.name==='symbol'),strategy=f.find(e=>e.name==='strategy_id');assert.equal(currency.tag,'select');assert.equal(currency.value,'');assert.equal(strategy.value,'');currency.value=symbol;strategy.value=fixtures.py.id;if(symbol==='frxUSDJPY'){f.find(e=>e.name==='stake').value=10;await ids.operationPlanForm.events.submit({preventDefault(){},target:ids.operationPlanForm});assert.equal(ids.assetError.hidden,false);assert.equal(currency.value,symbol);assert.equal(f.find(e=>e.name==='stake').attrs['aria-invalid'],'true');f.find(e=>e.name==='stake').value=1;f.find(e=>e.name==='profit_target').value=50;}await ids.operationPlanForm.events.submit({preventDefault(){},target:ids.operationPlanForm});assert.equal(fields().find(e=>e.name==='symbol').value,'','successful save clears currency');assert.equal(fields().find(e=>e.name==='strategy_id').value,'','successful save clears strategy');};
   await add('frxUSDJPY');assert.equal(ids.analysisCards.children.length,3);assert.equal(status.operations[0].active,true);assert.equal(status.operations[2].active,false);
   await findButton(1,'edit').events.click();assert.equal(fields().find(e=>e.name==='symbol').value,'frxGBPUSD');fields().find(e=>e.name==='stake').value=2;await ids.operationPlanForm.events.submit({preventDefault(){},target:ids.operationPlanForm});assert.equal(status.operations[1].stake,2);assert.equal(status.operations[0].active,true);
   await add('frxAUDUSD');await add('frxEURJPY');assert.equal(status.operations.length,5);assert.equal(ids.operationFields.disabled,true);
   await findButton(1,'edit').events.click();assert.equal(ids.operationFields.disabled,false,'editing remains possible at five currencies');
  }
  await findButton(0,'stop').events.click();assert.equal(status.operations[0].active,false);assert.equal(status.operations[0].cycle.id,fixtures.status.operations[0].cycle.id);
 }
 if(ids.calendarRows){assert.ok(calls.some(c=>c.url==='/api/calendar'));assert.equal(ids.calendarRows.children.length,1);assert.ok(ids.calendar.textContent.includes('Fonte de teste'))}
 if(ids.strategyRows)assert.equal(ids.strategySelection,undefined);
}
console.log(`UI smoke: ${fixtures.pages.length} page/role combinations; independent start/stop, add during analysis, clear draft, edit saved rows, currency dropdown, real-mode hint, calendar and OAuth passed (simulated DOM/API).`);
})().catch(e=>{console.error(e);process.exitCode=1});
