"""User management authorization, migration and credential lifecycle tests. No external services."""
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from fastapi.testclient import TestClient
from app.auth import Auth,COOKIE,hash_password,verify_password
from app.core import Journal

ADMIN_PASSWORD='admin-password-for-tests-123'
OP_PASSWORD='operator-password-test-123'
NEW_PASSWORD='replacement-password-test-123'
HEADERS={'X-Robot-Request':'1'}


class UserMigrationTests(unittest.TestCase):
    def test_legacy_user_password_and_session_are_preserved(self):
        j=Journal(':memory:')
        j.db.executescript('CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,created REAL NOT NULL); CREATE TABLE sessions(token_hash TEXT PRIMARY KEY,user_id INTEGER NOT NULL,expires REAL NOT NULL);')
        encoded=hash_password(ADMIN_PASSWORD)
        j.db.execute('INSERT INTO users VALUES(7,?,?,?)',('legacy',encoded,time.time()))
        j.db.execute('INSERT INTO sessions VALUES(?,?,?)',(Auth.digest('legacy-session'),7,time.time()+60));j.db.commit()
        with patch.dict(os.environ,{'ADMIN_PASSWORD':'must-not-overwrite-existing-password'}):auth=Auth(j)
        self.assertEqual(auth.user('legacy-session'),{'id':7,'username':'legacy','role':'admin'})
        self.assertEqual(auth.users()[0]['active'],1)
        self.assertEqual(j.db.execute('SELECT password_hash FROM users').fetchone()[0],encoded)
        self.assertTrue(verify_password(ADMIN_PASSWORD,encoded))
        self.assertEqual(len(auth.users()),1)
        # Migration is repeatable and does not reseed an existing database.
        Auth(j);self.assertEqual(len(auth.users()),1);j.db.close()

    def test_last_active_administrator_is_protected(self):
        j=Journal(':memory:')
        with patch.dict(os.environ,{'ADMIN_PASSWORD':ADMIN_PASSWORD}):auth=Auth(j)
        uid=auth.users()[0]['id']
        with self.assertRaisesRegex(ValueError,'pelo menos um'):auth.update_user(uid,'operator',True,999)
        with self.assertRaisesRegex(ValueError,'pelo menos um'):auth.update_user(uid,'admin',False,999)
        self.assertEqual(auth.users()[0]['active'],1);j.db.close()


class UserApiTests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.data=patch.object(main,'DATA',self.root);self.env=patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':ADMIN_PASSWORD,'COOKIE_SECURE':'false'})
        self.worker=patch('app.main.Engine.run',new=AsyncMock())
        self.data.start();self.env.start();self.worker.start()
        self.client=TestClient(main.app);self.client.__enter__()
        self.login('admin',ADMIN_PASSWORD)
        self.admin=self.client.get('/api/auth/me').json()

    def tearDown(self):
        self.client.__exit__(None,None,None);self.worker.stop();self.env.stop();self.data.stop();self.tmp.cleanup()

    def login(self,username,password):
        r=self.client.post('/api/auth/login',headers=HEADERS,json={'username':username,'password':password})
        self.assertEqual(r.status_code,200,r.text)
        return self.client.cookies.get(COOKIE)

    def create(self,username='operator',role='operator'):
        r=self.client.post('/api/users',headers=HEADERS,json={'username':username,'password':OP_PASSWORD,'role':role})
        self.assertEqual(r.status_code,201,r.text);return r.json()

    def test_create_list_and_duplicate_validation(self):
        user=self.create()
        self.assertEqual(user['role'],'operator');self.assertEqual(user['active'],1)
        users=self.client.get('/api/users')
        self.assertEqual(users.status_code,200);self.assertEqual(len(users.json()),2)
        for forbidden in [OP_PASSWORD,ADMIN_PASSWORD,'password_hash','scrypt$']:
            self.assertNotIn(forbidden,users.text)
        self.assertEqual(self.client.post('/api/users',headers=HEADERS,json={'username':'OPERATOR','password':OP_PASSWORD}).status_code,400)
        self.assertEqual(self.client.post('/api/users',headers=HEADERS,json={'username':"user';--",'password':OP_PASSWORD}).status_code,422)
        self.assertEqual(self.client.post('/api/users',headers=HEADERS,json={'username':'other','password':'short'}).status_code,422)
        self.assertEqual(self.client.post('/api/users',headers=HEADERS,json={'username':'other','password':OP_PASSWORD,'role':'superadmin'}).status_code,422)
        with sqlite3.connect(self.root/'robot.sqlite3') as db:
            encoded=db.execute('SELECT password_hash FROM users WHERE id=?',(user['id'],)).fetchone()[0]
            self.assertNotEqual(encoded,OP_PASSWORD);self.assertTrue(verify_password(OP_PASSWORD,encoded))

    def test_operator_cannot_manage_users_or_integrations(self):
        self.create();self.login('operator',OP_PASSWORD)
        self.assertEqual(self.client.get('/api/auth/me').json()['role'],'operator')
        self.assertEqual(self.client.get('/api/status').status_code,200)
        self.assertEqual(self.client.get('/users').status_code,200)
        self.assertEqual(self.client.get('/settings').url.path,'/profile')
        self.assertEqual(self.client.get('/telegram').url.path,'/profile')
        for path in ['/api/users','/api/accounts','/api/telegram']:
            self.assertEqual(self.client.get(path).status_code,403,path)
        denied=[('post','/api/users',{'username':'attacker','password':OP_PASSWORD,'role':'admin'}),
          ('put',f"/api/users/{self.admin['id']}",{'role':'operator','active':False}),
          ('put',f"/api/users/{self.admin['id']}/password",{'new_password':NEW_PASSWORD}),
          ('put','/api/accounts/demo',{'app_id':'app','account_id':'DOT123','token':'fake'}),
          ('put','/api/settings',{}),('put','/api/telegram',{}),('post','/api/telegram/test',{})]
        for method,path,body in denied:
            self.assertEqual(getattr(self.client,method)(path,headers=HEADERS,json=body).status_code,403,path)
        self.assertEqual(self.client.post('/api/stop',headers=HEADERS).status_code,200)

    def test_each_user_changes_only_own_password(self):
        self.create();token=self.login('operator',OP_PASSWORD)
        bad=self.client.put('/api/auth/password',headers=HEADERS,json={'current_password':'wrong','new_password':NEW_PASSWORD})
        self.assertEqual(bad.status_code,400)
        result=self.client.put('/api/auth/password',headers=HEADERS,json={'current_password':OP_PASSWORD,'new_password':NEW_PASSWORD})
        self.assertEqual(result.status_code,200)
        self.assertEqual(self.client.get('/api/auth/me',headers={'Cookie':f'{COOKIE}={token}'}).status_code,401)
        self.assertEqual(self.client.post('/api/auth/login',headers=HEADERS,json={'username':'operator','password':OP_PASSWORD}).status_code,401)
        self.login('operator',NEW_PASSWORD)
        self.login('admin',ADMIN_PASSWORD)
        self.assertEqual(self.client.get('/api/auth/me').json()['role'],'admin')

    def test_admin_reset_revokes_target_sessions_preserves_admin(self):
        user=self.create();op_token=self.login('operator',OP_PASSWORD)
        self.login('admin',ADMIN_PASSWORD)
        r=self.client.put(f"/api/users/{user['id']}/password",headers=HEADERS,json={'new_password':NEW_PASSWORD})
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.client.get('/api/auth/me').status_code,200)
        self.assertEqual(self.client.get('/api/auth/me',headers={'Cookie':f'{COOKIE}={op_token}'}).status_code,401)
        self.assertEqual(self.client.post('/api/auth/login',headers=HEADERS,json={'username':'operator','password':OP_PASSWORD}).status_code,401)
        self.login('operator',NEW_PASSWORD)

    def test_disable_reactivate_and_role_change_revoke_access(self):
        user=self.create();token=self.login('operator',OP_PASSWORD);self.login('admin',ADMIN_PASSWORD)
        r=self.client.put(f"/api/users/{user['id']}",headers=HEADERS,json={'role':'operator','active':False})
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.client.get('/api/auth/me',headers={'Cookie':f'{COOKIE}={token}'}).status_code,401)
        self.assertEqual(self.client.post('/api/auth/login',headers=HEADERS,json={'username':'operator','password':OP_PASSWORD}).status_code,401)
        self.assertEqual(self.client.put(f"/api/users/{user['id']}",headers=HEADERS,json={'role':'operator','active':True}).status_code,200)
        token=self.login('operator',OP_PASSWORD);self.login('admin',ADMIN_PASSWORD)
        self.assertEqual(self.client.put(f"/api/users/{user['id']}",headers=HEADERS,json={'role':'admin','active':True}).status_code,200)
        self.assertEqual(self.client.get('/api/auth/me',headers={'Cookie':f'{COOKIE}={token}'}).status_code,401)
        self.login('operator',OP_PASSWORD)
        self.assertEqual(self.client.get('/api/users').status_code,200)

    def test_self_lockout_missing_user_and_csrf(self):
        path=f"/api/users/{self.admin['id']}"
        self.assertEqual(self.client.put(path,headers=HEADERS,json={'role':'admin','active':False}).status_code,400)
        self.assertEqual(self.client.put(path,headers=HEADERS,json={'role':'operator','active':True}).status_code,400)
        self.assertEqual(self.client.put(path+'/password',headers=HEADERS,json={'new_password':NEW_PASSWORD}).status_code,400)
        self.assertEqual(self.client.put('/api/users/99999/password',headers=HEADERS,json={'new_password':NEW_PASSWORD}).status_code,404)
        self.assertEqual(self.client.put('/api/users/99999',headers=HEADERS,json={'role':'operator','active':True}).status_code,404)
        self.assertEqual(self.client.post('/api/users',json={'username':'test','password':OP_PASSWORD}).status_code,403)
        self.client.post('/api/auth/logout',headers=HEADERS)
        self.assertEqual(self.client.get('/api/users').status_code,401)
        self.assertEqual(self.client.post('/api/users',headers=HEADERS,json={'username':'test','password':OP_PASSWORD}).status_code,401)

    def test_management_page_contains_forms_and_unique_ids(self):
        from html.parser import HTMLParser
        class Collector(HTMLParser):
            def __init__(self):super().__init__();self.ids=[]
            def handle_starttag(self,tag,attrs):self.ids.extend(v for k,v in attrs if k=='id')
        text=self.client.get('/users').text;p=Collector();p.feed(text)
        self.assertEqual(len(p.ids),len(set(p.ids)))
        for name in ['createUserForm','resetUserForm','userRows','usersPage']:
            self.assertIn(name,p.ids)
        self.assertNotIn(ADMIN_PASSWORD,text)
        self.assertNotIn('id="passwordForm"',text)
        self.assertIn('id="passwordForm"',self.client.get('/profile').text)
        self.assertIn('id="limitsFields"',self.client.get('/limits').text)

    def test_pages_render_only_the_requested_area_with_active_navigation(self):
        from app.pages import PAGES
        from html.parser import HTMLParser
        class Page(HTMLParser):
            def __init__(self):super().__init__();self.ids=[];self.areas=[];self.current=[]
            def handle_starttag(self,tag,attrs):
                attrs=dict(attrs)
                if 'id' in attrs:self.ids.append(attrs['id'])
                if 'data-page' in attrs:self.areas.append(attrs['data-page'])
                if tag=='a' and attrs.get('aria-current')=='page' and 'data-nav' in attrs:self.current.append(attrs['href'])
        for path,name,title,_,_,_ in PAGES:
            with self.subTest(path=path):
                response=self.client.get(path)
                self.assertEqual(response.status_code,200)
                parsed=Page();parsed.feed(response.text)
                self.assertEqual(parsed.areas,[name])
                self.assertEqual(parsed.current,['/strategies' if path=='/consensus' else path])
                self.assertEqual(len(parsed.ids),len(set(parsed.ids)))
                self.assertIn(f'<title>{title} · BINA</title>',response.text)
                self.assertNotIn('{{',response.text)
                self.assertNotIn('href="/#',response.text)
        dashboard=self.client.get('/').text
        for forbidden in ['id="settings"','id="backtest"','id="trades"','id="logs"','id="hourGrid"','id="passwordForm"']:
            self.assertNotIn(forbidden,dashboard)
        self.assertIn('href="/api/export"',self.client.get('/history').text)

    def test_page_access_requires_login_and_respects_role(self):
        from app.pages import PAGES
        self.create();self.login('operator',OP_PASSWORD)
        for path,name,_,_,restricted,_ in PAGES:
            with self.subTest(path=path):
                response=self.client.get(path,follow_redirects=False)
                if restricted:
                    self.assertEqual(response.status_code,303)
                    self.assertEqual(response.headers['location'],'/profile')
                else:
                    self.assertEqual(response.status_code,200)
                    self.assertIn(f'data-page="{name}"',response.text)
                    for url in ['/users','/settings','/telegram']:
                        self.assertNotIn(f'data-nav="{url}"',response.text)
        self.client.post('/api/auth/logout',headers=HEADERS)
        for path,*_ in PAGES:
            response=self.client.get(path,follow_redirects=False)
            self.assertEqual(response.status_code,303)
            self.assertEqual(response.headers['location'],'/login')
