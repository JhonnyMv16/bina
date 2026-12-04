"""OHLC(V), native timeframes and as-of contexts; no real network or orders."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from collections import deque
import time
from pydantic import ValidationError
from app.core import Candle,Settings,Journal,parse_csv
from app.market_data import DataSpec,closed_series,aggregate,fetch_market,backtest_market,MarketDataError,check_capabilities,chart_indicators
from app.python_strategy import PythonStrategy
from app.engine import Engine
from app.broker import Deriv
from app.operations import OperationPlan
from app.strategies import Strategy,StrategyStore
from strategy_runner.server import execute
from test_robot import FakeBroker

CODE='''DATA_PROTOCOL = 2
NAME = 'M15 fixture'
VERSION = '1.0.0'
DESCRIPTION = 'Closed M15 and last closed H1. Technical test only.'
MIN_CANDLES = 100
TIMEFRAME_SECONDS = 900
CONTEXT_TIMEFRAMES = {3600: 2}
PLOTS = [{'type': 'sma', 'period': 20}, {'type': 'sma', 'period': 99}]
def analyze(candles, parameters):
    assert len(candles)==100
    assert parameters['market']['contexts']['3600'][-1]['epoch']+3600<=parameters['market']['closed_at']
    return 'CALL'
'''
NOW=1796304000//3600*3600+900


def bars(tf,count,cutoff=NOW,volume=None,kind=None):
    end=cutoff//tf*tf
    return [Candle(epoch=end-(count-i)*tf,open=1,high=2,low=.5,close=1.5,volume=volume,volume_type=kind) for i in range(count)]


class DataTests(unittest.TestCase):
    def test_legacy_metadata_and_native_requirements(self):
        old=PythonStrategy.parse(Path('app/strategy_examples/estrategia_base.py').read_bytes())
        self.assertTrue(old.data_spec.legacy);self.assertEqual(old.data_spec.timeframe,60)
        s=PythonStrategy.parse(CODE.encode());self.assertEqual(s.data_spec.timeframe,900)
        self.assertEqual(s.data_spec.minute_warmup,1500);self.assertEqual(s.data_spec.contexts,{3600:2})
        self.assertEqual(s.data_spec.public()['volume_required'],'none')
    def test_legacy_own_constants_are_not_reinterpreted_as_data_metadata(self):
        old=Path('app/strategy_examples/estrategia_base.py').read_text()+"\nTIMEFRAME_SECONDS=900\nPLOTS=lambda: 123\n"
        strategy=PythonStrategy.parse(old.encode())
        self.assertEqual(strategy.protocol,1);self.assertEqual(strategy.data_spec.timeframe,60)
        self.assertFalse(strategy.data_spec.plots)
    def test_requirements_reject_invalid_or_excessive_data(self):
        for bad in [CODE.replace('900','61'),CODE.replace('{3600: 2}','{300: 2}'),CODE.replace('{3600: 2}','{3600: 3000}'),CODE.replace('100\nTIMEFRAME','2001\nTIMEFRAME'),CODE.replace("'period': 99","'period': 101"),CODE+"\nVOLUME_REQUIRED='assume'\n"]:
            with self.assertRaises(ValueError):PythonStrategy.parse(bad.encode())
        with self.assertRaises(ValueError):PythonStrategy.parse((CODE.replace('100\nTIMEFRAME','2000\nTIMEFRAME').replace('{3600: 2}','{3600: 2000,7200: 2}')).encode())
    def test_volume_absence_is_not_zero_and_quantity_requires_its_kind(self):
        self.assertIsNone(Candle(epoch=0,open=1,high=1,low=1,close=1).volume)
        for extra in [{'volume':5},{'volume_type':'real'},{'volume':-1,'volume_type':'real'},{'volume':float('nan'),'volume_type':'tick'}]:
            with self.assertRaises(ValidationError):Candle(epoch=0,open=1,high=1,low=1,close=1,**extra)
        self.assertEqual(Candle(epoch=0,open=1,high=1,low=1,close=1,volume=0,volume_type='real').volume,0)
    def test_alignment_duplicates_gaps_staleness_and_open_candles(self):
        good=bars(900,100);self.assertEqual(len(closed_series(good+[Candle(epoch=NOW,open=1,high=1,low=1,close=1)],900,100,NOW)),100)
        for wrong in [good[:-1],good[:-1]+[good[-2]],good[:10]+good[11:],bars(900,101,cutoff=NOW-900)]:
            with self.assertRaises(MarketDataError):closed_series(wrong,900,100,NOW)
        bad=list(good);bad[0]=bad[0].model_copy(update={'epoch':bad[0].epoch+60})
        with self.assertRaises(MarketDataError):closed_series(bad,900,100,NOW)
    def test_asof_h1_never_uses_current_incomplete_hour(self):
        rows=bars(60,1800);spec=PythonStrategy.parse(CODE.encode()).data_spec
        base,market=backtest_market(rows,spec,NOW)
        self.assertEqual(base[-1].epoch+900,NOW)
        last=market['contexts']['3600'][-1]
        self.assertEqual(last['epoch']+3600,NOW//3600*3600)
        future=bars(60,30,cutoff=NOW+1800)
        _,again=backtest_market(rows+future,spec,NOW)
        self.assertEqual(market,again)
    def test_aggregation_ohlc_and_explicit_volume_no_partial_or_filled_bars(self):
        rows=bars(60,60,cutoff=NOW//3600*3600,volume=3,kind='tick')
        h1=aggregate(rows,3600,NOW);self.assertEqual(len(h1),1)
        self.assertEqual(h1[0].volume,180);self.assertEqual(h1[0].volume_type,'tick')
        self.assertEqual(aggregate(rows[:-1],3600,NOW),[])
        none=aggregate([c.model_copy(update={'volume':None,'volume_type':None}) for c in rows],3600,NOW)
        self.assertIsNone(none[0].volume)
        with self.assertRaises(MarketDataError):closed_series(h1,3600,1,NOW,'real')
    def test_csv_volume_type_is_preserved(self):
        text='epoch,open,high,low,close,volume,volume_type\n'+'\n'.join(f'{i*60},1,2,.5,1,2,tick' for i in range(200))
        self.assertEqual(parse_csv(text)[0].volume_type,'tick')
    def test_native_json_is_supported_and_legacy_json_stays_m1(self):
        raw=json.loads(Path('app/strategy_examples/estrategia_base.json').read_text());old=Strategy(raw)
        raw['timeframe_seconds']=900;new=Strategy(raw)
        self.assertEqual(new.data_spec.timeframe,900);self.assertEqual(old.data_spec.timeframe,60)
    def test_chart_does_not_compute_average_across_gaps_or_wrong_price_source(self):
        rows=bars(900,25)+bars(900,10,cutoff=NOW+11*900)
        result=chart_indicators(rows,[{'type':'sma','period':20}],900)
        self.assertTrue(result[0]['points']);self.assertEqual(result[0]['points'][-1]['epoch'],NOW-900)
        raw=json.loads(Path('app/strategy_examples/estrategia_base.json').read_text())
        for indicator in raw['indicators'].values():indicator['source']='high'
        self.assertFalse(Strategy(raw).data_spec.plots)
    def test_volume_can_be_required_only_in_higher_timeframe(self):
        code=CODE+"\nVOLUME_REQUIRED='real'\nVOLUME_TIMEFRAMES=[3600]\n"
        spec=PythonStrategy.parse(code.encode()).data_spec
        self.assertEqual(spec.volume_for(900),'none');self.assertEqual(spec.volume_for(3600),'real')
        with self.assertRaises(ValueError):PythonStrategy.parse((code.replace('[3600]','[7200]')).encode())
    def test_ohlcv_rejects_boolean_numbers(self):
        for field in ('epoch','open','high','low','close'):
            raw=dict(epoch=0,open=1,high=1,low=1,close=1);raw[field]=True
            with self.assertRaises(ValidationError):Candle(**raw)
    def test_signal_client_rejects_missing_or_future_context_before_runner(self):
        strategy=PythonStrategy.parse(CODE.encode());base=bars(900,100)
        with patch.object(strategy,'request') as runner:
            with self.assertRaises(ValueError):strategy.signal(base,Settings())
            bad=dict(timeframe_seconds=900,closed_at=NOW,contexts={'3600':[c.model_dump() for c in bars(3600,2,cutoff=NOW+3600)]})
            with self.assertRaises(MarketDataError):strategy.signal(base,Settings(),bad)
            runner.assert_not_called()
    def test_explicit_m1_contract_gets_context_while_legacy_payload_is_preserved(self):
        strategy=PythonStrategy.parse(CODE.replace('TIMEFRAME_SECONDS = 900','TIMEFRAME_SECONDS = 60').replace('CONTEXT_TIMEFRAMES = {3600: 2}','CONTEXT_TIMEFRAMES = {}').encode())
        with patch.object(strategy,'request',return_value={'direction':None}) as runner:strategy.signal(bars(60,100),Settings())
        self.assertEqual(runner.call_args.args[1]['parameters']['market']['timeframe_seconds'],60)
    def test_sma_example_confirmed_crosses_and_flat_market(self):
        strategy=PythonStrategy.parse(Path('app/strategy_examples/sma20_sma99_m15_ohlc.py').read_bytes())
        for close,expected in [(1.1,'CALL'),(.9,'PUT'),(1,None)]:
            rows=[Candle(epoch=c.epoch,open=1,high=max(1,close) if i==99 else 1,low=min(1,close) if i==99 else 1,close=close if i==99 else 1) for i,c in enumerate(bars(900,100))]
            with patch.object(strategy,'request',side_effect=lambda path,body:execute(body)):
                self.assertEqual(strategy.signal(rows,Settings()),expected)
    def test_old_runner_cannot_accept_expanded_history(self):
        strategy=PythonStrategy.parse(CODE.replace('MIN_CANDLES = 100','MIN_CANDLES = 1500').encode())
        with patch.object(strategy,'request',return_value={'service':'bina-strategy-runner'}):
            with self.assertRaisesRegex(ValueError,'Atualize'):strategy.check_ready()
    def test_worker_handles_history_over_old_480_without_losing_data(self):
        raw=[c.model_dump(exclude_none=True) for c in bars(60,1500)]
        result=execute({'code':'def analyze(candles,parameters):\n return "CALL" if len(candles)==1500 else None','candles':raw,'parameters':{}})
        self.assertEqual(result,{'direction':'CALL'})


class NativeBroker(FakeBroker):
    provider='fixture';mode='demo';authenticated=True
    def __init__(self,now=NOW):super().__init__();self.now=now;self.requests=[]
    def market_capabilities(self,symbol):return {'timeframes':[60,900,3600],'volume_types':[]}
    async def rpc(self,payload):return {'time':self.now+2}
    async def history(self,symbol,timeframe,count,*,end):
        self.requests.append((symbol,timeframe,count,end))
        return bars(timeframe,count,cutoff=self.now)


class NativeEngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=NativeBroker();self.e=Engine(self.j,self.b)
        item=self.e.strategies.add(CODE.encode(),'python');self.id=item['id']
        self.e.operations.save(OperationPlan(assets=[{'symbol':'frxEURUSD','strategy_id':self.id}]))
    async def asyncTearDown(self):self.j.db.close()
    async def test_m15_runs_once_after_close_receives_h1_and_preserves_durable_entry(self):
        calls=[]
        def run(self,history,settings,market=None):
            calls.append((history,market));return 'CALL'
        with patch('app.engine.time.time',return_value=NOW+2),patch.object(PythonStrategy,'check_ready'),patch.object(PythonStrategy,'signal',new=run):
            await self.e.start(symbol='frxEURUSD');await self.e.cycle();await self.e.cycle()
        self.assertEqual(len(calls),1);self.assertEqual(self.b.buys,1)
        rows,market=calls[0];self.assertEqual(len(rows),100);self.assertEqual(market['closed_at'],NOW)
        self.assertEqual([r[1] for r in self.b.requests],[900,3600]);self.assertTrue(all(r[3]==NOW-1 for r in self.b.requests))
        self.assertEqual(self.j.unresolved()[0]['candle'],NOW-900)
        self.assertEqual(self.e.analysis['frxEURUSD']['timeframe_seconds'],900)
        self.assertEqual(len(self.e.analysis['frxEURUSD']['indicators']),2)
        self.assertEqual(self.e.analysis['frxEURUSD']['signals'][0]['epoch'],NOW-900)
    async def test_m15_late_request_never_buys(self):
        self.b.now=NOW+12
        with patch('app.engine.time.time',return_value=NOW+14),patch.object(PythonStrategy,'check_ready'),patch.object(PythonStrategy,'signal') as run:
            await self.e.start(symbol='frxEURUSD');await self.e.cycle()
        self.assertEqual(self.b.buys,0);run.assert_not_called();self.assertEqual(len(self.b.requests),2)
    async def test_volume_requirement_fails_before_any_order_on_unsupported_feed(self):
        strict=self.e.strategies.add((CODE+"\nVOLUME_REQUIRED='real'\n").replace("'1.0.0'","'1.0.1'").encode(),'python')
        self.e.operations.save(OperationPlan(assets=[{'symbol':'frxEURUSD','strategy_id':strict['id']}]))
        with self.assertRaisesRegex(MarketDataError,'não o fornece'):await self.e.start(symbol='frxEURUSD')
        self.assertFalse(self.b.requests);self.assertFalse(self.j.history())
    async def test_incomplete_context_blocks_only_this_evaluation(self):
        original=self.b.history
        async def missing(symbol,tf,count,*,end):return [] if tf==3600 else await original(symbol,tf,count,end=end)
        self.b.history=missing
        with patch('app.engine.time.time',return_value=NOW+2),patch.object(PythonStrategy,'check_ready'),patch.object(PythonStrategy,'signal') as run:
            await self.e.start(symbol='frxEURUSD');await self.e.cycle()
        self.assertTrue(self.e.running);self.assertEqual(self.b.buys,0);run.assert_not_called()
        self.assertIn('Histórico insuficiente',self.e.analysis['frxEURUSD']['reason'])
    async def test_deriv_native_request_uses_correct_granularity_count_and_cutoff(self):
        b=Deriv();b.rpc=AsyncMock(return_value={'candles':[c.model_dump(exclude_none=True) for c in bars(900,100)]})
        result=await b.history('frxEURUSD',900,102,end=NOW-1)
        self.assertEqual(len(result),100);request=b.rpc.call_args.args[0]
        self.assertEqual(request['granularity'],900);self.assertEqual(request['end'],str(NOW-1));self.assertNotIn('subscribe',request)
        self.assertEqual(b.market_capabilities('frxEURUSD')['volume_types'],[])


class VolumeFetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_h1_volume_can_be_used_without_volume_in_m15(self):
        broker=NativeBroker();broker.market_capabilities=lambda symbol:{'timeframes':[900,3600],'volume_types':['real']}
        async def history(symbol,tf,count,*,end):return bars(tf,count,volume=2 if tf==3600 else None,kind='real' if tf==3600 else None)
        broker.history=history
        spec=PythonStrategy.parse((CODE+"\nVOLUME_REQUIRED='real'\nVOLUME_TIMEFRAMES=[3600]\n").encode()).data_spec
        base,market,_=await fetch_market(broker,'frxEURUSD',spec,NOW)
        self.assertIsNone(base[-1].volume);self.assertEqual(market['contexts']['3600'][0]['volume_type'],'real')
    async def test_long_history_uses_shared_conservative_quota(self):
        from app.broker import BrokerRateLimitError
        broker=Deriv();broker.request_windows['history']=deque([time.monotonic()]*25)
        ws=AsyncMock()
        with self.assertRaises(BrokerRateLimitError):await broker._request(ws,{'ticks_history':'frxEURUSD','count':2000,'granularity':86400,'end':'latest'})
        ws.send.assert_not_awaited()
