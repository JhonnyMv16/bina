"""Provider storage, capabilities and browser gateway: no external requests."""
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
from app.strategies import StrategyStore
from app.brokers import registry
from app.brokers.base import BrokerRegistry
from app.brokers.catalog import BY_ID
from app.fleet import Fleet,account_key
from app.integrations import Vault
from app.engine import Engine
from app.broker import Deriv,BrokerTransportError
from test_robot import FakeBroker


class RegistryTests(unittest.TestCase):
    def test_catalog_never_installs_execution_or_fake_balances(self):
        self.assertEqual(len(BY_ID),11)
        for provider in BY_ID:
            self.assertEqual(registry.capabilities(provider)['execution'],provider=='deriv')
            if provider!='deriv':
                with self.assertRaises(ValueError):registry.create(provider,{'mode':'demo','account_id':'x'},'fake')
    def test_new_real_adapter_requires_permission_and_authenticated_demo_record(self):
        r=BrokerRegistry()
        with self.assertRaises(ValueError):r.register('newbroker',lambda *_:None,method='official_api',permission_reference='',real_supported=False)
        with self.assertRaises(ValueError):r.register('newbroker',lambda *_:None,method='official_api',permission_reference='https://test.invalid/permission',real_supported=True,contract_tested=True)
        with self.assertRaises(ValueError):r.register('newbroker',lambda *_:None,method='official_api',permission_reference='https://test.invalid/permission',real_supported=True,contract_tested=True,preserve_existing_real=True)
        r.register('newbroker',lambda *_:None,method='official_api',permission_reference='https://test.invalid/permission')
        with self.assertRaises(ValueError):r.create('newbroker',{'mode':'real','account_id':'x'},'')
        with self.assertRaises(ValueError):r.create('newbroker',{'mode':'demo','account_id':'x'},'')
    def test_old_deriv_namespaces_are_unchanged(self):
        import hashlib
        self.assertEqual(account_key('demo','SAME'),'deriv-'+hashlib.sha256(b'demo:SAME').hexdigest()[:24])
        self.assertNotEqual(account_key('demo','SAME'),account_key('demo','SAME','newbroker'))
    def test_provider_databases_allow_equal_account_and_contract_ids_without_leaks(self):
        with tempfile.TemporaryDirectory() as d:
            root=Journal(str(Path(d)/'robot.sqlite3'));root.account='SAME';root.currency='USD'
            other=Journal(str(Path(d)/'other.sqlite3'),shared=root,provider='newbroker');other.account='SAME';other.currency='USD'
            other.namespace=account_key('demo','SAME','newbroker');other.isolated=True
            root.save_integration('trading_accounts',{other.namespace:{'provider':'newbroker','mode':'demo','account_id':'SAME'}})
            StrategyStore(root).add(Path('app/strategy_examples/estrategia_base.json').read_bytes())
            self.assertEqual(len(StrategyStore(root).list()),len(StrategyStore(other).list()))
            other.save_config(Settings(max_open_stake=3));self.assertEqual(root.config().max_open_stake,5)
            self.assertEqual(other.config().max_open_stake,3)
            a=root.reserve('SAME',Settings(),60,'CALL');root.update(a,status='uncertain')
            self.assertTrue(root.uncertain_any());self.assertFalse(other.uncertain_any())
            b=other.reserve('SAME',Settings(),60,'CALL');other.update(b,status='open',contract_id='123')
            root.update(a,status='open',contract_id='123')
            other.update(b,status='settled',profit=1,settled=100)
            self.assertEqual(other.metrics(now=100)['pnl'],1);self.assertEqual(root.metrics(now=100)['pnl'],0)
            other.db.close();root.db.close()


class FleetProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_registered_provider_failure_and_budget_are_independent_of_deriv(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(str(Path(d)/'robot.sqlite3'));vault=Vault(Path(d));root=Engine(j,Deriv())
            def factory(c,t):
                b=Deriv('',t,c['account_id'],c['mode']);b.provider='testbroker';return b
            registry.register('testbroker',factory,method='authorized_websocket',permission_reference='https://test.invalid/permission')
            f=Fleet(root,vault,None,None)
            try:
                for provider in ('deriv','testbroker'):
                    key=account_key('demo','SAME',provider)
                    f.registry[key]={'provider':provider,'account_id':'SAME','mode':'demo','app_id':'app','token_encrypted':vault.encrypt('fake')}
                f.persist()
                with patch('app.fleet.Engine.run',new=AsyncMock()):await f.activate()
                deriv=f.get(account_key('demo','SAME'));other=f.get(account_key('demo','SAME','testbroker'))
                self.assertEqual(deriv.journal.path,j.path);self.assertNotEqual(other.journal.path,j.path)
                self.assertIs(deriv.broker.request_windows,root.broker.request_windows)
                self.assertIsNot(other.broker.request_windows,root.broker.request_windows)
                other.broker.close=AsyncMock();deriv.running=True
                await other.connection_failure(BrokerTransportError())
                self.assertTrue(deriv.running);self.assertTrue(other.reconnect_needed);self.assertFalse(other.running)
            finally:
                await f.close();registry._adapters.pop('testbroker',None);j.db.close()


class BrokersAPITests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory();self.h={'X-Robot-Request':'1'}
        self.patches=[patch.object(main,'DATA',Path(self.tmp.name)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'broker-gateway-test-password','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock())]
        for p in self.patches:p.start()
        self.c=TestClient(main.app);self.c.__enter__();self.c.post('/api/auth/login',headers=self.h,json={'username':'admin','password':'broker-gateway-test-password'})
    def tearDown(self):
        self.c.__exit__(None,None,None)
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()
    def test_catalog_shows_only_true_execution_and_unavailable_browser_is_independent(self):
        with patch('app.browser_sessions.BrowserSessions.health',new=AsyncMock(return_value={'available':False})):
            r=self.c.get('/api/brokers');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(sum(p['execution'] for p in r.json()['providers']),1)
        self.assertEqual(self.c.get('/health').status_code,200);self.assertFalse(self.c.get('/api/status').json()['running'])
        self.assertEqual(self.c.get('/brokers').status_code,200)
    def test_browser_profiles_and_input_have_admin_csrf_and_provider_isolation(self):
        calls=[]
        async def fake_call(method,path,body=None,timeout=12):
            calls.append((method,path,body))
            return httpx.Response(200,json={'ok':True,'manual_only':True,'width':1280,'height':800})
        with patch.object(self.main.app.state.browser_sessions,'call',side_effect=fake_call):
            r=self.c.post('/api/brokers/casatrade/browser',headers=self.h,json={});self.assertEqual(r.status_code,200,r.text);identifier=r.json()['id']
            self.assertEqual(self.c.post('/api/brokers/casatrade/browser',headers=self.h,json={}).json()['id'],identifier)
            self.assertEqual(self.c.post('/api/brokers/deriv/browser',headers=self.h,json={'profile_id':identifier}).status_code,400)
            r=self.c.post('/api/brokers/casatrade/browser',headers=self.h,json={'new_profile':True});self.assertNotEqual(r.json()['id'],identifier)
            body={'kind':'text','text':'password-not-to-log','frame_id':1,'event_id':'a'*32}
            self.assertEqual(self.c.post('/api/broker-browser/'+identifier+'/input',headers=self.h,json=body).status_code,200)
            logs=self.c.get('/api/status').text;self.assertNotIn('password-not-to-log',logs)
            self.assertEqual(self.c.post('/api/broker-browser/'+identifier+'/input',json=body).status_code,403)
            self.assertEqual(self.c.get('/api/broker-browser/'+'a'*32+'/frame').status_code,400)
            self.assertEqual(self.c.post('/api/brokers/unknown/browser',headers=self.h,json={}).status_code,400)
            polarium=self.c.post('/api/brokers/polarium/browser',headers=self.h,json={})
            self.assertEqual(polarium.status_code,200,polarium.text)
            self.assertEqual(polarium.json()['profile']['provider'],'polarium')
            self.assertNotEqual(polarium.json()['id'],identifier)
        self.c.post('/api/users',headers=self.h,json={'username':'operator','password':'operator-browser-test-password','role':'operator'})
        self.c.post('/api/auth/login',headers=self.h,json={'username':'operator','password':'operator-browser-test-password'})
        self.assertEqual(self.c.get('/brokers',follow_redirects=False).status_code,303)
        self.assertEqual(self.c.get('/api/brokers').status_code,403)
        self.assertEqual(self.c.post('/api/brokers/casatrade/browser',headers=self.h,json={}).status_code,403)
        self.assertEqual(self.c.get('/api/broker-browser/'+identifier+'/frame').status_code,403)
    def test_manual_disconnect_requires_no_active_analysis_or_pending_contracts(self):
        f=self.main.app.state.fleet;j=f.root.journal
        key=self.c.portal.call(f.save,'demo',{'account_id':'DEMO','app_id':'app','token_encrypted':self.main.app.state.vault.encrypt('fake')})
        self.c.portal.call(f.activate);e=f.get(key);e.broker.authenticated=True
        e.running=True
        self.assertEqual(self.c.post('/api/fleet/'+key+'/disconnect',headers=self.h).status_code,400)
        e.running=False;oid=self.c.portal.call(e.journal.reserve,'DEMO',Settings(),60,'CALL')
        self.assertEqual(self.c.post('/api/fleet/'+key+'/disconnect',headers=self.h).status_code,400)
        self.c.portal.call(lambda:e.journal.update(oid,status='rejected'))
        self.assertEqual(self.c.post('/api/fleet/'+key+'/disconnect',headers=self.h).status_code,200)
        self.assertFalse(e.reconnect_needed);self.assertFalse(e.connected)


class BrowserErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_service_errors_are_actionable_but_unknown_details_are_not_reflected(self):
        from fastapi import HTTPException
        from app.browser_sessions import BrowserSessions
        j=Journal(':memory:');manager=BrowserSessions(j)
        client=AsyncMock()
        try:
            for detail in ['Feche um navegador antes de abrir outro. Limite de 2 sessões Chromium ativas nesta VPS.','SECRET-cookie-must-not-return']:
                client.request.return_value=httpx.Response(409,json={'detail':detail})
                with patch('app.browser_sessions.httpx.AsyncClient') as factory:
                    factory.return_value.__aenter__.return_value=client
                    with self.assertRaises(HTTPException) as caught:await manager.call('POST','/sessions/test',{})
                if detail.startswith('Feche'):self.assertEqual(caught.exception.detail,detail)
                else:self.assertNotIn('SECRET',caught.exception.detail)
        finally:j.db.close()
