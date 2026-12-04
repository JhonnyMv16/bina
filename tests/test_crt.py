"""CRT closed-candle patterns, isolated execution and safe library installation."""
from pathlib import Path
import unittest
from unittest.mock import patch
from app.core import Journal,Settings
from app.strategies import StrategyStore
from app.python_strategy import PythonStrategy
from app.packaged_strategies import register_packaged,PACKAGES
from strategy_runner.server import execute

ROOT=Path('app/strategy_examples')
def candle(epoch,o=9,h=11,l=8,c=10):return dict(epoch=epoch,open=o,high=h,low=l,close=c)
def buy():return [candle(1080,10,11,8,9),candle(1140,8.5,10.5,7.5,9.5)]
def sell():return [candle(1080,9,11,8,10),candle(1140,10.5,11.5,8.5,9.5)]
def run(pair,filename='crt_m1.py',prefix=None):
    prefix=prefix if prefix is not None else [candle(i*60) for i in range(18)]
    rows=prefix+pair
    return execute(dict(code=(ROOT/filename).read_text(),candles=rows,parameters={}))['direction']

class CRTTests(unittest.TestCase):
    def test_contract_and_both_directions_with_only_closed_candles(self):
        for filename in PACKAGES:
            definition=PythonStrategy.parse((ROOT/filename).read_bytes());self.assertEqual(definition.data_spec.timeframe,60);self.assertEqual(definition.data_spec.volume,'none')
        self.assertEqual(run(buy()),'CALL');self.assertEqual(run(sell()),'PUT')
    def test_doji_missing_wicks_boundary_and_double_sweep_abstain(self):
        cases=[]
        for changes in ({'high':10},{'low':9},{'close':10}):
            pair=buy();pair[0].update(changes);cases.append(pair)
        for changes in ({'close':11,'high':11},{'close':8},{'high':11.5},{'low':8},{'epoch':1200}):
            pair=buy();pair[1].update(changes);cases.append(pair)
        for pair in cases:
            with self.subTest(pair=pair):self.assertIsNone(run(pair))
    def test_explicit_trend_variant_accepts_alignment_rejects_opposition(self):
        rising=[candle(i*60,o=5+i*.1,h=7+i*.1,l=4+i*.1,c=5+i*.1) for i in range(19)]
        falling=[candle(i*60,o=15-i*.1,h=16-i*.1,l=14-i*.1,c=15-i*.1) for i in range(19)]
        b=[{**r,'epoch':r['epoch']+60} for r in buy()];s=[{**r,'epoch':r['epoch']+60} for r in sell()]
        self.assertEqual(run(b,'crt_m1_sma20.py',rising),'CALL');self.assertIsNone(run(b,'crt_m1_sma20.py',falling))
        self.assertEqual(run(s,'crt_m1_sma20.py',falling),'PUT');self.assertIsNone(run(s,'crt_m1_sma20.py',rising))
    def test_no_future_bar_or_stake_parameter_changes_the_confirmed_pattern(self):
        code=(ROOT/'crt_m1.py').read_text();rows=[candle(i*60) for i in range(18)]+buy()
        a=execute(dict(code=code,candles=rows,parameters={'stake':1,'martingale_enabled':False}))
        b=execute(dict(code=code,candles=rows,parameters={'stake':100,'martingale_enabled':True}))
        self.assertEqual(a,b);self.assertEqual(a['direction'],'CALL')
    def test_packaged_versions_install_once_never_assign_and_respect_deletion(self):
        j=Journal(':memory:');store=StrategyStore(j);before=j.integration('operations_demo')
        register_packaged(store);self.assertEqual(len(store.list()),4);self.assertEqual(before,j.integration('operations_demo'));self.assertEqual(store.selected(),'builtin:ema-rsi')
        ids=[r['id'] for r in store.list() if r['format']=='python'];hashes=[store.get(i).sha for i in ids]
        register_packaged(store);self.assertEqual(len(store.list()),4);self.assertEqual([store.get(i).sha for i in ids],hashes)
        store.remove(ids[0]);register_packaged(store);self.assertEqual(len(store.list()),3);j.db.close()
    def test_same_name_version_conflict_never_overwrites_user_code(self):
        j=Journal(':memory:');store=StrategyStore(j)
        source=(ROOT/'crt_m1.py').read_text().replace("return 'CALL'","return None")
        custom=store.add(source.encode(),'python');register_packaged(store)
        self.assertEqual(store.get(custom['id']).text,source);self.assertEqual(len(store.list()),4);j.db.close()
