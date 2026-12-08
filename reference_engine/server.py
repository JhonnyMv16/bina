"""Networkless reference calculation. No broker credentials or execution code."""
import contextlib,hashlib,io,json,math,os,socketserver,warnings
from http.server import BaseHTTPRequestHandler
from pathlib import Path
import numpy,pandas,pandas_ta
import collector
REVISION='upstream-a3c79c4'
SOURCE_SHA='7f9548fda4e9021732081273a0b794fa2ced6afa3c569ff650002705a553a956'
COLLECTOR_SHA='b9f8d58f9159ae6e5bfda447d0fcbec9c3a6180a945d48d7ecdf265f8cf26c48'
SOCKET='/run/bina-reference/engine.sock'

def health():
    actual=hashlib.sha256(Path('/reference/trading/tecnhical_analysis_strategies.py').read_bytes()).hexdigest()
    collector_sha=hashlib.sha256(Path('/reference/collector.py').read_bytes()).hexdigest()
    return dict(ok=actual==SOURCE_SHA and collector_sha==COLLECTOR_SHA,collector_sha256=collector_sha,revision=REVISION,source_sha256=actual,numpy=numpy.__version__,pandas=pandas.__version__,pandas_ta=pandas_ta.version,talib=False)

def evaluate(payload):
    rows=payload['candles'];tf=payload['timeframe_seconds']
    if type(tf)!=int or tf not in (60,120,180,300,600,900,1800,3600,7200,14400,28800,86400) or len(rows)!=2000:raise ValueError('Invalid window')
    clean=[];has_volume=all(r.get('volume') is not None for r in rows)
    for i,row in enumerate(rows):
        e=row['epoch'];o,h,l,c=[row[k] for k in ('open','high','low','close')]
        if type(e)!=int or e%tf or (i and e!=clean[-1]['epoch']+tf):raise ValueError('Invalid timestamp')
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in (o,h,l,c)) or l>min(o,c) or h<max(o,c) or l>h:raise ValueError('Invalid OHLC')
        item=dict(epoch=e,open=o,high=h,low=l,close=c)
        if has_volume:
            v=row['volume']
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0:raise ValueError('Invalid volume')
            item['volume']=v
        clean.append(item)
    votes=[];evaluated=[None];observed=[None];observations={};original=collector.RULE_BASED_STRATEGIES
    def capture(name,fn):
        def call(df):
            evaluated[0]=int(df['epoch'].iloc[-1]) if len(df) else None
            if not observations and len(df):
                # Observe the actual prepared frame; never change it or its rules.
                try:
                    observed[0]=evaluated[0]
                    for key in list(df.columns)[:80]:
                        if key in ('volume','epoch') or not isinstance(key,str) or len(key)>80:continue
                        value=df[key].iloc[-1];previous=df[key].iloc[-2] if len(df)>1 else None
                        if isinstance(value,(int,float,numpy.number)) and not isinstance(value,(bool,numpy.bool_)) and math.isfinite(float(value)):
                            observations[key]={'value':float(value),'previous':float(previous) if isinstance(previous,(int,float,numpy.number)) and math.isfinite(float(previous)) else None}
                except Exception:observations.clear()
            direction,confidence=fn(df)
            if direction not in ('CALL','PUT',None):raise ValueError('Invalid vote')
            votes.append(dict(rule=name,direction=direction,note='Função original; abstenção também pode indicar indicador indisponível.' if direction is None else ''))
            return direction,confidence
        return call
    collector.RULE_BASED_STRATEGIES={k:capture(k,fn) for k,fn in original.items()}
    try:
        with warnings.catch_warnings(),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            warnings.simplefilter('ignore');direction,_=collector.collect_rule_signals(pandas.DataFrame(clean),balance=0,min_agree=4)
    finally:collector.RULE_BASED_STRATEGIES=original
    calls=sum(v['direction']=='CALL' for v in votes);puts=sum(v['direction']=='PUT' for v in votes);agreeing=[v['rule'] for v in votes if direction and v['direction']==direction]
    return dict(revision=REVISION,source_sha256=SOURCE_SHA,collector_sha256=COLLECTOR_SHA,direction=direction,votes=votes,call_count=calls,put_count=puts,quorum=4,selected=len(votes),agreement_percent=5*len(agreeing),agreeing=agreeing,evaluated_epoch=evaluated[0],indicator_epoch=observed[0],observations=observations,input_epoch=clean[-1]['epoch'],dummy_volume=not has_volume,reason='Coletor original: quatro votos; CALL tem precedência no conflito. '+('Volume ausente: placeholder interno zero da origem, não volume de mercado. ' if not has_volume else '')+'Candles avaliados: '+str(evaluated[0]))

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def respond(self,status,data):
        raw=json.dumps(data,allow_nan=False).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):self.respond(200 if self.path=='/health' else 404,health() if self.path=='/health' else {})
    def do_POST(self):
        try:
            size=int(self.headers.get('Content-Length','0'))
            if self.path!='/evaluate' or not 0<size<=2000000:raise ValueError('Invalid request')
            data=evaluate(json.loads(self.rfile.read(size)));self.respond(200,data)
        except Exception:self.respond(400,dict(error='Reference calculation failed; no signal authorized.'))

if __name__=='__main__':
    Path(SOCKET).parent.mkdir(parents=True,exist_ok=True)
    if Path(SOCKET).exists():Path(SOCKET).unlink()
    server=socketserver.UnixStreamServer(SOCKET,Handler);os.chmod(SOCKET,0o660);server.serve_forever()
