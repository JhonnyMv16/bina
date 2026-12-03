'use strict';
const {spawnSync}=require('node:child_process'),fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const result=spawnSync(process.env.PYTHON||'python',['tests/ui_fixtures.py'],{encoding:'utf8',maxBuffer:10*1024*1024});if(result.status!==0)throw Error(result.stderr);
const fixtures=JSON.parse(result.stdout),source=fs.readFileSync('app/static/app.js','utf8'),operations=fs.readFileSync('app/static/operations.js','utf8');
(async()=>{
for(const fixture of fixtures.pages){
 const ids={},events={},calls=[];let intervals=0;const status=structuredClone(fixtures.status),catalog=structuredClone(fixtures.catalog);
 class Element{
  constructor(tag='div',attrs={}){this.tag=tag;this.attrs=attrs;this.children=[];this.events={};this.dataset={};this.value=attrs.value||'';this.type=attrs.type||(tag==='button'?'submit':'text');this.name=attrs.name;this.hidden='hidden' in attrs;this.disabled='disabled' in attrs;this.checked='checked' in attrs;this.textContent='';this.files=[{name:'test.json',size:100}];const classes=new Set();this.classList={toggle:(k,on)=>{const v=on??!classes.has(k);v?classes.add(k):classes.delete(k);return v},remove:k=>classes.delete(k)};}
  append(...nodes){for(let n of nodes){if(typeof n!=='object'){const t=new Element('#text');t.textContent=String(n);n=t}n.parent=this;this.children.push(n)}}
  replaceChildren(...n){this.children=[];this.append(...n)}
  remove(){this.parent.children=this.parent.children.filter(n=>n!==this)}
  setAttribute(k,v){this.attrs[k]=v;this[k]=v}addEventListener(k,fn){this.events[k]=fn}focus(){}contains(n){return this===n||this.children.some(c=>c.contains(n))}scrollIntoView(){}reset(){}reportValidity(){return true}
  querySelectorAll(selector){const out=[];const match=n=>selector==='[name]'?!!n.name:selector==='[data-admin]'?'data-admin'in n.attrs:selector==='button[type=submit]'?n.tag==='button'&&n.type==='submit':n.tag===selector;const walk=n=>{for(const c of n.children){if(match(c))out.push(c);walk(c)}};walk(this);return out}
  querySelector(s){return this.querySelectorAll(s)[0]||null}
  get elements(){const out=[];const walk=n=>{for(const c of n.children){if(['input','select','button','fieldset'].includes(c.tag))out.push(c);walk(c)}};walk(this);for(const e of out)if(e.name)out[e.name]=e;out.namedItem=k=>out.find(e=>e.name===k);return out}
 }
 const build=n=>{const e=new Element(n.tag,n.attrs);if(n.attrs.id)ids[n.attrs.id]=e;for(const c of n.children)e.append(build(c));if(e.tag==='select')e.value=e.children.find(c=>'selected'in c.attrs)?.value||e.children[0]?.value||'';return e};const root=build(fixture.tree);
 class FormDataMock{constructor(form){this.map=new Map();for(const e of form.elements)if(e.name)this.map.set(e.name,e.type==='file'?e.files[0]:String(e.value))}get(k){return this.map.get(k)}set(k,v){this.map.set(k,v)}[Symbol.iterator](){return this.map[Symbol.iterator]()}}
 const ctx=vm.createContext({console,FormData:FormDataMock,Option:class extends Element{constructor(text,value){super('option',{value});this.textContent=text}},document:{getElementById:id=>ids[id]||null,createElement:tag=>new Element(tag),createTextNode:text=>{const e=new Element('#text');e.textContent=text;return e},createElementNS:(_,tag)=>new Element(tag),querySelectorAll:s=>s.startsWith('#')?(ids[s.split(' ')[0].slice(1)]?.querySelectorAll(s.split(' ')[1])||[]):root.querySelectorAll(s),addEventListener:(k,fn)=>events[k]=fn},window:{location:{pathname:fixture.path,assign:()=>{throw Error('unexpected redirect')}},confirm:()=>true},setTimeout:()=>0,setInterval:()=>intervals++,fetch:async(url,opts)=>{
  calls.push({url,opts});let data;
  if(url==='/api/auth/me')data={id:1,username:'test',role:fixture.role};else if(url==='/api/status')data=status;
  else if(url.startsWith('/api/analytics?'))data=fixtures.analytics;else if(url==='/api/strategies'&&opts.method==='GET')data=catalog;
  else if(url==='/api/operations')data={mode:'demo',account:'D',assets:status.operations};
  else if(url.startsWith('/api/operations?')&&opts.method==='PUT'){const body=JSON.parse(opts.body);assert.equal(body.assets.length,5);for(const a of body.assets){assert.equal(typeof a.profit_target,'number');assert.equal(typeof a.max_loss,'number');assert.ok(Array.isArray(a.allowed_hours));assert.ok(a.min_payout<=2);}status.operations=body.assets.map(a=>({...a,strategy:catalog.items.find(i=>i.id===a.strategy_id),cycle:{...fixtures.status.operations[0].cycle,profit_target:a.profit_target,max_loss:a.max_loss},analysis:{candles:[],reason:'Saved'}}));data={ok:true};}
  else if(url==='/api/users')data=[{id:1,username:'admin',role:'admin',active:1,created:1}];else if(url==='/api/accounts')data={demo:{},real:{}};else if(url==='/api/telegram')data={recent:[],queue:0};
  else if(url==='/api/strategies/validate'||url==='/api/strategies'&&opts.method==='POST')data=catalog.items[1];
  else throw Error('Unexpected API '+url);
  return{status:200,ok:true,json:async()=>data};
 }});
 vm.runInContext(source,ctx);vm.runInContext(operations,ctx);await events.DOMContentLoaded();
 assert.equal(ids.toast.textContent,'',fixture.path+' '+ids.toast.textContent);assert.equal(intervals,1);assert.equal(calls.some(c=>c.url.startsWith('/api/analytics?')),!!ids.period);
 if(fixture.path==='/'){for(const id of ['start','stop','connect','operationPlanForm','limitsForm'])assert.equal(ids[id],undefined);assert.ok(ids.pairPerformance)}
 if(ids.limitsFields)assert.equal(ids.limitsFields.disabled,fixture.role!=='admin');
 if(ids.operationFields){assert.equal(ids.operationFields.disabled,fixture.role!=='admin');assert.equal(ids.assetsEditor.children.length,2);
  if(fixture.role==='admin'){
   for(let i=0;i<6;i++)ids.addAsset.events.click();assert.equal(ids.assetsEditor.children.length,5);assert.equal(ids.start.disabled,true);
   const pairs=['frxUSDJPY','frxAUDUSD','frxEURJPY'];for(let i=2;i<5;i++){const fields=ids.assetsEditor.children[i].querySelectorAll('[name]');const strategy=fields.find(f=>f.name==='strategy_id');assert.equal(strategy.value,'','new rows must never choose a strategy by default');fields.find(f=>f.name==='symbol').value=pairs[i-2];strategy.value=i===4?fixtures.py.id:catalog.items[1].id;}
   await ids.operationPlanForm.events.submit({preventDefault(){},target:ids.operationPlanForm});assert.equal(ids.assetsEditor.children.length,5);assert.equal(ids.start.disabled,false);assert.ok(calls.some(c=>c.url.startsWith('/api/operations?mode=demo&account=D')));
  }
 }
 if(ids.strategyRows)assert.equal(ids.strategySelection,undefined);
}
console.log(`UI smoke: ${fixtures.pages.length} page/role combinations; dashboard separation, permissions, five-pair cap, explicit strategies and plan serialization passed (simulated DOM/API).`);
})().catch(e=>{console.error(e);process.exitCode=1});
