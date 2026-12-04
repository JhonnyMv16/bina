"""Groq wire contract and read-only market preview. No credentials or real requests."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
import httpx
from fastapi.testclient import TestClient
from app.ai_strategy import AIAdvisor,AIInput,ai_metadata
from app.core import Journal,Settings
from app.integrations import Vault
from app.operations import OperationPlan
from test_robot import NOW,candles

MODEL='openai/gpt-oss-20b'
def answer(direction='CALL',**extra):
    return {'choices':[{'finish_reason':'stop','message':{'role':'assistant','content':json.dumps({'direction':direction,'reason':'Leitura dos candles de teste',**extra})}}]}

class GroqTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.j=Journal(':memory:');self.ai=AIAdvisor(self.j,Vault(Path(self.tmp.name)))
    async def asyncTearDown(self):self.j.db.close();self.tmp.cleanup()
    def network(self,data,status=200,sent=None):
        real=httpx.AsyncClient
        def handler(request):
            if sent is not None:sent.append(request)
            return httpx.Response(status,json=data)
        return patch('app.ai_strategy.httpx.AsyncClient',side_effect=lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    def config(self,**kwargs):return AIInput(provider='groq',model=MODEL,api_key='groq-test-secret',**kwargs)
    async def test_groq_receives_100_exact_closed_candles_and_only_strict_decision_is_returned(self):
        self.ai.save(self.config(enabled=True));sent=[];rows=candles(110)
        for direction,expected in [('CALL','CALL'),('PUT','PUT'),('NONE',None)]:
            with self.network(answer(direction),sent=sent):result=await self.ai.signal(rows,Settings())
            self.assertEqual(result,expected)
        self.assertEqual(len(sent),3);payload=json.loads(sent[0].content)
        self.assertEqual(str(sent[0].url),'https://api.groq.com/openai/v1/chat/completions')
        self.assertEqual(sent[0].headers['authorization'],'Bearer groq-test-secret')
        self.assertEqual(payload['response_format']['json_schema']['strict'],True)
        self.assertEqual(payload['model'],MODEL);self.assertFalse(payload['stream']);self.assertEqual(payload['reasoning_effort'],'low')
        self.assertNotIn('store',payload);self.assertNotIn('max_output_tokens',payload);self.assertNotIn('input',payload)
        snapshot=json.loads(payload['messages'][1]['content'])
        self.assertEqual(snapshot['candles'],[[r.epoch,r.open,r.high,r.low,r.close] for r in rows[-100:]])
        self.assertEqual(snapshot['timeframe_seconds'],60);self.assertEqual(snapshot['expiry_minutes'],5)
        self.assertNotIn('groq-test-secret',sent[0].content.decode());self.assertNotIn('groq-test-secret',json.dumps(self.ai.public()))
        self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0],0)
    async def test_groq_signal_uses_engine_guards_and_durable_intent_without_duplicate_order(self):
        from app.engine import Engine
        from test_operations import MultiBroker
        self.ai.save(self.config(enabled=True));broker=MultiBroker();engine=Engine(self.j,broker,ai=self.ai)
        engine.operations.save(OperationPlan(assets=[{'symbol':'frxEURUSD','strategy_id':'builtin:ai'}]))
        with patch('app.engine.time.time',return_value=NOW),self.network(answer()) as network:
            await engine.start(symbol='frxEURUSD');await engine.cycle();await engine.cycle()
        self.assertEqual(broker.buys,1);self.assertEqual(network.call_count,1)
        self.assertEqual(self.j.unresolved()[0]['stake'],1);self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM ai_calls').fetchone()[0],1)
    async def test_three_providers_keep_separate_encrypted_keys_and_version_hash(self):
        self.ai.save(AIInput(api_key='openai-secret'));previous=ai_metadata(self.j)['sha256']
        with patch('app.ai_strategy.httpx.AsyncClient') as network:
            self.ai.save(AIInput(provider='groq',model=MODEL));self.assertFalse(self.ai.public()['key_configured'])
            self.assertNotEqual(previous,ai_metadata(self.j)['sha256']);self.ai.save(self.config())
            self.ai.save(AIInput(provider='gemini',model='gemini-3.5-flash-lite',api_key='google-secret'))
            self.ai.save(AIInput(provider='groq',model=MODEL));network.assert_not_called()
        self.assertEqual(self.ai.vault.decrypt(self.ai.config()['key_encrypted']),'groq-test-secret')
        metadata=ai_metadata(self.j);self.assertIn('Groq',metadata['name']);self.assertEqual(metadata['provider'],'groq');self.assertEqual(metadata['model'],MODEL)
        expected=dict(provider='groq',model=MODEL,prompt=self.ai.config()['prompt'],window=100,protocol=2)
        import hashlib
        self.assertEqual(metadata['sha256'],hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest())
        self.assertNotIn('secret',json.dumps(self.ai.public()))
        with self.assertRaises(ValueError):self.ai.resolve_config(AIInput(provider='gemini',model='gemini-bad/path'))
    async def test_groq_rejects_incomplete_refusals_tool_calls_and_invalid_schema(self):
        bad=[answer('BUY'),answer(stake=999),{'choices':[]},answer()|{'choices':[{'finish_reason':'length','message':{'content':'{}'}}]}]
        for field,value in [('refusal','Denied'),('tool_calls',[{}]),('content',None),('role','tool')]:
            item=answer();item['choices'][0]['message'][field]=value;bad.append(item)
        self.ai.save(self.config(enabled=True))
        for data in bad:
            self.ai.blocked_signature=None
            with self.network(data):
                with self.assertRaises(ValueError):await self.ai.signal(candles(),Settings())
        self.assertEqual(self.ai.used(),len(bad));self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0],0)
    async def test_rate_limit_and_schema_errors_are_safe_and_never_retried(self):
        self.ai.save(self.config(enabled=True))
        for status in (400,401,403,404,429,503):
            self.ai.blocked_signature=None;sent=[]
            with self.network({'error':{'message':'groq-test-secret','code':'json_validate_failed','param':'response_format'}},status,sent):
                with self.assertRaises(ValueError) as err:await self.ai.signal(candles(),Settings())
            self.assertIn('Groq',str(err.exception));self.assertNotIn('groq-test-secret',str(err.exception));self.assertEqual(len(sent),1)
            with patch('app.ai_strategy.httpx.AsyncClient') as network:
                with self.assertRaisesRegex(ValueError,'pausadas'):await self.ai.signal(candles(),Settings())
                network.assert_not_called()
    async def test_market_preview_returns_evidence_without_saving_or_authorizing_and_shares_cooldown(self):
        data=self.config();market=dict(provider='deriv',symbol='frxEURUSD',timeframe_seconds=60,closed_at=NOW//60*60,candles=[[r.epoch,r.open,r.high,r.low,r.close] for r in candles()])
        with self.network(answer('NONE')):
            result=await self.ai.test(data,market=market)
        self.assertEqual(result['direction'],'NONE');self.assertEqual(result['market']['candle_count'],100)
        self.assertEqual(len(result['market']['input_sha256']),64);self.assertNotIn('candles',result['market'])
        self.assertFalse(self.ai.config());self.assertFalse(self.ai.last_error);self.assertFalse(self.ai.last_reason)
        with patch('app.ai_strategy.httpx.AsyncClient') as network:
            with self.assertRaisesRegex(ValueError,'30 segundos'):await self.ai.test(data)
            network.assert_not_called()
        self.assertEqual(self.ai.used(),1);self.assertEqual(self.j.db.execute('SELECT status FROM ai_calls').fetchone()[0],'preview_completed')

class PreviewApiTests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory();self.h={'X-Robot-Request':'1'}
        self.patches=[patch.object(main,'DATA',Path(self.tmp.name)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'preview-test-password-123','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock())]
        for p in self.patches:p.start()
        self.c=TestClient(main.app);self.c.__enter__();self.c.post('/api/auth/login',headers=self.h,json={'username':'admin','password':'preview-test-password-123'})
        self.e=main.app.state.engine;self.c.portal.call(self.e.operations.save,OperationPlan(assets=[{'symbol':'frxEURUSD','strategy_id':'builtin:ema-rsi'}]))
        self.e.broker.authenticated=True
        self.e.broker.server_time=AsyncMock(return_value=NOW);self.e.broker.candles=AsyncMock(return_value=candles()+[candles()[-1].model_copy(update={'epoch':NOW//60*60})]);self.e.broker.health_reason=lambda:None
        self.e.broker.buy=AsyncMock();self.e.start=AsyncMock()
        self.body={'provider':'groq','model':MODEL,'api_key':'test-preview-key'}
        self.url='/api/ai/preview?account_key=selected-test-account&symbol=frxEURUSD'
        self.resolve=patch.object(main.app.state.fleet,'resolve',return_value=self.e);self.resolver=self.resolve.start()
        self.clock=patch('app.main.time.time',return_value=NOW);self.clock.start()
    def tearDown(self):
        self.clock.stop();self.resolve.stop();self.c.__exit__(None,None,None)
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()
    def test_saved_groq_is_visible_in_operation_catalog_without_changing_ai_id(self):
        response=self.c.put('/api/ai',headers=self.h,json={**self.body,'enabled':True})
        self.assertEqual(response.status_code,200,response.text)
        catalog=self.c.get('/api/strategies').json()['items'];ai=next(x for x in catalog if x['id']=='builtin:ai')
        self.assertIn('Análise por IA · Groq',ai['name']);self.assertEqual(ai['provider'],'groq')
        self.assertEqual(ai['model'],MODEL);self.assertTrue(ai['enabled']);self.assertTrue(ai['key_configured'])
        self.e.broker.buy.assert_not_called();self.e.start.assert_not_called()
    def test_preview_filters_open_candle_and_never_starts_or_buys(self):
        self.e.running=True
        with patch.object(self.main.app.state.ai,'request_direction',new=AsyncMock(return_value={'direction':'CALL','reason':'Prévia simulada'})) as ai:
            r=self.c.post(self.url,headers=self.h,json=self.body);self.assertEqual(r.status_code,200,r.text)
            snapshot=ai.call_args.args[1];self.assertEqual(len(snapshot['candles']),100)
            self.assertEqual(snapshot['candles'][-1][0]+60,NOW//60*60);self.assertNotIn('account',snapshot)
            self.assertEqual(r.json()['direction'],'CALL');self.assertEqual(r.json()['market']['symbol'],'frxEURUSD')
            self.resolver.assert_called_with('selected-test-account');self.e.start.assert_not_called();self.e.broker.buy.assert_not_called()
            self.assertTrue(self.e.running);self.assertFalse(self.c.portal.call(self.main.app.state.ai.config))
    def test_invalid_stale_disconnected_or_missing_key_cannot_consult_ai(self):
        with patch.object(self.main.app.state.ai,'request_direction',new=AsyncMock()) as ai:
            self.e.broker.authenticated=False;self.assertEqual(self.c.post(self.url,headers=self.h,json=self.body).status_code,400);self.e.broker.authenticated=True
            for rows in [candles(99),candles()[:-1],candles()[:30]+candles()[31:]]:
                self.e.broker.candles.return_value=rows
                self.assertEqual(self.c.post(self.url,headers=self.h,json=self.body).status_code,400)
            self.e.broker.candles.return_value=candles();self.e.broker.server_time.return_value=NOW-100
            self.assertEqual(self.c.post(self.url,headers=self.h,json=self.body).status_code,400)
            self.e.broker.server_time.return_value=NOW;self.e.broker.health_reason=lambda:'Conexão degradada.'
            self.assertEqual(self.c.post(self.url,headers=self.h,json=self.body).status_code,400)
            body=dict(self.body,api_key='');self.assertEqual(self.c.post(self.url,headers=self.h,json=body).status_code,400)
            ai.assert_not_called();self.assertEqual(self.c.portal.call(self.main.app.state.ai.used),0)
    def test_preview_requires_admin_csrf_and_explicit_registered_selection(self):
        self.assertEqual(self.c.post(self.url,json=self.body).status_code,403)
        self.assertEqual(self.c.post('/api/ai/preview',headers=self.h,json=self.body).status_code,422)
        self.assertEqual(self.c.post(self.url.replace('frxEURUSD','frxGBPUSD'),headers=self.h,json=self.body).status_code,400)
        self.c.post('/api/users',headers=self.h,json={'username':'operator','password':'preview-operator-password-123'})
        self.c.post('/api/auth/login',headers=self.h,json={'username':'operator','password':'preview-operator-password-123'})
        self.assertEqual(self.c.post(self.url,headers=self.h,json=self.body).status_code,403)
