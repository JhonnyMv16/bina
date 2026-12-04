"""Financial controls tested without broker, AI or Telegram requests."""
import asyncio,json,tempfile,unittest,hashlib
from pathlib import Path
from unittest.mock import patch,AsyncMock
from app.core import Journal,Settings,Candle,backtest
from app.operations import AssetOperation,OperationPlan
from app.cycles import OperationCycles
from app.engine import Engine,contract_facts
from app.consensus import ConsensusInput,ConsensusStrategy,catalog
from test_operations import MultiBroker,PAIRS,plan
import test_per_pair_controls as controls
from test_robot import NOW

class MartingaleTests(unittest.TestCase):
    def setUp(self):
        self.j=Journal(':memory:');self.j.account='A';self.j.currency='USD';self.cycles=OperationCycles(self.j)
        self.a=AssetOperation(symbol=PAIRS[0],strategy_id='builtin:ema-rsi',max_loss=50,max_consecutive_losses=10,martingale_enabled=True)
    def tearDown(self):self.j.db.close()
    def settle(self,profit,epoch):
        cid=self.cycles.current(self.a.symbol)['id'];oid=self.j.reserve('A',self.a.config(self.j.config()),epoch,'CALL',cycle_id=cid)
        self.j.update(oid,status='settled',profit=profit,settled=epoch);return oid
    def test_disabled_default_rounding_cap_and_reset(self):
        self.assertEqual(AssetOperation(symbol=PAIRS[0],strategy_id='builtin:ema-rsi').sizing(8)['next_stake'],1)
        for i,expected in enumerate([2,4,4]):
            self.settle(-1,100+i);self.assertEqual(self.cycles.status(self.a)['next_stake'],expected)
        self.settle(0,110);self.assertEqual(self.cycles.status(self.a)['next_stake'],1)
        self.settle(-1,120);self.settle(.8,130);self.assertEqual(self.cycles.status(self.a)['next_stake'],1)
        self.assertEqual(self.a.model_copy(update={'stake':.35,'martingale_multiplier':1.5}).sizing(1)['next_stake'],.53)
    def test_restart_engine_preserves_levels_and_limits_latch(self):
        self.settle(-1,100);self.assertEqual(OperationCycles(self.j).status(self.a)['martingale_step'],1)
        small=self.a.model_copy(update={'max_loss':2});status=self.cycles.status(small)
        self.assertTrue(status['stopped']);self.assertEqual(status['stop_code'],'budget')
        self.assertTrue(self.cycles.status(self.a)['stopped'])
    def test_refused_and_uncertain_are_not_losses(self):
        oid=self.j.reserve('A',self.a.config(self.j.config()),100,'CALL',cycle_id=self.cycles.current(self.a.symbol)['id']);self.j.update(oid,status='rejected')
        self.assertEqual(self.cycles.status(self.a)['martingale_step'],0)
    def test_execution_snapshot_is_atomic_immutable_and_no_fake_historical_fields(self):
        oid=self.j.reserve('A',Settings(),100,'CALL',execution={'martingale_enabled':True,'base_stake':1,'martingale_step':1})
        record=self.j.history()[0];self.assertEqual(json.loads(record['execution_details'])['martingale_step'],1);self.assertIsNone(record['entry_price'])
        with self.assertRaises(ValueError):self.j.reserve('A',Settings(),101,'CALL',execution={'value':float('nan')})
        self.assertEqual(len(self.j.history()),1)
        self.j.update(oid,status='settled',profit=-1,settled=110,**contract_facts({'entry_tick':'1.2','exit_tick':1.1,'date_start':100,'date_expiry':110,'sell_time':110}))
        self.assertEqual(self.j.history()[0]['entry_price'],1.2)
        self.assertEqual(contract_facts({'entry_tick':True,'exit_tick':'nan','date_start':-1}),{})
    def test_offline_simulation_sizes_and_stops_without_live_calls(self):
        rows=[Candle(epoch=i*60,open=2,high=2,low=1,close=1) for i in range(100)]
        config=Settings(duration_minutes=1,daily_loss_limit=50,max_open_stake=50,max_consecutive_losses=10,max_trades=20)
        report=backtest(rows,config,decision=lambda *_:'CALL',warmup=2,sizing_policy=self.a.sizing)
        self.assertEqual([x['stake'] for x in report['deals'][:4]],[1,2,4,4]);self.assertIsNotNone(report['stop_reason'])

class SubsetEngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=MultiBroker();self.b.mode='demo';self.e=Engine(self.j,self.b);self.e.operations.save(plan(PAIRS[:3]));self.clock=patch('app.engine.time.time',return_value=NOW);self.clock.start()
    async def asyncTearDown(self):self.clock.stop();self.j.db.close()
    async def test_selected_start_never_enables_unselected_and_preserves_other_active(self):
        await self.e.start(symbol=PAIRS[0]);await self.e.start(symbols=[PAIRS[1]])
        self.assertTrue(self.e.is_active(PAIRS[0]));self.assertTrue(self.e.is_active(PAIRS[1]));self.assertFalse(self.e.is_active(PAIRS[2]))
    async def test_stop_during_subset_validation_cancels_start(self):
        async def validate(_):await self.e.stop_pair(PAIRS[0])
        self.b.validate_symbols=AsyncMock(side_effect=validate)
        with self.assertRaisesRegex(ValueError,'cancelado'):await self.e.start(symbols=PAIRS[:2])
        self.assertFalse(self.e.running)
    async def test_expected_config_and_real_confirmation_cannot_be_bypassed(self):
        with self.assertRaisesRegex(ValueError,'Configura'):await self.e.start(symbols=PAIRS[:1],expected_assets={})
        self.b.mode='real';self.j.mode='real';self.e.operations.save(plan(PAIRS[:1]),'real')
        with self.assertRaisesRegex(ValueError,'real'):await self.e.start(symbols=PAIRS[:1])
    async def test_actual_next_stake_is_reserved_and_unknown_ack_never_retried(self):
        asset=self.e.operations.get()[0].model_copy(update={'martingale_enabled':True,'max_loss':50,'max_consecutive_losses':10})
        self.e.operations.save(OperationPlan(assets=[asset]));cid=self.e.cycles.current(asset.symbol)['id']
        oid=self.j.reserve(self.b.account,asset.config(self.j.config()),100,'CALL',cycle_id=cid);self.j.update(oid,status='settled',profit=-1,settled=101);self.j.db.execute('UPDATE orders SET created=? WHERE id=?',(NOW-100,oid));self.j.db.commit()
        self.b.buy=AsyncMock(side_effect=TimeoutError('lost ack'));self.b.proposal=AsyncMock(return_value={'id':'P','ask_price':2,'payout':3.7})
        with patch('app.engine.signal',return_value='CALL'):
            await self.e.start(symbol=asset.symbol);await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buy.call_count,1,str(self.e.analysis.get(asset.symbol,{}).get('reason')));order=self.j.history()[0];self.assertEqual(order['status'],'uncertain');self.assertEqual(order['stake'],2);self.assertEqual(json.loads(order['execution_details'])['martingale_step'],1)

class ControlsAPITests(unittest.TestCase):
    setUp=controls.IncrementalAPITests.setUp
    tearDown=controls.IncrementalAPITests.tearDown
    post=controls.IncrementalAPITests.post
    asset=controls.IncrementalAPITests.asset
    def test_batch_start_stop_and_real_guard_no_budget_reset(self):
        self.post('asset',self.asset(PAIRS[0]));self.post('asset',self.asset(PAIRS[1]))
        target=lambda s:dict(account_key='',mode='demo',account='DD',symbol=s)
        body=dict(action='start',targets=[target(PAIRS[0])]);r=self.c.post('/api/operations/batch',headers=self.h,json=body)
        self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['succeeded'],1,r.text);self.assertTrue(self.e.is_active(PAIRS[0]));self.assertFalse(self.e.is_active(PAIRS[1]))
        cid=self.c.portal.call(lambda:self.e.cycles.current(PAIRS[0])['id']);body['action']='stop';r=self.c.post('/api/operations/batch',headers=self.h,json=body);self.assertEqual(r.json()['succeeded'],1);self.assertFalse(self.e.running);self.assertEqual(cid,self.c.portal.call(lambda:self.e.cycles.current(PAIRS[0])['id']))
        self.c.portal.call(lambda:self.e.cycles.stop(PAIRS[0],'target','Meta'));body['action']='start';r=self.c.post('/api/operations/batch',headers=self.h,json=body);self.assertEqual(r.json()['failed'],1)
        self.assertEqual(self.c.post('/api/operations/batch',json=body).status_code,403)
    def test_bulk_delete_keeps_history_and_blocks_active_pending_wrong_context(self):
        for symbol in PAIRS[:3]:self.post('asset',self.asset(symbol))
        self.post(PAIRS[0]+'/start',{})
        def seed():
            oid=self.e.journal.reserve('DD',Settings(symbol=PAIRS[1]),100,'CALL');self.e.journal.update(oid,status='open',contract_id='fixture')
        self.c.portal.call(seed)
        targets=[dict(account_key='',mode='demo',account='DD',symbol=s) for s in PAIRS[:3]]
        r=self.c.post('/api/operations/batch',headers=self.h,json=dict(action='delete',targets=targets));self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['succeeded'],1);self.assertEqual(r.json()['failed'],2)
        self.assertEqual(len(self.c.portal.call(self.e.operations.get)),2);self.assertEqual(len(self.c.portal.call(self.e.journal.history)),1)
        self.assertTrue(self.e.is_active(PAIRS[0]))
    def test_unused_strategy_can_be_removed_while_other_analyses_run(self):
        items=self.c.get('/api/strategies').json()['items'];item=next(i for i in items if i['name'].startswith('CRT M1'))
        self.e.running=True
        r=self.c.delete('/api/strategies/'+item['id'],headers=self.h);self.assertEqual(r.status_code,200,r.text);self.assertTrue(self.e.running)
    def test_clear_history_admin_csrf_and_scope(self):
        self.assertEqual(self.c.post('/api/history/clear').status_code,403)
        self.assertEqual(self.c.post('/api/history/clear',headers=self.h).status_code,200)
    def test_crt_available_on_site_without_assignment_and_downloadable(self):
        items=self.c.get('/api/strategies').json()['items']
        self.assertEqual(len([i for i in items if i['name'].startswith('CRT M1')]),2)
        self.assertFalse(self.e.running);self.assertFalse(any(a.strategy_id in {i['id'] for i in items if i['name'].startswith('CRT M1')} for a in self.c.portal.call(self.e.operations.get)))
        for example in ('crt_m1','crt_m1_sma20'):
            r=self.c.get('/api/strategies/template?format=python&example='+example);self.assertEqual(r.status_code,200);self.assertEqual(r.content,Path('app/strategy_examples/'+example+'.py').read_bytes())
    def test_history_filters_pagination_details_and_account_isolation(self):
        self.e.journal.account='DD';self.e.broker.account='DD'
        def seed():
            ids=[]
            for i in range(3):
                oid=self.e.journal.reserve('DD',Settings(),100+i,'CALL');self.e.journal.update(oid,status='settled',settled=200+i,profit=-1);ids.append(oid)
            self.e.journal.reserve('OTHER',Settings(),104,'CALL');return ids
        ids=self.c.portal.call(seed)
        response=self.c.get('/api/history?limit=2');self.assertEqual(response.status_code,200,response.text);self.assertEqual(response.json()['total'],3);self.assertEqual(len(response.json()['items']),2)
        self.assertEqual(len(self.c.get('/api/history?offset=2').json()['items']),1)
        self.assertEqual(self.c.get('/api/history?symbol=INVALID').json()['total'],0)
        self.assertEqual(self.c.get('/api/history?date_from=2026-12-05&date_to=2026-12-01').status_code,400)
        self.assertEqual(self.c.get('/api/history?date_to=9999-12-31').status_code,400)
        self.assertEqual(self.c.get('/api/orders/'+str(ids[0])).json()['execution_details'],{})
        self.assertEqual(self.c.get('/api/orders/'+str(ids[-1]+1)).status_code,404)
        self.assertEqual(self.c.get('/entry').status_code,200)

class ReferenceContractTests(unittest.TestCase):
    def test_exact_source_file_and_immutable_revision_config(self):
        from app.reference_client import SOURCE_SHA,COLLECTOR_SHA
        self.assertEqual(hashlib.sha256(Path('reference_engine/trading/tecnhical_analysis_strategies.py').read_bytes()).hexdigest(),SOURCE_SHA)
        self.assertEqual(hashlib.sha256(Path('reference_engine/collector.py').read_bytes()).hexdigest(),COLLECTOR_SHA)
        original=ConsensusInput.model_validate(catalog()['original_defaults']);self.assertEqual(len(original.rules),20)
        with self.assertRaises(ValueError):ConsensusInput.model_validate({**original.model_dump(),'quorum':3})
        self.assertEqual(ConsensusStrategy(original).data_spec.volume,'none');self.assertEqual(ConsensusInput().engine_revision,'1.0.0')
    def test_reference_service_failure_never_falls_back_to_adapted_math(self):
        strategy=ConsensusStrategy(ConsensusInput.model_validate(catalog()['original_defaults']))
        with patch('app.reference_client.request',side_effect=ValueError('offline')):
            with self.assertRaises(ValueError):strategy.check_ready()

    def test_malformed_reference_votes_raise_local_value_error(self):
        from app.reference_client import evaluate
        rows=[Candle(epoch=i*60,open=1,high=1,low=1,close=1) for i in range(2000)]
        for votes in (None,[None]*20,['CALL']*20):
            with patch('app.reference_client.request',return_value={'votes':votes}):
                with self.assertRaises(ValueError):evaluate(rows,60,{})
