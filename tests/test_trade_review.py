"""Evidence, expiry and local loss review; no broker/AI/Telegram traffic."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from app.core import Journal,Settings,Candle
from app.engine import Engine,contract_facts
from app.trade_review import countdown,contract_now,build_review,ensure_loss_review,record_observation
from app.observations import clean_observations
from app.consensus import ConsensusInput,ConsensusStrategy
from app.operations import OperationPlan
from test_robot import FakeBroker,NOW
import test_broker_modularity as broker_tests


def loss_order(**changes):
    return dict(id=1,status='settled',profit=-1,entry_price=1.2,exit_price=1.1,direction='CALL',strategy_name='Perfil Alpha',strategy_id='script:test',strategy_sha256='a'*64,**changes)


class TimingTests(unittest.TestCase):
    def test_authoritative_expiry_wins_over_estimated_duration(self):
        r=dict(status='open',contract_id='1',broker_expiry_at=1100,opened_at=1000,execution_details='{"expiry_minutes":15}')
        self.assertEqual(countdown(r,1050)['seconds_remaining'],50);self.assertEqual(countdown(r,1050)['source'],'broker')
        self.assertEqual(countdown(r,1101)['state'],'awaiting_result');self.assertEqual(countdown(r,1101)['seconds_remaining'],0)
    def test_estimate_is_explicit_and_only_for_confirmed_contracts(self):
        r=dict(status='open',contract_id='1',opened_at=1000,execution_details={'expiry_minutes':15})
        self.assertEqual(countdown(r,1010)['seconds_remaining'],890);self.assertEqual(countdown(r,1010)['source'],'estimated')
        for status in ('uncertain','pending'):
            r['status']=status;self.assertEqual(countdown(r,1010)['state'],'unconfirmed');self.assertIsNone(countdown(r,1010)['expires_at'])
        self.assertIsNone(countdown(dict(status='open',contract_id='1',created=1000),1010)['expires_at'])
    def test_modern_spot_fields_and_legacy_fallback_are_not_current_spot_guesses(self):
        f=contract_facts({'entry_spot':'1.2','exit_spot':'1.1','entry_tick':99,'date_expiry':'1100','date_start':1000,'sell_time':1101})
        self.assertEqual(f['entry_price'],1.2);self.assertEqual(f['exit_price'],1.1);self.assertEqual(f['broker_expiry_at'],1100)
        self.assertEqual(contract_facts({'entry_tick':'1.3'})['entry_price'],1.3)
        self.assertEqual(contract_facts({'current_spot':1.2,'entry_spot':True,'exit_spot':'nan'}),{})
    def test_countdown_uses_valid_clock_offset_without_changing_order(self):
        with patch('app.trade_review.time.time',return_value=1000):
            self.assertEqual(contract_now(SimpleNamespace(clock_offset=2)),1002)
            self.assertEqual(contract_now(SimpleNamespace(clock_offset=float('nan'))),1000)
            self.assertEqual(contract_now(SimpleNamespace(clock_offset=200)),1000)


class ReviewTests(unittest.TestCase):
    def test_conflict_old_candle_and_indicators_are_observations_not_a_causal_verdict(self):
        evidence=dict(timeframe_seconds=60,input_epoch=1200,indicator_epoch=600,bars=[{'epoch':600,'open':1,'high':1.3,'low':.9,'close':1.2}],
            observations={k:{'value':v} for k,v in {'macd':-2,'macd_signal':-1,'adx':16,'close':1.2,'bb_upper':1.1,'bb_lower':.9}.items()},
            profile={'rules':['bollinger_bands','bollinger_breakout'],'parameters':{'adx_min':25}})
        analysis=dict(evaluated_epoch=600,quorum=4,votes=[{'rule':str(i),'direction':'CALL' if i<5 else 'PUT'} for i in range(9)],dummy_volume=True)
        r=build_review(loss_order(),evidence,analysis)
        codes={x['code'] for x in r['findings']}
        self.assertTrue({'adverse_exit','conflict','older_evaluation','macd_opposed','adx_below','outside_bands'}<=codes)
        self.assertIn('Não há causa técnica comprovada',r['summary']);self.assertEqual(r['profile_name'],'Perfil Alpha')
        self.assertTrue(any('volume real' in s for s in r['limitations']));self.assertTrue(r['recommendations'])
        self.assertEqual(evidence['profile']['parameters']['adx_min'],25)
    def test_old_missing_data_is_not_reconstructed_or_replaced_by_current_prices(self):
        order=loss_order();order.update(entry_price=None,exit_price=None)
        r=build_review(order);self.assertEqual(r['status'],'limited');self.assertEqual(r['bars'],[])
        self.assertEqual(r['observations'],{});self.assertIn('faltam preços',r['summary'])
        self.assertTrue(any('gráfico antigo' in s for s in r['limitations']))
    def test_wins_ties_and_rejections_are_not_loss_reviews(self):
        for status,profit in [('settled',.8),('settled',0),('open',-1),('rejected',-1)]:
            o=loss_order();o.update(status=status,profit=profit);self.assertIsNone(build_review(o))
    def test_conflicting_profit_price_data_recommends_verification_not_broker_fault(self):
        o=loss_order();o['exit_price']=1.3;r=build_review(o)
        self.assertIn('não explicam',r['summary']);self.assertIn('extrato',r['recommendations'][0])
    def test_invalid_optional_observations_do_not_become_indicator_values(self):
        r=clean_observations({'rsi':{'value':float('nan')},'adx':{'value':True},'ema':{'value':1,'previous':float('inf')},'bad':{'value':10**10000}})
        self.assertEqual(r,{'ema':{'value':1.,'previous':None}})

    def test_original_optional_observations_never_change_the_validated_vote(self):
        from app.reference_client import evaluate
        ids=[str(i) for i in range(20)];rows=[Candle(epoch=i*60,open=1,high=1,low=1,close=1) for i in range(2000)]
        base=dict(votes=[dict(rule=i,direction='CALL' if n<4 else None) for n,i in enumerate(ids)],evaluated_epoch=119880,input_epoch=119940,direction='CALL',call_count=4,put_count=0)
        for extra in ({'indicator_epoch':119880,'observations':{'ADX_14':{'value':19,'previous':18}}},{'indicator_epoch':-1,'observations':{'ADX_14':{'value':19}}},{'observations':{'ADX_14':{'value':float('nan')}}}):
            with patch('app.reference_client.request',return_value={**base,**extra}):r=evaluate(rows,60,ids)
            self.assertEqual(r['direction'],'CALL');self.assertEqual(r['call_count'],4)
            self.assertEqual(bool(r['observations']),extra.get('indicator_epoch')==119880)


class PersistenceTests(unittest.TestCase):
    def setUp(self):self.j=Journal(':memory:');self.e=Engine(self.j,FakeBroker());self.j.currency='USD'
    def tearDown(self):self.j.db.close()
    def test_intent_votes_and_evidence_rollback_together_on_invalid_evidence(self):
        with self.assertRaises(ValueError):self.j.reserve('DEMO123',Settings(),60,'CALL',analysis={'votes':[]},evidence={'bad':float('nan')})
        for table in ('orders','consensus_votes','trade_evidence'):self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)
    def test_archived_profile_is_recovered_by_exact_hash_not_current_configuration(self):
        config=ConsensusInput();item=self.e.strategies.add(ConsensusStrategy(config).text.encode(),'consensus')
        oid=self.j.reserve('DEMO123',Settings(),60,'CALL',strategy=item,analysis={'votes':[],'quorum':4})
        self.j.update(oid,status='settled',profit=-1,entry_price=1.2,exit_price=1.1,settled=NOW)
        self.e.strategies.edit_consensus(item['id'],config.model_copy(update={'quorum':5}))
        row=self.j.db.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone();r=ensure_loss_review(self.j,row)
        self.assertEqual(r['profile']['quorum'],4);self.assertEqual(r['strategy_sha256'],item['sha256']);self.assertEqual(r['status'],'limited')
        self.j.clear_visible_history();self.assertEqual(ensure_loss_review(self.j,row),r)
        self.assertEqual(self.j.db.execute('SELECT profit FROM orders WHERE id=?',(oid,)).fetchone()[0],-1)
    def test_quote_samples_are_bounded_and_preserve_receipt_provenance(self):
        for i in range(505):record_observation(self.j,1,{'current_spot':str(1+i*.001)},now=1000+i)
        rows=json.loads(self.j.db.execute('SELECT samples FROM trade_observations').fetchone()[0])
        self.assertEqual(len(rows),500);self.assertEqual(rows[0]['received_at'],1005);self.assertIsNone(rows[-1]['spot_at'])
        record_observation(self.j,1,{'current_spot':'nan'},now=2000)
        self.assertEqual(len(json.loads(self.j.db.execute('SELECT samples FROM trade_observations').fetchone()[0])),500)


class EngineEvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=FakeBroker();self.e=Engine(self.j,self.b);self.j.currency='USD'
        self.e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id='builtin:ema-rsi')]))
    async def asyncTearDown(self):self.j.db.close()
    async def test_capture_is_durable_before_buy_and_does_not_duplicate_buy(self):
        original=self.b.buy
        async def buy(pid,stake):
            row=self.j.unresolved()[0];self.assertEqual(row['status'],'pending')
            data=json.loads(self.j.db.execute('SELECT evidence FROM trade_evidence WHERE order_id=?',(row['id'],)).fetchone()[0])
            self.assertEqual(data['strategy']['sha256'],'builtin');self.assertTrue(data['bars']);self.assertTrue(data['observations'])
            self.assertLessEqual(len(data['bars']),240);return await original(pid,stake)
        self.b.buy=buy
        with patch('app.engine.time.time',return_value=NOW),patch('app.engine.signal',return_value='CALL'):
            await self.e.start(symbol='frxEURUSD');await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buys,1)
    async def test_review_or_sampling_error_cannot_undo_settlement_or_stop_other_analysis(self):
        oid=self.j.reserve('DEMO123',Settings(),60,'CALL');self.j.update(oid,status='open',contract_id='123')
        self.e.running=True;self.e.active_symbols={'frxEURUSD'}
        self.b.contract=AsyncMock(return_value={'is_sold':1,'profit':'-1','entry_spot':'1.2','exit_spot':'1.1'})
        with patch('app.engine.ensure_loss_review',side_effect=ValueError('SECRET')),patch('app.engine.record_observation',side_effect=ValueError('SECRET')):await self.e.settle()
        row=self.j.db.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone();self.assertEqual(row['status'],'settled');self.assertEqual(row['entry_price'],1.2)
        self.assertTrue(self.e.running);self.assertEqual(self.b.buys,0)
        self.assertNotIn('SECRET',str([r[0] for r in self.j.db.execute('SELECT message FROM logs')]))
    async def test_loss_review_is_created_automatically_on_settlement(self):
        oid=self.j.reserve('DEMO123',Settings(),60,'CALL');self.j.update(oid,status='open',contract_id='123')
        self.b.contract=AsyncMock(return_value={'is_sold':1,'profit':'-1','entry_spot':'1.2','exit_spot':'1.1','current_spot':'1.1'})
        await self.e.settle();r=json.loads(self.j.db.execute('SELECT review FROM loss_reviews WHERE order_id=?',(oid,)).fetchone()[0])
        self.assertIn('preço final',r['summary']);self.assertEqual(len(r['samples']),1)


class ReviewAPITests(unittest.TestCase):
    setUp=broker_tests.BrokersAPITests.setUp
    tearDown=broker_tests.BrokersAPITests.tearDown
    def test_review_respects_account_scope_and_is_available_after_visual_history_clear(self):
        f=self.main.app.state.fleet;v=self.main.app.state.vault
        keys=[self.c.portal.call(f.save,'demo',{'account_id':a,'app_id':'app','token_encrypted':v.encrypt('fake')}) for a in ('REVIEW_A','REVIEW_B')]
        self.c.portal.call(f.activate)
        def seed():
            e=f.get(keys[0]);e.journal.currency='USD';oid=e.journal.reserve('REVIEW_A',Settings(),60,'CALL');e.journal.update(oid,status='settled',profit=-1,entry_price=1.2,exit_price=1.1,settled=NOW);return oid
        oid=self.c.portal.call(seed)
        self.assertEqual(self.c.get('/api/orders/'+str(oid),params={'account_key':keys[1]}).status_code,404)
        r=self.c.get('/api/orders/'+str(oid),params={'account_key':keys[0]});self.assertEqual(r.status_code,200,r.text);self.assertIn('preço final',r.json()['loss_review']['summary'])
        self.c.post('/api/history/clear?account_key='+keys[0],headers=self.h)
        self.assertEqual(self.c.get('/api/orders/'+str(oid),params={'account_key':keys[0]}).json()['loss_review'],r.json()['loss_review'])
