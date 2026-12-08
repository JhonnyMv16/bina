"""Offline parity check with the pinned source collector; no financial execution."""
import contextlib,io,math,warnings
import pandas as pd
import collector
from server import evaluate,health
assert health()['ok']
for phase in (0,1,2):
    rows=[]
    for i in range(2000):
        c=100+math.sin(i/17+phase)*3+math.sin(i/3)*.3+i*.001
        o=c+math.sin(i)*.1
        rows.append(dict(epoch=i*60,open=o,high=max(o,c)+.2,low=min(o,c)-.2,close=c))
    for volume in (False,True):
        sample=[{**r,**({'volume':100+i%13} if volume else {})} for i,r in enumerate(rows)]
        with warnings.catch_warnings(),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            warnings.simplefilter('ignore')
            expected,_=collector.collect_rule_signals(pd.DataFrame(sample),balance=0,min_agree=4)
        actual=evaluate(dict(candles=sample,timeframe_seconds=60))
        assert actual['direction']==expected
        assert len(actual['votes'])==20 and actual['dummy_volume']==(not volume)
        assert actual['evaluated_epoch'] is None or actual['evaluated_epoch']<=sample[-1]['epoch']
        assert actual['direction']==('CALL' if actual['call_count']>=4 else 'PUT' if actual['put_count']>=4 else None)
        assert actual['observations'] and actual['indicator_epoch'] in {r['epoch'] for r in sample}
        assert 'volume' not in actual['observations']
        for value in actual['observations'].values():
            assert math.isfinite(value['value'])
            assert value['previous'] is None or math.isfinite(value['previous'])
try:evaluate(dict(candles=rows[:-1],timeframe_seconds=60))
except ValueError:pass
else:raise AssertionError('Short window accepted')
print('Pinned original collector parity passed: six OHLC(V) windows with recorded indicators; no orders, models or network.')
