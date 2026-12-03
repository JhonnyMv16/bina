"""Per-pair goals, persistent stops, rearming and account isolation. No external services."""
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
from app.operations import OperationPlan,AssetOperation
from app.strategies import BUILTIN
from test_operations import MultiBroker,PAIRS
from test_robot import NOW,candles


def asset(symbol=PAIRS[0],**kwargs):return AssetOperation(symbol=symbol,strategy_id=BUILTIN,**kwargs)

class CycleStoreTests(unittest.TestCase):
    def setUp(self):
        self.j=Journal(':memory:');self.e=Engine(self.j,MultiBroker());self.j.currency='USD';self.a=asset()
        self.counter=0
    def tearDown(self):self.j.db.close()
    def deal(self,profit,a=None,status='settled'):
        a=a or self.a;cycle=self.e.cycles.current(a.symbol);self.counter+=1
        oid=self.j.reserve(self.j.account,a.config(self.j.config()),self.counter,'CALL',cycle_id=cycle['id'])
        self.j.update(oid,status=status,profit=profit,settled=time.time() if status=='settled' else None,contract_id=str(100+self.counter) if status=='open' else None)
        return oid
    def test_target_stops_only_that_pair_and_logs_once(self):
        a=asset(profit_target=.8);b=asset(PAIRS[1],profit_target=2)
        self.deal(.8,a);self.deal(.4,b)
        self.assertEqual(self.e.cycles.status(a)['stop_code'],'target');self.assertFalse(self.e.cycles.status(b)['stopped'])
        count=self.j.db.execute('SELECT COUNT(*) FROM logs').fetchone()[0]
        self.e.cycles.status(a);self.e.cycles.status(a)
        self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM logs').fetchone()[0],count)
    def test_loss_stops_pair_and_does_not_mix_other_pair_results(self):
        a=asset(max_loss=1);b=asset(PAIRS[1],max_loss=3)
        self.deal(-1,a);self.deal(-1,b)
        self.assertEqual(self.e.cycles.status(a)['stop_code'],'loss');self.assertFalse(self.e.cycles.status(b)['stopped'])
    def test_loss_is_net_result_and_reserves_next_entry(self):
        a=asset(max_loss=2.5,profit_target=20,max_consecutive_losses=20)
        self.deal(1,a);self.deal(-1,a);self.deal(-1,a)
        self.assertEqual(self.e.cycles.status(a)['pnl'],-1);self.assertFalse(self.e.cycles.status(a)['stopped'])
        self.deal(-1,a)
        status=self.e.cycles.status(a);self.assertEqual(status['pnl'],-2);self.assertEqual(status['stop_code'],'budget')
    def test_open_contract_does_not_permanently_stop_for_temporary_reserved_budget(self):
        a=asset(max_loss=1);self.deal(None,a,status='open')
        self.assertFalse(self.e.cycles.status(a)['stopped']);self.assertIsNotNone(self.e.cycles.entry_reason(a))
        with self.assertRaises(ValueError):self.e.cycles.restart(a)
    def test_new_cycle_does_not_delete_old_orders_or_reuse_results(self):
        a=asset(profit_target=1);self.deal(1,a);old=self.e.cycles.status(a)
        new=self.e.cycles.restart(a)
        self.assertNotEqual(old['id'],new['id']);self.assertEqual(new['pnl'],0);self.assertFalse(new['stopped'])
        self.assertEqual(self.j.history()[0]['cycle_id'],old['id'])
    def test_global_restart_and_day_change_do_not_clear_stopped_cycle(self):
        a=asset(max_loss=1);self.deal(-1,a);old=self.e.cycles.status(a)
        self.e.reset_analysis()
        with patch('app.cycles.time.time',return_value=time.time()+86400):self.assertEqual(self.e.cycles.status(a)['id'],old['id'])
        self.assertTrue(self.e.cycles.status(a)['stopped'])
    def test_changing_limits_or_readding_pair_does_not_silently_rearm(self):
        a=asset(max_loss=1);self.deal(-1,a);self.e.cycles.status(a)
        changed=asset(max_loss=100);self.assertTrue(self.e.cycles.status(changed)['stopped'])
        self.e.operations.save(OperationPlan(assets=[]));self.e.operations.save(OperationPlan(assets=[changed]));self.assertTrue(self.e.cycles.status(changed)['stopped'])
    def test_legacy_open_contract_adopted_but_settled_history_not_counted(self):
        old=self.j.reserve(self.j.account,Settings(),1,'CALL');self.j.update(old,status='settled',profit=50,settled=time.time())
        pending=self.j.reserve(self.j.account,Settings(),2,'CALL');self.j.update(pending,status='open',contract_id='123')
        state=self.e.cycles.status(self.a);self.assertEqual(state['pnl'],0);self.assertEqual(state['open_count'],1)
        self.assertEqual(self.j.db.execute('SELECT cycle_id FROM orders WHERE id=?',(old,)).fetchone()[0],0)
        self.assertEqual(self.j.db.execute('SELECT cycle_id FROM orders WHERE id=?',(pending,)).fetchone()[0],state['id'])
    def test_legacy_foreign_currency_is_not_aggregated_into_cycle(self):
        self.j.currency='EUR';oid=self.j.reserve(self.j.account,Settings(),1,'CALL');self.j.update(oid,status='open',contract_id='foreign')
        self.j.currency='USD';state=self.e.cycles.status(self.a)
        self.assertEqual(state['open_stake'],0);self.assertEqual(self.j.db.execute('SELECT cycle_id FROM orders WHERE id=?',(oid,)).fetchone()[0],0)
        self.assertIsNotNone(self.j.capacity_reason(self.a.config(self.j.config())))
    def test_cycle_scope_is_account_mode_and_symbol(self):
        self.deal(-1,asset(max_loss=1));self.assertTrue(self.e.cycles.status(asset(max_loss=1))['stopped'])
        self.j.account='OTHER';self.assertFalse(self.e.cycles.status(asset(max_loss=1))['stopped'])
        self.j.account='DEMO123';self.j.mode='real';self.assertFalse(self.e.cycles.status(asset(max_loss=1))['stopped'])
    def test_stop_survives_database_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'db');j=Journal(path);e=Engine(j,MultiBroker());a=asset(max_loss=1)
            e.operations.save(OperationPlan(assets=[a]));cid=e.cycles.current(a.symbol)['id'];oid=j.reserve(j.account,a.config(j.config()),1,'CALL',cycle_id=cid);j.update(oid,status='settled',profit=-1,settled=time.time());e.cycles.status(a);j.db.close()
            j=Journal(path);e=Engine(j,MultiBroker());self.assertEqual(e.cycles.status(a)['stop_code'],'loss');j.db.close()
    def test_invalid_limits_and_nonfinite_values_are_rejected(self):
        for kwargs in [dict(profit_target=0),dict(max_loss=.2),dict(max_loss=.5,stake=1),dict(max_loss=float('nan')),dict(profit_target=float('inf')),dict(allowed_hours=[1,1])]:
            with self.assertRaises(ValueError):asset(**kwargs)

    def test_migration_copies_old_limits_per_pair_once(self):
        from app.operations import OperationStore
        self.j.save_config(Settings(daily_loss_limit=9,daily_profit_limit=12,max_trades=25,min_payout=1,news_filter=True))
        self.j.save_integration('operations_demo',[dict(symbol=PAIRS[0],strategy_id=BUILTIN,stake=1)])
        store=OperationStore(self.j,self.e.strategies);a=store.get()[0]
        self.assertEqual((a.max_loss,a.profit_target,a.max_trades,a.min_payout,a.news_filter),(9,12,25,1,True))
        a.profit_target=7;store.save(OperationPlan(assets=[a]));again=OperationStore(self.j,self.e.strategies)
        self.assertEqual(again.get()[0].profit_target,7)
    def test_entry_count_and_loss_streak_are_independent(self):
        a=asset(max_trades=1);b=asset(PAIRS[1],max_consecutive_losses=2)
        self.deal(0,a);self.deal(-1,b);self.deal(-1,b)
        self.assertEqual(self.e.cycles.status(a)['stop_code'],'trades');self.assertEqual(self.e.cycles.status(b)['stop_code'],'streak')

class IndividualEngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=MultiBroker();self.e=Engine(self.j,self.b)
        self.clock=patch('app.engine.time.time',return_value=NOW);self.clock.start();self.sig=patch('app.engine.signal',return_value='CALL');self.sig.start()
    async def asyncTearDown(self):self.clock.stop();self.sig.stop();self.j.db.close()
    async def advance(self):
        self.b.rpc=AsyncMock(return_value={'time':NOW+60});self.b.candles=AsyncMock(return_value=[c.model_copy(update={'epoch':c.epoch+60}) for c in candles()])
        self.e.contract_checks.clear()
        with patch('app.engine.time.time',return_value=NOW+60):await self.e.cycle()
    async def test_profit_target_pair_stops_others_continue(self):
        a=asset(profit_target=.8);b=asset(PAIRS[1],profit_target=5);self.e.operations.save(OperationPlan(assets=[a,b]));await self.e.start();await self.e.cycle()
        first={r['symbol']:r['contract_id'] for r in self.j.unresolved()}
        self.b.contract=AsyncMock(side_effect=lambda cid:{'is_sold':1,'profit':.8 if cid==first[a.symbol] else 0})
        await self.advance();self.assertTrue(self.e.running);self.assertEqual(self.b.buys,3)
        self.assertEqual({r['symbol'] for r in self.j.unresolved()},{b.symbol});self.assertEqual(self.e.cycles.status(a)['stop_code'],'target')
    async def test_loss_stop_does_not_stop_winning_other_pair(self):
        a=asset(max_loss=1);b=asset(PAIRS[1]);self.e.operations.save(OperationPlan(assets=[a,b]));await self.e.start();await self.e.cycle();first={r['symbol']:r['contract_id'] for r in self.j.unresolved()}
        self.b.contract=AsyncMock(side_effect=lambda cid:{'is_sold':1,'profit':-1 if cid==first[a.symbol] else .5})
        await self.advance();self.assertTrue(self.e.running);self.assertEqual(self.b.buys,3);self.assertEqual(self.e.cycles.status(a)['stop_code'],'loss')
    async def test_all_targets_reached_stop_motor_and_start_does_not_rearm(self):
        a=asset(profit_target=.8);self.e.operations.save(OperationPlan(assets=[a]));await self.e.start();await self.e.cycle();self.b.contract=AsyncMock(return_value={'is_sold':1,'profit':.8})
        await self.advance();self.assertFalse(self.e.running)
        with self.assertRaisesRegex(ValueError,'Novo ciclo'):await self.e.start()
    async def test_manual_pause_during_proposal_stops_only_that_pair(self):
        a=asset();b=asset(PAIRS[1]);self.e.operations.save(OperationPlan(assets=[a,b]))
        def stop_first():
            self.e.cycles.stop(a.symbol,'manual','Operação parada manualmente.');self.b.callback=None
        self.b.callback=stop_first;await self.e.start();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertEqual(self.j.unresolved()[0]['symbol'],b.symbol);self.assertTrue(self.e.running)
    async def test_one_pair_schedule_does_not_block_another(self):
        from datetime import datetime
        from app.core import TZ
        hour=datetime.fromtimestamp(NOW,TZ).hour;a=asset(allowed_hours=[(hour+1)%24]);b=asset(PAIRS[1])
        self.e.operations.save(OperationPlan(assets=[a,b]));await self.e.start();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertEqual(self.j.unresolved()[0]['symbol'],b.symbol)

class IndividualApiTests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.env=patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'individual-test-password-123','COOKIE_SECURE':'false'});self.data=patch.object(main,'DATA',self.root);self.worker=patch('app.main.Engine.run',new=AsyncMock());self.env.start();self.data.start();self.worker.start();self.c=TestClient(main.app);self.c.__enter__();self.h={'X-Robot-Request':'1'};self.c.post('/api/auth/login',headers=self.h,json={'username':'admin','password':'individual-test-password-123'})
        self.c.put('/api/operations?mode=demo',headers=self.h,json={'assets':[asset(profit_target=.8).model_dump()]})
    def tearDown(self):self.c.__exit__(None,None,None);self.worker.stop();self.data.stop();self.env.stop();self.tmp.cleanup()
    def profit(self,value):
        row=self.c.get('/api/operations').json()['assets'][0];cycle=row['cycle']
        with sqlite3.connect(self.root/'robot.sqlite3') as db:db.execute("INSERT INTO orders(account,symbol,candle,direction,stake,created,status,profit,settled,mode,cycle_id) VALUES(?,?,?,'CALL',1,?,'settled',?,?,'demo',?)",('',PAIRS[0],int(time.time()),time.time(),value,time.time(),cycle['id']))
        return cycle['id']
    def test_individual_controls_persist_and_capacity_has_only_two_fields(self):
        self.assertEqual(set(self.c.get('/api/limits').json()),{'max_open_trades','max_open_stake'})
        cid=self.profit(.8);row=self.c.get('/api/status').json()['operations'][0];self.assertEqual(row['cycle']['stop_code'],'target')
        r=self.c.post('/api/operations/'+PAIRS[0]+'/restart?mode=demo',headers=self.h,json={'confirm_real':False});self.assertEqual(r.status_code,200,r.text);self.assertNotEqual(r.json()['id'],cid);self.assertFalse(self.c.get('/api/status').json()['running'])
    def test_operator_can_pause_but_cannot_reset_financial_cycle(self):
        self.c.post('/api/users',headers=self.h,json={'username':'operator','password':'operator-test-password-123'});self.c.post('/api/auth/login',headers=self.h,json={'username':'operator','password':'operator-test-password-123'})
        self.assertEqual(self.c.post('/api/operations/'+PAIRS[0]+'/pause?mode=demo',headers=self.h).status_code,200)
        self.assertEqual(self.c.post('/api/operations/'+PAIRS[0]+'/restart?mode=demo',headers=self.h,json={}).status_code,403)
        self.assertEqual(self.c.get('/api/operations').json()['assets'][0]['cycle']['stop_code'],'manual')
    def test_real_restart_requires_explicit_confirmation_and_context(self):
        self.c.put('/api/accounts/real',headers=self.h,json={'app_id':'new-app','account_id':'ROT123','token':'fake-test-token'})
        self.c.post('/api/mode',headers=self.h,json={'mode':'real'});self.c.put('/api/operations?mode=real&account=ROT123',headers=self.h,json={'assets':[asset().model_dump()]})
        url='/api/operations/'+PAIRS[0]+'/restart?mode=real&account=ROT123'
        self.assertEqual(self.c.post(url,headers=self.h,json={}).status_code,400)
        self.assertEqual(self.c.post(url,headers=self.h,json={'confirm_real':True}).status_code,200)
        self.assertEqual(self.c.post('/api/operations/'+PAIRS[0]+'/restart?mode=demo',headers=self.h,json={'confirm_real':True}).status_code,400)

    def test_manual_pause_preserves_open_contract_and_blocks_rearm_until_settled(self):
        row=self.c.get('/api/operations').json()['assets'][0]
        with sqlite3.connect(self.root/'robot.sqlite3') as db:db.execute("INSERT INTO orders(account,symbol,candle,direction,stake,created,status,contract_id,mode,cycle_id) VALUES('',?,99,'CALL',1,?,'open','12345','demo',?)",(PAIRS[0],time.time(),row['cycle']['id']))
        self.assertEqual(self.c.post('/api/operations/'+PAIRS[0]+'/pause?mode=demo',headers=self.h).status_code,200)
        self.assertEqual(self.c.get('/api/status').json()['open_orders'][0]['status'],'open')
        self.assertEqual(self.c.post('/api/operations/'+PAIRS[0]+'/restart?mode=demo',headers=self.h,json={}).status_code,400)
    def test_restart_one_pair_is_allowed_while_other_confirmed_contract_stays_open(self):
        self.c.put('/api/operations?mode=demo',headers=self.h,json={'assets':[asset(profit_target=.8).model_dump(),asset(PAIRS[1]).model_dump()]})
        self.profit(.8);rows=self.c.get('/api/operations').json()['assets'];second=rows[1]
        with sqlite3.connect(self.root/'robot.sqlite3') as db:db.execute("INSERT INTO orders(account,symbol,candle,direction,stake,created,status,contract_id,mode,cycle_id) VALUES('',?,99,'CALL',1,?,'open','12345','demo',?)",(PAIRS[1],time.time(),second['cycle']['id']))
        self.main.app.state.engine.running=True
        result=self.c.post('/api/operations/'+PAIRS[0]+'/restart?mode=demo',headers=self.h,json={})
        self.assertEqual(result.status_code,200,result.text);self.assertTrue(self.c.get('/api/status').json()['running'])
        self.assertEqual(self.c.get('/api/status').json()['open_orders'][0]['symbol'],PAIRS[1])
