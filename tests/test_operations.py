"""Multi-symbol capacity, explicit assignments, isolation and preservation tests."""
import asyncio
import copy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import AsyncMock,patch
from fastapi.testclient import TestClient
from app.core import Journal,Settings
from app.engine import Engine
from app.operations import OperationPlan
from app.strategies import BUILTIN
from test_robot import FakeBroker,NOW,candles
from test_strategies import raw,source

PAIRS=['frxEURUSD','frxGBPUSD','frxUSDJPY','frxAUDUSD','frxEURJPY']
def plan(symbols=PAIRS,strategy=BUILTIN):return OperationPlan(assets=[dict(symbol=s,strategy_id=strategy) for s in symbols])
class MultiBroker(FakeBroker):
    async def buy(self,pid,stake):
        self.buys+=1
        if self.outcome:raise self.outcome
        return {'contract_id':1000+self.buys}

class MultiEngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=MultiBroker();self.e=Engine(self.j,self.b);self.e.operations.save(plan())
        self.clock=patch('app.engine.time.time',return_value=NOW);self.clock.start();self.sig=patch('app.engine.signal',return_value='CALL');self.sig.start()
    async def asyncTearDown(self):self.clock.stop();self.sig.stop();self.j.db.close()
    async def test_five_pairs_can_hold_five_distinct_contracts_no_duplicate_candle(self):
        await self.e.start();await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buys,5);self.assertEqual(len(self.e.analysis),5)
        self.assertEqual({r['symbol'] for r in self.j.unresolved()},set(PAIRS))
        self.assertEqual(len({r['contract_id'] for r in self.j.unresolved()}),5)
    async def test_polling_does_not_repeat_same_minute_history_or_contract_calls(self):
        original=self.b.candles;self.b.candles=AsyncMock(side_effect=original);self.b.contract=AsyncMock(return_value={'is_sold':0})
        await self.e.start();await self.e.cycle();await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.candles.await_count,5);self.assertEqual(self.b.contract.await_count,5)
    async def test_each_pair_uses_its_own_strategy(self):
        doc=source();doc['entry']['call']['op']='lt';doc['entry']['put']['op']='gt'
        item=self.e.strategies.add(raw(doc));assets=plan(PAIRS[:2]);assets.assets[1].strategy_id=item['id'];self.e.operations.save(assets)
        await self.e.start();await self.e.cycle();rows=sorted(self.j.unresolved(),key=lambda r:r['symbol'])
        self.assertEqual({r['symbol']:r['direction'] for r in rows},{PAIRS[0]:'CALL',PAIRS[1]:'PUT'})
        self.assertEqual(next(r for r in rows if r['symbol']==PAIRS[1])['strategy_id'],item['id'])
    async def test_capacity_and_exposure_limit_all_pairs_together(self):
        self.j.save_config(Settings(max_open_trades=2,max_open_stake=2))
        await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,2);self.assertEqual(len(self.e.analysis),5)
        self.assertTrue(any('Máximo' in a['reason'] for a in self.e.analysis.values()))
    async def test_old_shared_daily_loss_does_not_replace_individual_pair_budget(self):
        self.j.save_config(Settings(daily_loss_limit=2.5,max_open_stake=5))
        await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,5)
        self.assertEqual(self.j.exposure()['stake'],5)
    async def test_uncertain_buy_stops_every_pair_and_no_retries_after_restart(self):
        self.b.outcome=TimeoutError();await self.e.start();await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertFalse(self.e.running);self.assertEqual(self.j.unresolved()[0]['status'],'uncertain')
        with self.assertRaises(ValueError):await self.e.start()
    async def test_stop_during_first_proposal_prevents_all_buys(self):
        self.b.callback=lambda:setattr(self.e,'running',False)
        await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,0)
    async def test_settlement_and_analysis_continue_for_other_pairs(self):
        await self.e.start();await self.e.cycle();self.b.contract=AsyncMock(return_value={'is_sold':1,'profit':0})
        await self.e.cycle();self.assertEqual(len(self.j.unresolved()),0);self.assertEqual(self.b.buys,5)
    async def test_disabled_pair_never_analyzed_and_no_implicit_new_plan(self):
        assets=plan(PAIRS[:2]);assets.assets[1].enabled=False;self.e.operations.save(assets)
        await self.e.start();await self.e.cycle();self.assertEqual(set(self.e.analysis),{PAIRS[0]})
        self.e.running=False;self.j.db.execute('DELETE FROM orders');self.j.db.commit();self.e.operations.save(OperationPlan(assets=[]))
        with self.assertRaisesRegex(ValueError,'pelo menos'):await self.e.start()

    async def test_exposure_cap_blocks_buys_even_with_free_position_slots(self):
        self.j.save_config(Settings(max_open_trades=5,max_open_stake=1.5))
        await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,1)
        self.assertEqual(len(self.e.analysis),5)
    async def test_same_pair_cannot_open_again_next_minute_and_resume_known_contract(self):
        self.e.operations.save(plan(PAIRS[:1]));await self.e.start();await self.e.cycle();await self.e.stop();await self.e.start()
        self.b.rpc=AsyncMock(return_value={'time':NOW+60});self.b.candles=AsyncMock(return_value=[c.model_copy(update={'epoch':c.epoch+60}) for c in candles()])
        with patch('app.engine.time.time',return_value=NOW+60):await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertIn('Já existe',self.e.analysis[PAIRS[0]]['reason'])
    async def test_old_shared_entry_cap_is_not_applied_to_other_pairs(self):
        self.j.save_config(Settings(max_trades=2));await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,5)
    async def test_python_runtime_failure_stops_all_new_entries(self):
        base=Path(__file__).resolve().parents[1]/'app/strategy_examples/estrategia_base.py';item=self.e.strategies.add(base.read_bytes(),'python')
        assets=plan();assets.assets[0].strategy_id=item['id'];self.e.operations.save(assets)
        with patch('app.python_strategy.PythonStrategy.check_ready'),patch('app.python_strategy.PythonStrategy.signal',side_effect=ValueError('bad strategy')):
            await self.e.start();await self.e.cycle()
        self.assertEqual(self.b.buys,0);self.assertFalse(self.e.running)

class OperationModelTests(unittest.TestCase):
    def test_max_100_unique_pairs_and_explicit_strategy(self):
        for data in [{'assets':[dict(symbol=s,strategy_id=BUILTIN) for s in [f"ASSET{i}" for i in range(101)]]}, {'assets':[dict(symbol=PAIRS[0],strategy_id=BUILTIN)]*2},{'assets':[dict(symbol=PAIRS[0])]}]:
            with self.assertRaises(ValueError):OperationPlan.model_validate(data)
    def test_legacy_plan_migration_is_once_and_preserves_exposure(self):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'db');j=Journal(path)
            old=Settings(symbol=PAIRS[1],stake=2).model_dump();old.pop('max_open_trades');old.pop('max_open_stake')
            j.db.execute('INSERT INTO config VALUES(1,?)',(json.dumps(old),));j.db.commit();j.db.close()
            j=Journal(path);e=Engine(j,MultiBroker());self.assertEqual(e.operations.get()[0].symbol,PAIRS[1]);self.assertEqual(j.config().max_open_trades,1);self.assertEqual(j.config().max_open_stake,2)
            e.operations.save(OperationPlan(assets=[]));j.db.close();j=Journal(path);e=Engine(j,MultiBroker());self.assertEqual(e.operations.get(),[]);j.db.close()
    def test_consecutive_losses_use_settlement_order_and_performance_groups(self):
        j=Journal(':memory:');j.account='D';j.currency='USD'
        a=j.reserve('D',Settings(symbol=PAIRS[0]),1,'CALL');b=j.reserve('D',Settings(symbol=PAIRS[1]),2,'PUT')
        j.update(b,status='settled',profit=1,settled=100);j.update(a,status='settled',profit=-1,settled=200)
        self.assertEqual(j.metrics()['consecutive_losses'],1)
        groups=j.analytics(now=300)['by_symbol'];self.assertEqual(len(groups),2);j.db.close()
    def test_foreign_currency_not_added_to_selected_exposure(self):
        j=Journal(':memory:');j.account='D';j.currency='EUR'
        oid=j.reserve('D',Settings(),1,'CALL');j.update(oid,status='open',contract_id='1');j.currency='USD'
        self.assertEqual(j.exposure()['stake'],0);self.assertTrue(j.exposure()['uncertain']);j.db.close()

class OperationsApiTests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'operations-test-password-123','COOKIE_SECURE':'false'});self.data=patch.object(main,'DATA',Path(self.tmp.name));self.worker=patch('app.main.Engine.run',new=AsyncMock());self.env.start();self.data.start();self.worker.start();self.c=TestClient(main.app);self.c.__enter__();self.h={'X-Robot-Request':'1'};self.c.post('/api/auth/login',headers=self.h,json={'username':'admin','password':'operations-test-password-123'})
    def tearDown(self):self.c.__exit__(None,None,None);self.worker.stop();self.data.stop();self.env.stop();self.tmp.cleanup()
    def test_dashboard_only_performance_and_operations_persist_per_mode(self):
        text=self.c.get('/').text
        for id in ['start','stop','connect','operationPlanForm','limitsForm']:self.assertNotIn(f'id="{id}"',text)
        self.assertIn('id="pairPerformance"',text);self.assertIn('id="operationPlanForm"',self.c.get('/operations').text);self.assertIn('meta de lucro',self.c.get('/limits').text.lower())
        r=self.c.put('/api/operations?mode=demo',headers=self.h,json=plan().model_dump());self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(len(self.c.get('/api/status').json()['operations']),5);self.assertNotIn('strategy_info',self.c.get('/api/status').json())
        self.assertEqual(self.c.put('/api/strategies/selection/demo',headers=self.h,json={'strategy_id':BUILTIN}).status_code,410)
        excessive=plan().model_dump();excessive['assets']=[dict(symbol=f'ASSET{i}',strategy_id=BUILTIN) for i in range(101)]
        self.assertEqual(self.c.put('/api/operations?mode=demo',headers=self.h,json=excessive).status_code,422)
        self.assertEqual(self.c.put('/api/operations?mode=real',headers=self.h,json=plan().model_dump()).status_code,400)
    def test_permissions_and_limits_validate_against_each_entry(self):
        self.c.put('/api/operations?mode=demo',headers=self.h,json=plan().model_dump())
        limits=self.c.get('/api/limits').json();limits['max_open_stake']=.5
        self.assertEqual(self.c.put('/api/limits?mode=demo',headers=self.h,json=limits).status_code,400)
        limits['max_open_stake']=2;limits['max_open_trades']=2
        self.assertEqual(self.c.put('/api/limits?mode=demo',headers=self.h,json=limits).status_code,200)
        self.c.post('/api/users',headers=self.h,json={'username':'operator','password':'operator-test-password-123'});self.c.post('/api/auth/login',headers=self.h,json={'username':'operator','password':'operator-test-password-123'})
        self.assertEqual(self.c.get('/operations').status_code,200);self.assertEqual(self.c.get('/api/operations').status_code,200)
        self.assertEqual(self.c.put('/api/operations?mode=demo',headers=self.h,json=plan().model_dump()).status_code,403);self.assertEqual(self.c.put('/api/limits?mode=demo',headers=self.h,json=limits).status_code,403)
