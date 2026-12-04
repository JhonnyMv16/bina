import asyncio
import json
import sqlite3
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
from fastapi.testclient import TestClient
from app.auth import Auth,hash_password,verify_password,COOKIE
from app.broker import account_url,BrokerError
from app.core import Journal,Settings
from app.engine import Engine
from app.operations import OperationPlan
from app.strategies import BUILTIN
from app.integrations import Telegram,TelegramInput,Vault


class AuthTests(unittest.TestCase):
    def test_hash_salted_and_sessions_expire_password_change(self):
        encoded=hash_password('a-long-test-password-123')
        self.assertNotEqual(encoded,hash_password('a-long-test-password-123'))
        self.assertTrue(verify_password('a-long-test-password-123',encoded))
        self.assertFalse(verify_password('wrong',encoded))
        j=Journal(':memory:')
        with patch.dict(os.environ,{'ADMIN_PASSWORD':'a-long-test-password-123'}):a=Auth(j)
        token=a.login('admin','a-long-test-password-123','127.0.0.1')
        self.assertNotEqual(j.db.execute('SELECT token_hash FROM sessions').fetchone()[0],token)
        u=a.user(token);self.assertEqual(u['username'],'admin')
        a.password(u['id'],'a-long-test-password-123','new-long-test-password-123')
        self.assertIsNone(a.user(token))
        token=a.login('admin','new-long-test-password-123','127.0.0.1')
        with patch('app.auth.time.time',return_value=time.time()+43201):self.assertIsNone(a.user(token))
        j.db.close()

    def test_rate_limit_persists(self):
        j=Journal(':memory:')
        with patch.dict(os.environ,{'ADMIN_PASSWORD':'a-long-test-password-123'}):a=Auth(j)
        for _ in range(5):
            with self.assertRaises(ValueError):a.login('admin','wrong','ip1')
        with self.assertRaisesRegex(ValueError,'Muitas tentativas'):a.login('admin','a-long-test-password-123','ip1')
        self.assertIsNotNone(a.login('admin','a-long-test-password-123','ip2'))
        j.db.close()


class AnalyticsTests(unittest.TestCase):
    def test_separation_ties_ranking_and_currency(self):
        j=Journal(':memory:');j.mode='demo';j.account='D';j.currency='USD'
        for i in range(24):
            oid=j.reserve('D',Settings(),i,'CALL');j.update(oid,status='settled',profit=0 if i==0 else -1 if i==1 else .8,settled=time.time())
        a=j.analytics();self.assertEqual(a['trades'],24);self.assertEqual(a['ties'],1);self.assertEqual(a['losses'],1)
        self.assertAlmostEqual(a['pnl'],16.6);self.assertAlmostEqual(a['returned'],40.6)
        self.assertIsNotNone(a['best_hour'])
        j.mode='real';j.account='R';j.currency='EUR'
        oid=j.reserve('R',Settings(),100,'PUT');j.update(oid,status='settled',profit=-1,settled=time.time())
        self.assertEqual(j.analytics()['trades'],1);self.assertEqual(j.metrics()['wins'],0)
        self.assertIsNone(j.analytics()['best_hour']);self.assertEqual(j.analytics()['currency'],'EUR')
        j.mode='demo';j.account='D';j.currency='USD';self.assertEqual(j.analytics()['trades'],24)
        j.db.close()

    def test_mode_settings_independent(self):
        j=Journal(':memory:');j.save_config(Settings(stake=2));j.mode='real'
        self.assertEqual(j.config().stake,1);j.save_config(Settings(stake=3));j.mode='demo';self.assertEqual(j.config().stake,2);j.db.close()

    def test_account_url_requires_exact_mode(self):
        url='wss://api.derivws.com/trading/v1/options/ws/real?otp=x'
        self.assertEqual(account_url(url,'real'),url)
        with self.assertRaises(BrokerError):account_url(url,'demo')
        with self.assertRaises(BrokerError):account_url(url.replace('api.derivws.com','other.example'),'real')


class TelegramTests(unittest.IsolatedAsyncioTestCase):
    async def test_encryption_dedup_and_retry(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(':memory:');v=Vault(Path(d));t=Telegram(j,v)
            token='123456:'+('a'*30)
            t.save(TelegramInput(enabled=True,chat_id='1234',token=token))
            raw=j.db.execute("SELECT value FROM integrations WHERE name='telegram'").fetchone()[0]
            self.assertNotIn(token,raw);self.assertNotIn('token_encrypted',t.public())
            t.emit('entries','Entrada','one');t.emit('entries','Entrada','one');self.assertEqual(t.public()['queue'],1)
            t._send=AsyncMock(side_effect=ValueError('simulated outage'))
            await t.deliver_one();row=j.db.execute('SELECT * FROM notifications').fetchone();self.assertEqual(row['attempts'],1);self.assertEqual(row['status'],'queued')
            j.db.execute('UPDATE notifications SET retry_at=0');j.db.commit();t._send=AsyncMock()
            await t.deliver_one();self.assertEqual(j.db.execute('SELECT status FROM notifications').fetchone()[0],'sent')
            self.assertEqual(Vault(Path(d)).decrypt(t.config()['token_encrypted']),token)
            j.db.close()

    async def test_disabled_category_and_destination_changes(self):
        with tempfile.TemporaryDirectory() as d:
            j=Journal(':memory:');t=Telegram(j,Vault(Path(d)))
            t.save(TelegramInput(enabled=True,chat_id='1234',token='123456:'+('a'*30),entries=False))
            t.emit('entries','entry');self.assertEqual(t.public()['queue'],0)
            t.emit('connection','lost');self.assertEqual(t.public()['queue'],1)
            t.save(TelegramInput(enabled=True,chat_id='5678'))
            self.assertEqual(t.public()['queue'],0)
            t._send=AsyncMock();await t.deliver_one();t._send.assert_not_awaited();j.db.close()

    async def test_real_start_requires_confirmation(self):
        from test_robot import FakeBroker
        j=Journal(':memory:');b=FakeBroker();b.mode='real';e=Engine(j,b)
        e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=BUILTIN)]))
        with self.assertRaisesRegex(ValueError,'Confirme'):await e.start()
        await e.start(confirm_real=True);self.assertTrue(e.running);j.db.close()


class ApiV2Tests(unittest.TestCase):
    def test_login_accounts_real_guard_telegram_and_logout(self):
        import app.main as main
        with tempfile.TemporaryDirectory() as d,patch.object(main,'DATA',Path(d)),patch.dict(os.environ,{'ADMIN_PASSWORD':'test-password-long-123','COOKIE_SECURE':'false','DERIV_APP_ID':'','DERIV_TOKEN':''}),patch('app.main.Engine.run',new=AsyncMock()):
            with TestClient(main.app) as c:
                headers={'X-Robot-Request':'1'}
                self.assertEqual(c.get('/').url.path,'/login')
                self.assertEqual(c.post('/api/auth/login',headers=headers,json={'username':'admin','password':'wrong'}).status_code,401)
                r=c.post('/api/auth/login',headers=headers,json={'username':'admin','password':'test-password-long-123'})
                self.assertEqual(r.status_code,200);self.assertIn('httponly',r.headers['set-cookie'].lower());self.assertIn('samesite=strict',r.headers['set-cookie'].lower())
                self.assertEqual(c.get('/settings').status_code,200)
                for mode,aid in [('demo','DOT123'),('real','ROT123')]:
                    self.assertEqual(c.put('/api/accounts/'+mode,headers=headers,json={'app_id':'new-app','account_id':aid,'token':'fake-token-no-real-account'}).status_code,200)
                self.assertNotIn('fake-token',c.get('/api/accounts').text)
                self.assertEqual(c.post('/api/mode',headers=headers,json={'mode':'real'}).status_code,200)
                self.assertEqual(c.get('/api/status').json()['mode'],'real')
                self.assertFalse(c.get('/api/status').json()['running'])
                # Simulate an authenticated server-side real session; do not connect or buy.
                main.app.state.engine.broker.authenticated=True
                main.app.state.engine.broker.rpc=AsyncMock(side_effect=lambda payload:{'active_symbols':[{'underlying_symbol':'frxEURUSD','is_trading_suspended':0}]} if 'active_symbols' in payload else {'contracts_for':{'available':[{'contract_type':t,'min_contract_duration':'1m','max_contract_duration':'1d'} for t in ('CALL','PUT')]}})
                self.assertEqual(c.put('/api/operations?mode=real&account=ROT123',headers=headers,json={'assets':[{'symbol':'frxEURUSD','strategy_id':BUILTIN}]}).status_code,200)
                self.assertEqual(c.post('/api/start',headers=headers,json={}).status_code,400)
                self.assertEqual(c.post('/api/start',headers=headers,json={'confirm_real':True}).status_code,200)
                self.assertEqual(main.app.state.engine.broker.rpc.await_count,2)
                self.assertEqual(c.post('/api/mode',headers=headers,json={'mode':'demo'}).status_code,400)
                self.assertEqual(c.post('/api/stop',headers=headers).status_code,200)
                self.assertEqual(c.post('/api/mode',headers=headers,json={'mode':'demo'}).status_code,200)
                payload={'enabled':True,'chat_id':'1234','token':'123456:'+('a'*30)}
                self.assertEqual(c.put('/api/telegram',headers=headers,json=payload).status_code,200)
                self.assertNotIn(payload['token'],c.get('/api/telegram').text)
                self.assertEqual(c.get('/api/analytics').json()['trades'],0)
                self.assertIn('text/csv',c.get('/api/export').headers['content-type'])
                self.assertEqual(c.post('/api/auth/logout',headers=headers).status_code,200)
                self.assertEqual(c.get('/api/status').status_code,401)
                with sqlite3.connect(Path(d)/'robot.sqlite3') as db:
                    stored=db.execute('SELECT password_hash FROM users').fetchone()[0]
                self.assertNotIn('test-password-long-123',stored)
