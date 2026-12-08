"""Independent history/display/cycle controls; no live broker requests."""
import tempfile
import unittest
from pathlib import Path
from app.core import Journal,Settings
from app.cleanup import reset_counters,pair_counters,reset_at
from app.cycles import OperationCycles
from app.engine import Engine
from app.operations import OperationPlan
from test_robot import FakeBroker,NOW
import test_broker_modularity as broker_tests


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.j=Journal(':memory:');self.j.account='A';self.j.currency='USD';self.e=Engine(self.j,FakeBroker());self.j.account='A'
        self.e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id='builtin:ema-rsi'),dict(symbol='frxGBPUSD',strategy_id='builtin:ema-rsi')]))
    def tearDown(self):self.j.db.close()
    def order(self,symbol='frxEURUSD',status='settled',profit=-1,account='A',currency='USD'):
        self.j.currency=currency;cycle=self.e.cycles.current(symbol)
        oid=self.j.reserve(account,Settings(symbol=symbol),self.j.db.total_changes+1,'CALL',cycle_id=cycle['id'])
        self.j.update(oid,status=status,profit=profit,settled=NOW);self.j.currency='USD';return oid
    def test_history_and_visual_counters_are_independent_and_never_reset_risk(self):
        oid=self.order();cycle=self.e.cycles.current('frxEURUSD');before=self.e.cycles.metrics(cycle)
        self.j.clear_visible_history('frxEURUSD');self.assertFalse(pair_counters(self.j,cycle)['cleared'])
        self.assertEqual(self.e.cycles.metrics(cycle),before);reset_counters(self.j,'frxEURUSD')
        self.assertEqual(pair_counters(self.j,cycle)['losses'],0);self.assertEqual(self.e.cycles.metrics(cycle),before)
        self.assertEqual(self.j.db.execute('SELECT profit FROM orders WHERE id=?',(oid,)).fetchone()[0],-1)
    def test_counter_reset_keeps_history_and_counts_later_settlement_of_old_open_order(self):
        self.order();pending=self.order(status='open',profit=0);reset_counters(self.j,'frxEURUSD')
        self.assertEqual(len(self.j.history(visible_only=True)),2)
        self.j.update(pending,status='settled',profit=-1,settled=NOW+1)
        c=pair_counters(self.j,self.e.cycles.current('frxEURUSD'));self.assertEqual(c['losses'],1);self.assertEqual(c['pnl'],-1)
        self.assertEqual(self.e.cycles.metrics(self.e.cycles.current('frxEURUSD'))['losses'],2)
    def test_reset_scopes_account_currency_symbol_and_raw_analytics_remain_complete(self):
        self.order();self.order('frxGBPUSD');self.order(account='B');self.order(currency='EUR')
        raw=self.j.analytics(now=NOW);reset_counters(self.j,'frxEURUSD')
        self.assertEqual(self.j.analytics(now=NOW),raw);view=self.j.analytics(now=NOW,display_counters=True)
        self.assertEqual(view['trades'],1);self.assertEqual(view['by_symbol'][0]['symbol'],'frxGBPUSD')
        self.j.account='B';self.assertIsNone(reset_at(self.j));self.assertEqual(self.j.analytics(now=NOW,display_counters=True)['trades'],1)
        self.j.account='A';self.j.currency='EUR';self.assertIsNone(reset_at(self.j));self.assertEqual(self.j.analytics(now=NOW,display_counters=True)['trades'],1)
    def test_reset_persists_after_restart_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'robot.sqlite3';j=Journal(p);j.account='A';j.currency='USD';oid=j.reserve('A',Settings(),60,'CALL');j.update(oid,status='settled',profit=-1,settled=NOW)
            self.assertEqual(reset_counters(j),1);self.assertEqual(reset_counters(j),0);j.db.close()
            j=Journal(p);j.account='A';j.currency='USD';self.assertEqual(j.analytics(now=NOW,display_counters=True)['trades'],0);self.assertEqual(len(j.history()),1);self.assertIsNotNone(reset_at(j));j.db.close()


class CleanupAPITests(unittest.TestCase):
    setUp=broker_tests.BrokersAPITests.setUp
    tearDown=broker_tests.BrokersAPITests.tearDown
    def seed(self,mode='demo'):
        f=self.main.app.state.fleet;v=self.main.app.state.vault
        key=self.c.portal.call(f.save,mode,{'account_id':'CLEAN','app_id':'app','token_encrypted':v.encrypt('fake')});self.c.portal.call(f.activate)
        def setup():
            e=f.get(key);e.journal.currency='USD';e.broker.currency='USD';e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id='builtin:ema-rsi'),dict(symbol='frxGBPUSD',strategy_id='builtin:ema-rsi')]))
            cycle=e.cycles.current('frxEURUSD');oid=e.journal.reserve('CLEAN',Settings(),60,'CALL',cycle_id=cycle['id']);e.journal.update(oid,status='settled',profit=-1,settled=NOW)
            return cycle['id'],oid
        cycle,oid=self.c.portal.call(setup)
        return key,dict(account_key=key,mode=mode,account='CLEAN',currency='USD'),cycle,oid
    def test_admin_context_and_csrf_guards(self):
        key,q,cycle,oid=self.seed();url='/api/cleanup'
        self.assertEqual(self.c.post(url,params=q,json={'action':'counters'}).status_code,403)
        for override in ({'mode':'real'},{'account':'WRONG'},{'currency':'EUR'}):self.assertGreaterEqual(self.c.post(url,params={**q,**override},headers=self.h,json={'action':'counters'}).status_code,400)
        self.assertEqual(self.c.post(url,params=q,headers=self.h,json={'action':'counters','confirm_real':'false'}).status_code,422)
        def role():self.main.app.state.auth.db.execute("UPDATE users SET role='operator' WHERE username='admin'");self.main.app.state.auth.db.commit()
        self.c.portal.call(role);self.assertEqual(self.c.post(url,params=q,headers=self.h,json={'action':'counters'}).status_code,403)
    def test_cleanup_actions_preserve_other_data_and_return_to_zero_without_start(self):
        key,q,cycle,oid=self.seed();f=self.main.app.state.fleet;e=f.get(key)
        r=self.c.post('/api/cleanup',params=q,headers=self.h,json={'action':'counters','symbol':'frxEURUSD'});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.c.get('/api/history',params={'account_key':key}).json()['total'],1)
        r=self.c.post('/api/cleanup',params=q,headers=self.h,json={'action':'history'});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.c.get('/api/history',params={'account_key':key}).json()['total'],0)
        self.assertEqual(self.c.portal.call(lambda:e.cycles.metrics(e.cycles.current('frxEURUSD')))['losses'],1)
        r=self.c.post('/api/cleanup',params=q,headers=self.h,json={'action':'cycle','symbol':'frxEURUSD','expected_cycle_id':cycle});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['cycle']['losses'],0);self.assertFalse(e.running)
        self.assertGreaterEqual(self.c.post('/api/cleanup',params=q,headers=self.h,json={'action':'cycle','symbol':'frxEURUSD','expected_cycle_id':cycle}).status_code,400)
        self.assertEqual(self.c.portal.call(lambda:e.journal.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0]),1)
    def test_cycle_requires_specific_paused_pair_no_pending_and_real_confirmation(self):
        key,q,cycle,oid=self.seed('real');e=self.main.app.state.fleet.get(key);body={'action':'cycle','symbol':'frxEURUSD','expected_cycle_id':cycle}
        for bad in ({'action':'cycle'},{**body},{**body,'expected_cycle_id':99999}):self.assertGreaterEqual(self.c.post('/api/cleanup',params=q,headers=self.h,json=bad).status_code,400)
        body['confirm_real']=True;e.running=True;e.active_symbols={'frxEURUSD'}
        self.assertIn('Pause',self.c.post('/api/cleanup',params=q,headers=self.h,json=body).json()['detail'])
        e.running=False;e.resume_plan={'assets':{'frxEURUSD':{}}}
        self.assertGreaterEqual(self.c.post('/api/cleanup',params=q,headers=self.h,json=body).status_code,400);e.resume_plan=None
        def pending():
            order=e.journal.reserve('CLEAN',Settings(),120,'CALL',cycle_id=cycle);e.journal.update(order,status='open',contract_id='fake');return order
        pending_id=self.c.portal.call(pending)
        self.assertGreaterEqual(self.c.post('/api/cleanup',params=q,headers=self.h,json=body).status_code,400)
        self.c.portal.call(lambda:e.journal.update(pending_id,status='settled',profit=0,settled=NOW))
        self.assertEqual(self.c.post('/api/cleanup',params=q,headers=self.h,json=body).status_code,200)

    def test_stopped_financial_cycle_requires_manual_pause_and_keeps_other_pair_running(self):
        key,q,cycle,oid=self.seed();e=self.main.app.state.fleet.get(key)
        def stopped():
            e.running=True;e.active_symbols={'frxEURUSD','frxGBPUSD'};e.cycles.stop('frxEURUSD','loss','Limite de perda atingido.')
        self.c.portal.call(stopped)
        body={'action':'cycle','symbol':'frxEURUSD','expected_cycle_id':cycle}
        self.assertGreaterEqual(self.c.post('/api/cleanup',params=q,headers=self.h,json=body).status_code,400)
        self.c.portal.call(e.stop_pair,'frxEURUSD')
        self.assertEqual(self.c.post('/api/cleanup',params=q,headers=self.h,json=body).status_code,200)
        self.assertFalse(e.is_active('frxEURUSD'));self.assertTrue(e.is_active('frxGBPUSD'))
