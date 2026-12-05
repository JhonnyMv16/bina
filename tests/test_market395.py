"""Availability must be checked at execution time, without sending real orders."""
import asyncio
import unittest
from unittest.mock import AsyncMock,patch
from pathlib import Path
from app.broker import Deriv,BrokerDataError
from app.core import Journal
from app.engine import Engine
from app.operations import OperationPlan
from app.python_strategy import PythonStrategy
from app.brokers import registry
from app.brokers.catalog import BY_ID
from test_market_data import NativeBroker,CODE,NOW

OPEN={'open':True,'state':'open','reason':''}
CLOSED={'open':False,'state':'closed','reason':'Mercado fechado na corretora.'}
UNKNOWN={'open':None,'state':'unknown','reason':'Disponibilidade não confirmada.'}


class AvailabilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_buy_check_forces_refresh_even_if_analysis_catalog_is_recent(self):
        b=Deriv();b.rpc=AsyncMock(side_effect=[
            {'active_symbols':[{'symbol':'frxEURUSD','exchange_is_open':1}]},
            {'active_symbols':[{'symbol':'frxEURUSD','exchange_is_open':0}]}])
        with patch('app.broker.time.monotonic',return_value=100):
            self.assertTrue((await b.market_status('frxEURUSD'))['open'])
            self.assertTrue((await b.entry_market_status('frxEURUSD'))['open'])
            self.assertFalse((await b.entry_market_status('frxEURUSD',before_buy=True))['open'])
        self.assertEqual(b.rpc.call_count,2)

    async def test_missing_market_flag_or_removed_symbol_is_unknown(self):
        b=Deriv();b.rpc=AsyncMock(return_value={'active_symbols':[{'symbol':'frxEURUSD'}]})
        for symbol in ('frxEURUSD','frxUSDMXN'):
            result=await b.entry_market_status(symbol,before_buy=True)
            self.assertIsNone(result['open']);self.assertEqual(result['state'],'unknown')
        b.rpc=AsyncMock(return_value={'active_symbols':[{'bad':'data'}]})
        with self.assertRaises(BrokerDataError):await b.entry_market_status('frxEURUSD',before_buy=True)

    async def test_one_catalog_refresh_is_shared_by_concurrent_pairs(self):
        b=Deriv()
        async def catalog(_):
            await asyncio.sleep(0)
            return {'active_symbols':[{'symbol':s,'exchange_is_open':'1'} for s in ('A','B')]}
        b.rpc=AsyncMock(side_effect=catalog)
        result=await asyncio.gather(b.market_status('A'),b.market_status('B'))
        self.assertTrue(all(r['open'] for r in result));self.assertEqual(b.rpc.call_count,1)

    async def test_symbol_picker_receives_closed_and_suspended_flags_without_guessing(self):
        b=Deriv();b._request=AsyncMock(return_value={'active_symbols':[
            {'symbol':'frxEURUSD','exchange_is_open':'0','is_trading_suspended':'0'},
            {'symbol':'frxGBPUSD','exchange_is_open':1,'is_trading_suspended':1},
            {'symbol':'frxUSDMXN'}]})
        with patch('app.broker.connect') as connection:
            connection.return_value.__aenter__=AsyncMock(return_value=object())
            connection.return_value.__aexit__=AsyncMock(return_value=False)
            rows=await b.symbols()
        self.assertFalse(rows[0]['open']);self.assertFalse(rows[0]['suspended'])
        self.assertTrue(rows[1]['open']);self.assertTrue(rows[1]['suspended'])
        self.assertIsNone(rows[2]['open'])


class ExecutionAvailabilityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=NativeBroker();self.e=Engine(self.j,self.b)
        item=self.e.strategies.add(CODE.encode(),'python')
        self.e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=item['id'])]))
        self.ready=patch.object(PythonStrategy,'check_ready',return_value=None);self.ready.start()
        self.sig=patch.object(PythonStrategy,'signal',return_value='CALL');self.sig.start()
        self.b.market_status=AsyncMock(return_value=OPEN)
        self.b.proposal=AsyncMock(wraps=self.b.proposal)
        self.b.entry_market_status=AsyncMock(return_value=OPEN)

    async def asyncTearDown(self):
        self.ready.stop();self.sig.stop();self.j.db.close()

    async def run_cycle(self):
        with patch('app.engine.time.time',return_value=NOW+2):
            await self.e.start(symbol='frxEURUSD');await self.e.cycle()

    def assert_no_order(self):
        self.assertEqual(self.b.buys,0)
        self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0],0)
        self.assertTrue(self.e.is_active('frxEURUSD'))

    async def test_closes_during_analysis_no_proposal_no_buy_no_financial_loss(self):
        self.b.entry_market_status.return_value=CLOSED
        await self.run_cycle();self.assert_no_order();self.b.proposal.assert_not_awaited()
        self.assertTrue(self.e.analysis['frxEURUSD']['market_closed'])

    async def test_closes_after_proposal_no_intent_or_buy(self):
        self.b.entry_market_status.side_effect=[OPEN,CLOSED]
        await self.run_cycle();self.assert_no_order();self.b.proposal.assert_awaited_once()
        self.assertEqual(self.b.entry_market_status.call_args.kwargs,{'before_buy':True})

    async def test_unknown_market_blocks_before_history_without_stopping_authorization(self):
        self.b.market_status.return_value=UNKNOWN
        await self.run_cycle();self.assert_no_order();self.assertFalse(self.b.requests)
        self.assertEqual(self.e.analysis['frxEURUSD']['market_state'],'unknown')

    async def test_one_closed_pair_does_not_stop_an_open_pair(self):
        first=self.e.operations.get()[0].model_dump()
        self.e.operations.save(OperationPlan(assets=[first,{**first,'symbol':'frxGBPUSD'}]))
        async def availability(symbol):return CLOSED if symbol=='frxEURUSD' else OPEN
        self.b.market_status.side_effect=availability
        with patch('app.engine.time.time',return_value=NOW+2):
            await self.e.start();await self.e.cycle()
        self.assertEqual(self.b.buys,1)
        self.assertTrue(self.e.analysis['frxEURUSD']['market_closed'])
        self.assertTrue(self.e.is_active('frxEURUSD'));self.assertTrue(self.e.is_active('frxGBPUSD'))
        self.assertEqual(self.j.db.execute('SELECT symbol FROM orders').fetchone()[0],'frxGBPUSD')

    async def test_failed_final_availability_does_not_create_intent(self):
        self.b.entry_market_status.side_effect=[OPEN,BrokerDataError('Catálogo indisponível.')]
        await self.run_cycle();self.assert_no_order()
        self.assertTrue(self.e.analysis['frxEURUSD']['data_waiting'])

    async def test_manual_stop_during_final_check_prevents_buy(self):
        async def check(symbol,*,before_buy=False):
            if before_buy:await self.e.stop_pair(symbol)
            return OPEN
        self.b.entry_market_status.side_effect=check
        await self.run_cycle();self.assertEqual(self.b.buys,0)
        self.assertFalse(self.e.is_active('frxEURUSD'))
        self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0],0)

    async def test_final_check_cannot_extend_twelve_second_entry_window(self):
        with patch('app.engine.time.time',return_value=NOW+2) as clock:
            async def check(symbol,*,before_buy=False):
                if before_buy:clock.return_value=NOW+13
                return OPEN
            self.b.entry_market_status.side_effect=check
            await self.e.start(symbol='frxEURUSD');await self.e.cycle()
        self.assert_no_order();self.assertIn('atraso',self.e.analysis['frxEURUSD']['reason'])

    async def test_confirmed_open_still_sends_one_buy_with_durable_intent(self):
        await self.run_cycle();self.assertEqual(self.b.buys,1)
        with patch('app.engine.time.time',return_value=NOW+3):await self.e.cycle()
        self.assertEqual(self.b.buys,1)
        self.assertEqual(self.j.db.execute('SELECT status FROM orders').fetchone()[0],'open')


class PolariumEvidenceTests(unittest.TestCase):
    def test_polarium_is_honest_about_execution_and_has_a_real_manual_entry(self):
        item=BY_ID['polarium']
        self.assertEqual(item['site'],'https://app.polariumbroker.com/')
        self.assertEqual(item['reviewed_at'],'2026-12-05')
        self.assertFalse(registry.capabilities('polarium')['execution'])
        self.assertIn('execução automática não habilitada',item['reason'])
        self.assertTrue(Path('app'+item['logo']).is_file())
        with self.assertRaises(ValueError):registry.create('polarium',{'mode':'demo','account_id':'x'},'')
