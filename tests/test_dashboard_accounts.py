"""Regression coverage: dashboard/database is the only source of Deriv credentials."""
import asyncio
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from fastapi.testclient import TestClient

ROOT=Path(__file__).resolve().parents[1]
LEGACY={'DERIV_APP_ID':'legacy-app','DERIV_TOKEN':'legacy-token-not-real','DERIV_ACCOUNT_ID':'OLD123'}


class InstallerTests(unittest.TestCase):
    def test_installer_does_not_request_or_store_broker_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            script=Path(d)/'configure.py';shutil.copyfile(ROOT/'configure.py',script)
            r=subprocess.run([sys.executable,str(script)],input='',text=True,capture_output=True,timeout=10)
            self.assertEqual(r.returncode,0)
            content=(Path(d)/'.env').read_text()
            self.assertIn('ADMIN_PASSWORD=',content)
            self.assertNotIn('DERIV_',content)
            self.assertIn('Contas e segurança',r.stdout)
            self.assertEqual((Path(d)/'.env').stat().st_mode & 0o777,0o600)

    def test_existing_environment_file_is_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            script=Path(d)/'configure.py';shutil.copyfile(ROOT/'configure.py',script)
            path=Path(d)/'.env';previous='ADMIN_USER=existing\nDERIV_APP_ID=existing-app\n';path.write_text(previous)
            r=subprocess.run([sys.executable,str(script)],input='',text=True,capture_output=True,timeout=10)
            self.assertNotEqual(r.returncode,0)
            self.assertEqual(path.read_text(),previous)


class DashboardAccountTests(unittest.TestCase):
    def test_legacy_pending_orders_allow_restoring_only_the_same_account(self):
        import app.main as main
        from app.core import Journal,Settings
        headers={'X-Robot-Request':'1'}
        with tempfile.TemporaryDirectory() as d,patch.object(main,'DATA',Path(d)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'restore-test-password-123','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock()):
            j=Journal(str(Path(d)/'robot.sqlite3'))
            j.reserve('DOT123',Settings(),100,'CALL');j.db.close()
            with TestClient(main.app) as c:
                c.post('/api/auth/login',headers=headers,json={'username':'admin','password':'restore-test-password-123'})
                data={'app_id':'new-app','account_id':'DIFFERENT','token':'restore-test-only'}
                self.assertEqual(c.put('/api/accounts/demo',headers=headers,json=data).status_code,400)
                data['account_id']='DOT123'
                self.assertEqual(c.put('/api/accounts/demo',headers=headers,json=data).status_code,200)
                self.assertEqual(c.get('/api/status').json()['unresolved'],1)
                self.assertFalse(c.get('/api/status').json()['running'])
                self.assertEqual(c.put('/api/accounts/demo',headers=headers,json=data).status_code,400)

    def test_dashboard_save_edit_and_restart_preserve_both_accounts(self):
        import app.main as main
        password='dashboard-test-password-123'
        headers={'X-Robot-Request':'1'}
        values={**LEGACY,'ADMIN_USER':'admin','ADMIN_PASSWORD':password,'COOKIE_SECURE':'false'}
        with tempfile.TemporaryDirectory() as d,patch.object(main,'DATA',Path(d)),patch.dict(os.environ,values),patch('app.main.Engine.run',new=AsyncMock()):
            def login(client):
                self.assertEqual(client.post('/api/auth/login',headers=headers,json={'username':'admin','password':password}).status_code,200)
            with TestClient(main.app) as c:
                login(c)
                # Even legacy environment values must not silently configure a trading account.
                self.assertFalse(c.get('/api/status').json()['configured'])
                self.assertEqual(c.get('/api/accounts').json()['demo'],{'token_configured':False})
                error=c.post('/api/connect',headers=headers)
                self.assertEqual(error.status_code,400)
                self.assertIn('dashboard',error.json()['detail'])
                self.assertNotIn('DERIV_',error.text)
                for mode,aid in [('demo','DOT123'),('real','ROT123')]:
                    body={'app_id':'app-original','account_id':aid,'token':'saved-'+mode+'-test-only'}
                    self.assertEqual(c.put('/api/accounts/'+mode,headers=headers,json=body).status_code,200)
                    # Updating App ID is a dashboard operation, with a matching PAT.
                    body.update(app_id='app-edited-'+mode,token='edited-'+mode+'-test-only')
                    self.assertEqual(c.put('/api/accounts/'+mode,headers=headers,json=body).status_code,200)
                    body['token']=''
                    self.assertEqual(c.put('/api/accounts/'+mode,headers=headers,json=body).status_code,200)
                public=c.get('/api/accounts')
                self.assertNotIn('test-only',public.text)
                self.assertEqual(public.json()['demo']['app_id'],'app-edited-demo')
                self.assertEqual(public.json()['real']['app_id'],'app-edited-real')
                self.assertEqual(c.post('/api/mode',headers=headers,json={'mode':'real'}).status_code,200)
                self.assertEqual(main.app.state.engine.broker.token,'edited-real-test-only')
            # Same disk state, new process lifecycle, no import/override from .env.
            with TestClient(main.app) as c:
                login(c)
                self.assertEqual(c.get('/api/status').json()['mode'],'real')
                self.assertEqual(main.app.state.engine.broker.app_id,'app-edited-real')
                self.assertEqual(main.app.state.engine.broker.token,'edited-real-test-only')
                self.assertFalse(c.get('/api/status').json()['running'])
                self.assertEqual(c.post('/api/mode',headers=headers,json={'mode':'demo'}).status_code,200)
                self.assertEqual(main.app.state.engine.broker.app_id,'app-edited-demo')
                self.assertEqual(main.app.state.engine.broker.token,'edited-demo-test-only')


class UtilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_terminal_utility_ignores_environment_credentials(self):
        import tools as cli
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{**LEGACY,'DATA_DIR':d}),patch.object(sys,'argv',['tools.py','accounts']),patch('tools.httpx.AsyncClient') as client:
            with self.assertRaisesRegex(SystemExit,'dashboard'):
                await cli.main()
            client.assert_not_called()
