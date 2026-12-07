"""DOM/API fixtures only; no broker or network."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import json
from html.parser import HTMLParser
from app.pages import PAGES,render_page
from app.brokers.catalog import CATALOG
from app.brokers import registry
from app.core import Journal
from app.strategies import StrategyStore,BUILTIN
from app.operations import OperationStore,OperationPlan
from app.cycles import OperationCycles
from app.consensus import catalog as consensus_catalog
from app.packaged_strategies import register_packaged
from app.performance import report as performance_report
from app.engine import Engine
from app.core import Settings
from test_robot import FakeBroker
from unittest.mock import patch
class DOM(HTMLParser):
    def __init__(self):super().__init__();self.root={'tag':'document','attrs':{},'children':[]};self.stack=[self.root]
    def handle_starttag(self,tag,attrs):
        node=dict(tag=tag,attrs=dict(attrs),children=[]);self.stack[-1]['children'].append(node)
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:self.stack.append(node)
    def handle_endtag(self,tag):
        if self.stack[-1]['tag']==tag:self.stack.pop()
j=Journal(':memory:');j.account='D';j.currency='USD';store=StrategyStore(j);ops=OperationStore(j,store)
item=store.add((Path(__file__).resolve().parents[1]/'app/strategy_examples/estrategia_base.json').read_bytes());py=store.add((Path(__file__).resolve().parents[1]/'app/strategy_examples/estrategia_base.py').read_bytes(),'python')
ops.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=BUILTIN),dict(symbol='frxGBPUSD',strategy_id=item['id'])]))
register_packaged(store)
cycles=OperationCycles(j)
assets=[]
for a in ops.get():assets.append({**a.model_dump(),'strategy':store.metadata(a.strategy_id,a.config(j.config())),'cycle':cycles.status(a),'analysis':dict(candles=[dict(close=1),dict(close=2)],reason='Teste local',signal=None,analyzed_at=0)})
status=dict(mode='demo',account='D',running=False,connected=True,configured=True,reconnecting=False,evaluating=False,reason='Simulação local',balance=100,currency='USD',last_balance_at=0,operations=assets,exposure=dict(count=0,stake=0,uncertain=False),unresolved=0,open_orders=[],config=j.config().model_dump(),metrics=j.metrics(),trades=[],logs=[],report=None,rejections=[],auth_type='oauth',auth_expires_at=1999999999,auth_expired=False,reconnection=dict(auto_resume=True,waiting=[]),calendar=dict(configured=False,error='',events=0,updated_at=0))
fixtures=[]
for role in ('admin','operator'):
    for path,_,_,_,restricted,_ in PAGES:
        if restricted and role!='admin':continue
        dom=DOM();dom.feed(render_page(path,role));fixtures.append(dict(path=path,role=role,tree=dom.root,html=render_page(path,role)))
for role in ('admin','operator'):
    html=render_page('/entry',role);dom=DOM();dom.feed(html);fixtures.append(dict(path='/entry',role=role,tree=dom.root,html=html))
pj=Journal(':memory:');pb=FakeBroker();pb.account='D';pe=Engine(pj,pb);pj.currency='USD'
pc={**consensus_catalog()['original_defaults'],'name':'Consenso original de teste'}
pm=pe.strategies.add(json.dumps(pc).encode(),'consensus')
pe.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=BUILTIN),dict(symbol='frxGBPUSD',strategy_id=pm['id'])]));pe.running=True;pe.active_symbols={'frxEURUSD','frxGBPUSD'}
for i in range(40):
    symbol='frxEURUSD' if i<20 else 'frxGBPUSD';meta=pe.strategies.metadata(BUILTIN if i<20 else pm['id'],Settings())
    with patch('app.core.time.time',return_value=1796304000+i*3600):oid=pj.reserve('D',Settings(symbol=symbol),i*60,'CALL',strategy=meta,analysis={'engine_revision':'upstream-a3c79c4'} if i>=20 else None)
    pj.update(oid,status='settled',profit=.8 if i<20 else -1,settled=1796304000+i*3600+900)
pr=performance_report(pe,now=1796462400)
pd={g['sha256']:performance_report(pe,detail=(g['strategy_id'],g['version'],g['sha256']),now=1796462400) for g in pr['strategies']}
print(json.dumps(dict(performance=pr,performance_details=pd,consensus=consensus_catalog(),brokers=[{**p,**registry.capabilities(p['id'])} for p in CATALOG],pages=fixtures,status=status,analytics=j.analytics(),catalog=dict(items=[{**i,'used_by':ops.uses(i['id'])} for i in store.list()]),py=py)))
