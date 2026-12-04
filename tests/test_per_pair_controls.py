"""Independent runtime controls and incremental edits, without broker/network calls."""
import asyncio
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
from fastapi.testclient import TestClient
from app.core import Journal,Settings
from app.engine import Engine
from app.operations import OperationPlan
from app.strategies import BUILTIN
from test_operations import MultiBroker,PAIRS,plan
from test_robot import NOW

class IndividualRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=MultiBroker();self.b.mode='demo';self.e=Engine(self.j,self.b)
        self.e.operations.save(plan(PAIRS[:2]))
        self.clock=patch('app.engine.time.time',return_value=NOW);self.clock.start()
        self.signal=patch('app.engine.signal',return_value='CALL');self.signal.start()
    async def asyncTearDown(self):self.clock.stop();self.signal.stop();self.j.db.close()

    async def test_start_only_one_and_add_second_without_restarting_first(self):
        await self.e.start(symbol=PAIRS[0]);await self.e.cycle()
        self.assertEqual({r['symbol'] for r in self.j.unresolved()},{PAIRS[0]})
        first=self.e.cycles.current(PAIRS[0])['id']
        await self.e.start(symbol=PAIRS[1]);await self.e.cycle()
        self.assertEqual({r['symbol'] for r in self.j.unresolved()},set(PAIRS[:2]))
        self.assertEqual(self.b.buys,2);self.assertEqual(self.e.cycles.current(PAIRS[0])['id'],first)

    async def test_stop_one_during_proposal_prevents_its_buy_but_other_continues(self):
        await self.e.start(symbol=PAIRS[0]);await self.e.start(symbol=PAIRS[1])
        original=self.b.proposal
        async def proposal(config,direction):
            if config.symbol==PAIRS[0]:await self.e.stop_pair(PAIRS[0])
            return await original(config,direction)
        self.b.proposal=proposal;await self.e.cycle()
        self.assertTrue(self.e.running);self.assertFalse(self.e.is_active(PAIRS[0]));self.assertTrue(self.e.is_active(PAIRS[1]))
        self.assertEqual([r['symbol'] for r in self.j.unresolved()],[PAIRS[1]])

    async def test_stop_resume_keeps_budget_and_known_contract_settlement(self):
        await self.e.start(symbol=PAIRS[0]);await self.e.cycle();cid=self.e.cycles.current(PAIRS[0])['id']
        await self.e.stop_pair(PAIRS[0]);self.assertFalse(self.e.running)
        self.b.contract=AsyncMock(return_value={'is_sold':1,'profit':-1});await self.e.cycle()
        await self.e.start(symbol=PAIRS[0])
        self.assertEqual(self.e.cycles.current(PAIRS[0])['id'],cid)
        self.assertEqual(self.e.cycles.status(self.e.operations.asset(PAIRS[0]))['pnl'],-1)

    async def test_restart_of_engine_does_not_resume_runtime_pairs(self):
        await self.e.start(symbol=PAIRS[0]);new=Engine(self.j,self.b)
        self.assertFalse(new.is_active(PAIRS[0]));self.assertFalse(new.running)
        self.assertFalse(new.operation_rows()[0]['active'])

    async def test_financial_stop_and_uncertainty_cannot_be_bypassed_by_individual_start(self):
        self.e.cycles.stop(PAIRS[0],'target','Meta atingida')
        with self.assertRaises(ValueError):await self.e.start(symbol=PAIRS[0])
        self.j.reserve(self.b.account,Settings(symbol=PAIRS[1]),100,'CALL')
        with self.assertRaises(ValueError):await self.e.start(symbol=PAIRS[1])
        self.assertFalse(self.e.running)

    async def test_real_confirmation_and_expected_account_are_rechecked(self):
        self.b.mode='real';self.j.mode='real';self.e.operations.save(plan(PAIRS[:1]),'real')
        with self.assertRaises(ValueError):await self.e.start(symbol=PAIRS[0])
        with self.assertRaises(ValueError):await self.e.start(True,PAIRS[0],expected=('demo',self.b.account))
        await self.e.start(True,PAIRS[0],expected=('real',self.b.account));self.assertTrue(self.e.is_active(PAIRS[0]))

    async def test_stop_during_start_validation_cancels_only_requested_pair(self):
        await self.e.start(symbol=PAIRS[1])
        async def validate(symbols):await self.e.stop_pair(PAIRS[0])
        self.b.validate_symbols=AsyncMock(side_effect=validate)
        with self.assertRaisesRegex(ValueError,'cancelado'):await self.e.start(symbol=PAIRS[0])
        self.assertFalse(self.e.is_active(PAIRS[0]));self.assertTrue(self.e.is_active(PAIRS[1]))

    async def test_stop_before_connection_finishes_invalidates_original_start_token(self):
        token=(self.e.stop_generation,0);await self.e.stop_pair(PAIRS[0])
        with self.assertRaisesRegex(ValueError,'cancelado'):await self.e.start(symbol=PAIRS[0],stop_token=token)
        self.assertFalse(self.e.running)


class IncrementalAPITests(unittest.TestCase):
    def setUp(self):
        import app.main as main
        self.main=main;self.tmp=tempfile.TemporaryDirectory();self.h={'X-Robot-Request':'1'}
        self.patches=[patch.object(main,'DATA',Path(self.tmp.name)),patch.dict(os.environ,{'ADMIN_USER':'admin','ADMIN_PASSWORD':'individual-api-password-123','COOKIE_SECURE':'false'}),patch('app.main.Engine.run',new=AsyncMock())]
        for p in self.patches:p.start()
        self.c=TestClient(main.app);self.c.__enter__();self.c.post('/api/auth/login',headers=self.h,json={'username':'admin','password':'individual-api-password-123'})
        self.c.put('/api/accounts/demo',headers=self.h,json={'app_id':'test-app','account_id':'DD','token':'not-real'})
        self.e=main.app.state.engine;self.e.broker.rpc=AsyncMock(side_effect=lambda payload:{'active_symbols':[{'underlying_symbol':s} for s in PAIRS]} if 'active_symbols' in payload else {'contracts_for':{'available':[{'contract_type':t,'min_contract_duration':'1m','max_contract_duration':'1d'} for t in ('CALL','PUT')]}})
        async def connect():self.e.broker.authenticated=True;self.e.broker.authenticated_demo=True;self.e.broker.currency='USD'
        self.e.broker.open=AsyncMock(side_effect=connect)
    def tearDown(self):
        self.c.__exit__(None,None,None)
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()
    def post(self,path,data=None,method='post'):
        return getattr(self.c,method)('/api/operations/'+path+'?mode=demo&account=DD',headers=self.h,**({'json':data} if data is not None else {}))
    def asset(self,symbol):return {'symbol':symbol,'strategy_id':BUILTIN}

    def test_add_while_other_active_edit_one_and_five_pair_limit(self):
        self.assertEqual(self.post('asset',self.asset(PAIRS[0])).status_code,201)
        self.assertEqual(self.post(PAIRS[0]+'/start',{}).status_code,200)
        self.e.broker.open.assert_awaited_once()
        for s in PAIRS[1:]:self.assertEqual(self.post('asset',self.asset(s)).status_code,201)
        self.assertEqual(self.post('asset',self.asset('frxNZDUSD')).status_code,400)
        self.assertTrue(self.e.is_active(PAIRS[0]));self.assertFalse(self.e.is_active(PAIRS[1]))
        self.assertEqual(self.post('asset/'+PAIRS[0],self.asset(PAIRS[0]),'put').status_code,400)
        self.assertEqual(self.post('asset/'+PAIRS[1],{**self.asset(PAIRS[1]),'stake':2},'put').status_code,200)
        self.assertTrue(self.e.is_active(PAIRS[0]));self.assertFalse(self.e.is_active(PAIRS[1]))
        self.assertEqual(self.post('asset/'+PAIRS[1],method='delete').status_code,200)
        self.assertEqual(len(self.c.get('/api/operations').json()['assets']),4)

    def test_confirmed_other_contract_allows_adding_but_target_edit_and_uncertainty_block(self):
        self.post('asset',self.asset(PAIRS[0]))
        def reserve():
            oid=self.e.journal.reserve('DD',Settings(symbol=PAIRS[0]),100,'CALL');self.e.journal.update(oid,status='open',contract_id='123');return oid
        oid=self.c.portal.call(reserve)
        self.assertEqual(self.post('asset',self.asset(PAIRS[1])).status_code,201)
        self.assertEqual(self.post('asset/'+PAIRS[0],self.asset(PAIRS[0]),'put').status_code,400)
        self.assertEqual(self.post('asset/'+PAIRS[0],method='delete').status_code,400)
        self.c.portal.call(lambda:self.e.journal.update(oid,status='uncertain'))
        self.assertEqual(self.post('asset',self.asset(PAIRS[2])).status_code,400)

    def test_operators_control_pairs_but_cannot_change_plan(self):
        self.post('asset',self.asset(PAIRS[0]))
        self.c.post('/api/users',headers=self.h,json={'username':'operator','password':'individual-operator-password','role':'operator'})
        self.c.post('/api/auth/login',headers=self.h,json={'username':'operator','password':'individual-operator-password'})
        self.assertEqual(self.post('asset',self.asset(PAIRS[1])).status_code,403)
        self.assertEqual(self.post(PAIRS[0]+'/start',{}).status_code,200)
        self.assertEqual(self.post(PAIRS[0]+'/stop').status_code,200)
        self.assertFalse(self.e.is_active(PAIRS[0]))

    def test_mode_failure_explains_missing_real_and_switch_requires_stopping(self):
        r=self.c.post('/api/mode',headers=self.h,json={'mode':'real'})
        self.assertEqual(r.status_code,400);self.assertIn('ainda não vinculada',r.text)
        self.assertFalse(self.c.get('/api/status').json()['available_modes']['real'])
        self.post('asset',self.asset(PAIRS[0]));self.post(PAIRS[0]+'/start',{})
        self.assertEqual(self.c.post('/api/mode',headers=self.h,json={'mode':'real'}).status_code,400)
        self.post(PAIRS[0]+'/stop')
        self.assertEqual(self.c.put('/api/accounts/real',headers=self.h,json={'app_id':'test-app','account_id':'RR','token':'not-real'}).status_code,200)
        self.assertEqual(self.c.post('/api/mode',headers=self.h,json={'mode':'real'}).status_code,200)
        self.assertFalse(self.e.running);self.assertFalse(self.e.connected)

    def test_legacy_running_plan_does_not_auto_start_new_pair_and_wrong_context_rejected(self):
        self.post('asset',self.asset(PAIRS[0]));self.e.running=True;self.e.active_symbols=None
        self.assertEqual(self.post('asset',self.asset(PAIRS[1])).status_code,201)
        self.assertFalse(self.e.is_active(PAIRS[1]));self.assertTrue(self.e.is_active(PAIRS[0]))
        r=self.c.post('/api/operations/asset?mode=real&account=RR',headers=self.h,json=self.asset(PAIRS[2]));self.assertEqual(r.status_code,400)
