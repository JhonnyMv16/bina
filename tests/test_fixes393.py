import unittest,json
from unittest.mock import AsyncMock,patch
from app.core import Journal,Settings
from app.engine import Engine
from app.broker import Deriv,BrokerDataError
from app.operations import OperationPlan
from app.python_strategy import PythonStrategy
import test_consensus as base
from test_market_data import NativeBroker,CODE,NOW,bars

class EditTests(unittest.TestCase):
    setUp=base.ConsensusApiTests.setUp
    tearDown=base.ConsensusApiTests.tearDown
    create=base.ConsensusApiTests.create
    assign=base.ConsensusApiTests.assign
    def put(self,item,**changes):
        data={**self.c.get('/api/consensus/'+item['id']).json(),**changes}
        return self.c.put('/api/consensus/'+item['id']+'?expected_sha256='+item['sha256'],headers=self.h,json=data)
    def test_edit_keeps_identity_binding_and_archives_original_source(self):
        item=self.create();self.assign(item);e=self.main.app.state.engine
        def seed():
            oid=e.journal.reserve('A',Settings(),100,'CALL',strategy=item,analysis=base.profile().evaluate(base.trend(250)))
            e.journal.update(oid,status='settled',profit=-1,settled=200);return oid
        oid=self.c.portal.call(seed);r=self.put(item,quorum=1,name='Editado');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['id'],item['id']);self.assertNotEqual(r.json()['sha256'],item['sha256']);self.assertEqual(len(self.c.get('/api/consensus').json()['profiles']),1)
        self.assertEqual(self.c.get('/api/operations').json()['assets'][0]['strategy_id'],item['id'])
        def verify():
            old=e.journal.db.execute('SELECT strategy_sha256 FROM orders WHERE id=?',(oid,)).fetchone()[0]
            archive=e.strategies.db.execute('SELECT source FROM strategy_revisions WHERE strategy_id=?',(item['id'],)).fetchone()[0]
            self.assertEqual(old,item['sha256']);self.assertEqual(json.loads(archive),base.profile().source)
            from app.consensus import rule_statistics
            self.assertEqual(rule_statistics(e.journal,item['id'],sha256=r.json()['sha256'])['orders'],0)
        self.c.portal.call(verify);self.assertEqual(self.put(item,quorum=2).status_code,400)
        imported=self.c.post('/api/consensus',headers=self.h,json=base.profile().source);self.assertEqual(imported.status_code,201,imported.text);self.assertNotEqual(imported.json()['id'],item['id'])
    def test_only_affected_active_resume_pending_pairs_block_edit(self):
        item=self.create();self.assign(item);e=self.main.app.state.engine
        e.running=True;e.active_symbols={'frxEURUSD'};self.assertEqual(self.put(item,quorum=1).status_code,400)
        e.active_symbols={'frxGBPUSD'};self.assertEqual(self.put(item,quorum=1).status_code,200)
        item=self.c.get('/api/consensus').json()['profiles'][0];e.running=False;e.resume_plan={'assets':{'frxEURUSD':{}}}
        self.assertEqual(self.put(item,quorum=2).status_code,400);e.resume_plan=None
        self.c.portal.call(lambda:e.journal.reserve('A',Settings(),100,'CALL',strategy=item));self.assertEqual(self.put(item,quorum=2).status_code,400)
    def test_clear_changes_pair_display_but_preserves_cycle_and_pending(self):
        item=self.create();self.assign(item);e=self.main.app.state.engine
        def seed():
            e.journal.account='A';e.journal.currency='USD';e.broker.account='A'
            cid=e.cycles.current('frxEURUSD')['id'];oid=e.journal.reserve('A',Settings(),100,'CALL',cycle_id=cid);e.journal.update(oid,status='settled',profit=-1,settled=200)
        self.c.portal.call(seed)
        r=self.c.post('/api/history/clear?symbol=frxEURUSD',headers=self.h);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['history']['trades'],0)
        def verify():
            row=e.operation_rows()[0];self.assertEqual(row['history']['pnl'],0);self.assertEqual(row['cycle']['pnl'],-1);self.assertEqual(len(e.journal.history()),1)
        self.c.portal.call(verify)

class ProviderNormalizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_reversed_identical_duplicates_normalize_but_conflicts_and_offset_reject(self):
        b=Deriv();raw=[r.model_dump(exclude_none=True) for r in bars(900,4)]
        b.rpc=AsyncMock(return_value={'candles':list(reversed(raw))+[raw[0]]});out=await b.history('frxEURUSD',900,6,end=NOW-1)
        self.assertEqual([r.epoch for r in out],[r['epoch'] for r in raw])
        for bad in ([*raw,{**raw[0],'close':raw[0]['open']}],[{**raw[0],'epoch':raw[0]['epoch']+1}]):
            b.rpc=AsyncMock(return_value={'candles':bad})
            with self.assertRaises(BrokerDataError):await b.history('frxEURUSD',900,6,end=NOW-1)

class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.j=Journal(':memory:');self.b=NativeBroker();self.e=Engine(self.j,self.b)
        item=self.e.strategies.add(CODE.encode(),'python');self.e.operations.save(OperationPlan(assets=[dict(symbol='frxEURUSD',strategy_id=item['id'])]))
        self.ready=patch.object(PythonStrategy,'check_ready',return_value=None);self.ready.start();self.sig=patch.object(PythonStrategy,'signal',return_value='CALL');self.sig.start()
    async def asyncTearDown(self):self.ready.stop();self.sig.stop();self.j.db.close()
    async def test_bad_data_recovers_on_retry_without_restart_or_duplicate_buy(self):
        original=self.b.history;first=True
        async def history(*args,**kwargs):
            nonlocal first
            rows=await original(*args,**kwargs)
            if first:first=False;return list(reversed(rows))
            return rows
        self.b.history=AsyncMock(side_effect=history)
        with patch('app.engine.time.time',return_value=NOW+2):await self.e.start(symbol='frxEURUSD');await self.e.cycle()
        self.assertTrue(self.e.running);self.assertEqual(self.b.buys,0);self.assertTrue(self.e.analysis['frxEURUSD']['data_waiting']);count=self.b.history.call_count
        with patch('app.engine.time.time',return_value=NOW+3):await self.e.cycle()
        self.assertEqual(self.b.history.call_count,count)
        with patch('app.engine.time.time',return_value=NOW+5):await self.e.cycle();await self.e.cycle()
        self.assertEqual(self.b.buys,1);self.assertFalse(self.e.analysis['frxEURUSD'].get('data_waiting',False))
    async def test_retry_delayed_past_window_reports_wait_and_recovers_next_bar(self):
        original=self.b.history;self.b.history=AsyncMock(side_effect=BrokerDataError('OHLC inválido'))
        with patch('app.engine.time.time',return_value=NOW+2):await self.e.start(symbol='frxEURUSD');await self.e.cycle()
        count=self.b.history.call_count;self.b.history.side_effect=original
        with patch('app.engine.time.time',return_value=NOW+10):await self.e.cycle()
        self.assertEqual(self.b.history.call_count,count);self.assertIn('próxima vela',self.e.analysis['frxEURUSD']['reason']);self.assertTrue(self.e.running)
        self.b.now=NOW+900
        with patch('app.engine.time.time',return_value=NOW+902):await self.e.cycle()
        self.assertEqual(self.b.buys,1)
    async def test_expired_window_waits_next_bar_and_manual_stop_cancels_retry(self):
        original=self.b.history
        self.b.history=AsyncMock(side_effect=BrokerDataError('OHLC inválido'))
        with patch('app.engine.time.time',return_value=NOW+11):await self.e.start(symbol='frxEURUSD');await self.e.cycle()
        count=self.b.history.call_count;self.b.history.side_effect=original
        with patch('app.engine.time.time',return_value=NOW+13):await self.e.cycle()
        self.assertEqual(self.b.history.call_count,count);self.assertEqual(self.b.buys,0)
        await self.e.stop_pair('frxEURUSD');self.b.now=NOW+900
        with patch('app.engine.time.time',return_value=NOW+902):await self.e.cycle()
        self.assertEqual(self.b.buys,0)
