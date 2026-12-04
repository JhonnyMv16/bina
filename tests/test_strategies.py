"""Declarative strategies, selection, replay and execution safeguards. Simulated brokers only."""
import copy
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from fastapi.testclient import TestClient
from app.core import Candle,Journal,Settings,backtest
from app.engine import Engine
from app.operations import OperationPlan
from app.strategies import Strategy,StrategyStore,BUILTIN,MAX_BYTES
from test_robot import FakeBroker,NOW,candles

BASE=Path(__file__).resolve().parents[1]/'app/strategy_examples/estrategia_base.json'
HEADERS={'X-Robot-Request':'1'}


def source():
    value=json.loads(BASE.read_text())
    value.update(name='Teste de regras',min_candles=20,indicators={})
    value['entry']={'call':{'left':{'series':'close','offset':0},'op':'gt','right':{'value':0}},
                    'put':{'left':{'series':'close','offset':0},'op':'lt','right':{'value':0}}}
    return value


def raw(value=None):return json.dumps(value if value is not None else source()).encode()


class ScriptTests(unittest.TestCase):
    def test_base_file_and_flat_market(self):
        script=Strategy.parse(BASE.read_bytes())
        self.assertEqual(script.required,100);self.assertIsNone(script.signal(candles(120)))
        self.assertEqual(Strategy.parse(script.text.encode()).sha,script.sha)

    def test_non_json_executable_duplicate_and_oversized_inputs_rejected(self):
        for bad in [b'import os; os.system("id")',b'<script>alert(1)</script>',b'{"name":1,"name":2}',b'\xff',b' '* (MAX_BYTES+1),b'['*1000+b']'*1000]:
            with self.subTest(bad=bad[:25]),self.assertRaises(ValueError):Strategy.parse(bad)

    def test_schema_rejects_unknown_fields_types_nan_and_future_offsets(self):
        invalid=[]
        for key,value in [('schema_version',2),('schema_version',True),('timeframe_seconds',61),('min_candles',481),('name','x'),('name',' '*100+'abc'),('version','1/2'),('python','exec()')]:
            doc=source();doc[key]=value;invalid.append(doc)
        for operand in [{'series':'close','offset':-1},{'series':'close','offset':11},{'series':'missing','offset':0},{'value':float('nan')},{'value':True},{'value':1e20},{'value':10**400}]:
            doc=source();doc['entry']['call']['left']=operand;invalid.append(doc)
        for doc in invalid:
            with self.subTest(doc=doc),self.assertRaises(ValueError):Strategy.parse(raw(doc))

    def test_rule_depth_empty_group_and_indicator_limits(self):
        invalid=[]
        for rule in [{'all':[]},{'any':[]},{'left':{'value':1},'op':'execute','right':{'value':0}}]:
            doc=source();doc['entry']['call']=rule;invalid.append(doc)
        doc=source();rule=doc['entry']['call']
        for _ in range(8):rule={'all':[rule]}
        doc['entry']['call']=rule;invalid.append(doc)
        for indicators in [{'close':{'type':'ema','period':9,'source':'close'}},{'x':{'type':'unknown','period':9,'source':'close'}},{'x':{'type':'ema','period':151,'source':'close'}},{f'x{i}':{'type':'ema','period':9,'source':'close'} for i in range(13)}]:
            doc=source();doc['indicators']=indicators;invalid.append(doc)
        for doc in invalid:
            with self.assertRaises(ValueError):Strategy.parse(raw(doc))

    def test_crosses_offsets_groups_and_conflicting_signals(self):
        doc=source();doc['entry']['call']={'left':{'series':'close','offset':0},'op':'crosses_above','right':{'value':1}}
        doc['entry']['put']={'left':{'series':'close','offset':0},'op':'crosses_below','right':{'value':1}}
        strategy=Strategy.parse(raw(doc));rows=candles(30)
        rows[-1]=Candle(epoch=rows[-1].epoch,open=1,high=2,low=1,close=2)
        self.assertEqual(strategy.signal(rows),'CALL')
        rows[-1]=Candle(epoch=rows[-1].epoch,open=1,high=1,low=.5,close=.5)
        self.assertEqual(strategy.signal(rows),'PUT')
        self.assertIsNone(strategy.signal(rows[:10]))
        doc=source();doc['entry']['call']={'all':[doc['entry']['call'],{'any':[doc['entry']['call']]}]}
        self.assertEqual(Strategy.parse(raw(doc)).signal(rows),'CALL')
        doc['entry']['put']=copy.deepcopy(doc['entry']['call'])
        self.assertIsNone(Strategy.parse(raw(doc)).signal(rows))

    def test_sma_rsi_and_ema_rule_values(self):
        doc=source();doc['indicators']={'s':{'type':'sma','period':5,'source':'close'},'r':{'type':'rsi','period':5,'source':'close'},'e':{'type':'ema','period':5,'source':'close'}}
        doc['entry']['call']={'all':[{'left':{'series':'r','offset':0},'op':'eq','right':{'value':100}}, {'left':{'series':'close','offset':0},'op':'gt','right':{'series':'s','offset':0}}, {'left':{'series':'close','offset':1},'op':'gt','right':{'series':'e','offset':1}}]}
        rows=[Candle(epoch=i*60,open=i+1,close=i+1,high=i+1,low=i+1) for i in range(100)]
        self.assertEqual(Strategy.parse(raw(doc)).signal(rows),'CALL')
        rows=list(reversed(rows))
        self.assertIsNone(Strategy.parse(raw(doc)).signal(rows))

    def test_custom_backtest_has_next_bar_entry_and_no_future_inputs(self):
        rows=candles(400);strategy=Strategy.parse(raw());seen=[]
        def decision(history,config):seen.append(history[-1].epoch);return strategy.signal(history,config)
        first=backtest(rows,Settings(),decision=decision,warmup=strategy.required)
        self.assertEqual(first['deals'][0]['epoch'],rows[280].epoch)
        self.assertEqual(seen[0],rows[279].epoch)
        changed=list(rows);changed[-1]=Candle(epoch=rows[-1].epoch,open=1,high=2,low=1,close=2)
        second=backtest(changed,Settings(),decision=strategy.signal,warmup=strategy.required)
        self.assertEqual(first['deals'][:-1],second['deals'][:-1]);self.assertAlmostEqual(second['pnl'],.8)


class StoreTests(unittest.TestCase):
    def test_selection_versions_and_order_metadata_survive_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'database');j=Journal(path);store=StrategyStore(j)
            self.assertEqual(store.selected(),BUILTIN)
            item=store.add(raw());store.select(item['id'],'demo')
            self.assertEqual(store.selected('real'),BUILTIN)
            j.reserve('DEMO',Settings(),60,'CALL',strategy=item);j.db.close()
            j=Journal(path);store=StrategyStore(j)
            self.assertEqual(store.selected('demo'),item['id']);self.assertEqual(store.get(item['id']).sha,item['sha256'])
            order=j.unresolved()[0];self.assertEqual(order['strategy_sha256'],item['sha256']);self.assertEqual(order['strategy_version'],'1.0.0');j.db.close()

    def test_immutable_versions_duplicates_and_selected_delete_guard(self):
        j=Journal(':memory:');store=StrategyStore(j);item=store.add(raw())
        with self.assertRaises(ValueError):store.add(raw())
        changed=source();changed['description']='alterada'
        with self.assertRaisesRegex(ValueError,'versão'):store.add(raw(changed))
        changed['version']='1.0.1';new=store.add(raw(changed));self.assertNotEqual(new['id'],item['id'])
        store.select(item['id'],'real')
        with self.assertRaises(ValueError):store.remove(item['id'])
        with self.assertRaises(ValueError):store.remove(BUILTIN)
        store.select(BUILTIN,'real');store.remove(item['id'])
        with self.assertRaises(ValueError):store.get(item['id'])
        j.db.close()

    def test_corrupted_or_missing_strategy_is_not_silently_replaced(self):
        j=Journal(':memory:');store=StrategyStore(j);item=store.add(raw())
        j.db.execute('UPDATE strategies SET sha256=? WHERE id=?',('wrong',item['id']));j.db.commit()
        with self.assertRaisesRegex(ValueError,'Integridade'):store.get(item['id'])
        with self.assertRaises(ValueError):store.select('missing','demo')
        self.assertEqual(store.selected('demo'),BUILTIN);j.db.close()

    def test_legacy_orders_migrate_in_place(self):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'db');db=sqlite3.connect(path)
            db.executescript('''CREATE TABLE orders(id INTEGER PRIMARY KEY,account TEXT NOT NULL,symbol TEXT NOT NULL,candle INTEGER NOT NULL,direction TEXT NOT NULL,stake REAL NOT NULL,created REAL NOT NULL,status TEXT NOT NULL,contract_id TEXT,profit REAL,settled REAL,UNIQUE(account,symbol,candle)); INSERT INTO orders VALUES(7,'D','TEST',60,'CALL',1,1,'uncertain',NULL,NULL,NULL);''');db.close()
            j=Journal(path);row=j.unresolved()[0]
            self.assertEqual(row['id'],7);self.assertEqual(row['status'],'uncertain');self.assertEqual(row['strategy_id'],BUILTIN);j.db.close()


class CustomEngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=FakeBroker();self.e=Engine(self.j,self.b)
        self.clock=patch('app.engine.time.time',return_value=NOW);self.clock.start()
        item=self.e.strategies.add(raw());self.item=item;self.e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=item['id'])]))
    async def asyncTearDown(self):self.clock.stop();self.j.db.close()

    async def test_selected_custom_rules_drive_buy_and_metadata(self):
        with patch('app.engine.signal',side_effect=AssertionError('builtin should not run')):
            await self.e.start();await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertEqual(self.j.unresolved()[0]['strategy_id'],self.item['id'])
        self.assertEqual(self.e.analysis['frxEURUSD']['signal']['strategy_id'],self.item['id'])

    async def test_custom_rules_cannot_bypass_risk_payout_or_pause(self):
        self.b.pay=1.1;await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,0)
        self.b.pay=1.85;self.e.reset_analysis();self.b.callback=lambda:setattr(self.e,'running',False)
        await self.e.cycle();self.assertEqual(self.b.buys,0)
        self.j.reserve('DEMO',Settings(),0,'CALL')
        with self.assertRaises(ValueError):await self.e.start()

    async def test_custom_strategy_respects_real_confirmation_and_evaluation_guard(self):
        self.b.mode='real';self.e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=self.item['id'])]),mode='real');self.j.mode='real'
        with self.assertRaisesRegex(ValueError,'Confirme'):await self.e.start()
        self.e.evaluating=True
        with self.assertRaisesRegex(ValueError,'avaliação'):await self.e.start(confirm_real=True)
        self.e.evaluating=False;await self.e.start(confirm_real=True);self.assertTrue(self.e.running)

    async def test_invalid_selected_script_halts_without_buy(self):
        await self.e.start();self.j.db.execute('UPDATE strategies SET sha256=?',('wrong',));self.j.db.commit()
        await self.e.cycle();self.assertEqual(self.b.buys,0);self.assertFalse(self.e.running)
        self.assertIn('inválida',self.e.reason)


class StrategyApiTests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{'ADMIN_PASSWORD':'strategy-test-password-123','ADMIN_USER':'admin','COOKIE_SECURE':'false'})
        self.data=patch.object(main,'DATA',Path(self.tmp.name));self.worker=patch('app.main.Engine.run',new=AsyncMock())
        self.env.start();self.data.start();self.worker.start();self.client=TestClient(main.app);self.client.__enter__()
        self.client.post('/api/auth/login',headers=HEADERS,json={'username':'admin','password':'strategy-test-password-123'})
    def tearDown(self):
        self.client.__exit__(None,None,None);self.worker.stop();self.data.stop();self.env.stop();self.tmp.cleanup()
    def upload(self,body=None,path='/api/strategies',filename='test.json'):
        return self.client.post(path,headers=HEADERS,files={'file':(filename,body or raw(),'application/json')})

    def test_import_validate_select_source_delete_and_backtest(self):
        self.assertEqual(self.client.get('/strategies').status_code,200)
        self.assertEqual(self.client.get('/api/strategies/template').status_code,200)
        self.assertEqual(self.client.get('/api/strategies/guide').status_code,200)
        self.assertTrue(self.upload(path='/api/strategies/validate').json()['valid'])
        self.assertEqual(len(self.client.get('/api/strategies').json()['items']),4)
        response=self.upload();self.assertEqual(response.status_code,201,response.text);item=response.json()
        self.assertEqual(self.client.get('/api/strategies/'+item['id']+'/source').status_code,200)
        self.assertEqual(self.client.put('/api/operations?mode=demo',headers=HEADERS,json={'assets':[{'symbol':'frxEURUSD','strategy_id':item['id']}]}).status_code,200)
        status=self.client.get('/api/status').json();self.assertFalse(status['running']);self.assertEqual(status['operations'][0]['strategy']['id'],item['id'])
        self.assertEqual('selected' in self.client.get('/api/strategies').json(),False)
        csv='epoch,open,high,low,close\n'+'\n'.join(f'{1700000040+i*60},1,1.1,.9,1' for i in range(400))
        result=self.client.post('/api/backtest',headers=HEADERS,files={'file':('history.csv',csv)},data={'payout':'.8','symbol':'frxEURUSD'})
        self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json()['trades'],24)
        self.assertEqual(result.json()['strategy_info']['sha256'],item['sha256']);self.assertFalse(self.main.app.state.engine.evaluating)
        self.assertEqual(self.client.delete('/api/strategies/'+item['id'],headers=HEADERS).status_code,400)
        self.client.put('/api/operations?mode=demo',headers=HEADERS,json={'assets':[{'symbol':'frxEURUSD','strategy_id':BUILTIN}]})
        self.assertEqual(self.client.delete('/api/strategies/'+item['id'],headers=HEADERS).status_code,200)
        self.assertEqual(self.client.get('/api/report').json()['strategy_info']['id'],item['id'])

    def test_native_m15_backtest_accepts_long_m1_history_with_closed_h1(self):
        from test_market_data import CODE,NOW
        from app.python_strategy import PythonStrategy
        from strategy_runner.server import execute
        response=self.upload(CODE.encode(),filename='native.py');self.assertEqual(response.status_code,201,response.text)
        item=response.json()
        response=self.client.put('/api/operations?mode=demo',headers=HEADERS,json={'assets':[{'symbol':'frxEURUSD','strategy_id':item['id']}]})
        self.assertEqual(response.status_code,200,response.text)
        start=NOW-2100*60
        csv='epoch,open,high,low,close\n'+'\n'.join(f'{start+i*60},1,1,.9,1' for i in range(2100))
        with patch.object(PythonStrategy,'request',side_effect=lambda path,body:execute(body)):
            result=self.client.post('/api/backtest',headers=HEADERS,files={'file':('native.csv',csv)},data={'payout':'.8','symbol':'frxEURUSD'})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['trades'],40)
        self.assertEqual(result.json()['strategy_info']['data_requirements']['timeframe_seconds'],900)
        self.assertFalse(self.main.app.state.engine.evaluating)
        example=self.client.get('/api/strategies/template?format=python&example=sma_m15')
        self.assertEqual(example.status_code,200);self.assertIn('sem filtro H1',example.text)

    def test_permissions_and_executable_upload_rejection(self):
        self.assertEqual(self.upload(filename='strategy.py').status_code,400)
        self.assertEqual(self.upload(b'{"exec":"bad"}').status_code,400)
        self.client.post('/api/users',headers=HEADERS,json={'username':'operator','password':'operator-test-password-123'})
        self.client.post('/api/auth/login',headers=HEADERS,json={'username':'operator','password':'operator-test-password-123'})
        self.assertEqual(self.client.get('/strategies',follow_redirects=False).status_code,303)
        for url in ['/api/strategies','/api/strategies/template','/api/strategies/guide']:
            self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(self.upload().status_code,403)
        self.assertEqual(self.client.put('/api/strategies/selection/real',headers=HEADERS,json={'strategy_id':BUILTIN}).status_code,403)
        self.assertEqual(self.client.delete('/api/strategies/anything',headers=HEADERS).status_code,403)
        self.assertEqual(self.client.get('/api/status').status_code,200)
        self.client.post('/api/auth/logout',headers=HEADERS)
        self.assertEqual(self.upload().status_code,401)
        self.assertEqual(self.client.post('/api/strategies',files={'file':('test.json',raw())}).status_code,403)

    def test_running_pending_evaluation_and_bad_selection_are_blocked(self):
        e=self.main.app.state.engine;item=self.upload().json()
        for flag in ['running','evaluating']:
            setattr(e,flag,True)
            self.assertEqual(self.upload().status_code,400)
            self.assertEqual(self.client.put('/api/operations?mode=demo',headers=HEADERS,json={'assets':[{'symbol':'frxEURUSD','strategy_id':item['id']}]}).status_code,400)
            self.assertEqual(self.client.delete('/api/strategies/'+item['id'],headers=HEADERS).status_code,200)
            setattr(e,flag,False)
            item=self.upload().json()
        self.assertEqual(self.client.put('/api/operations?mode=demo',headers=HEADERS,json={'assets':[{'symbol':'frxEURUSD','strategy_id':'missing'}]}).status_code,400)
        with sqlite3.connect(Path(self.tmp.name)/'robot.sqlite3') as db:
            db.execute("INSERT INTO orders(account,symbol,candle,direction,stake,created,status) VALUES('D','TEST',60,'CALL',1,1,'pending')")
        self.assertEqual(self.client.put('/api/operations?mode=demo',headers=HEADERS,json={'assets':[{'symbol':'frxEURUSD','strategy_id':item['id']}]}).status_code,400)
        self.assertEqual(self.client.get('/api/operations').json()['assets'],[])

    def test_invalid_backtest_does_not_leave_evaluation_locked(self):
        self.client.put('/api/operations?mode=demo',headers=HEADERS,json={'assets':[{'symbol':'frxEURUSD','strategy_id':BUILTIN}]})
        response=self.client.post('/api/backtest',headers=HEADERS,files={'file':('invalid.csv','bad')},data={'symbol':'frxEURUSD'})
        self.assertEqual(response.status_code,400);self.assertFalse(self.main.app.state.engine.evaluating)
