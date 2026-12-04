"""Wire-shaped transport regressions. No network, real orders, or credentials."""
import asyncio
import json
import time
import unittest
from collections import deque
from unittest.mock import AsyncMock,patch
import httpx
from app.broker import Deriv,BrokerTransportError,BrokerAuthError,BrokerRateLimitError,BrokerDegradedError
from app.core import Journal,Settings
from app.engine import Engine
from test_operations import MultiBroker,PAIRS,plan
from test_robot import NOW


class QueueSocket:
    def __init__(self):self.incoming=asyncio.Queue();self.requests=[];self.lost=False
    async def send(self,raw):
        body=json.loads(raw);self.requests.append(body)
        if self.lost:raise OSError('SECRET otp must never appear')
        if 'ping' in body:data={'ping':'pong'}
        elif 'balance' in body:data={'balance':{'currency':'USD','balance':100}}
        elif 'ticks_history' in body:data={'candles':[{'epoch':60,'open':1,'high':2,'low':1,'close':1.5}],'subscription':{'id':'stream-1'}}
        else:data={'time':NOW}
        await self.incoming.put(json.dumps({'req_id':body['req_id'],**data}))
    async def recv(self):return await self.incoming.get()
    async def close(self):pass


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.b=Deriv('app','FAKE_SECRET','acct');self.ws=QueueSocket();self.b.ws=self.ws
        self.b.authenticated=True;self.b.multiplex=True;self.b.reader=asyncio.create_task(self.b._read_messages())
    async def asyncTearDown(self):await self.b.close()
    async def test_single_reader_dispatches_stream_and_rpc_without_losing_either(self):
        initial=await self.b.candles('frxEURUSD');self.assertEqual(len(initial),1)
        await self.ws.incoming.put(json.dumps({'req_id':3,'ohlc':{'symbol':'frxEURUSD','epoch':121,'open_time':120,'open':1,'high':2,'low':1,'close':1.8,'granularity':60},'subscription':{'id':'stream-1'}}))
        await self.b.balance();self.assertEqual(self.b.balance_value,100)
        rows=await self.b.candles('frxEURUSD');self.assertEqual([r.epoch for r in rows],[60,120])
        self.assertEqual(sum('ticks_history' in r for r in self.ws.requests),1)
        await self.b.heartbeat();self.assertIsNotNone(self.b.latency_ms);self.assertEqual(self.b.diagnostics()['market_streams'],1)
    async def test_stale_or_invalid_stream_forces_new_history_and_forgotten_subscription(self):
        await self.b.candles('frxEURUSD');self.b.stream_times['frxEURUSD']=0
        await self.b.candles('frxEURUSD');self.assertTrue(any('forget' in x for x in self.ws.requests))
        self.b._stream_update({'ohlc':{'symbol':'frxEURUSD','epoch':'SECRET'}})
        self.assertIn('frxEURUSD',self.b.stream_errors)
        await self.b.candles('frxEURUSD');self.assertNotIn('frxEURUSD',self.b.stream_errors)
        self.b.market['frxEURUSD'][0].close=1.1;self.b.stream_times['frxEURUSD']=0
        fresh=await self.b.candles('frxEURUSD');self.assertEqual(fresh[0].close,1.5)
    async def test_close_failure_clears_state_and_caches_without_escaping(self):
        await self.b.candles('frxEURUSD');self.ws.close=AsyncMock(side_effect=OSError('SECRET'))
        await self.b.close();self.assertIsNone(self.b.ws);self.assertFalse(self.b.authenticated);self.assertFalse(self.b.market)
    async def test_send_failure_is_uncertain_transport_never_a_refusal_and_is_sanitized(self):
        self.ws.lost=True
        with self.assertRaises(BrokerTransportError) as caught:await self.b.buy('proposal',1)
        self.assertTrue(caught.exception.sent);self.assertNotIn('SECRET',str(caught.exception))
    async def test_ping_exempt_from_quota_and_local_limit_prevents_send(self):
        self.b.request_windows['data']=deque([time.monotonic()]*200)
        await self.b.heartbeat();count=len(self.ws.requests)
        with self.assertRaises(BrokerRateLimitError) as caught:await self.b.balance()
        self.assertGreater(caught.exception.retry_after,0);self.assertEqual(count,len(self.ws.requests))
    async def test_clock_uses_midpoint_and_slow_clock_is_not_mislabeled_as_ntp(self):
        self.b.rpc=AsyncMock(return_value={'time':1002})
        with patch('app.broker.time.time',return_value=1000),patch('app.broker.time.monotonic',side_effect=[10,12]):
            self.assertEqual(await self.b.server_time(),1003);self.assertEqual(self.b.clock_offset,1)
        with patch('app.broker.time.monotonic',side_effect=[10,14]):
            with self.assertRaises(BrokerDegradedError):await self.b.server_time()
    async def test_otp_network_and_auth_failure_have_different_categories(self):
        await self.b.close()
        with patch('app.broker.httpx.AsyncClient',side_effect=httpx.ConnectError('SECRET')):
            with self.assertRaises(BrokerTransportError):await self.b.open()
        client=AsyncMock();client.post.return_value=httpx.Response(401)
        with patch('app.broker.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value=client
            with self.assertRaises(BrokerAuthError):await self.b.open()
        self.assertFalse(self.b.authenticated)
    async def test_stream_without_initial_id_is_not_subscribed_twice_and_racing_push_is_kept(self):
        self.b.stream_requested.add('frxEURUSD');self.b.market['frxEURUSD']=[]
        self.b.rpc=AsyncMock(return_value={'candles':[{'epoch':60,'open':1,'high':2,'low':1,'close':1.5}]})
        await self.b.candles('frxEURUSD')
        self.assertNotIn('subscribe',self.b.rpc.call_args.args[0])
        self.b._stream_update({'ohlc':{'symbol':'frxEURUSD','epoch':121,'open_time':120,'open':1,'high':2,'low':1,'close':1.8},'subscription':{'id':'late-id'}})
        self.assertEqual(self.b.stream_ids['frxEURUSD'],'late-id')
        await self.b.sync_market([]);self.assertNotIn('frxEURUSD',self.b.stream_requested)
    async def test_public_catalog_failure_cannot_invalidate_authenticated_account_socket(self):
        temporary=QueueSocket();temporary.lost=True
        with self.assertRaises(BrokerTransportError):await self.b._request(temporary,{'active_symbols':'brief'})
        self.assertTrue(self.b.authenticated)
        self.assertIsNone(self.b.last_response_at)
        await self.b.balance();self.assertTrue(self.b.authenticated)
    async def test_market_cache_resubscribes_after_close_and_new_transport(self):
        await self.b.candles('frxEURUSD');await self.b.close()
        ws=QueueSocket();self.b.ws=ws;self.b.authenticated=True;self.b.multiplex=True;self.b.reader=asyncio.create_task(self.b._read_messages())
        await self.b.candles('frxEURUSD');self.assertEqual(sum('ticks_history' in r and r.get('subscribe')==1 for r in ws.requests),1)


class SupervisorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=MultiBroker();self.b.mode='demo';self.e=Engine(self.j,self.b);self.e.operations.save(plan(PAIRS[:1]));await self.e.start(symbol=PAIRS[0])
    async def asyncTearDown(self):self.j.db.close()
    async def one_loop(self):
        with patch('app.engine.asyncio.sleep',side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):await self.e.run()
    async def test_typed_transport_recovers_authorized_set_even_when_close_raises(self):
        self.e.cycle=AsyncMock(side_effect=BrokerTransportError('Safe'));self.b.close=AsyncMock(side_effect=OSError('SECRET'))
        await self.one_loop();self.assertTrue(self.e.reconnect_needed);self.assertIn(PAIRS[0],self.e.resume_plan['assets']);self.assertFalse(self.e.running)
        self.b.authenticated_demo=True;self.e.cycle=AsyncMock();await self.e.restore_after_connection();self.assertTrue(self.e.is_active(PAIRS[0]))
    async def test_quota_does_not_clear_authorized_analyses_or_reconnect(self):
        self.e.cycle=AsyncMock(side_effect=BrokerRateLimitError(retry_after=20));await self.one_loop()
        self.assertTrue(self.e.running);self.assertFalse(self.e.reconnect_needed);self.assertGreater(self.e.throttle_until,time.time())
    async def test_auth_failure_cancels_resume_without_retry_loop(self):
        self.e.cycle=AsyncMock(side_effect=BrokerAuthError('Renove a autorização.'));await self.one_loop()
        self.assertFalse(self.e.running);self.assertFalse(self.e.reconnect_needed);self.assertIsNone(self.e.resume_plan)
        self.assertEqual(self.e.connection_status()['failures'][0]['kind'],'authorization')
    async def test_unknown_purchase_remains_uncertain_and_is_never_retried(self):
        self.b.buy=AsyncMock(side_effect=BrokerTransportError(sent=True))
        with patch('app.engine.time.time',return_value=NOW),patch('app.engine.signal',return_value='CALL'):
            await self.e.cycle();self.assertEqual(self.j.unresolved()[0]['status'],'uncertain')
            self.assertIsNone(self.e.resume_plan);self.assertTrue(self.e.reconnect_needed)
            self.assertEqual(self.b.buy.await_count,1)
    async def test_unhealthy_connection_prevents_proposal_and_intent(self):
        self.b.health_reason=lambda:'Conexão degradada.';self.b.proposal=AsyncMock()
        with patch('app.engine.time.time',return_value=NOW),patch('app.engine.signal',return_value='CALL'):await self.e.cycle()
        self.b.proposal.assert_not_awaited();self.assertFalse(self.j.history());self.assertTrue(self.e.running)
