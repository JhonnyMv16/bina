"""PAT/OAuth use simulated providers only: never send a real token/order."""
import base64
import hashlib
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient
from app.broker import BrokerError, Deriv
from app.deriv_auth import FLOW_COOKIE, OAuthInput, discover_accounts

ROWS=[{'account_id':'SAME_USER_DEMO','account_type':'demo','currency':'USD','balance':'10000','private':'not-for-browser'},
      {'account_id':'SAME_USER_REAL','account_type':'real','currency':'USD'}]
H={'X-Robot-Request':'1'}
PAT={'app_id':'pat-app','token':'test-pat-secret'}
OAUTH={'client_id':'oauth-app','redirect_uri':'https://testserver/deriv/callback'}


def provider(rows=ROWS, status=200):
    client=AsyncMock()
    client.get.return_value=httpx.Response(status,json={'data':rows,'private':'not-for-browser'})
    client.post.return_value=httpx.Response(200,json={'access_token':'test-oauth-secret','token_type':'Bearer','expires_in':3600})
    return client


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_oauth_otp_omits_app_header_and_still_checks_exact_mode(self):
        c=provider()
        c.post.return_value=httpx.Response(200,json={'data':{'url':'wss://api.derivws.com/trading/v1/options/ws/real?otp=test'}})
        with patch('app.broker.httpx.AsyncClient') as factory,patch('app.broker.connect',new=AsyncMock()) as ws:
            factory.return_value.__aenter__.return_value=c
            b=Deriv('oauth-app','secret','SAME_USER_DEMO','demo',auth_type='oauth',expires_at=time.time()+100)
            with self.assertRaises(BrokerError):await b.open()
            ws.assert_not_called()
            self.assertNotIn('Deriv-App-ID',c.post.call_args.kwargs['headers'])
            c.post.return_value=httpx.Response(200,json={'data':{'url':'wss://api.derivws.com/trading/v1/options/ws/demo?otp=test'}})
            b.balance=AsyncMock(return_value={});b.heartbeat=AsyncMock()
            await b.open();self.assertTrue(b.authenticated_demo)
            await b.close()

    async def test_scope_headers_and_allowlisted_response(self):
        c=provider()
        with patch('app.deriv_auth.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value=c
            result=await discover_accounts(PAT['token'],PAT['app_id'])
            self.assertEqual(c.get.call_args.kwargs['headers'],{'Authorization':'Bearer test-pat-secret','Deriv-App-ID':'pat-app'})
            self.assertEqual(result[0],{'account_id':'SAME_USER_DEMO','mode':'demo','currency':'USD'})
            await discover_accounts('oauth-secret',auth_type='oauth')
            self.assertNotIn('Deriv-App-ID',c.get.call_args.kwargs['headers'])
            self.assertFalse(factory.call_args.kwargs['follow_redirects'])

    async def test_ambiguous_mode_wrong_shape_duplicates_and_raw_errors_rejected(self):
        bad=[[{'account_id':'DOT123','currency':'USD'}],
             [{'account_id':'ROT123','account_type':'virtual'}],
             [ROWS[0],ROWS[0]], {'accounts':ROWS},
             [{'account_id':'../bad','account_type':'demo'}]]
        for rows in bad:
            c=provider(rows)
            with patch('app.deriv_auth.httpx.AsyncClient') as factory:
                factory.return_value.__aenter__.return_value=c
                with self.assertRaises(BrokerError):await discover_accounts('secret','app')
        c=provider(status=401)
        with patch('app.deriv_auth.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value=c
            with self.assertRaisesRegex(BrokerError,'permissão trade'):await discover_accounts('secret','app')

    async def test_expired_token_blocks_new_orders_but_keeps_contract_queries(self):
        b=Deriv('app','secret','id','demo',auth_type='oauth',expires_at=time.time()-1)
        b.authenticated=True;b.ws=object();b._request=AsyncMock(return_value={'proposal_open_contract':{}})
        with self.assertRaises(BrokerError):await b.buy('id',1)
        with self.assertRaises(BrokerError):await b.rpc({'proposal':1})
        self.assertEqual(await b.contract(123),{})
        self.assertEqual(b._request.await_count,1)
        with self.assertRaises(BrokerError):await Deriv('app','secret','id',auth_type='oauth',expires_at=0).open()

    def test_only_https_exact_callback_without_userinfo_or_query(self):
        for uri in ['http://example.com/deriv/callback','https://example.com/wrong','https://user:pass@example.com/deriv/callback','https://example.com/deriv/callback?code=x','https://example.com/deriv/callback#x']:
            with self.assertRaises(ValueError):OAuthInput(client_id='app',redirect_uri=uri)
        self.assertEqual(OAuthInput(**OAUTH).redirect_uri,OAUTH['redirect_uri'])


class LinkAPITests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main
        self.tmp=tempfile.TemporaryDirectory()
        self.patches=[patch.object(main,'DATA',Path(self.tmp.name)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'test-authorize-password-123','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock())]
        for p in self.patches:p.start()
        self.client=TestClient(main.app);self.client.__enter__()
        self.client.post('/api/auth/login',headers=H,json={'username':'admin','password':'test-authorize-password-123'})
        self.remote=provider()
        self.net=patch('app.deriv_auth.httpx.AsyncClient');factory=self.net.start()
        factory.return_value.__aenter__.return_value=self.remote

    def tearDown(self):
        self.net.stop();self.client.__exit__(None,None,None)
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()

    def begin(self):
        self.assertEqual(self.client.put('/api/deriv/oauth',headers=H,json=OAUTH).status_code,200)
        return self.start()

    def start(self):
        r=self.client.post('/api/deriv/oauth/start',headers=H)
        self.assertEqual(r.status_code,200,r.text)
        q=parse_qs(urlsplit(r.json()['url']).query)
        return q

    def callback(self,q,**kwargs):
        return self.client.get('/deriv/callback',params={'state':q['state'][0],'code':'one-time-test-code',**kwargs},follow_redirects=False)

    def select(self,mode='demo',aid='SAME_USER_DEMO',ticket=None):
        if ticket is None:ticket=self.client.get('/api/deriv/link').json()['ticket']
        return self.client.post('/api/deriv/select',headers=H,json={'mode':mode,'account_id':aid,'ticket':ticket})

    def test_pat_discovery_requires_explicit_selection_encrypts_and_keeps_engine_stopped(self):
        r=self.client.post('/api/deriv/pat',headers=H,json=PAT)
        self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn('secret',r.text);self.assertNotIn('private',r.text)
        self.assertFalse(self.client.get('/api/status').json()['configured'])
        self.assertEqual(self.select('real','SAME_USER_DEMO').status_code,400)
        self.assertEqual(self.select().status_code,200)
        self.assertEqual(self.select('real','SAME_USER_REAL').status_code,200)
        public=self.client.get('/api/accounts')
        self.assertNotIn('secret',public.text);self.assertNotIn('encrypted',public.text)
        e=self.main.app.state.engine
        self.assertFalse(e.running);self.assertFalse(e.connected)
        self.assertEqual(e.broker.token,PAT['token'])
        self.assertNotIn(PAT['token'],self.client.portal.call(lambda: str([dict(r) for r in e.journal.db.execute('SELECT value FROM integrations')])))
        self.assertEqual(self.client.portal.call(lambda:e.journal.integration('account_demo'))['auth_type'],'pat')
        self.assertEqual(self.select(ticket='wrong-ticket-xxxxxxxxxxxx').status_code,400)
        self.main.app.state.deriv_link.stages.clear()
        self.assertEqual(self.select(ticket=r.json()['ticket']).status_code,400)

    def test_oauth_pkce_cookie_single_use_exchange_and_persisted_expiry(self):
        q=self.begin()
        self.assertEqual(q['scope'],['trade']);self.assertEqual(q['code_challenge_method'],['S256'])
        self.assertEqual(q['redirect_uri'],[OAUTH['redirect_uri']])
        flow=self.main.app.state.deriv_link.flows[q['state'][0]]
        challenge=base64.urlsafe_b64encode(hashlib.sha256(flow['verifier'].encode()).digest()).decode().rstrip('=')
        self.assertEqual(q['code_challenge'],[challenge])
        # Simulate Strict main cookie withheld on the cross-site callback.
        from app.auth import COOKIE
        session=self.client.cookies.get(COOKIE);self.client.cookies.delete(COOKIE)
        r=self.callback(q)
        self.assertEqual(r.status_code,200)
        self.assertIn('/settings?deriv=authorized',r.text)
        self.assertNotIn('one-time-test-code',r.text)
        self.assertEqual(r.headers['referrer-policy'],'no-referrer')
        self.client.cookies.set(COOKIE,session)
        body=self.remote.post.call_args.kwargs['data']
        self.assertEqual(body['code_verifier'],flow['verifier']);self.assertEqual(body['grant_type'],'authorization_code')
        self.assertNotIn('Deriv-App-ID',self.remote.get.call_args.kwargs['headers'])
        data=self.client.get('/api/deriv/link')
        self.assertNotIn('secret',data.text);self.assertNotIn('verifier',data.text)
        self.assertEqual(self.select().status_code,200)
        b=self.main.app.state.engine.broker
        self.assertEqual(b.auth_type,'oauth');self.assertGreater(b.expires_at,time.time()+3500)
        restored=self.client.portal.call(lambda:self.main.make_broker(self.main.app.state.engine.journal,self.main.app.state.vault,'demo'))
        self.assertEqual(restored.token,'test-oauth-secret');self.assertEqual(restored.expires_at,b.expires_at)
        self.assertFalse(restored.authenticated)
        self.assertIn('/settings?deriv=failed',self.callback(q).text)
        self.assertEqual(self.remote.post.await_count,1)
        # Manual blank PAT must not silently convert an OAuth token into PAT credentials.
        self.assertEqual(self.client.put('/api/accounts/demo',headers=H,json={'app_id':'oauth-app','account_id':'SAME_USER_DEMO','token':''}).status_code,400)

    def test_wrong_browser_state_expiry_denial_and_revoked_admin_never_exchange(self):
        q=self.begin();cookie=self.client.cookies.get(FLOW_COOKIE)
        self.client.cookies.delete(FLOW_COOKIE)
        self.assertIn('failed',self.callback(q).text)
        self.assertEqual(self.remote.post.await_count,0)
        self.client.cookies.set(FLOW_COOKIE,cookie)
        self.assertIn('failed',self.callback({'state':['unknown']}).text)
        q=self.start();self.main.app.state.deriv_link.flows[q['state'][0]]['deadline']=0
        self.assertIn('failed',self.callback(q).text)
        q=self.start()
        self.assertIn('failed',self.callback(q,error='access_denied',error_description='secret-provider-message').text)
        self.assertNotIn('secret-provider-message',self.client.get('/api/deriv/link').text)
        q=self.start();self.client.post('/api/auth/logout',headers=H)
        self.assertIn('failed',self.callback(q).text)
        self.assertEqual(self.remote.post.await_count,0)

    def test_privilege_csrf_session_binding_and_host_validation(self):
        self.assertEqual(self.client.post('/api/deriv/pat',json=PAT).status_code,403)
        staged=self.client.post('/api/deriv/pat',headers=H,json=PAT).json()
        self.client.post('/api/auth/login',headers=H,json={'username':'admin','password':'test-authorize-password-123'})
        self.assertEqual(self.select(ticket=staged['ticket']).status_code,400)
        self.assertEqual(self.client.get('/api/deriv/link').json()['accounts'],[])
        self.client.put('/api/deriv/oauth',headers=H,json={**OAUTH,'redirect_uri':'https://another.example/deriv/callback'})
        self.assertEqual(self.client.post('/api/deriv/oauth/start',headers=H).status_code,400)
        self.client.post('/api/users',headers=H,json={'username':'operator','password':'test-operator-password-123','role':'operator'})
        self.client.post('/api/auth/login',headers=H,json={'username':'operator','password':'test-operator-password-123'})
        for path,method,body in [('/api/deriv/link','get',None),('/api/deriv/pat','post',PAT),('/api/deriv/oauth','put',OAUTH),('/api/deriv/oauth/start','post',{}),('/api/deriv/select','post',{'ticket':staged['ticket'],'mode':'demo','account_id':'SAME_USER_DEMO'})]:
            self.assertEqual(getattr(self.client,method)(path,headers=H,**({'json':body} if body is not None else {})).status_code,403)

    def test_active_engine_blocks_and_pending_allows_only_verified_same_account_renewal(self):
        e=self.main.app.state.engine
        self.client.post('/api/deriv/pat',headers=H,json=PAT)
        self.assertEqual(self.select().status_code,200)
        e.running=True
        self.assertEqual(self.client.post('/api/deriv/pat',headers=H,json=PAT).status_code,200)
        self.assertEqual(self.select().status_code,400)
        e.running=False;e.evaluating=True
        self.assertEqual(self.select().status_code,400)
        e.evaluating=False
        from app.core import Settings
        self.client.portal.call(lambda:e.journal.reserve('SAME_USER_DEMO',Settings(),100,'CALL'))
        self.assertEqual(self.client.post('/api/deriv/pat',headers=H,json={**PAT,'token':'renewed-test-secret'}).status_code,200)
        self.assertEqual(self.select('real','SAME_USER_REAL').status_code,200)
        self.assertEqual(e.broker.account,'SAME_USER_DEMO')
        self.assertEqual(self.select().status_code,200)
        self.assertEqual(e.broker.token,'renewed-test-secret')
        self.assertEqual(self.client.get('/api/status').json()['unresolved'],1);self.assertFalse(e.running)
        self.client.post('/api/deriv/pat',headers=H,json={**PAT,'app_id':'different-app'})
        self.assertEqual(self.select().status_code,400)

    def test_provider_failure_and_bad_expiry_never_replace_saved_credentials(self):
        self.client.post('/api/deriv/pat',headers=H,json=PAT);self.select()
        for response in [httpx.Response(401,json={'access_token':'secret-failure'}),httpx.Response(200,json={'access_token':'secret-failure','token_type':'Bearer','expires_in':0})]:
            q=self.begin();self.remote.post.return_value=response
            self.assertIn('failed',self.callback(q).text)
            self.assertNotIn('secret-failure',self.client.get('/api/deriv/link').text)
            self.assertEqual(self.main.app.state.engine.broker.token,PAT['token'])

    def test_expired_oauth_rejects_engine_start(self):
        q=self.begin();self.callback(q);self.assertEqual(self.select().status_code,200)
        e=self.main.app.state.engine;e.broker.authenticated=True;e.broker.expires_at=time.time()-1
        r=self.client.post('/api/start',headers=H,json={'confirm_real':False})
        self.assertEqual(r.status_code,400);self.assertIn('OAuth expirada',r.text)
        self.assertFalse(e.running)
        self.assertTrue(self.client.get('/api/status').json()['auth_expired'])
        from app.core import Settings
        self.client.portal.call(lambda:e.journal.reserve('SAME_USER_DEMO',Settings(),100,'CALL'))
        q=self.start();self.callback(q)
        self.assertEqual(self.select().status_code,200)
        self.assertFalse(e.broker.auth_expired);self.assertFalse(e.running)
        self.assertEqual(self.client.get('/api/status').json()['unresolved'],1)
