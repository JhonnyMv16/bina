import asyncio
import base64
import json
import os
import tempfile
import time
import unittest
import httpx
from datetime import datetime
from pathlib import Path
from unittest.mock import patch, AsyncMock
from fastapi.testclient import TestClient
from app.broker import Deriv, BrokerError, demo_url
from app.core import Candle, Settings, Journal, day_start, parse_csv, backtest
from app.engine import Engine, Calendar, Feed
from app.operations import OperationPlan
from app.strategies import BUILTIN

NOW = 1796304002  # deterministic clock near the beginning of a minute
NOW = NOW//60*60+2


def candles(n=100):
    return [Candle(epoch=NOW//60*60-(n-i)*60,open=1,high=1.1,low=.9,close=1) for i in range(n)]


class FakeBroker:
    configured = authenticated_demo = True
    currency = 'USD'
    balance_value = 100
    account = 'DEMO123'
    def __init__(self):
        self.buys=0; self.outcome=None; self.pay=1.85; self.callback=None
    async def rpc(self,payload): return {'time':NOW}
    async def candles(self,symbol): return candles()
    async def balance(self): return {}
    async def proposal(self,config,direction):
        if self.callback: self.callback()
        return {'id':'proposal', 'ask_price':1, 'payout':self.pay}
    async def buy(self,pid,stake):
        self.buys+=1
        if self.outcome: raise self.outcome
        return {'contract_id':98765}
    async def contract(self,cid): return {'is_sold':0}
    async def close(self): self.authenticated_demo=False


class RulesTests(unittest.TestCase):
    def test_demo_guard(self):
        good='wss://api.derivws.com/trading/v1/options/ws/demo?otp=secret'
        self.assertEqual(demo_url(good),good)
        for bad in [good.replace('/demo','/real'),good.replace('api.derivws.com','evil.example'),
                    good.replace('wss:','ws:'),good.replace('?otp=secret',''),good.replace('api.derivws.com','api.derivws.com@evil.example')]:
            with self.assertRaises(BrokerError): demo_url(bad)

    def test_non_finite_settings_rejected(self):
        for stake in [float('nan'),float('inf'),-1]:
            with self.assertRaises(ValueError): Settings(stake=stake)

    def test_crossed_settings_rejected(self):
        with self.assertRaises(ValueError): Settings(fast=30,slow=20)

    def test_bahia_midnight_not_utc(self):
        dt=datetime.fromisoformat('2026-12-03T01:00:00+00:00')
        self.assertEqual(datetime.fromtimestamp(day_start(dt.timestamp()),dt.tzinfo).isoformat(),'2026-12-02T03:00:00+00:00')

    def test_invalid_ohlc_and_gaps_rejected(self):
        with self.assertRaises(ValueError): Candle(epoch=0,open=2,high=1,low=1,close=2)
        csv='epoch,open,high,low,close\n'+'\n'.join(f'{i*60},1,1,1,1' for i in range(200))
        self.assertEqual(len(parse_csv(csv)),200)
        with self.assertRaises(ValueError): parse_csv(csv.replace('120,1,1,1,1','121,1,1,1,1'))

    def test_backtest_uses_next_open_and_only_past(self):
        rows=candles(400)
        seen=[]
        def decide(history,settings):
            seen.append(history[-1].epoch)
            return 'CALL'
        with patch('app.core.signal',decide): result=backtest(rows,Settings())
        self.assertEqual(result['trades'],24)
        self.assertEqual(result['deals'][0]['epoch'],rows[280].epoch)
        self.assertEqual(seen[0],rows[279].epoch)
        self.assertEqual(result['pnl'],0)
        self.assertEqual(result['ties'],24)
        self.assertEqual(result['validation'],'Não comprovada')

    def test_holdout_outcomes_do_not_change_earlier_decision_inputs(self):
        rows=candles(400)
        with patch('app.core.signal',return_value='CALL'):
            first=backtest(rows,Settings())
            changed=list(rows);changed[399]=Candle(epoch=rows[399].epoch,open=1,high=2,low=.9,close=2)
            second=backtest(changed,Settings())
        self.assertEqual(first['deals'][:-1],second['deals'][:-1])
        self.assertAlmostEqual(second['pnl'],.8)

    def test_calendar_scopes_and_freshness(self):
        c=Calendar()
        self.assertIsNotNone(c.reason('frxEURUSD',NOW))
        c.feed=Feed(updated_at=NOW,events=[dict(title='Evento',at=NOW+600,symbols=['frxEURUSD'])])
        self.assertIsNotNone(c.reason('frxEURUSD',NOW))
        self.assertIsNone(c.reason('R_100',NOW))
        self.assertIsNotNone(c.reason('R_100',NOW+21601))


class JournalTests(unittest.TestCase):
    def setUp(self): self.j=Journal(':memory:')
    def tearDown(self): self.j.db.close()
    def test_persist_and_unique_candle(self):
        self.j.reserve('D',Settings(),100,'CALL')
        with self.assertRaises(Exception): self.j.reserve('D',Settings(),100,'CALL')
        self.assertEqual(len(self.j.unresolved()),1)
        self.assertIsNotNone(self.j.risk_reason(Settings()))
    def test_gross_loss_budget_reserves_next_stake(self):
        for idx,profit in enumerate([-1,-1,2,-1,-1]):
            order=self.j.reserve('D',Settings(),idx,'CALL')
            self.j.update(order,status='settled',profit=profit,settled=time.time())
        self.assertIsNone(self.j.risk_reason(Settings(max_consecutive_losses=10)))
        self.assertIsNotNone(self.j.risk_reason(Settings(stake=2,max_consecutive_losses=10)))
        self.assertEqual(self.j.metrics()['gross_loss'],4)
    def test_overnight_open_does_not_reset_exposure(self):
        order=self.j.reserve('D',Settings(),100,'CALL')
        self.j.update(order,status='open',contract_id='5')
        self.assertIsNotNone(self.j.risk_reason(Settings(),time.time()+86400))
    def test_uncertainty_survives_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'db')
            j=Journal(path);i=j.reserve('D',Settings(),100,'CALL');j.update(i,status='uncertain');j.db.close()
            restored=Journal(path)
            self.assertEqual(restored.unresolved()[0]['status'],'uncertain')
            restored.db.close()


class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:'); self.b=FakeBroker(); self.e=Engine(self.j,self.b)
        self.e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=BUILTIN)]))
        self.clock=patch('app.engine.time.time',return_value=NOW);self.clock.start()
        self.sig=patch('app.engine.signal',return_value='CALL');self.sig.start()
    async def asyncTearDown(self): self.clock.stop();self.sig.stop();self.j.db.close()
    async def test_no_orders_until_started(self):
        await self.e.cycle();self.assertEqual(self.b.buys,0)
    async def test_single_buy_no_duplicate_candle(self):
        await self.e.start();await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertEqual(self.j.history()[0]['status'],'open')
    async def test_lost_buy_response_blocks_retries(self):
        self.b.outcome=TimeoutError()
        await self.e.start();await self.e.cycle();await self.e.cycle()
        self.assertFalse(self.e.running);self.assertEqual(self.b.buys,1)
        self.assertEqual(self.j.history()[0]['status'],'uncertain')
        with self.assertRaises(ValueError): await self.e.start()
    async def test_pause_during_proposal_prevents_buy(self):
        self.b.callback=lambda:setattr(self.e,'running',False)
        await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,0)
    async def test_low_payout_skips(self):
        self.b.pay=1.5
        await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,0)
    async def test_explicit_rejection_is_recorded_without_retry(self):
        self.b.outcome=BrokerError('Deriv recusou a solicitação: InvalidContract')
        await self.e.start();await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertEqual(self.j.history()[0]['status'],'rejected')
        self.assertFalse(self.e.running)
    async def test_news_filter_without_source_blocks(self):
        assets=self.e.operations.get();assets[0].news_filter=True;self.e.operations.save(OperationPlan(assets=assets))
        await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,0)
    async def test_settles_while_paused(self):
        i=self.j.reserve(self.b.account,Settings(),100,'CALL');self.j.update(i,status='open',contract_id='7')
        self.b.contract=AsyncMock(return_value={'is_sold':1,'profit':'0.85'})
        await self.e.cycle();self.assertEqual(self.j.history()[0]['profit'],.85)
        self.assertEqual(self.b.buys,0)
    async def test_real_connection_not_started(self):
        self.b.authenticated_demo=False
        with self.assertRaises(ValueError): await self.e.start()
    async def test_stale_and_future_candles_not_traded(self):
        self.b.candles=AsyncMock(return_value=[c.model_copy(update={'epoch':c.epoch-600}) for c in candles()])
        await self.e.start();await self.e.cycle();self.assertEqual(self.b.buys,0)
        self.b.candles=AsyncMock(return_value=[c.model_copy(update={'epoch':c.epoch+10000}) for c in candles()])
        await self.e.cycle();self.assertEqual(self.b.buys,0)


class ApiTests(unittest.TestCase):
    def test_auth_csrf_and_demo_state(self):
        import app.main as m
        with tempfile.TemporaryDirectory() as d,patch.object(m,'DATA',Path(d)),patch.dict(os.environ,{'ADMIN_PASSWORD':'a-secure-test-password-123','COOKIE_SECURE':'false'}):
            with TestClient(m.app) as c:
                self.assertEqual(c.get('/api/status').status_code,401)
                self.assertEqual(c.post('/api/auth/login',headers={'X-Robot-Request':'1'},json={'username':'admin','password':'a-secure-test-password-123'}).status_code,200)
                s=c.get('/api/status').json()
                self.assertEqual(s['mode'],'demo');self.assertFalse(s['running']);self.assertIsNone(s['balance'])
                self.assertEqual(c.post('/api/start').status_code,403)
                self.assertEqual(c.post('/api/start',headers={'X-Robot-Request':'1'}).status_code,400)
                self.assertEqual(c.put('/api/settings',headers={'X-Robot-Request':'1'},json={'stake':'NaN'}).status_code,422)
                self.assertEqual(c.put('/api/settings',headers={'X-Robot-Request':'1'},json={'fast':40,'slow':10}).status_code,422)
                text=c.get('/').text
                self.assertIn('Rentabilidade não comprovada',text)
                self.assertNotIn('DERIV_TOKEN',c.get('/api/status').text)
                headers={'X-Robot-Request':'1'}
                self.assertEqual(c.put('/api/settings',headers=headers,json={'stake':1.25}).status_code,200)
                self.assertEqual(c.put('/api/operations?mode=demo',headers=headers,json={'assets':[{'symbol':'frxEURUSD','strategy_id':BUILTIN}]}).status_code,200)
                csv='epoch,open,high,low,close\n'+'\n'.join(f'{1700000040+i*60},1,1.1,0.9,1' for i in range(400))
                response=c.post('/api/backtest',headers=headers,files={'file':('test.csv',csv,'text/csv')},data={'payout':'0.8','symbol':'frxEURUSD'})
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.json()['validation'],'Não comprovada')
                self.assertEqual(c.get('/api/report').status_code,200)
                self.assertEqual(c.get('/api/status').json()['report']['candles'],400)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_request_routing_and_error(self):
        broker=Deriv()
        ws=AsyncMock()
        ws.recv.side_effect=[json.dumps({'req_id':99}),json.dumps({'req_id':1,'time':42})]
        self.assertEqual((await broker._request(ws,{'time':1}))['time'],42)
        self.assertEqual(json.loads(ws.send.call_args.args[0]),{'time':1,'req_id':1})
        ws.recv.side_effect=[json.dumps({'req_id':2,'error':{'code':'InvalidToken','message':'do not expose raw messages'}})]
        with self.assertRaisesRegex(BrokerError,'InvalidToken'): await broker._request(ws,{'balance':1})

    async def test_new_proposal_fields_and_max_price(self):
        broker=Deriv();broker.currency='USD';broker.authenticated_demo=True;broker.authenticated=True
        broker.rpc=AsyncMock(return_value={'proposal':{'id':'p'}})
        await broker.proposal(Settings(),'CALL')
        sent=broker.rpc.call_args.args[0]
        self.assertEqual(sent['underlying_symbol'],'frxEURUSD');self.assertNotIn('symbol',sent)
        broker.rpc=AsyncMock(return_value={'buy':{'contract_id':7}})
        await broker.buy('p',1)
        self.assertEqual(broker.rpc.call_args.args[0],{'buy':'p','price':1})

    async def test_real_otp_response_rejected_before_connect(self):
        response=httpx.Response(200,json={'data':{'url':'wss://api.derivws.com/trading/v1/options/ws/real?otp=x'}})
        client=AsyncMock();client.__aenter__.return_value=client;client.post.return_value=response
        with patch('app.broker.httpx.AsyncClient',return_value=client),patch('app.broker.connect',new_callable=AsyncMock) as connection:
            b=Deriv('new-app','test-token','ROT123')
            with self.assertRaises(BrokerError): await b.open()
            connection.assert_not_called();self.assertFalse(b.authenticated_demo)


if __name__=='__main__': unittest.main()
