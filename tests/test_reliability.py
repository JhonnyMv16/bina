"""Recovery, actionable errors and Telegram diagnostics. Simulated services only."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
import httpx
from fastapi.testclient import TestClient
from app.core import Journal,Settings
from app.engine import Engine
from app.integrations import Vault,Telegram,TelegramInput,TelegramError
from test_operations import MultiBroker,PAIRS,plan
from test_robot import NOW

class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=MultiBroker();self.b.mode='demo';self.e=Engine(self.j,self.b);self.e.operations.save(plan(PAIRS[:2]))
        self.clock=patch('app.engine.time.time',return_value=NOW);self.clock.start()
    async def asyncTearDown(self):self.clock.stop();self.j.db.close()
    async def suspended(self):
        self.j.save_integration('reconnection',{'auto_resume':True});await self.e.start(symbol=PAIRS[0]);candidate=self.e.capture_resume();self.e.halt('Test transport failure');self.e.resume_plan=candidate
    async def test_recovers_only_original_pair_then_performs_a_normal_guarded_entry(self):
        await self.suspended();await self.e.restore_after_connection()
        self.assertTrue(self.e.is_active(PAIRS[0]));self.assertFalse(self.e.is_active(PAIRS[1]))
        with patch('app.engine.signal',return_value='CALL'):await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertEqual(self.j.unresolved()[0]['symbol'],PAIRS[0])
    async def test_stop_and_config_edit_cancel_recovery_without_resetting_cycle(self):
        await self.suspended();cid=self.e.cycles.current(PAIRS[0])['id'];await self.e.stop_pair(PAIRS[0]);await self.e.restore_after_connection();self.assertFalse(self.e.running)
        await self.suspended();assets=self.e.operations.get();assets[0].stake=2;self.e.operations.save(type(plan())(assets=assets));await self.e.restore_after_connection()
        self.assertFalse(self.e.running);self.assertEqual(self.e.cycles.current(PAIRS[0])['id'],cid)
    async def test_uncertain_order_and_financial_stop_always_block_recovery(self):
        await self.suspended();self.j.reserve(self.b.account,Settings(),100,'CALL');await self.e.restore_after_connection();self.assertFalse(self.e.running)
        self.j.db.execute('DELETE FROM orders');self.j.db.commit();await self.suspended();self.e.cycles.stop(PAIRS[0],'target','Meta atingida');await self.e.restore_after_connection();self.assertFalse(self.e.running)
    async def test_account_currency_and_restart_do_not_reactivate_other_context(self):
        await self.suspended();self.b.currency='EUR';await self.e.restore_after_connection();self.assertFalse(self.e.running)
        self.b.currency='USD';await self.suspended();self.b.account='DIFFERENT';await self.e.restore_after_connection();self.assertFalse(self.e.running)
        new=Engine(self.j,self.b);self.assertFalse(new.running);self.assertIsNone(new.resume_plan)
    async def test_disabled_policy_and_manual_global_stop_cancel_recovery(self):
        self.j.save_integration('reconnection',{'auto_resume':False});await self.e.start(symbol=PAIRS[0]);self.assertIsNone(self.e.capture_resume())
        await self.suspended();await self.e.stop();await self.e.restore_after_connection();self.assertFalse(self.e.running)
    async def test_stop_during_validation_cannot_resume_later_pair(self):
        await self.suspended();self.e.resume_plan['assets'][PAIRS[1]]=self.e.operations.asset(PAIRS[1]).model_dump()
        async def validate(symbols):await self.e.stop_pair(PAIRS[1])
        self.b.validate_symbols=AsyncMock(side_effect=validate);await self.e.restore_after_connection()
        self.assertTrue(self.e.is_active(PAIRS[0]));self.assertFalse(self.e.is_active(PAIRS[1]))
    async def test_clock_timeout_through_run_captures_then_recovers_without_duplicate_buy(self):
        self.j.save_integration('reconnection',{'auto_resume':True});await self.e.start(symbol=PAIRS[0]);self.b.rpc=AsyncMock(side_effect=TimeoutError())
        with patch('app.engine.asyncio.sleep',side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):await self.e.run()
        self.assertFalse(self.e.running);self.assertIn(PAIRS[0],self.e.reconnection()['waiting']);self.assertEqual(self.b.buys,0)
        self.b.authenticated_demo=True;self.b.rpc=AsyncMock(return_value={'time':NOW});await self.e.restore_after_connection();self.assertTrue(self.e.is_active(PAIRS[0]))

    async def test_known_open_contract_is_checked_and_never_rebought_after_recovery(self):
        self.j.save_integration('reconnection',{'auto_resume':True});await self.e.start(symbol=PAIRS[0])
        with patch('app.engine.signal',return_value='CALL'):
            await self.e.cycle();candidate=self.e.capture_resume();self.e.halt('Test failure');self.e.resume_plan=candidate
            self.e.contract_checks.clear();await self.e.restore_after_connection();self.e.analysis.clear();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertEqual(len(self.j.unresolved()),1)

class TelegramDiagnosticTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.j=Journal(':memory:');self.t=Telegram(self.j,Vault(Path(self.tmp.name)))
        self.token='123456:'+('a'*30);self.t.save(TelegramInput(enabled=True,chat_id='1234',token=self.token))
    async def asyncTearDown(self):self.j.db.close();self.tmp.cleanup()
    async def call_with(self,response,fn):
        client=AsyncMock();client.post.return_value=response
        with patch('app.integrations.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value=client
            return await fn()
    async def test_token_destination_permission_and_network_errors_are_distinct_without_secrets(self):
        for code,description,fragment in [(401,'bad '+self.token,'token'),(400,'Bad Request: chat not found','Chat ID numérico'),(403,'Forbidden','permissão')]:
            with self.assertRaises(TelegramError) as c:await self.call_with(httpx.Response(code,json={'ok':False,'error_code':code,'description':description}),self.t.test)
            self.assertIn(fragment,str(c.exception));self.assertNotIn(self.token,str(c.exception))
        with patch('app.integrations.httpx.AsyncClient',side_effect=httpx.ConnectError('secret '+self.token)):
            with self.assertRaisesRegex(TelegramError,'HTTPS'):await self.t.test()
        self.assertNotIn(self.token,self.t.last_error)
    async def test_read_only_check_never_sends_and_manual_test_works_when_alerts_disabled(self):
        self.t.save(TelegramInput(enabled=False,chat_id='1234'))
        client=AsyncMock();client.post.side_effect=[httpx.Response(200,json={'ok':True,'result':{'id':1}}),httpx.Response(200,json={'ok':True,'result':{'type':'private'}}),httpx.Response(200,json={'ok':True,'result':{'message_id':1}})]
        with patch('app.integrations.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value=client
            self.assertTrue((await self.t.check())['ok']);self.assertEqual(client.post.await_count,2)
            self.assertTrue(client.post.call_args.args[0].endswith('/getChat'))
            await self.t.test();self.assertFalse(self.t.config()['enabled'])
    async def test_retry_after_and_permanent_failures_are_applied_to_queue(self):
        self.t.emit('errors','Test','test')
        response=httpx.Response(429,json={'ok':False,'error_code':429,'parameters':{'retry_after':180}})
        await self.call_with(response,self.t.deliver_one)
        row=dict(self.j.db.execute('SELECT * FROM notifications').fetchone());self.assertEqual(row['status'],'queued');self.assertGreater(row['retry_at'],__import__('time').time()+175)
        self.j.db.execute('UPDATE notifications SET retry_at=0');self.j.db.commit()
        await self.call_with(httpx.Response(401,json={'ok':False,'error_code':401}),self.t.deliver_one)
        self.assertEqual(self.j.db.execute('SELECT status FROM notifications').fetchone()[0],'failed')
    async def test_pasted_spaces_are_trimmed_and_saved_key_does_not_return(self):
        data=TelegramInput(token=' '+self.token+' ',chat_id=' 1234 ');self.assertEqual(data.token,self.token);self.assertEqual(data.chat_id,'1234')
        self.assertNotIn(self.token,json.dumps(self.t.public()))

class ConfigurationErrorsTests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory();self.h={'X-Robot-Request':'1'}
        self.patches=[patch.object(main,'DATA',Path(self.tmp.name)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'configuration-errors-password','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock())]
        for p in self.patches:p.start()
        self.c=TestClient(main.app);self.c.__enter__();self.c.post('/api/auth/login',headers=self.h,json={'username':'admin','password':'configuration-errors-password'})
    def tearDown(self):
        self.c.__exit__(None,None,None)
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()
    def add(self,**overrides):return self.c.post('/api/operations/asset?mode=demo&account=',headers=self.h,json={'symbol':'frxEURAUD','strategy_id':'builtin:ema-rsi',**overrides})
    def test_create_and_edit_profit_target_both_accept_same_valid_values(self):
        r=self.add(profit_target=100);self.assertEqual(r.status_code,201,r.text)
        asset=r.json()['assets'][0];body={k:asset[k] for k in __import__('app.operations',fromlist=['AssetOperation']).AssetOperation.model_fields}
        body['profit_target']=250
        r=self.c.put('/api/operations/asset/frxEURAUD?mode=demo&account=',headers=self.h,json=body);self.assertEqual(r.status_code,200,r.text)
    def test_shared_capacity_conflict_shows_both_values_and_location_without_changing_limit(self):
        r=self.add(stake=10,max_loss=15,profit_target=50);self.assertEqual(r.status_code,400)
        for text in ('10,00','5,00','Capacidade da conta','EUR/AUD'):self.assertIn(text,r.json()['detail'])
        self.assertEqual(self.c.get('/api/limits').json()['max_open_stake'],5)
        self.c.put('/api/limits?mode=demo&account=',headers=self.h,json={'max_open_stake':12,'max_open_trades':5})
        self.assertEqual(self.add(stake=10,max_loss=15,profit_target=50).status_code,201)
    def test_individual_loss_and_field_validation_are_actionable_and_private(self):
        r=self.add(stake=10,max_loss=5);self.assertEqual(r.status_code,422)
        self.assertIn('10,00',r.json()['detail']);self.assertEqual(r.json()['field_errors'][0]['field'],'stake')
        r=self.add(profit_target=-1);self.assertIn('Meta de lucro',r.json()['detail'])
        r=self.add(stake=0.1);self.assertIn('0,35',r.json()['detail'])
        r=self.add(extra='SECRET_SHOULD_NOT_REFLECT');self.assertNotIn('SECRET_SHOULD_NOT_REFLECT',r.text)

    def test_ai_configuration_is_private_versioned_and_does_not_call_provider(self):
        body={'enabled':True,'api_key':'fake-ai-secret','model':'gpt-6.2-sol','prompt':'Aguarde quando a evidência for fraca.','max_calls_day':5}
        with patch('app.ai_strategy.httpx.AsyncClient') as network:
            r=self.c.put('/api/ai',headers=self.h,json=body);self.assertEqual(r.status_code,200,r.text);network.assert_not_called()
        self.assertNotIn('fake-ai-secret',r.text);self.assertTrue(r.json()['key_configured'])
        body.update(api_key='',prompt='Aguarde quando a evidência for fraca; examine tendência.')
        self.assertEqual(self.c.put('/api/ai',headers=self.h,json=body).status_code,200)
        count=self.c.portal.call(lambda:self.main.app.state.engine.journal.db.execute('SELECT COUNT(*) FROM ai_versions').fetchone()[0]);self.assertEqual(count,2)
        self.add(strategy_id='builtin:ai')
        self.assertEqual(self.c.get('/api/strategies/builtin:ai/source').status_code,400)
        r=self.c.post('/api/backtest',headers=self.h,files={'file':('test.csv','x','text/csv')},data={'symbol':'frxEURAUD'})
        self.assertEqual(r.status_code,400);self.assertIn('offline',r.text)
        self.assertFalse(self.c.get('/api/status').json()['evaluating'])
        self.main.app.state.engine.running=True
        self.assertEqual(self.c.put('/api/ai',headers=self.h,json=body).status_code,200)
        self.assertTrue(self.main.app.state.engine.running)
        self.main.app.state.engine.running=False
        self.c.post('/api/users',headers=self.h,json={'username':'operator','password':'ai-operator-password-123','role':'operator'})
        self.c.post('/api/auth/login',headers=self.h,json={'username':'operator','password':'ai-operator-password-123'})
        self.assertEqual(self.c.get('/api/ai').status_code,403);self.assertEqual(self.c.put('/api/reconnection',headers=self.h,json={'auto_resume':False}).status_code,403)
