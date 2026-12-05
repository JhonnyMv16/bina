"""Closed OHLC(V) contract. No synthetic bars, inferred volume or future contexts."""
from dataclasses import dataclass,field
import math
from .core import Candle

TIMEFRAMES=(60,120,180,300,600,900,1800,3600,7200,14400,28800,86400)
MAX_HISTORY=2000
MAX_TOTAL_BARS=4000


class MarketDataError(ValueError):pass


@dataclass(frozen=True)
class DataSpec:
    timeframe:int=60
    history:int=100
    contexts:dict=field(default_factory=dict)
    volume:str='none'
    plots:tuple=()
    volume_timeframes:tuple=()

    @classmethod
    def from_constants(cls,c):
        tf=c.get('TIMEFRAME_SECONDS',60);history=c['MIN_CANDLES'];contexts=c.get('CONTEXT_TIMEFRAMES',{})
        volume=c.get('VOLUME_REQUIRED','none');plots=c.get('PLOTS',[]);volume_frames=c.get('VOLUME_TIMEFRAMES',[])
        if type(tf) is not int or tf not in TIMEFRAMES:raise ValueError('TIMEFRAME_SECONDS deve ser um timeframe suportado, em segundos.')
        if not isinstance(contexts,dict) or len(contexts)>3:raise ValueError('CONTEXT_TIMEFRAMES aceita até 3 séries adicionais.')
        normalized={}
        for key,count in contexts.items():
            if type(key) is not int or key not in TIMEFRAMES or key<=tf or key%tf:raise ValueError('Contextos devem ser timeframes maiores e múltiplos do principal.')
            if type(count) is not int or not 1<=count<=MAX_HISTORY:raise ValueError('Histórico de contexto deve estar entre 1 e 2.000 velas.')
            normalized[key]=count
        if history+sum(normalized.values())>MAX_TOTAL_BARS:raise ValueError('A soma dos históricos não pode superar 4.000 velas.')
        if volume not in ('none','real','tick','reported'):raise ValueError('VOLUME_REQUIRED: none, real, tick ou reported; nenhum volume é presumido.')
        if not isinstance(volume_frames,list) or len(volume_frames)>4 or any(type(t) is not int or t not in (tf,*normalized) for t in volume_frames) or len(set(volume_frames))!=len(volume_frames) or (volume=='none' and volume_frames):raise ValueError('VOLUME_TIMEFRAMES deve listar apenas timeframes declarados com volume exigido.')
        if not isinstance(plots,list) or len(plots)>4:raise ValueError('PLOTS aceita até 4 médias declarativas.')
        for p in plots:
            if not isinstance(p,dict) or set(p)!={'type','period'} or p['type'] not in ('sma','ema') or type(p['period']) is not int or not 2<=p['period']<=min(history,500):
                raise ValueError('Cada plot deve declarar type sma/ema e period entre 2 e o histórico, até 500.')
        return cls(tf,history,normalized,volume,tuple(plots),tuple(volume_frames))

    def public(self):
        return dict(timeframe_seconds=self.timeframe,history=self.history,contexts={str(k):v for k,v in self.contexts.items()},volume_required=self.volume,plots=list(self.plots),volume_timeframes=list(self.volume_timeframes or ((self.timeframe,*self.contexts) if self.volume!='none' else ())))

    def volume_for(self,timeframe):
        return self.volume if not self.volume_timeframes or timeframe in self.volume_timeframes else 'none'

    @property
    def legacy(self):return self.timeframe==60 and self.history<=480 and not self.contexts and self.volume=='none'

    @property
    def minute_warmup(self):return max(self.history*self.timeframe,*[k*v for k,v in self.contexts.items()])//60 if self.contexts else self.history*self.timeframe//60

    @property
    def minute_window(self):return self.minute_warmup+max(self.contexts.keys(),default=self.timeframe)//60


def spec_for(strategy,required):
    return getattr(strategy,'data_spec',DataSpec(history=required))


def check_capabilities(broker,symbol,spec):
    if spec.legacy:return
    method=getattr(broker,'market_capabilities',None)
    caps=method(symbol) if method else {'timeframes':[60],'volume_types':[]}
    if any(tf not in caps.get('timeframes',[]) for tf in (spec.timeframe,*spec.contexts)):
        raise MarketDataError('A corretora não fornece os timeframes exigidos por esta estratégia. Escolha uma fonte compatível; nenhuma vela será inventada.')
    if spec.volume!='none':
        kinds=set(caps.get('volume_types',[]))
        if not kinds or (spec.volume!='reported' and spec.volume not in kinds):
            raise MarketDataError('Esta estratégia exige volume '+spec.volume+', mas a fonte desta corretora não o fornece. OHLC não contém volume; não será substituído por variação de preço ou contagem inventada.')


def closed_series(raw,timeframe,count,cutoff,volume='none'):
    rows=[c if isinstance(c,Candle) else Candle.model_validate(c) for c in raw]
    if any(c.epoch%timeframe for c in rows) or any(b.epoch<=a.epoch for a,b in zip(rows,rows[1:])):
        raise MarketDataError('OHLC fora de ordem, duplicado ou desalinhado ao timeframe. Entrada bloqueada.')
    rows=[c for c in rows if c.epoch+timeframe<=cutoff]
    if len(rows)<count:raise MarketDataError('Histórico insuficiente: recebidas '+str(len(rows))+' de '+str(count)+' velas fechadas exigidas neste timeframe.')
    recent=rows[-count:]
    if any(b.epoch-a.epoch!=timeframe for a,b in zip(recent,recent[1:])):
        raise MarketDataError('Histórico com lacunas. Não é permitido preencher velas ausentes.')
    expected=int(cutoff)//timeframe*timeframe
    if recent[-1].epoch+timeframe!=expected:raise MarketDataError('Dados desatualizados para o fechamento esperado. Entrada bloqueada.')
    if volume!='none':
        if any(c.volume is None or c.volume_type is None or (volume!='reported' and c.volume_type!=volume) for c in recent):
            raise MarketDataError('Volume exigido ausente ou de outro tipo. Não houve sinal autorizado.')
        if len({c.volume_type for c in recent})!=1:raise MarketDataError('Tipos de volume misturados na mesma série.')
    return recent


async def fetch_market(broker,symbol,spec,cutoff):
    check_capabilities(broker,symbol,spec)
    native=getattr(broker,'history',None)
    if not native:raise MarketDataError('Adaptador sem histórico nativo para esta estratégia.')
    chart_count=min(MAX_HISTORY,max(spec.history,max((p['period'] for p in spec.plots),default=0)+120))
    raw=await native(symbol,spec.timeframe,chart_count+2,end=cutoff-1)
    base=closed_series(raw,spec.timeframe,spec.history,cutoff,spec.volume_for(spec.timeframe))
    contexts={}
    for tf,count in spec.contexts.items():
        rows=await native(symbol,tf,count+2,end=cutoff-1)
        contexts[str(tf)]=[c.model_dump(exclude_none=True) for c in closed_series(rows,tf,count,cutoff,spec.volume_for(tf))]
    market=dict(provider=getattr(broker,'provider','unknown'),symbol=symbol,timeframe_seconds=spec.timeframe,closed_at=cutoff,contexts=contexts,volume_required=spec.volume,volume_timeframes=spec.public()['volume_timeframes'])
    chart=[c if isinstance(c,Candle) else Candle.model_validate(c) for c in raw]
    chart=[c for c in chart if c.epoch+spec.timeframe<=cutoff]
    return base,market,chart


def aggregate(rows,timeframe,cutoff):
    """Backtest M1 source -> complete native-size bars, no gap filling."""
    buckets={}
    for c in rows:
        if c.epoch+60>cutoff:continue
        start=c.epoch//timeframe*timeframe
        if start+timeframe<=cutoff:buckets.setdefault(start,[]).append(c)
    result=[]
    for start,group in sorted(buckets.items()):
        if len(group)!=timeframe//60 or any(c.epoch!=start+i*60 for i,c in enumerate(group)):continue
        kinds={c.volume_type for c in group}
        available=len(kinds)==1 and None not in kinds and all(c.volume is not None for c in group)
        result.append(Candle(epoch=start,open=group[0].open,high=max(c.high for c in group),low=min(c.low for c in group),close=group[-1].close,
                             volume=sum(c.volume for c in group) if available else None,volume_type=group[0].volume_type if available else None))
    return result


def backtest_market(history,spec,cutoff):
    base=closed_series(aggregate(history,spec.timeframe,cutoff),spec.timeframe,spec.history,cutoff,spec.volume_for(spec.timeframe))
    contexts={str(tf):[c.model_dump(exclude_none=True) for c in closed_series(aggregate(history,tf,cutoff),tf,count,cutoff,spec.volume_for(tf))] for tf,count in spec.contexts.items()}
    return base,dict(provider='csv',timeframe_seconds=spec.timeframe,closed_at=cutoff,contexts=contexts,volume_required=spec.volume,volume_timeframes=spec.public()['volume_timeframes'])


def chart_indicators(rows,plots,timeframe=60):
    result=[]
    for plot in plots:
        period=plot['period'];kind=plot['type'];points=[];value=None;rolling=0.0;window=[];previous=None
        for c in rows:
            if previous is not None and c.epoch-previous!=timeframe:window=[];value=None;rolling=0.0
            previous=c.epoch;window.append(c.close)
            if len(window)>period:expired=window.pop(0)
            else:expired=0
            if kind=='sma':
                rolling+=c.close
                rolling-=expired
                if len(window)>=period:points.append({'epoch':c.epoch,'value':rolling/period})
            else:
                value=c.close if value is None else c.close*2/(period+1)+value*(1-2/(period+1))
                if len(window)>=period:points.append({'epoch':c.epoch,'value':value})
        result.append(dict(name=kind.upper()+' '+str(period),points=points[-120:]))
    return result
