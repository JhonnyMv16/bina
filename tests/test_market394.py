"""Regression for a real Deriv boundary fragment and closed-market responses.
Public reproduction was read-only; all tests below use deterministic fixtures.
"""
import unittest
from unittest.mock import AsyncMock,patch
from app.core import Candle,Journal
from app.broker import Deriv,BrokerDataError,BrokerRequestError
from app.engine import Engine
from app.market_data import closed_series
from app.operations import OperationPlan
from app.python_strategy import PythonStrategy
from test_market_data import NativeBroker,CODE,NOW

def row(epoch,close=1.2):return dict(epoch=epoch,open=1.1,high=1.3,low=1,close=close)

class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_partial_oldest_bar_is_discarded_and_refetched_not_rounded(self):
        b=Deriv();partial=row(1796324159,1.15);valid=[row(1796324160+i*60) for i in range(3)]
        b.rpc=AsyncMock(side_effect=[{'candles':[partial,*valid]},{'candles':[row(1796323980),row(1796324040),row(1796324100,1.25)]}])
        rows=await b.history('frxAUDUSD',60,4,end=1796324339)
        self.assertEqual([r.epoch for r in rows],[1796324100,1796324160,1796324220,1796324280])
        self.assertEqual(rows[0].close,1.25);self.assertNotEqual(rows[0].close,partial['close'])
        self.assertEqual(b.rpc.call_args_list[1].args[0]['end'],'1796324159')
        self.assertEqual(len(closed_series(rows,60,4,1796324340)),4)
    async def test_provider_2000_cap_still_delivers_2000_complete_bars(self):
        start=1796324160;valid=[row(start+i*60) for i in range(1999)];b=Deriv()
        b.rpc=AsyncMock(side_effect=[{'candles':[row(start-1),*valid]},{'candles':[row(start-60)]}])
        rows=await b.history('frxAUDUSD',60,2002,end=start+1999*60-1)
        self.assertEqual(len(closed_series(rows,60,2000,start+1999*60)),2000)
    async def test_mid_window_shift_or_conflicting_duplicate_still_blocks(self):
        for data in ([row(120),row(181),row(240)],[row(119),row(120),row(120,1.25)]):
            b=Deriv();b.rpc=AsyncMock(return_value={'candles':data})
            with self.assertRaises(BrokerDataError):await b.history('frxAUDUSD',60,4,end=299)
    async def test_missing_predecessor_is_not_invented_and_gap_still_rejected(self):
        b=Deriv();b.rpc=AsyncMock(side_effect=[{'candles':[row(119),row(120),row(180)]},{'candles':[row(0)]}])
        rows=await b.history('frxAUDUSD',60,4,end=239);self.assertEqual(len(rows),2)
        with self.assertRaises(ValueError):closed_series(rows,60,3,240)
        b.rpc=AsyncMock(return_value={'candles':[row(120),row(240)]});rows=await b.history('frxAUDUSD',60,4,end=299)
        with self.assertRaises(ValueError):closed_series(rows,60,2,300)

class MarketStatusTests(unittest.IsolatedAsyncioTestCase):
    async def test_catalog_cached_between_pairs_and_refreshed_after_opening(self):
        b=Deriv();closed={'underlying_symbol':'frxAUDUSD','exchange_is_open':0};opened={**closed,'exchange_is_open':1}
        b.rpc=AsyncMock(side_effect=[{'active_symbols':[closed]},{'active_symbols':[opened]}])
        with patch('app.broker.time.monotonic',return_value=100):self.assertFalse((await b.market_status('frxAUDUSD'))['open'])
        with patch('app.broker.time.monotonic',return_value=120):self.assertFalse((await b.market_status('frxAUDUSD'))['open'])
        self.assertEqual(b.rpc.call_count,1)
        with patch('app.broker.time.monotonic',return_value=161):self.assertTrue((await b.market_status('frxAUDUSD'))['open'])
    async def test_nested_closed_market_refusal_is_translated_without_leaking_raw_text(self):
        b=Deriv();payload={'proposal':1,'underlying_symbol':'frxEURJPY'}
        response={'error':{'code':'ContractBuyValidationError','message':'This market is presently closed. Market will open at 2026-12-07 00:00:00. secret=never-show'}}
        with self.assertRaises(BrokerRequestError) as context:b._refusal(response,payload)
        self.assertIn('Mercado fechado',str(context.exception));self.assertIn('06/12/2026 às 21:00',str(context.exception));self.assertNotIn('secret',str(context.exception))
        self.assertFalse((await b.market_status('frxEURJPY'))['open'])
    async def test_other_validation_errors_are_not_mislabeled_as_closed(self):
        b=Deriv()
        with self.assertRaises(BrokerRequestError) as context:b._refusal({'error':{'code':'ContractBuyValidationError','message':'invalid amount secret=do-not-show'}},{'proposal':1})
        self.assertNotIn('Mercado fechado',str(context.exception));self.assertNotIn('secret',str(context.exception))

class EngineMarketTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=NativeBroker();self.e=Engine(self.j,self.b)
        item=self.e.strategies.add(CODE.encode(),'python');self.e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=item['id'])]))
        self.ready=patch.object(PythonStrategy,'check_ready',return_value=None);self.ready.start();self.sig=patch.object(PythonStrategy,'signal',return_value='CALL');self.sig.start()
        self.b.market_status=AsyncMock(return_value={'open':False,'state':'closed','reason':'Mercado fechado na Deriv.'})
    async def asyncTearDown(self):self.ready.stop();self.sig.stop();self.j.db.close()
    async def test_closed_waits_without_history_or_buys_then_recovers_after_opening(self):
        with patch('app.engine.time.time',return_value=NOW+2):await self.e.start(symbol='frxEURUSD');await self.e.cycle()
        self.assertTrue(self.e.running);self.assertEqual(self.b.buys,0);self.assertFalse(self.b.requests)
        self.assertTrue(self.e.operation_rows()[0]['analysis']['market_closed']);self.assertIn('aguardando mercado',self.e.reason)
        self.b.market_status.return_value={'open':True,'state':'open','reason':''}
        with patch('app.engine.time.time',return_value=NOW+5):await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertFalse(self.e.analysis['frxEURUSD'].get('market_closed',False))
    async def test_manual_stop_prevents_resume_on_opening(self):
        with patch('app.engine.time.time',return_value=NOW+2):await self.e.start(symbol='frxEURUSD');await self.e.cycle()
        await self.e.stop_pair('frxEURUSD');self.b.market_status.return_value={'open':True,'state':'open','reason':''}
        with patch('app.engine.time.time',return_value=NOW+5):await self.e.cycle()
        self.assertEqual(self.b.buys,0);self.assertFalse(self.e.running)
