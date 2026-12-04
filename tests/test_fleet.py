"""Multicontas: migration, explicit routing, scoped budgets and uncertain execution.
All accounts, broker replies and AI calls below are simulated.
"""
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
from app.operations import OperationPlan
from app.ai_strategy import AIAdvisor,AIInput,AI_ID
from app.integrations import Vault
from app.engine import Engine
from app.broker import BrokerRequestError,Deriv
from test_operations import MultiBroker,plan,PAIRS
from test_robot import NOW,candles


class FleetAPITests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory();self.h={'X-Robot-Request':'1'}
        self.patches=[patch.object(main,'DATA',Path(self.tmp.name)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'multiconta-test-password-123','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock())]
        for p in self.patches:p.start()
        self.c=TestClient(main.app);self.c.__enter__();self.c.post('/api/auth/login',headers=self.h,json={'username':'admin','password':'multiconta-test-password-123'})
        for mode,aid in [('demo','DEMO123'),('real','REAL123')]:
            r=self.c.put('/api/accounts/'+mode,headers=self.h,json={'app_id':'test-app','account_id':aid,'token':'fake-'+mode});self.assertEqual(r.status_code,200,r.text)
        # Legacy plans migrate exactly once to the matching account, never copied to unrelated accounts.
        self.c.post('/api/operations/asset?mode=demo&account=DEMO123',headers=self.h,json={'symbol':PAIRS[0],'strategy_id':'builtin:ema-rsi'})
        data=self.c.get('/api/fleet');self.assertEqual(data.status_code,200,data.text)
        self.accounts={c['mode']:c for c in data.json()['accounts']}
    def tearDown(self):
        self.c.__exit__(None,None,None)
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()
    def query(self,mode):
        c=self.accounts[mode];return f"mode={mode}&account={c['account']}&account_key={c['key']}"
    def engine(self,mode):return self.main.app.state.fleet.get(self.accounts[mode]['key'])
    def add(self,mode,symbol=PAIRS[0],**extra):return self.c.post('/api/operations/asset?'+self.query(mode),headers=self.h,json={'symbol':symbol,'strategy_id':'builtin:ema-rsi',**extra})
    def configure_broker(self,mode):
        e=self.engine(mode);b=e.broker
        async def open_account():b.authenticated=True;b.currency='USD';b.balance_value=100
        b.open=AsyncMock(side_effect=open_account);b.balance=AsyncMock();b.validate_symbols=AsyncMock();b.validate_contracts=AsyncMock()
        return e
    def test_migration_routing_same_symbol_and_private_credentials(self):
        self.assertEqual(len(self.accounts['demo']['operations']),1);self.assertEqual(self.accounts['real']['operations'],[])
        r=self.add('real',stake=2,profit_target=25);self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(self.c.get('/api/status?account_key='+self.accounts['demo']['key']).json()['operations'][0]['stake'],1)
        self.assertEqual(self.c.get('/api/status?account_key='+self.accounts['real']['key']).json()['operations'][0]['stake'],2)
        self.assertNotIn('fake-demo',self.c.get('/api/fleet').text);self.assertNotIn('token_encrypted',self.c.get('/api/fleet').text)
        self.assertEqual(self.c.get('/api/status?account_key=unknown').status_code,400)
        # Wrong mode cannot redirect an otherwise valid account key.
        r=self.c.post('/api/operations/asset?mode=demo&account=DEMO123&account_key='+self.accounts['real']['key'],headers=self.h,json={'symbol':PAIRS[1],'strategy_id':'builtin:ema-rsi'})
        self.assertEqual(r.status_code,400)
    def test_real_confirmation_parallel_accounts_and_financial_isolation(self):
        self.add('real');demo=self.configure_broker('demo');real=self.configure_broker('real')
        self.assertIs(demo.broker.request_windows,real.broker.request_windows)
        for mode in ('demo','real'):
            url='/api/operations/'+PAIRS[0]+'/start?'+self.query(mode)
            r=self.c.post(url,headers=self.h,json={})
            self.assertEqual(r.status_code,400 if mode=='real' else 200)
        r=self.c.post('/api/operations/'+PAIRS[0]+'/start?'+self.query('real'),headers=self.h,json={'confirm_real':True});self.assertEqual(r.status_code,200,r.text)
        self.assertTrue(demo.running);self.assertTrue(real.running)
        def reserve_both():
            for e in (demo,real):
                oid=e.journal.reserve(e.broker.account,Settings(),100,'CALL');e.journal.update(oid,status='open',contract_id=e.broker.account+'-contract')
            return demo.journal.exposure(),real.journal.exposure()
        a,b=self.c.portal.call(reserve_both);self.assertEqual(a['count'],1);self.assertEqual(b['count'],1);self.assertFalse(a['foreign']);self.assertFalse(b['foreign'])
        self.c.post('/api/operations/'+PAIRS[0]+'/stop?'+self.query('demo'),headers=self.h)
        self.assertFalse(demo.running);self.assertTrue(real.running)
    def test_uncertain_buy_in_one_account_blocks_all_accounts(self):
        self.add('real');demo=self.configure_broker('demo');self.configure_broker('real')
        self.c.portal.call(lambda:demo.journal.reserve('DEMO123',Settings(),100,'CALL'))
        r=self.c.post('/api/operations/'+PAIRS[0]+'/start?'+self.query('real'),headers=self.h,json={'confirm_real':True});self.assertEqual(r.status_code,400);self.assertIn('incerta',r.text)
    def test_new_same_mode_account_has_own_plan_and_cannot_replace_active_credentials(self):
        f=self.main.app.state.fleet;first=self.configure_broker('demo');first.running=True
        value={'app_id':'test-app','account_id':'DEMO456','token_encrypted':self.main.app.state.vault.encrypt('fake-another'),'auth_type':'pat','currency':'USD'}
        key=self.c.portal.call(f.save,'demo',value)
        self.assertEqual(self.c.get('/api/status?account_key='+key).json()['operations'],[]);self.assertTrue(first.running)
        old=first.broker.token
        with self.assertRaisesRegex(ValueError,'Pare as análises'):self.c.portal.call(f.save,'demo',{**value,'account_id':'DEMO123'})
        self.assertEqual(first.broker.token,old)
        # Another account's currency must never overwrite the legacy primary slot.
        second=f.get(key);first.broker.currency='USD';second.broker.currency='EUR'
        self.c.portal.call(self.main.save_account_currency,first);self.c.portal.call(self.main.save_account_currency,second)
        saved=self.c.portal.call(lambda:f.root.journal.integration('account_demo'))
        self.assertEqual(saved['currency'],'USD');self.assertEqual(f.registry[key]['currency'],'EUR')
        from tools import account_credentials
        selected=self.c.portal.call(account_credentials,f.root.journal,'demo','DEMO456')
        self.assertEqual(selected['account_id'],'DEMO456')
        with self.assertRaises(ValueError):self.c.portal.call(account_credentials,f.root.journal,'real','DEMO456')
    def test_saved_account_prompt_and_limits_are_preserved_on_reopening(self):
        self.add('real',profit_target=25)
        j=self.engine('real').journal;key=self.accounts['real']['key']
        self.c.portal.call(lambda:j.save_config(Settings(max_open_stake=20,max_open_trades=3)))
        other=Journal(str(Path(self.tmp.name)/'robot.sqlite3'));other.namespace=key;other.isolated=True;other.account='REAL123';other.mode='real'
        self.assertEqual(other.config().max_open_stake,20);self.assertEqual(other.integration('operations_real')[0]['profit_target'],25);other.db.close()


class RejectionAndScaleTests(unittest.IsolatedAsyncioTestCase):
    async def test_refused_proposal_is_visible_without_loss_order_or_connection_failure(self):
        j=Journal(':memory:');b=MultiBroker();e=Engine(j,b);e.operations.save(plan(PAIRS[:1]))
        b.proposal=AsyncMock(side_effect=BrokerRequestError('Deriv recusou proposal: MarketIsClosed. Mercado fechado.'))
        with patch('app.engine.signal',return_value='CALL'),patch('app.engine.time.time',return_value=NOW):await e.start();await e.cycle()
        self.assertEqual(b.buys,0);self.assertTrue(e.running);self.assertEqual(j.history(),[])
        rows=j.rejections();self.assertEqual(len(rows),1);self.assertEqual(rows[0]['stage'],'proposal');self.assertIn('MarketIsClosed',rows[0]['reason']);self.assertEqual(j.metrics(NOW)['gross_loss'],0);j.db.close()
    async def test_100_analyses_fetch_once_per_bar_and_still_obey_five_contract_cap(self):
        j=Journal(':memory:');b=MultiBroker();e=Engine(j,b)
        assets=[{'symbol':'ASSET'+str(i),'strategy_id':'builtin:ema-rsi'} for i in range(100)];e.operations.save(OperationPlan(assets=assets))
        source=b.candles;b.candles=AsyncMock(side_effect=source)
        with patch('app.engine.signal',return_value='CALL'),patch('app.engine.time.time',return_value=NOW):await e.start();await e.cycle();await e.cycle()
        self.assertEqual(b.candles.await_count,100);self.assertEqual(len(e.analysis),100);self.assertEqual(b.buys,5);self.assertLessEqual(j.exposure()['stake'],5);j.db.close()
    async def test_rate_guard_does_not_send_over_budget(self):
        b=Deriv();b.request_windows['data'].extend([__import__('time').monotonic()]*200)
        ws=AsyncMock()
        with self.assertRaisesRegex(Exception,'Limite preventivo'):await b._request(ws,{'balance':1})
        ws.send.assert_not_awaited()


class GeminiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.j=Journal(':memory:');self.ai=AIAdvisor(self.j,Vault(Path(self.tmp.name)))
    async def asyncTearDown(self):self.j.db.close();self.tmp.cleanup()
    async def test_google_uses_only_its_key_and_structured_output(self):
        self.ai.save(AIInput(enabled=True,api_key='openai-test'))
        with self.assertRaises(ValueError):self.ai.save(AIInput(provider='gemini',enabled=True,model='gemini-3.5-flash-lite'))
        self.ai.save(AIInput(provider='gemini',enabled=True,model='gemini-3.5-flash-lite',api_key='google-test'))
        real=httpx.AsyncClient;sent=[]
        def handler(r):
            sent.append(r);return httpx.Response(200,json={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps({'direction':'NONE','reason':'Aguardar'})}]}}]})
        with patch('app.ai_strategy.httpx.AsyncClient',side_effect=lambda **kw:real(transport=httpx.MockTransport(handler),**kw)):
            self.assertIsNone(await self.ai.signal(candles(),Settings()))
        self.assertEqual(sent[0].url.host,'generativelanguage.googleapis.com');self.assertEqual(sent[0].headers['x-goog-api-key'],'google-test');self.assertNotIn('openai-test',str(sent[0].headers));self.assertNotIn('key=',str(sent[0].url));self.assertEqual(json.loads(sent[0].content)['generationConfig']['responseMimeType'],'application/json');self.assertIn('responseJsonSchema',json.loads(sent[0].content)['generationConfig']);self.assertNotIn('responseFormat',json.loads(sent[0].content)['generationConfig'])
        self.assertNotIn('encrypted',json.dumps(self.ai.public()));self.assertNotIn('google-test',json.dumps(self.ai.public()))
    async def test_edit_prompt_in_flight_discards_old_answer_before_proposal(self):
        self.ai.save(AIInput(enabled=True,api_key='fake-ai-key'));b=MultiBroker();e=Engine(self.j,b,ai=self.ai);e.operations.save(OperationPlan(assets=[{'symbol':PAIRS[0],'strategy_id':AI_ID}]))
        async def changed(*args):
            self.ai.save(AIInput(enabled=True,prompt='Nova orientação para as próximas análises.'));return 'CALL'
        with patch.object(self.ai,'signal',side_effect=changed),patch('app.engine.time.time',return_value=NOW):await e.start();await e.cycle()
        self.assertEqual(b.buys,0);self.assertTrue(e.running);self.assertIn('alterada',e.analysis[PAIRS[0]]['reason'])

        # A later edit while the quote is in flight must also block the old decision.
        e.reset_analysis();original=b.proposal
        async def disable_during_proposal(*args):
            self.ai.save(AIInput(enabled=False));return await original(*args)
        with patch.object(self.ai,'signal',return_value='CALL'),patch.object(b,'proposal',side_effect=disable_during_proposal),patch('app.engine.time.time',return_value=NOW):await e.cycle()
        self.assertEqual(b.buys,0);self.assertIn('alterada',e.analysis[PAIRS[0]]['reason'])
