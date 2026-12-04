"""Manual AI connectivity tests never configure trading or place an order."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
import httpx
from fastapi.testclient import TestClient
from app.ai_strategy import AIAdvisor,AIInput
from app.core import Journal
from app.integrations import Vault


def decision(direction='NONE'):
    return {'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps({'direction':direction,'reason':'Resposta técnica simulada'})}]}]}


class ProbeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.j=Journal(':memory:');self.vault=Vault(Path(self.tmp.name));self.ai=AIAdvisor(self.j,self.vault)
    async def asyncTearDown(self):self.j.db.close();self.tmp.cleanup()
    def network(self,data,status=200,sent=None,fail=False):
        real=httpx.AsyncClient
        def handler(request):
            if sent is not None:sent.append(request)
            if fail:raise httpx.ReadTimeout('sensitive-fake-key in provider URL')
            return httpx.Response(status,json=data)
        return patch('app.ai_strategy.httpx.AsyncClient',side_effect=lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    def age_probe(self):self.j.db.execute('UPDATE ai_calls SET created=created-31');self.j.db.commit()
    async def test_disabled_saved_key_can_be_tested_without_mutating_runtime_or_config(self):
        self.ai.save(AIInput(enabled=False,api_key='sensitive-fake-key'))
        previous=self.ai.config();versions=self.j.db.execute('SELECT COUNT(*) FROM ai_versions').fetchone()[0]
        self.ai.last_reason='Runtime reason';self.ai.last_error='Runtime error';sent=[]
        with self.network(decision('CALL'),sent=sent):result=await self.ai.test(AIInput(prompt='Orientação em rascunho para testar.'))
        self.assertTrue(result['ok']);self.assertGreaterEqual(result['latency_ms'],0);self.assertEqual(self.ai.used(),1)
        self.assertEqual(self.ai.config(),previous);self.assertEqual(self.ai.last_reason,'Runtime reason');self.assertEqual(self.ai.last_error,'Runtime error')
        self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM ai_versions').fetchone()[0],versions)
        self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0],0)
        payload=json.loads(sent[0].content);sample=json.loads(payload['input'][1]['content'])
        self.assertTrue(sample['diagnostic']);self.assertEqual(len(sample['candles']),100);self.assertEqual(sample['symbol'],'BINA_DIAGNOSTIC')
        self.assertNotIn('sensitive-fake-key',sent[0].content.decode());self.assertNotIn('sensitive-fake-key',json.dumps(result));self.assertNotIn('direction',result)
    async def test_gemini_draft_key_is_not_saved_and_response_is_validated(self):
        data={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps({'direction':'NONE','reason':'Teste'})}]}}]};sent=[]
        with self.network(data,sent=sent):r=await self.ai.test(AIInput(provider='gemini',model='gemini-3.5-flash-lite',api_key='google-test-key'))
        self.assertTrue(r['ok']);self.assertIsNone(self.j.integration('ai'));self.assertEqual(sent[0].url.host,'generativelanguage.googleapis.com')
        self.assertEqual(sent[0].headers['x-goog-api-key'],'google-test-key');self.assertNotIn('key=',str(sent[0].url));self.assertEqual(self.ai.used(),1)
    async def test_missing_or_other_provider_key_sends_nothing(self):
        self.ai.save(AIInput(api_key='openai-test-only'))
        with patch('app.ai_strategy.httpx.AsyncClient') as network:
            with self.assertRaisesRegex(ValueError,'Informe a chave'):await self.ai.test(AIInput(provider='gemini',model='gemini-3.5-flash-lite'))
            network.assert_not_called()
        self.assertEqual(self.ai.used(),0)
    async def test_saved_quota_cannot_be_raised_by_an_unsaved_draft(self):
        self.ai.save(AIInput(api_key='saved-test-key',max_calls_day=1))
        with self.network(decision()) as network:
            await self.ai.test(AIInput(max_calls_day=2000));self.age_probe()
            with self.assertRaisesRegex(ValueError,'Limite diário'):await self.ai.test(AIInput(max_calls_day=2000))
            self.assertEqual(network.call_count,1)
        self.assertEqual(self.ai.used(),1);self.assertEqual(self.ai.config()['max_calls_day'],1)
    async def test_overlap_and_persistent_cooldown_prevent_duplicate_calls(self):
        data=AIInput(api_key='test-key')
        async with self.ai.probe_lock:
            with self.assertRaisesRegex(ValueError,'em andamento'):await self.ai.test(data)
        self.assertEqual(self.ai.used(),0)
        with self.network(decision()) as network:
            await self.ai.test(data)
            replacement=AIAdvisor(self.j,self.vault)
            with self.assertRaisesRegex(ValueError,'30 segundos'):await replacement.test(data)
            self.assertEqual(network.call_count,1)
    async def test_provider_and_transport_errors_are_sanitized_and_counted_without_retry(self):
        self.ai.save(AIInput(api_key='sensitive-fake-key'));self.ai.last_error='Existing runtime status'
        for status in (401,403,404,429,500):
            self.age_probe()
            with self.network({'error':{'message':'sensitive-fake-key'}},status) as network:
                with self.assertRaises(ValueError) as error:await self.ai.test(AIInput())
                self.assertNotIn('sensitive-fake-key',str(error.exception));self.assertEqual(network.call_count,1)
        self.age_probe()
        with self.network({},fail=True):
            with self.assertRaises(ValueError) as error:await self.ai.test(AIInput())
            self.assertNotIn('sensitive-fake-key',str(error.exception))
        self.assertEqual(self.ai.used(),6);self.assertEqual(self.ai.last_error,'Existing runtime status')
        self.assertEqual(self.j.db.execute("SELECT COUNT(*) FROM ai_calls WHERE status='test_failed'").fetchone()[0],6)
    async def test_invalid_output_does_not_report_a_successful_probe(self):
        for data in (decision('INVALID'),{'status':'incomplete','output':[]},decision()|{'output':[]}):
            self.age_probe()
            with self.network(data):
                with self.assertRaises(ValueError):await self.ai.test(AIInput(api_key='test-key'))
        self.assertEqual(self.j.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0],0);self.assertEqual(self.ai.used(),3)

    async def test_ai_refusal_pauses_only_ai_pairs_and_healthy_probe_does_not_resume_orders(self):
        from app.engine import Engine
        from app.operations import OperationPlan
        from test_operations import MultiBroker,PAIRS
        from test_robot import NOW
        self.ai.save(AIInput(enabled=True,api_key='fake-runtime-key',max_calls_day=10))
        broker=MultiBroker();engine=Engine(self.j,broker,ai=self.ai)
        engine.operations.save(OperationPlan(assets=[{'symbol':PAIRS[0],'strategy_id':'builtin:ai'},{'symbol':PAIRS[1],'strategy_id':'builtin:ai'},{'symbol':PAIRS[2],'strategy_id':'builtin:ema-rsi'}]))
        error={'error':{'code':'unsupported_parameter','param':'text.format','message':'sensitive-fake-key'}}
        with self.network(error,400) as network,patch('app.engine.time.time',return_value=NOW),patch('app.engine.signal',return_value='CALL'):
            await engine.start();await engine.cycle();await engine.cycle()
            self.assertEqual(network.call_count,1)
        self.assertTrue(engine.running);self.assertTrue(engine.is_active(PAIRS[2]));self.assertFalse(engine.is_active(PAIRS[0]));self.assertFalse(engine.is_active(PAIRS[1]))
        self.assertEqual(broker.buys,1);self.assertIn('HTTP 400',engine.analysis[PAIRS[0]]['reason']);self.assertIn('text.format',engine.analysis[PAIRS[0]]['reason'])
        with patch('app.ai_strategy.time.time',return_value=NOW),self.network(decision()):await self.ai.test(AIInput(enabled=True))
        self.assertIsNone(self.ai.blocked_signature);self.assertEqual(self.ai.last_error,'');self.assertFalse(engine.is_active(PAIRS[0]));self.assertEqual(broker.buys,1)
    async def test_provider_diagnostics_include_safe_status_code_and_field_only(self):
        error={'error':{'code':'unsupported_parameter','param':'text.format','message':'sensitive-fake-key'}}
        message=self.ai.provider_error(httpx.Response(400,json=error),'openai')
        self.assertIn('HTTP 400',message);self.assertIn('unsupported_parameter',message);self.assertIn('text.format',message);self.assertNotIn('sensitive-fake-key',message)
        message=self.ai.provider_error(httpx.Response(400,json={'error':{'code':'sensitive-fake-key','param':'sensitive-fake-key'}}),'gemini')
        self.assertNotIn('sensitive-fake-key',message)


class ProbeAPITests(unittest.TestCase):
    def test_admin_only_manual_probe_preserves_config_and_running_engine(self):
        import app.main as main
        h={'X-Robot-Request':'1'}
        with tempfile.TemporaryDirectory() as tmp,patch.object(main,'DATA',Path(tmp)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'test-ai-probe-password-123','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock()):
            with TestClient(main.app) as c:
                c.post('/api/auth/login',headers=h,json={'username':'admin','password':'test-ai-probe-password-123'})
                e=main.app.state.engine;e.running=True
                body={'api_key':'draft-test-secret','enabled':False,'prompt':'Orientação de teste sem habilitar entradas.'}
                self.assertEqual(c.post('/api/ai/test',json=body).status_code,403)
                with patch.object(main.app.state.ai,'request_direction',new=AsyncMock(return_value={'direction':'CALL','reason':'Simulado'})) as request:
                    r=c.post('/api/ai/test',headers=h,json=body);self.assertEqual(r.status_code,200,r.text);request.assert_awaited_once()
                    self.assertNotIn('draft-test-secret',r.text);self.assertTrue(e.running)
                    self.assertEqual(c.portal.call(main.app.state.ai.config),{});self.assertEqual(c.portal.call(lambda:e.journal.db.execute('SELECT COUNT(*) FROM orders').fetchone()[0]),0)
                    c.post('/api/users',headers=h,json={'username':'operator','password':'operator-probe-password-123','role':'operator'})
                    c.post('/api/auth/login',headers=h,json={'username':'operator','password':'operator-probe-password-123'})
                    self.assertEqual(c.post('/api/ai/test',headers=h,json=body).status_code,403)
                    c.cookies.clear();self.assertEqual(c.post('/api/ai/test',headers=h,json=body).status_code,401)
                    request.assert_awaited_once()
