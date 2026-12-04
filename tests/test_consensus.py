"""Deterministic rule math, immutable profiles, no-future replay and durable votes.
Every broker, AI reply and financial order in this module is a controlled fixture.
"""
import asyncio
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.consensus import ConsensusInput,ConsensusStrategy,Parameters,RULES,DEFAULT_RULES,features,rule_vote,decide,average,smooth,rule_statistics
from app.core import Journal,Candle,Settings
from app.strategies import StrategyStore,parse_strategy
from app.operations import OperationPlan
from app.engine import Engine
from test_robot import NOW
from test_market_data import NativeBroker


def trend(count=300,step=.01,end=NOW//60*60,tf=60,volume=None):
    # close/open/high/low are internally coherent even on downward fixtures.
    return [Candle(epoch=end-(count-i)*tf,open=100+i*step-.003,high=100+i*step+.005,low=100+i*step-.005,close=100+i*step,volume=volume,volume_type='tick' if volume is not None else None) for i in range(count)]

def profile(**kw):
    data=dict(name='Perfil de teste',history=250,rules=['trend_follow','ichimoku_base_conversion'],quorum=2)
    data.update(kw);return ConsensusStrategy(ConsensusInput(**data))

class ConsensusMathTests(unittest.TestCase):
    def test_defaults_exactly_cover_active_twenty_rule_catalog_and_no_fake_volume(self):
        self.assertEqual(len(RULES),20);self.assertEqual(len(DEFAULT_RULES),18)
        s=ConsensusStrategy(ConsensusInput());self.assertEqual(s.data_spec.history,2000);self.assertEqual(s.config.quorum,4)
        self.assertEqual(s.data_spec.volume,'none');self.assertEqual(ConsensusStrategy.parse(s.text.encode()).sha,s.sha)
        self.assertEqual(ConsensusStrategy(ConsensusInput(rules=['multi_confirm'],quorum=1)).data_spec.volume,'reported')
    def test_indicator_reference_for_arithmetic_series(self):
        rows=trend(300);p=Parameters();f=features(rows,p);last=rows[-1].close
        self.assertAlmostEqual(f['sma_fast'][-1],last-.245,places=10)
        self.assertAlmostEqual(f['sma_slow'][-1],last-.995,places=10)
        self.assertAlmostEqual(f['ema_fast'][-1],last-.035,places=10)
        self.assertAlmostEqual(f['ema_slow'][-1],last-.1,places=10)
        self.assertAlmostEqual(f['macd'][-1],.07,places=10)
        self.assertAlmostEqual(f['macd_signal'][-1],.07,places=10)
        self.assertAlmostEqual(f['bb_upper'][-1],last-.095+2*.01*math.sqrt(399/12),places=10)
        self.assertEqual(f['rsi'][-1],100);self.assertAlmostEqual(f['atr'][-1],.015,places=10)
        self.assertAlmostEqual(f['adx'][-1],100,places=10);self.assertAlmostEqual(f['di_plus'][-1],100/1.5,places=10)
        self.assertEqual(f['di_minus'][-1],0);self.assertAlmostEqual(f['stoch'][-1],100*.135/.14,places=9)
        self.assertAlmostEqual(f['tenkan'],last-.04,places=10);self.assertAlmostEqual(f['kijun'],last-.125,places=10)
        self.assertAlmostEqual(f['ha_close']-f['ha_open'],.02,places=9)
        self.assertEqual(average([1,2,3,4],3),[None,None,2,3]);self.assertEqual(smooth([1,2,3,4],3),[None,None,2,3])
    def test_trend_votes_follow_both_directions_and_flat_consensus_is_not_an_entry(self):
        for step,direction in [(.01,'CALL'),(-.01,'PUT')]:
            s=profile();r=s.evaluate(trend(step=step));self.assertEqual(r['direction'],direction)
            self.assertEqual(len(r['agreeing']),2);self.assertEqual(r['agreement_percent'],100)
            f=features(trend(step=step),Parameters());self.assertEqual(rule_vote('psar',f,Parameters()),direction)
        rows=[Candle(epoch=i*60,open=1,high=1,low=1,close=1) for i in range(250)]
        self.assertIsNone(ConsensusStrategy(ConsensusInput(history=250)).signal(rows))
    def test_conflicting_quorums_never_prefer_call_by_iteration_order(self):
        votes=[dict(rule=str(i),direction='CALL' if i<4 else 'PUT') for i in range(8)]
        c=ConsensusInput(rules=DEFAULT_RULES[:8],quorum=4)
        self.assertIsNone(decide(votes,c)['direction']);self.assertIsNone(decide(list(reversed(votes)),c)['direction'])
        c.conflict='majority';self.assertIsNone(decide(votes,c)['direction'])
        votes.append(dict(rule='extra',direction='PUT'));self.assertEqual(decide(votes,c)['direction'],'PUT')
    def test_vote_threshold_counts_abstentions_and_optional_percentage(self):
        votes=[dict(rule='a',direction='CALL'),dict(rule='b',direction='CALL'),dict(rule='c',direction=None)]
        c=ConsensusInput(rules=DEFAULT_RULES[:3],quorum=2,min_agreement_percent=70)
        self.assertIsNone(decide(votes,c)['direction']);c.min_agreement_percent=60
        self.assertEqual(decide(votes,c)['direction'],'CALL')
    def test_individual_rules_preserve_reversion_breakout_and_threshold_polarity(self):
        f=features(trend(),Parameters());p=Parameters()
        f['close'][-1]=f['bb_upper'][-1]+1
        self.assertEqual(rule_vote('bollinger_breakout',f,p),'CALL');self.assertEqual(rule_vote('bollinger_bands',f,p),'PUT')
        f['close'][-1]=f['bb_lower'][-1]-1
        self.assertEqual(rule_vote('bollinger_breakout',f,p),'PUT');self.assertEqual(rule_vote('bollinger_bands',f,p),'CALL')
        f['stoch'][-1]=10;f['rsi'][-1]=20;f['adx'][-1]=24
        self.assertEqual(rule_vote('stoch_rsi',f,p),'CALL');self.assertIsNone(rule_vote('stoch_rsi_reversal',f,p))
        f['adx'][-1]=25;self.assertEqual(rule_vote('stoch_rsi_reversal',f,p),'CALL')
        f['macd'][-1]=2;f['macd_signal'][-1]=1;f['sma_fast'][-1]=2;f['sma_slow'][-1]=1
        self.assertEqual(rule_vote('sma_rsi_macd_combo',f,p),'CALL')
    def test_volume_required_rules_cannot_run_without_real_source_values(self):
        s=profile(rules=['multi_confirm'],quorum=1)
        with self.assertRaisesRegex(ValueError,'Volume'):s.evaluate(trend())
        result=s.evaluate(trend(volume=0));self.assertIsNone(result['direction']);self.assertIn('UTC',result['votes'][0]['note'])
        rows=trend(250,end=250*60,volume=2);f=features(rows,Parameters())
        expected=sum((r.high+r.low+r.close)/3 for r in rows)/len(rows)
        self.assertAlmostEqual(f['vwap'],expected,places=10)
        f=features(rows[1:],Parameters());self.assertIsNone(f['vwap'])
    def test_all_twenty_rules_produce_only_valid_votes_on_varied_closed_inputs(self):
        for step in (.01,-.01,0):
            for i in range(3):
                rows=trend(300,step=step,end=300*60,volume=2)
                if i:rows[-1]=rows[-1].model_copy(update={'close':rows[-1].close+(.003 if i==1 else -.003)})
                result=profile(history=250,rules=[r[0] for r in RULES],quorum=4).evaluate(rows)
                self.assertEqual(len(result['votes']),20)
                for vote in result['votes']:self.assertIn(vote['direction'],('CALL','PUT',None))
    def test_schema_rejects_unknown_rules_duplicates_excesses_and_invalid_parameters(self):
        for bad in [dict(rules=['evil'],quorum=1),dict(rules=['breakout','breakout'],quorum=1),dict(rules=['breakout'],quorum=2),dict(history=249),dict(timeframe_seconds=61),dict(history=True),dict(engine_revision='9'),dict(parameters={'sma_fast':200,'sma_slow':50}),dict(parameters={'psar_step':.1,'psar_max':.05}),dict(parameters={'sma_slow':500},history=250),dict(parameters={'bb_std':float('nan')})]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):ConsensusInput(**bad)
        with self.assertRaises(ValueError):ConsensusStrategy.parse(b'{"name":"one","name":"two"}')
        with self.assertRaises(ValueError):ConsensusStrategy.parse(b'x'*48001)
    def test_invalid_candle_windows_block_the_consensus(self):
        s=profile();rows=trend(250)
        for wrong in [rows[:-1],rows[:100]+rows[101:],rows[:-1]+[rows[-2]],rows[:-1]+[rows[-1].model_copy(update={'epoch':rows[-1].epoch+1})]]:
            with self.assertRaises(ValueError):s.evaluate(wrong)

class ConsensusStoreTests(unittest.TestCase):
    def test_profiles_survive_restart_export_import_and_immutable_name_version(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(str(Path(d)/'db'));store=StrategyStore(j);s=profile();item=store.add(s.text.encode(),'consensus')
            self.assertEqual(store.get(item['id']).sha,s.sha);j.db.close();j=Journal(str(Path(d)/'db'));store=StrategyStore(j)
            self.assertEqual(store.get(item['id']).source,s.source);self.assertEqual(parse_strategy(s.text.encode(),'json').kind,'consensus')
            with self.assertRaisesRegex(ValueError,'Incremente'):store.add(profile(quorum=1).text.encode(),'consensus')
            j.db.close()
    def test_intent_and_votes_commit_atomically_and_invalid_snapshot_rolls_back(self):
        j=Journal(':memory:');j.account='A';j.currency='USD';s=profile();meta=StrategyStore(j).add(s.text.encode(),'consensus');a=Settings()
        with self.assertRaises(ValueError):j.reserve('A',a,60,'CALL',strategy=meta,analysis={'value':float('nan')})
        self.assertEqual(j.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0],0)
        oid=j.reserve('A',a,60,'CALL',strategy=meta,analysis={'agreeing':['trend_follow']})
        self.assertEqual(j.db.execute('SELECT order_id FROM consensus_votes').fetchone()[0],oid);j.db.close()
    def test_historical_scores_are_account_and_version_scoped_and_ties_not_losses(self):
        j=Journal(':memory:');j.account='A';j.currency='USD';store=StrategyStore(j);meta=store.add(profile().text.encode(),'consensus')
        for i,(account,profit) in enumerate([('A',1),('A',0),('A',-1),('B',99)]):
            oid=j.reserve(account,Settings(),i*60,'CALL',strategy=meta,analysis={'agreeing':['trend_follow']});j.update(oid,status='settled',profit=profit,settled=i)
        result=rule_statistics(j,meta['id'],.5);s=next(r for r in result['rules'] if r['rule']=='trend_follow')
        self.assertEqual((s['wins'],s['losses'],s['ties']),(1,1,1));self.assertEqual(s['score'],.375);self.assertEqual(result['orders'],3)
        self.assertEqual(rule_statistics(j,'missing')['orders'],0);j.db.close()

class ConsensusBroker(NativeBroker):
    currency='EUR'
    async def history(self,symbol,timeframe,count,*,end):return trend(count,tf=timeframe,end=self.now//timeframe*timeframe)
    async def candles(self,symbol):return trend(500,end=self.now//60*60)

class ConsensusEngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=ConsensusBroker();self.e=Engine(self.j,self.b)
        self.item=self.e.strategies.add(profile().text.encode(),'consensus');self.e.operations.save(OperationPlan(assets=[{'symbol':'frxEURUSD','strategy_id':self.item['id'],'duration_minutes':7}]))
    async def asyncTearDown(self):self.j.db.close()
    async def test_votes_are_durable_before_buy_and_once_per_candle_with_configured_expiry(self):
        observed=[]
        async def buy(proposal_id,stake):
            row=self.j.db.execute('SELECT o.status,v.details FROM orders o JOIN consensus_votes v ON v.order_id=o.id').fetchone();observed.append(json.loads(row['details']));self.assertEqual(row['status'],'pending');return {'contract_id':123,'buy_price':stake}
        with patch('app.engine.time.time',return_value=self.b.now+2),patch.object(self.b,'buy',new=buy),patch.object(self.b,'proposal',wraps=self.b.proposal) as proposal:
            await self.e.start(symbol='frxEURUSD');await self.e.cycle();await self.e.cycle()
        self.assertEqual(len(observed),1);self.assertEqual(observed[0]['direction'],'CALL');self.assertEqual(proposal.call_args.args[0].duration_minutes,7)
        self.assertEqual(len(self.j.unresolved()),1);self.assertTrue(self.e.analysis['frxEURUSD']['consensus']['votes'])
    async def test_native_m15_uses_the_correct_history_and_no_stale_or_duplicate_entry(self):
        item=self.e.strategies.add(profile(name='M15',timeframe_seconds=900,history=500).text.encode(),'consensus');self.e.operations.save(OperationPlan(assets=[{'symbol':'frxEURUSD','strategy_id':item['id']}]))
        with patch('app.engine.time.time',return_value=self.b.now+2):
            await self.e.start(symbol='frxEURUSD');await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertEqual(self.e.analysis['frxEURUSD']['timeframe_seconds'],900)
    async def test_profile_requiring_volume_is_rejected_before_fetch_or_buy(self):
        item=self.e.strategies.add(profile(name='Volume',rules=['multi_confirm'],quorum=1).text.encode(),'consensus');self.e.operations.save(OperationPlan(assets=[{'symbol':'frxEURUSD','strategy_id':item['id']}]))
        with self.assertRaisesRegex(ValueError,'volume'):await self.e.start(symbol='frxEURUSD')
        self.assertEqual(self.b.buys,0)
    async def test_calculation_failure_pauses_only_the_affected_pair(self):
        self.e.operations.save(OperationPlan(assets=[{'symbol':'frxEURUSD','strategy_id':self.item['id']},{'symbol':'frxGBPUSD','strategy_id':'builtin:ema-rsi'}]))
        with patch('app.engine.time.time',return_value=self.b.now+2),patch.object(ConsensusStrategy,'evaluate',side_effect=ValueError('Dados inválidos')):
            await self.e.start();await self.e.cycle()
        self.assertFalse(self.e.is_active('frxEURUSD'));self.assertTrue(self.e.is_active('frxGBPUSD'))
    async def test_lost_buy_reply_keeps_vote_snapshot_and_blocks_resending(self):
        with patch('app.engine.time.time',return_value=self.b.now+2),patch.object(self.b,'buy',new=AsyncMock(side_effect=TimeoutError('lost ack'))) as buy:
            await self.e.start(symbol='frxEURUSD');await self.e.cycle();await self.e.cycle()
        self.assertEqual(buy.call_count,1);self.assertEqual(self.j.unresolved()[0]['status'],'uncertain')
        self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM consensus_votes').fetchone()[0],1)

class ConsensusApiTests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory();self.h={'X-Robot-Request':'1'}
        self.patches=[patch.object(main,'DATA',Path(self.tmp.name)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'consensus-test-password-123','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock())]
        for p in self.patches:p.start()
        self.c=TestClient(main.app);self.c.__enter__();self.c.post('/api/auth/login',headers=self.h,json={'username':'admin','password':'consensus-test-password-123'})
    def tearDown(self):
        self.c.__exit__(None,None,None)
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()
    def create(self,**kwargs):
        response=self.c.post('/api/consensus',headers=self.h,json=profile(**kwargs).source)
        self.assertEqual(response.status_code,201,response.text);return response.json()
    def assign(self,item):
        r=self.c.put('/api/operations?mode=demo',headers=self.h,json={'assets':[{'symbol':'frxEURUSD','strategy_id':item['id']}]})
        self.assertEqual(r.status_code,200,r.text)
    def test_page_catalog_create_export_reimport_and_version_protection(self):
        self.assertEqual(self.c.get('/consensus').status_code,200);catalog=self.c.get('/api/consensus').json()
        self.assertEqual(len(catalog['rules']),20);self.assertEqual(catalog['profiles'],[])
        item=self.create();self.assertEqual(item['format'],'consensus');self.assertFalse(self.main.app.state.engine.running)
        saved=self.c.get('/api/consensus/'+item['id']).json();self.assertEqual(saved,profile().source)
        self.assertEqual(self.c.post('/api/consensus',headers=self.h,json=saved).status_code,400)
        exported=self.c.get('/api/strategies/'+item['id']+'/source');self.assertEqual(exported.status_code,200)
        result=self.c.post('/api/strategies/validate',headers=self.h,files={'file':('profile.json',exported.content)})
        self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json()['format'],'consensus')
        self.assign(item);self.assertEqual(self.c.delete('/api/strategies/'+item['id'],headers=self.h).status_code,400)
        new=self.create(version='1.0.1',quorum=1);self.assertNotEqual(new['id'],item['id'])
        self.assertEqual(self.c.get('/api/consensus/'+item['id']).json(),saved)
    def test_delete_unused_consensus_while_other_analyses_active(self):
        item=self.create();self.main.app.state.engine.running=True
        response=self.c.delete('/api/strategies/'+item['id'],headers=self.h)
        self.assertEqual(response.status_code,200,response.text);self.assertTrue(self.main.app.state.engine.running)
        self.assertFalse(any(p['id']==item['id'] for p in self.c.get('/api/consensus').json()['profiles']))
    def test_invalid_config_idle_guards_admin_csrf_and_no_credential_leak(self):
        self.assertEqual(self.c.post('/api/consensus',json=profile().source).status_code,403)
        bad=dict(profile().source,quorum=20);self.assertEqual(self.c.post('/api/consensus',headers=self.h,json=bad).status_code,422)
        self.main.app.state.engine.running=True
        self.assertEqual(self.c.post('/api/consensus',headers=self.h,json=profile().source).status_code,201)
        self.assertTrue(self.main.app.state.engine.running)
        self.main.app.state.engine.running=False
        self.c.post('/api/users',headers=self.h,json={'username':'operator','password':'consensus-operator-password-123'})
        self.c.post('/api/auth/login',headers=self.h,json={'username':'operator','password':'consensus-operator-password-123'})
        self.assertEqual(self.c.get('/api/consensus').status_code,403)
        self.assertEqual(self.c.post('/api/consensus',headers=self.h,json=profile().source).status_code,403)
        self.assertEqual(self.c.get('/consensus',follow_redirects=False).status_code,303)
    def test_2000_m1_history_backtest_uses_full_window_and_preserves_holdout_causality(self):
        item=self.create(history=2000);self.assign(item)
        rows=trend(2400,end=2400*60)
        def csv(source):return 'epoch,open,high,low,close\n'+'\n'.join(f'{r.epoch},{r.open},{r.high},{r.low},{r.close}' for r in source)
        def run(source):
            r=self.c.post('/api/backtest',headers=self.h,files={'file':('history.csv',csv(source))},data={'symbol':'frxEURUSD'})
            self.assertEqual(r.status_code,200,r.text);return r.json()
        first=run(rows);self.assertGreater(first['trades'],0);self.assertEqual(first['strategy_info']['format'],'consensus')
        changed=list(rows);last=changed[-1];changed[-1]=last.model_copy(update={'open':last.open-1,'high':last.high,'low':last.low-1,'close':last.close-1})
        second=run(changed);self.assertEqual(first['deals'][:-1],second['deals'][:-1])
    def test_native_m15_csv_aggregation_has_100_percent_closed_window(self):
        item=self.create(history=250,timeframe_seconds=900);self.assign(item)
        rows=trend(4000,end=4000*60);csv='epoch,open,high,low,close\n'+'\n'.join(f'{r.epoch},{r.open},{r.high},{r.low},{r.close}' for r in rows)
        result=self.c.post('/api/backtest',headers=self.h,files={'file':('m1.csv',csv)},data={'symbol':'frxEURUSD'})
        self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json()['trades'],17)
        self.assertEqual(result.json()['deals'][0]['epoch'],3750*60)
    def test_order_vote_lookup_and_rule_statistics_respect_account_scope(self):
        item=self.create();e=self.main.app.state.engine
        def seed():
            e.journal.account='A';e.journal.currency='USD';e.broker.account='A'
            evaluation=profile().evaluate(trend(250));evaluation.update(candle=60,timeframe_seconds=60)
            oid=e.journal.reserve('A',Settings(),60,'CALL',strategy=item,analysis=evaluation)
            e.journal.update(oid,status='settled',profit=1,settled=100)
            other=e.journal.reserve('B',Settings(),60,'CALL',strategy=item,analysis=evaluation)
            return oid,other
        oid,other=self.c.portal.call(seed)
        response=self.c.get('/api/orders/'+str(oid)+'/consensus');self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(len(response.json()['analysis']['votes']),2)
        self.assertEqual(self.c.get('/api/orders/'+str(other)+'/consensus').status_code,404)
        with patch.object(self.main.app.state.fleet,'resolve',return_value=e) as resolve:
            result=self.c.get('/api/consensus/'+item['id']+'/statistics?account_key=account-a')
            self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json()['orders'],1);resolve.assert_called_with('account-a')
        history=self.c.get('/api/orders').json();self.assertTrue(history[0]['consensus_available']);self.assertEqual(len(history),1)
