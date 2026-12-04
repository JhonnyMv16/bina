"""AI output never bypasses the trading engine; all requests and orders are simulated."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import httpx
from app.ai_strategy import AIAdvisor,AIInput,AI_ID
from app.integrations import Vault
from app.core import Journal,Settings
from app.engine import Engine
from app.broker import Deriv,BrokerError
from app.operations import OperationPlan
from test_operations import MultiBroker,plan,PAIRS
from test_robot import NOW,candles
from test_market_connection import MarketSocket


def response(direction='CALL',**extra):
    return {'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps({'direction':direction,'reason':'Leitura de teste',**extra})}]}]}

class AIAndContractTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.j=Journal(':memory:');self.v=Vault(Path(self.tmp.name));self.ai=AIAdvisor(self.j,self.v)
        self.b=MultiBroker();self.b.mode='demo';self.e=Engine(self.j,self.b,ai=self.ai)
        self.ai.save(AIInput(enabled=True,api_key='fake-ai-key',max_calls_day=2))
        self.e.operations.save(OperationPlan(assets=[{'symbol':PAIRS[0],'strategy_id':AI_ID}]))
        self.clock=patch('app.ai_strategy.time.time',return_value=NOW);self.clock.start()
    async def asyncTearDown(self):self.clock.stop();self.j.db.close();self.tmp.cleanup()
    def network(self,data,status=200,requests=None):
        real=httpx.AsyncClient
        def handler(r):
            if requests is not None:requests.append(r)
            return httpx.Response(status,json=data)
        return patch('app.ai_strategy.httpx.AsyncClient',side_effect=lambda **kwargs:real(transport=httpx.MockTransport(handler),**kwargs))
    async def test_ai_direction_uses_normal_fixed_entry_guards_and_no_secret_market_payload(self):
        sent=[]
        with self.network(response(),requests=sent):await self.e.start(symbol=PAIRS[0]);await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertEqual(len(sent),1)
        data=json.loads(sent[0].content);self.assertFalse(data['store']);self.assertEqual(data['text']['format']['type'],'json_schema')
        self.assertNotIn(self.b.account,sent[0].content.decode());self.assertNotIn('fake-ai-key',sent[0].content.decode())
        self.assertEqual(self.j.unresolved()[0]['stake'],1);self.assertEqual(self.ai.used(),1)
        self.assertNotIn('fake-ai-key',json.dumps(self.ai.public()))
    async def test_ai_none_invalid_output_and_extra_amount_never_create_orders(self):
        with self.network(response('NONE')):await self.e.start(symbol=PAIRS[0]);await self.e.cycle()
        self.assertEqual(self.b.buys,0)
        self.e.reset_analysis()
        with self.network(response(stake=99)):await self.e.cycle()
        self.assertEqual(self.b.buys,0);self.assertFalse(self.e.running)
    async def test_quota_and_provider_error_are_fail_closed_without_auto_retry(self):
        with self.network({'error':{'message':'secret fake-ai-key'}},401):
            with self.assertRaisesRegex(ValueError,'chave de API'):await self.ai.signal(candles(),Settings())
        self.assertNotIn('fake-ai-key',self.ai.last_error)
        with self.network(response('NONE')) as network:
            with self.assertRaisesRegex(ValueError,'consultas pausadas'):await self.ai.signal(candles(),Settings())
            network.assert_not_called()
        # Explicitly saving corrected settings permits a new attempt; there is no paid automatic retry.
        self.ai.save(AIInput(enabled=True,max_calls_day=2))
        with self.network(response('NONE')):await self.ai.signal(candles(),Settings())
        with self.assertRaisesRegex(ValueError,'Limite diário'):await self.ai.signal(candles(),Settings())
    async def test_disabled_ai_is_not_silently_selected_or_contacted(self):
        self.ai.save(AIInput(enabled=False));self.e.operations.save(plan(PAIRS[:1]));self.assertNotEqual(self.e.operations.get()[0].strategy_id,AI_ID)
        with self.assertRaisesRegex(ValueError,'Configure e ative'):self.ai.ready()
    async def test_late_ai_window_does_not_spend_an_api_call(self):
        with patch('app.engine.time.time',return_value=NOW+6),self.network(response()) as network:
            await self.e.start(symbol=PAIRS[0]);await self.e.cycle();network.assert_not_called()
        self.assertEqual(self.b.buys,0);self.assertEqual(self.ai.used(),0)
    async def test_duration_rejection_is_explained_before_any_buy(self):
        b=Deriv();b.rpc=__import__('unittest.mock',fromlist=['AsyncMock']).AsyncMock(return_value={'contracts_for':{'available':[{'contract_type':t,'min_contract_duration':'15m','max_contract_duration':'1d'} for t in ('CALL','PUT')]}})
        asset=plan(PAIRS[:1]).assets[0]
        with self.assertRaisesRegex(BrokerError,'15 minutos'):await b.validate_contracts([asset])
        asset.duration_minutes=15;await b.validate_contracts([asset])

class TradingSocket(MarketSocket):
    def __init__(self,journal,lose_buy=False):super().__init__();self.journal=journal;self.lose_buy=lose_buy
    async def recv(self):
        request=self.requests[-1];data={'req_id':request['req_id']}
        if 'proposal' in request:return json.dumps({**data,'proposal':{'id':'quote','ask_price':1,'payout':1.85}})
        if 'buy' in request:
            assert self.journal.unresolved()[0]['status']=='pending','intent must exist before buy acknowledgement'
            if self.lose_buy:raise TimeoutError('Lost response')
            return json.dumps({**data,'buy':{'contract_id':123,'buy_price':1}})
        if 'proposal_open_contract' in request:return json.dumps({**data,'proposal_open_contract':{'is_sold':1,'profit':.85}})
        return await super().recv()

class WireEntryTests(unittest.IsolatedAsyncioTestCase):
    async def test_wire_proposal_buy_and_settlement_and_lost_response_have_expected_journal_states(self):
        for lose in (False,True):
            j=Journal(':memory:');b=Deriv('test-app','not-real','DEMO123');b.ws=TradingSocket(j,lose);b.authenticated=True;b.authenticated_demo=True;b.currency='USD';b.balance_value=100
            wire=b.ws;e=Engine(j,b);e.operations.save(plan(PAIRS[:1]))
            with patch('app.engine.time.time',return_value=NOW),patch('app.engine.signal',return_value='CALL'):
                await e.start(symbol=PAIRS[0]);await e.cycle()
                if lose:
                    self.assertEqual(j.unresolved()[0]['status'],'uncertain');self.assertFalse(e.running);self.assertIsNone(e.capture_resume())
                else:
                    self.assertEqual(j.unresolved()[0]['status'],'open');await e.cycle();self.assertEqual(j.history()[0]['status'],'settled');self.assertEqual(j.history()[0]['profit'],.85)
            self.assertEqual(sum('buy' in r for r in wire.requests),1);j.db.close()
