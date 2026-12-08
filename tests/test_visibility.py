"""Visibility is a library preference, never a strategy or execution mutation."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app.core import Journal,Settings
from app.strategies import StrategyStore,Strategy,BUILTIN,AI_ID
from app.consensus import ConsensusInput,ConsensusStrategy
from app.operations import OperationStore,OperationPlan
from app.engine import Engine
from test_robot import FakeBroker,NOW
import test_broker_modularity as broker_tests

BASE=Path('app/strategy_examples/estrategia_base.json')


class VisibilityStoreTests(unittest.TestCase):
    def setUp(self):
        self.j=Journal(':memory:');self.store=StrategyStore(self.j);self.ops=OperationStore(self.j,self.store)
        self.item=self.store.add(BASE.read_bytes())
    def tearDown(self):self.j.db.close()
    def test_all_formats_default_visible_and_hiding_does_not_change_source_or_sha(self):
        self.assertTrue(all(not i['hidden'] for i in self.store.list()))
        for identifier in (BUILTIN,AI_ID,self.item['id']):
            before=self.store.metadata(identifier,Settings());after=self.store.set_hidden(identifier,True)
            self.assertTrue(after['hidden']);self.assertEqual(before['sha256'],after['sha256'])
            self.assertFalse(self.store.set_hidden(identifier,False)['hidden'])
    def test_hidden_cannot_be_newly_bound_but_existing_binding_can_be_edited(self):
        self.ops.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=self.item['id'])]))
        self.store.set_hidden(self.item['id'],True)
        self.ops.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=self.item['id'],stake=2)]))
        self.assertEqual(self.ops.asset('frxEURUSD').stake,2)
        with self.assertRaisesRegex(ValueError,'Mostrar nas operações'):
            self.ops.save(OperationPlan(assets=[dict(symbol='frxGBPUSD',strategy_id=self.item['id'])]))
        self.assertEqual(self.ops.asset('frxEURUSD').stake,2)
        self.store.set_hidden(self.item['id'],False)
        self.ops.save(OperationPlan(assets=[dict(symbol='frxGBPUSD',strategy_id=self.item['id'])]))
    def test_shared_library_preference_is_consistent_across_providers_accounts(self):
        other=Journal(':memory:',shared=self.j,provider='other')
        try:
            shared=StrategyStore(other);shared.set_hidden(self.item['id'],True)
            self.assertTrue(self.store.is_hidden(self.item['id']))
            self.assertTrue(shared.metadata(self.item['id'],Settings())['hidden'])
        finally:other.db.close()
    def test_consensus_edit_preserves_visibility_without_changing_archived_revision(self):
        config=ConsensusInput();item=self.store.add(ConsensusStrategy(config).text.encode(),'consensus')
        self.store.set_hidden(item['id'],True)
        updated=self.store.edit_consensus(item['id'],config.model_copy(update={'name':'Perfil editado'}))
        self.assertTrue(updated['hidden']);self.assertEqual(updated['id'],item['id'])
        old=self.j.db.execute('SELECT sha256 FROM strategy_revisions WHERE strategy_id=?',(item['id'],)).fetchone()[0]
        self.assertEqual(old,item['sha256'])
    def test_remove_unused_hidden_version_cleans_preference_and_reimport_starts_visible(self):
        self.store.set_hidden(self.item['id'],True);self.store.remove(self.item['id'])
        self.assertFalse(self.store.is_hidden(self.item['id']))
        self.assertFalse(self.store.add(BASE.read_bytes())['hidden'])
    def test_migration_and_restart_preserve_source_and_visibility(self):
        with tempfile.TemporaryDirectory() as folder:
            path=str(Path(folder)/'old.sqlite3');j=Journal(path);source=Strategy.parse(BASE.read_bytes())
            j.db.execute('CREATE TABLE strategies(id TEXT PRIMARY KEY,source TEXT NOT NULL,sha256 TEXT NOT NULL UNIQUE,created REAL NOT NULL)')
            j.db.execute('INSERT INTO strategies VALUES(?,?,?,?)',('old',source.text,source.sha,1));j.db.commit()
            store=StrategyStore(j);self.assertFalse(store.metadata('old',Settings())['hidden'])
            store.set_hidden('old',True);j.db.close();j=Journal(path)
            try:
                store=StrategyStore(j);self.assertTrue(store.metadata('old',Settings())['hidden'])
                self.assertEqual(store.get('old').text,source.text);self.assertEqual(store.get('old').sha,source.sha)
            finally:j.db.close()


class HiddenExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_already_authorized_hidden_strategy_still_uses_normal_execution_and_history(self):
        j=Journal(':memory:');b=FakeBroker();e=Engine(j,b);j.currency='USD'
        try:
            e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=BUILTIN)]))
            with patch('app.engine.time.time',return_value=NOW),patch('app.engine.signal',return_value='CALL'):
                await e.start(symbol='frxEURUSD');e.strategies.set_hidden(BUILTIN,True)
                self.assertTrue(e.is_active('frxEURUSD'));await e.cycle()
            self.assertEqual(b.buys,1)
            row=j.unresolved()[0];self.assertEqual(row['strategy_sha256'],'builtin');self.assertEqual(row['status'],'open')
            self.assertTrue(e.strategies.metadata(BUILTIN,Settings())['hidden'])
        finally:j.db.close()


class VisibilityAPITests(unittest.TestCase):
    setUp=broker_tests.BrokersAPITests.setUp
    tearDown=broker_tests.BrokersAPITests.tearDown
    def test_admin_can_hide_during_active_account_without_stopping_it_or_changing_plan(self):
        f=self.main.app.state.fleet;v=self.main.app.state.vault
        key=self.c.portal.call(f.save,'demo',{'account_id':'VISIBILITY','app_id':'app','token_encrypted':v.encrypt('fake')});self.c.portal.call(f.activate)
        def seed():
            e=f.get(key);e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=BUILTIN)]));e.running=True;e.active_symbols={'frxEURUSD'}
            return e.operations.get()[0].model_dump()
        before=self.c.portal.call(seed);url='/api/strategies/'+BUILTIN+'/visibility'
        r=self.c.put(url,headers=self.h,json={'hidden':True});self.assertEqual(r.status_code,200,r.text);self.assertTrue(r.json()['hidden'])
        self.assertTrue(f.get(key).is_active('frxEURUSD'))
        self.assertEqual(self.c.portal.call(lambda:f.get(key).operations.get()[0].model_dump()),before)
        rows=self.c.get('/api/strategies').json()['items'];self.assertTrue(next(i for i in rows if i['id']==BUILTIN)['hidden'])
    def test_visibility_requires_admin_csrf_known_identity_and_strict_boolean(self):
        url='/api/strategies/'+BUILTIN+'/visibility'
        self.assertEqual(self.c.put(url,json={'hidden':True}).status_code,403)
        self.assertGreaterEqual(self.c.put(url,headers=self.h,json={'hidden':'yes'}).status_code,400)
        self.assertEqual(self.c.put('/api/strategies/missing/visibility',headers=self.h,json={'hidden':True}).status_code,400)
        self.c.post('/api/users',headers=self.h,json={'username':'operator','password':'operator-library-password','role':'operator'})
        self.c.post('/api/auth/login',headers=self.h,json={'username':'operator','password':'operator-library-password'})
        self.assertEqual(self.c.put(url,headers=self.h,json={'hidden':True}).status_code,403)
    def test_library_workspace_has_one_menu_and_two_compatible_pages(self):
        from html.parser import HTMLParser
        class Links(HTMLParser):
            def __init__(self):super().__init__();self.menu=[]
            def handle_starttag(self,tag,attrs):
                attrs=dict(attrs)
                if tag=='a' and 'data-nav' in attrs:self.menu.append(attrs['href'])
        for page in ('/strategies','/consensus'):
            r=self.c.get(page);self.assertEqual(r.status_code,200);links=Links();links.feed(r.text)
            self.assertIn('/strategies',links.menu);self.assertNotIn('/consensus',links.menu)
            self.assertIn('Editor de consensos',r.text);self.assertIn('aria-label="Estratégias e consensos"',r.text)
