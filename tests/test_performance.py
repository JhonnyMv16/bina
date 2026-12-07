"""Strategy ranking uses settlements; pause controls never place/close contracts."""
import unittest
import tempfile
import threading
import sqlite3
from pathlib import Path
from unittest.mock import patch
from app.core import Journal,Settings,day_start
from app.engine import Engine
from app.performance import report,async_report
from app.operations import OperationPlan
from test_robot import FakeBroker
import test_broker_modularity as broker_tests

NOW=1800000000
A=dict(id='script:A',name='Consenso A',version='1',sha256='a'*64)
B=dict(id='script:B',name='Estratégia B',version='1',sha256='b'*64)


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.j=Journal(':memory:');self.e=Engine(self.j,FakeBroker());self.j.currency='USD';self.seq=0
    def tearDown(self):self.j.db.close()
    def order(self,profit,*,meta=A,symbol='frxEURUSD',stake=1,stamp=None,status='settled',currency='USD',mode='demo',account='DEMO123'):
        self.seq+=1;stamp=NOW-100+self.seq if stamp is None else stamp
        self.j.currency=currency;self.j.mode=mode
        with patch('app.core.time.time',return_value=stamp-60):
            oid=self.j.reserve(account,Settings(symbol=symbol,stake=stake,daily_loss_limit=100,max_open_stake=100),self.seq*60,'CALL',strategy=meta)
        self.j.update(oid,status=status,profit=profit,settled=stamp if status=='settled' else None)
        self.j.currency='USD';self.j.mode='demo';return oid
    def results(self,**kwargs):return report(self.e,now=NOW,**kwargs)
    def test_metrics_drawdown_ties_martingale_stakes_and_sample_threshold(self):
        for p,s in [(.8,1),(-1,1),(-2,2),(0,1),(.8,1)]:self.order(p,stake=s)
        self.order(4,meta=B,stake=5,symbol='frxGBPUSD')
        r=self.results(min_trades=5);a=next(g for g in r['strategies'] if g['strategy_id']==A['id'])
        self.assertEqual((a['trades'],a['wins'],a['losses'],a['ties']),(5,2,2,1))
        self.assertEqual(a['pnl'],-1.4);self.assertEqual(a['staked'],6);self.assertEqual(a['returned'],4.6)
        self.assertEqual(a['roi'],-23.33);self.assertEqual(a['win_rate'],50)
        self.assertEqual(a['max_drawdown'],3);self.assertEqual(a['max_loss_streak'],2)
        self.assertIsNone(r['best']);self.assertEqual(r['worst'],a['key'])
        self.assertEqual(self.results(min_trades=1)['strategies'][0]['strategy_id'],B['id'])
    def test_same_strategy_new_hash_and_each_pair_are_separate(self):
        self.order(-1);self.order(.8,symbol='frxGBPUSD');self.order(.8,meta={**A,'sha256':'c'*64})
        rows=self.results(min_trades=1)['strategies'];self.assertEqual(len(rows),2)
        old=next(g for g in rows if g['sha256']==A['sha256'])
        self.assertEqual(len(old['by_symbol']),2);self.assertEqual(old['pnl'],-.2)
        detail=report(self.e,detail=(A['id'],'1',A['sha256']),min_trades=1,now=NOW)
        self.assertEqual(len(detail['strategies']),1);self.assertEqual(detail['strategies'][0]['daily'][-1]['equity'],-.2)
    def test_hidden_history_remains_in_financial_ranking_and_deleted_strategy_survives(self):
        self.order(-1);self.j.clear_visible_history()
        r=self.results(min_trades=1);self.assertEqual(r['summary']['pnl'],-1)
        self.assertTrue(r['strategies'][0]['historical_only']);self.assertEqual(r['strategies'][0]['name'],'Consenso A')
    def test_demo_real_accounts_currencies_and_unrecorded_currency_never_mix(self):
        self.order(.8);self.order(99,mode='real');self.order(99,account='OTHER');self.order(99,currency='EUR');self.order(99,currency='')
        r=self.results();self.assertEqual(r['summary']['pnl'],.8);self.assertEqual(set(r['currencies']),{'','EUR','USD'})
        self.assertEqual(self.results(currency='EUR')['summary']['pnl'],99);self.assertFalse(self.results(currency='EUR')['pause_available'])
        self.assertEqual(self.results(currency='')['summary']['pnl'],99)
        self.j.currency='';self.assertTrue(self.results()['currency_required'])
    def test_pending_open_uncertain_and_rejections_are_not_losses(self):
        for status in ('open','pending','uncertain','rejected'):self.order(None,status=status)
        r=self.results();s=r['summary'];self.assertEqual(s['pnl'],0);self.assertEqual(s['trades'],0)
        self.assertEqual(s['open_count'],3);self.assertEqual(s['uncertain_count'],2);self.assertIsNone(s['roi'])
        self.assertIsNone(r['worst']);self.assertIsNone(r['best'])
    def test_settlement_cutoff_is_bahia_midnight_not_creation_or_future(self):
        start=day_start(NOW);self.order(.8,stamp=start);self.order(-1,stamp=start-1);self.order(99,stamp=NOW+1)
        self.assertEqual(self.results(days=1)['summary']['pnl'],.8)
    def test_nonfinite_profit_is_not_presented_as_real_performance(self):
        self.order(float('inf'));r=self.results();self.assertEqual(r['invalid_rows'],1);self.assertEqual(r['summary']['trades'],0)
    def test_consensus_revision_comes_from_recorded_votes_not_name(self):
        oid=self.order(.8)
        self.j.db.execute('INSERT INTO consensus_votes VALUES(?,?)',(oid,'{"engine_revision":"upstream-a3c79c4"}'));self.j.db.commit()
        g=self.results()['strategies'][0];self.assertEqual(g['format'],'consensus');self.assertEqual(g['engine_revision'],'upstream-a3c79c4')
    def test_unselected_account_cannot_aggregate_all_accounts(self):
        self.j.account=None
        with self.assertRaises(ValueError):self.results()


class PerformanceAPITests(unittest.TestCase):
    setUp=broker_tests.BrokersAPITests.setUp
    tearDown=broker_tests.BrokersAPITests.tearDown
    def prepare(self):
        f=self.main.app.state.fleet;v=self.main.app.state.vault
        key=self.c.portal.call(f.save,'demo',{'account_id':'PERF_A','app_id':'app','token_encrypted':v.encrypt('fake')})
        self.c.portal.call(f.activate)
        def seed():
            e=f.get(key);e.journal.currency=e.broker.currency='USD'
            meta=e.strategies.add(Path('app/strategy_examples/estrategia_base.json').read_bytes())
            e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=meta['id']),dict(symbol='frxGBPUSD',strategy_id='builtin:ema-rsi')]))
            e.running=True;e.active_symbols={'frxEURUSD','frxGBPUSD'}
            return meta
        item=self.c.portal.call(seed);return key,f.get(key),item
    def payload(self,key,item,**kwargs):
        return dict(account_key=key,mode='demo',account='PERF_A',currency='USD',targets=[dict(strategy_id=item['id'],version=item['version'],sha256=item['sha256'])],**kwargs)
    def test_page_and_api_require_auth_and_valid_explicit_context(self):
        key,e,item=self.prepare();r=self.c.get('/api/performance',params={'account_key':key});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['account'],'PERF_A');self.assertEqual(r.json()['summary']['trades'],0)
        self.assertEqual(self.c.get('/performance').status_code,200)
        self.assertGreaterEqual(self.c.get('/api/performance',params={'account_key':key,'days':0}).status_code,400)
        self.assertGreaterEqual(self.c.get('/api/performance',params={'account_key':key,'strategy_id':item['id']}).status_code,400)
        self.assertGreaterEqual(self.c.get('/api/performance').status_code,400)
        self.c.post('/api/auth/logout',headers=self.h)
        self.assertEqual(self.c.get('/performance',follow_redirects=False).status_code,303)
        self.assertEqual(self.c.get('/api/performance',params={'account_key':key}).status_code,401)
    def test_pause_matches_hash_preserves_open_contract_cycle_and_other_strategy(self):
        key,e,item=self.prepare()
        def seed():
            a=e.operations.asset('frxEURUSD');cycle=e.cycles.current(a.symbol)['id'];oid=e.journal.reserve('PERF_A',a.config(e.journal.config()),60,'CALL',strategy=item,cycle_id=cycle)
            e.journal.update(oid,status='open',contract_id='123');return oid,cycle
        oid,cycle=self.c.portal.call(seed);body=self.payload(key,item)
        self.assertEqual(self.c.post('/api/performance/stop',json=body).status_code,403)
        stale={**body,'targets':[{**body['targets'][0],'sha256':'0'*64}]}
        self.assertEqual(self.c.post('/api/performance/stop',headers=self.h,json=stale).json()['matched'],0)
        self.assertTrue(e.is_active('frxEURUSD'))
        r=self.c.post('/api/performance/stop',headers=self.h,json=body);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['symbols'],['frxEURUSD']);self.assertFalse(e.is_active('frxEURUSD'));self.assertTrue(e.is_active('frxGBPUSD'))
        def verify():
            row=e.journal.db.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
            self.assertEqual(row['status'],'open');self.assertEqual(row['cycle_id'],cycle)
            self.assertEqual(e.cycles.current('frxEURUSD')['id'],cycle)
        self.c.portal.call(verify)
    def test_stop_cancels_resume_and_does_not_allow_wrong_mode_currency_or_account(self):
        key,e,item=self.prepare();body=self.payload(key,item)
        for change in ({'mode':'real'},{'account':'OTHER'},{'currency':'EUR'}):
            self.assertEqual(self.c.post('/api/performance/stop',headers=self.h,json={**body,**change}).status_code,400)
        def waiting():e.running=False;e.resume_plan={'assets':{'frxEURUSD':{},'frxGBPUSD':{}}}
        self.c.portal.call(waiting)
        r=self.c.post('/api/performance/stop',headers=self.h,json=body);self.assertEqual(r.json()['stopped'],1)
        self.assertNotIn('frxEURUSD',e.resume_plan['assets']);self.assertIn('frxGBPUSD',e.resume_plan['assets'])
        self.assertGreater(e.pair_stop_generation['frxEURUSD'],0)


class BackgroundReportTests(unittest.IsolatedAsyncioTestCase):
    async def test_report_uses_a_read_only_connection_off_the_trading_thread(self):
        with tempfile.TemporaryDirectory() as folder:
            j=Journal(str(Path(folder)/'robot.sqlite3'));e=Engine(j,FakeBroker());j.currency='USD'
            oid=j.reserve('DEMO123',Settings(),60,'CALL',strategy=A);j.update(oid,status='settled',profit=.8,settled=NOW-1)
            thread=threading.get_ident();real=report;threads=[]
            def checked(view,*args,**kwargs):
                threads.append(threading.get_ident())
                with self.assertRaises(sqlite3.OperationalError):view.journal.db.execute('DELETE FROM orders')
                return real(view,*args,**kwargs)
            try:
                with patch('app.performance.report',side_effect=checked):r=await async_report(e,now=NOW)
                self.assertNotEqual(threads,[thread]);self.assertEqual(r['summary']['pnl'],.8)
                self.assertEqual(j.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0],1)
            finally:j.db.close()
