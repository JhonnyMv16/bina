"""Regressions for EURUSD/InvalidSymbol and false connection-loss reports."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from app.broker import Deriv, BrokerError, BrokerRequestError
from app.core import Journal
from app.engine import Engine
from app.operations import OperationPlan
from app.strategies import BUILTIN
from test_robot import NOW, FakeBroker

CATALOG=[{'underlying_symbol':'frxEURUSD','underlying_symbol_name':'EUR/USD','market':'forex','is_trading_suspended':0,'exchange_is_open':1}]


def plan(symbol):
    return OperationPlan(assets=[{'symbol':symbol,'strategy_id':BUILTIN}])


class MarketSocket:
    """Wire-shaped responses; a buy is always a test failure."""
    def __init__(self):self.requests=[]
    async def send(self,value):self.requests.append(json.loads(value))
    async def recv(self):
        body=self.requests[-1];data={'req_id':body['req_id'],'echo_req':body}
        if 'ping' in body:data['ping']='pong'
        elif 'active_symbols' in body:data['active_symbols']=CATALOG
        elif 'time' in body:data['time']=NOW
        elif 'contracts_for' in body:data['contracts_for']={'available':[{'contract_type':t,'min_contract_duration':'1m','max_contract_duration':'1d'} for t in ('CALL','PUT')]}
        elif 'balance' in body:data['balance']={'balance':100,'currency':'USD'}
        elif 'ticks_history' in body:
            if body['ticks_history']=='EURUSD':data['error']={'code':'InvalidSymbol','message':'RAW SECRET MUST NOT BE SHOWN'}
            else:data['candles']=[dict(epoch=NOW//60*60-(100-i)*60,open='1.0',high='1.1',low='0.9',close='1.0') for i in range(100)]
        else:raise AssertionError('Unexpected trading request')
        return json.dumps(data)
    async def close(self):pass


class MarketConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=Deriv('test-app','not-real','DEMO123');self.ws=MarketSocket()
        self.b.ws=self.ws;self.b.authenticated=True;self.b.authenticated_demo=True;self.b.currency='USD';self.b.balance_value=100
        self.e=Engine(self.j,self.b)
        self.clock=patch('app.engine.time.time',return_value=NOW);self.clock.start()
    async def asyncTearDown(self):
        self.clock.stop();self.j.db.close()

    async def test_invalid_symbol_blocked_before_start_without_dropping_account(self):
        self.e.operations.save(plan('EURUSD'))
        with self.assertRaisesRegex(BrokerError,'Código oficial: frxEURUSD'):await self.e.start()
        self.assertFalse(self.e.running);self.assertTrue(self.e.connected)
        self.assertEqual([list(r)[0] for r in self.ws.requests],['active_symbols'])
        self.assertIn('InvalidSymbol',self.e.reason)
        self.assertEqual(self.j.history(),[])

    async def test_official_symbol_analyzes_through_real_adapter_without_orders(self):
        self.e.operations.save(plan('frxEURUSD'))
        await self.e.start();await self.e.cycle()
        self.assertTrue(self.e.running);self.assertTrue(self.e.connected)
        self.assertEqual(len(self.e.analysis['frxEURUSD']['candles']),100)
        self.assertEqual(self.e.analysis['frxEURUSD']['reason'],'Sem sinal da estratégia deste par.')
        self.assertEqual(self.j.history(),[])

    async def test_direct_market_refusal_is_sanitized_not_a_disconnection(self):
        with self.assertRaises(BrokerRequestError) as caught:await self.b.candles('EURUSD')
        self.assertIn('ticks_history (EURUSD): InvalidSymbol',str(caught.exception))
        self.assertNotIn('SECRET',str(caught.exception));self.assertTrue(self.b.authenticated)

    async def test_loop_refusal_pauses_and_does_not_reconnect_or_repeat_buy(self):
        self.e.operations.save(plan('frxEURUSD'))
        await self.e.start()
        self.b.candles=AsyncMock(side_effect=BrokerRequestError('Deriv recusou ticks_history (frxEURUSD): InvalidSymbol.'))
        self.b.close=AsyncMock()
        with patch('app.engine.asyncio.sleep',side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):await self.e.run()
        self.assertFalse(self.e.running);self.assertTrue(self.e.connected)
        self.assertIn('InvalidSymbol',self.e.reason)
        self.assertFalse(self.e.reconnect_needed);self.b.close.assert_not_awaited()
        self.assertEqual(self.j.history(),[])

    async def test_transport_failure_logs_phase_and_keeps_reconnect_stopped(self):
        self.e.operations.save(plan('frxEURUSD'));await self.e.start()
        self.b.candles=AsyncMock(side_effect=TimeoutError('secret URL/token must not be logged'))
        with patch('app.engine.asyncio.sleep',side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):await self.e.run()
        self.assertFalse(self.e.connected);self.assertFalse(self.e.running);self.assertTrue(self.e.reconnect_needed)
        self.assertIn('histórico de frxEURUSD (TimeoutError)',self.e.reason)
        self.assertNotIn('secret',self.e.reason)
        self.assertEqual(self.j.history(),[])

    async def test_bad_candles_fail_closed_without_exposing_payload(self):
        self.b.rpc=AsyncMock(return_value={'candles':[{'close':'SECRET'}]})
        with self.assertRaisesRegex(BrokerError,'velas inválidas'):await self.b.candles('frxEURUSD')
        self.b.rpc=AsyncMock(return_value={'active_symbols':[dict(CATALOG[0],is_trading_suspended=1)]})
        with self.assertRaisesRegex(BrokerError,'suspensa'):await self.b.validate_symbols(['frxEURUSD'])


class ConnectButtonAPITests(unittest.TestCase):
    def test_connect_is_idempotent_for_an_authenticated_account(self):
        import app.main as main
        h={'X-Robot-Request':'1'}
        with tempfile.TemporaryDirectory() as d,patch.object(main,'DATA',Path(d)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'market-connection-test-123','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock()):
            with TestClient(main.app) as c:
                c.post('/api/auth/login',headers=h,json={'username':'admin','password':'market-connection-test-123'})
                b=main.app.state.engine.broker;b.authenticated=True
                with patch.object(b,'open',new=AsyncMock()) as opened,patch.object(b,'close',new=AsyncMock()) as closed:
                    r=c.post('/api/connect',headers=h)
                    self.assertEqual(r.json(),{'connected':True,'already_connected':True})
                    opened.assert_not_awaited();closed.assert_not_awaited()
