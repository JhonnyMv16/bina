"""Audited OHLC adaptation of alexisselorm/binary_options_bot (MIT).
Copyright (c) [2025] [Alexis S. G-K]. See THIRD_PARTY_NOTICES.md.
No upstream executable, model, credential loader or order sender is imported.
"""
from __future__ import annotations
import hashlib
import json
import math
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator
from .market_data import DataSpec,TIMEFRAMES,closed_series
from .observations import from_series

ORIGIN='https://github.com/alexisselorm/binary_options_bot'
ORIGIN_COMMIT='a3c79c4ef3e3a5381c1b9479f608ff21cab8d8a7'
ENGINE_REVISION='1.0.0'
# The active source catalogue has 20 rules, not every name listed in its README.
RULES=(
 ('sma_rsi','SMA + RSI','SMA rápida/lenta e RSI em extremo.',False),
 ('macd_cross','MACD','Linha MACD acima/abaixo do sinal; não exige novo cruzamento.',False),
 ('sma_rsi_macd_combo','SMA + RSI + MACD','As três condições precisam concordar.',False),
 ('bollinger_bands','Retorno às bandas','CALL abaixo da banda inferior; PUT acima da superior.',False),
 ('adx_trend','Tendência ADX','Força ADX e direção +DI/−DI.',False),
 ('ichimoku_base_conversion','Ichimoku: conversão/base','Tenkan versus Kijun, sem usar projeções futuras.',False),
 ('breakout','Rompimento de canal','Fechamento rompe máxima/mínima da janela anterior.',False),
 ('trend_follow','EMA + ADX','EMA rápida/lenta e força ADX.',False),
 ('stoch_rsi','Estocástico + RSI','Estocástico de preço e RSI em extremos; não é StochRSI.',False),
 ('heikin_ashi','Heikin Ashi','Direção do candle HA calculado a partir de OHLC fechado.',False),
 ('candle_reversal','Reversão de candle','Adaptação explícita: engolfo, martelo e estrela cadente.',False),
 ('atr_breakout','Rompimento ATR','Fechamento além da máxima/mínima anterior mais ATR.',False),
 ('psar','PSAR','SAR de alta e baixa; corrige a leitura apenas de alta da origem.',False),
 ('ema_cross_adx','EMA de abertura/fechamento','Cruzamento EMA close/open e limiar ADX próprio.',False),
 ('golden_death_cross','Cruzamento SMA','Novo cruzamento estrito SMA rápida/lenta.',False),
 ('harmonic_rsi_divergence','Zonas + RSI + VWAP','Exige volume e zonas de preço configuradas para o ativo.',True),
 ('bollinger_breakout','Rompimento Bollinger','Opera na direção do fechamento fora das bandas.',False),
 ('stoch_rsi_reversal','Reversão estocástica + ADX','Estocástico/RSI em extremos e força ADX.',False),
 ('squeeze_momentum_breakout','Bandas + Keltner + momentum','Bandas fora do Keltner, rompimento e RSI/MACD.',False),
 ('multi_confirm','Confirmação múltipla + VWAP','Três de cinco condições de preço/RSI/MACD/VWAP; exige volume.',True),
)
RULE_BY_ID={r[0]:r for r in RULES}
DEFAULT_RULES=[r[0] for r in RULES if not r[3]]

class Parameters(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False,strict=True,validate_default=True)
    sma_fast:int=Field(50,ge=2,le=200,title='SMA rápida')
    sma_slow:int=Field(200,ge=3,le=500,title='SMA lenta')
    ema_fast:int=Field(8,ge=2,le=200,title='EMA rápida')
    ema_slow:int=Field(21,ge=3,le=500,title='EMA lenta')
    rsi_period:int=Field(14,ge=2,le=100,title='Período RSI')
    rsi_low:float=Field(30,ge=0,le=49,title='RSI inferior')
    rsi_high:float=Field(70,ge=51,le=100,title='RSI superior')
    macd_fast:int=Field(12,ge=2,le=100,title='MACD rápido')
    macd_slow:int=Field(26,ge=3,le=200,title='MACD lento')
    macd_signal:int=Field(9,ge=2,le=100,title='Sinal MACD')
    adx_period:int=Field(14,ge=2,le=100,title='Período ADX')
    adx_min:float=Field(25,ge=0,le=100,title='ADX mínimo')
    ema_cross_adx_min:float=Field(13,ge=0,le=100,title='ADX mínimo para EMA close/open')
    bb_period:int=Field(20,ge=2,le=200,title='Período Bollinger')
    bb_std:float=Field(2,ge=.1,le=5,title='Desvios Bollinger')
    breakout_period:int=Field(20,ge=2,le=200,title='Janela de rompimento')
    atr_period:int=Field(14,ge=2,le=100,title='Período ATR')
    atr_multiplier:float=Field(1,ge=.1,le=10,title='Multiplicador de rompimento ATR')
    stoch_period:int=Field(14,ge=2,le=100,title='Período estocástico')
    stoch_smooth:int=Field(3,ge=1,le=20,title='Suavização estocástica')
    stoch_low:float=Field(20,ge=0,le=49,title='Estocástico inferior')
    stoch_high:float=Field(80,ge=51,le=100,title='Estocástico superior')
    ichimoku_fast:int=Field(9,ge=2,le=100,title='Tenkan')
    ichimoku_slow:int=Field(26,ge=3,le=200,title='Kijun')
    psar_step:float=Field(.02,ge=.001,le=.2,title='Passo PSAR')
    psar_max:float=Field(.2,ge=.01,le=1,title='Aceleração máxima PSAR')
    kc_period:int=Field(20,ge=2,le=200,title='Período Keltner')
    kc_multiplier:float=Field(1.5,ge=.1,le=10,title='Multiplicador Keltner')
    momentum_rsi_low:float=Field(45,ge=0,le=49,title='RSI momentum de baixa')
    momentum_rsi_high:float=Field(55,ge=51,le=100,title='RSI momentum de alta')
    reversal_wick_ratio:float=Field(2,ge=1,le=10,title='Sombra longa / corpo da reversão')
    reversal_short_wick:float=Field(.3,ge=0,le=1,title='Sombra curta / corpo da reversão')
    vwap_near:float=Field(.003,gt=0,le=.1,title='Distância relativa máxima do VWAP')
    bear_zone_low:float=Field(311.7,gt=0,le=1e9,title='Zona de venda: preço inferior')
    bear_zone_high:float=Field(312.3,gt=0,le=1e9,title='Zona de venda: preço superior')
    bull_zone_low:float=Field(311,gt=0,le=1e9,title='Zona de compra: preço inferior')
    bull_zone_high:float=Field(311.7,gt=0,le=1e9,title='Zona de compra: preço superior')
    @model_validator(mode='after')
    def valid(self):
        for fast,slow in [(self.sma_fast,self.sma_slow),(self.ema_fast,self.ema_slow),(self.macd_fast,self.macd_slow),(self.ichimoku_fast,self.ichimoku_slow)]:
            if fast>=slow:raise ValueError('Períodos rápidos devem ser menores que os lentos.')
        if self.psar_step>self.psar_max:raise ValueError('Passo PSAR não pode superar sua aceleração máxima.')
        if self.bear_zone_low>=self.bear_zone_high or self.bull_zone_low>=self.bull_zone_high:raise ValueError('Cada zona deve ter preço inferior menor que o superior.')
        return self

class ConsensusInput(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False,strict=True,validate_default=True)
    engine:Literal['alexis-consensus']='alexis-consensus'
    engine_revision:Literal['1.0.0','upstream-a3c79c4']='1.0.0'
    origin_commit:Literal['a3c79c4ef3e3a5381c1b9479f608ff21cab8d8a7']=ORIGIN_COMMIT
    name:str=Field('Consenso técnico',min_length=3,max_length=80)
    version:str=Field('1.0.0',min_length=1,max_length=32,pattern=r'^[A-Za-z0-9._-]+$')
    description:str=Field('Consenso de regras técnicas adaptado de binary_options_bot. Experimental; sem rentabilidade comprovada.',max_length=600)
    timeframe_seconds:int=Field(60,ge=60,le=86400)
    history:int=Field(2000,ge=250,le=2000)
    rules:list[str]=Field(default_factory=lambda:list(DEFAULT_RULES),min_length=1,max_length=20)
    quorum:int=Field(4,ge=1,le=20)
    conflict:Literal['wait','majority','origin_first']='wait'
    min_agreement_percent:float=Field(0,ge=0,le=100)
    confidence_decay:float=Field(.5,ge=0,le=.99)
    parameters:Parameters=Field(default_factory=Parameters)
    @model_validator(mode='after')
    def valid(self):
        if self.engine_revision=='upstream-a3c79c4':
            if self.rules!=list(RULE_BY_ID) or self.quorum!=4 or self.history!=2000 or self.conflict!='origin_first' or self.min_agreement_percent!=0 or self.parameters!=Parameters():raise ValueError('Modo original exige 20 regras, 2000 velas, quatro votos, precedência CALL e parâmetros originais.')
        elif self.conflict=='origin_first':raise ValueError('Precedência original disponível somente na revisão original.')
        if self.timeframe_seconds not in TIMEFRAMES:raise ValueError('Timeframe não suportado.')
        if len(set(self.rules))!=len(self.rules) or any(k not in RULE_BY_ID for k in self.rules):raise ValueError('Escolha regras conhecidas sem repetições.')
        if self.quorum>len(self.rules):raise ValueError('O mínimo de votos não pode superar a quantidade de regras selecionadas.')
        if self.history<max(self.parameters.sma_slow,self.parameters.ema_slow,self.parameters.macd_slow+self.parameters.macd_signal,self.parameters.ichimoku_slow)+2:raise ValueError('Aumente o histórico para os períodos escolhidos.')
        if len(self.name.strip())<3 or any(ord(c)<32 for c in self.name+self.description):raise ValueError('Nome e descrição devem ser textos sem caracteres de controle.')
        return self


def average(values,period):
    out=[];window=[];total=0.
    for value in values:
        if value is None:window=[];total=0.;out.append(None);continue
        window.append(value);total+=value
        if len(window)>period:total-=window.pop(0)
        out.append(total/period if len(window)==period else None)
    return out


def smooth(values,period,*,wilder=False,seed_mean=True):
    out=[];seed=[];current=None;alpha=1/period if wilder else 2/(period+1)
    for value in values:
        if value is None:out.append(None);continue
        if current is None:
            if not seed_mean:current=value
            else:
                seed.append(value)
                if len(seed)<period:out.append(None);continue
                current=sum(seed)/period
        else:current=alpha*value+(1-alpha)*current
        out.append(current)
    return out


def psar_values(rows,step,maximum):
    falling=rows[1].low<rows[0].low and rows[0].low-rows[1].low>rows[1].high-rows[0].high
    sar=rows[0].high if falling else rows[0].low;extreme=rows[0].low if falling else rows[0].high;acceleration=step;out=[sar]
    for i in range(1,len(rows)):
        row=rows[i];previous=rows[i-1];sar+=acceleration*(extreme-sar)
        if falling:
            reverse=row.high>sar
            if row.low<extreme:extreme=row.low;acceleration=min(maximum,acceleration+step)
            sar=max(sar,previous.high,rows[max(0,i-2)].high)
        else:
            reverse=row.low<sar
            if row.high>extreme:extreme=row.high;acceleration=min(maximum,acceleration+step)
            sar=min(sar,previous.low,rows[max(0,i-2)].low)
        if reverse:
            sar=extreme;falling=not falling;extreme=row.low if falling else row.high;acceleration=step
        out.append(sar)
    return out


def features(rows,p):
    c=[r.close for r in rows];h=[r.high for r in rows];l=[r.low for r in rows];o=[r.open for r in rows];n=len(rows)
    sma_f=average(c,p.sma_fast);sma_s=average(c,p.sma_slow);ema_f=smooth(c,p.ema_fast);ema_s=smooth(c,p.ema_slow)
    macd_f=smooth(c,p.macd_fast);macd_s=smooth(c,p.macd_slow)
    macd=[a-b if a is not None and b is not None else None for a,b in zip(macd_f,macd_s)];macd_signal=smooth(macd,p.macd_signal)
    histogram=[a-b if a is not None and b is not None else None for a,b in zip(macd,macd_signal)]
    gains=[None]+[max(b-a,0) for a,b in zip(c,c[1:])];losses=[None]+[max(a-b,0) for a,b in zip(c,c[1:])]
    gain=smooth(gains,p.rsi_period,wilder=True);loss=smooth(losses,p.rsi_period,wilder=True)
    rsi=[None if a is None or b is None else 50 if a==b==0 else 100 if b==0 else 100-100/(1+a/b) for a,b in zip(gain,loss)]
    tr=[None]+[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,n)]
    atr=smooth(tr,p.atr_period,wilder=True);adx_tr=smooth(tr,p.adx_period,wilder=True)
    plus=[None];minus=[None]
    for i in range(1,n):
        up=h[i]-h[i-1];down=l[i-1]-l[i];plus.append(up if up>down and up>0 else 0.);minus.append(down if down>up and down>0 else 0.)
    plus=smooth(plus,p.adx_period,wilder=True);minus=smooth(minus,p.adx_period,wilder=True)
    di_p=[None if a is None or t is None else 100*a/t if t else 0 for a,t in zip(plus,adx_tr)]
    di_m=[None if a is None or t is None else 100*a/t if t else 0 for a,t in zip(minus,adx_tr)]
    dx=[None if a is None or b is None else 100*abs(a-b)/(a+b) if a+b else 0 for a,b in zip(di_p,di_m)];adx=smooth(dx,p.adx_period,wilder=True)
    mean=average(c,p.bb_period);std=[]
    for i,mid in enumerate(mean):std.append(None if mid is None else math.sqrt(sum((v-mid)**2 for v in c[i-p.bb_period+1:i+1])/p.bb_period))
    upper=[None if m is None else m+p.bb_std*s for m,s in zip(mean,std)];lower=[None if m is None else m-p.bb_std*s for m,s in zip(mean,std)]
    stoch=[]
    for i,value in enumerate(c):
        if i<p.stoch_period-1:stoch.append(None);continue
        hi=max(h[i-p.stoch_period+1:i+1]);lo=min(l[i-p.stoch_period+1:i+1]);stoch.append(100*(value-lo)/(hi-lo) if hi>lo else 50.)
    stoch=average(stoch,p.stoch_smooth)
    tenkan=(max(h[-p.ichimoku_fast:])+min(l[-p.ichimoku_fast:]))/2;kijun=(max(h[-p.ichimoku_slow:])+min(l[-p.ichimoku_slow:]))/2
    ha_open=(o[0]+c[0])/2;ha_close=(o[0]+h[0]+l[0]+c[0])/4
    for i in range(1,n):ha_open=(ha_open+ha_close)/2;ha_close=(o[i]+h[i]+l[i]+c[i])/4
    kc_mid=smooth(c,p.kc_period);kc_range=smooth(tr,p.kc_period)
    vwap=None;day=rows[-1].epoch//86400*86400;session=[r for r in rows if r.epoch>=day]
    if session and session[0].epoch==day and all(r.volume is not None for r in session):
        total=sum(r.volume for r in session)
        if total>0:vwap=sum((r.high+r.low+r.close)/3*r.volume for r in session)/total
    return dict(close=c,open=o,high=h,low=l,sma_fast=sma_f,sma_slow=sma_s,ema_fast=ema_f,ema_slow=ema_s,ema_open=smooth(o,p.ema_fast,seed_mean=False),
        macd=macd,macd_signal=macd_signal,histogram=histogram,rsi=rsi,atr=atr,adx=adx,di_plus=di_p,di_minus=di_m,bb_upper=upper,bb_lower=lower,stoch=stoch,
        tenkan=tenkan,kijun=kijun,ha_open=ha_open,ha_close=ha_close,psar=psar_values(rows,p.psar_step,p.psar_max),kc_mid=kc_mid,kc_range=kc_range,vwap=vwap)


def rule_vote(name,f,p):
    c=f['close'];h=f['high'];l=f['low'];o=f['open'];last=c[-1]
    def side(a,b):return 'CALL' if a>b else 'PUT' if a<b else None
    def crossed(a,b):return 'CALL' if a[-2]<b[-2] and a[-1]>b[-1] else 'PUT' if a[-2]>b[-2] and a[-1]<b[-1] else None
    def oscillator():return 'CALL' if f['stoch'][-1]<p.stoch_low and f['rsi'][-1]<p.rsi_low else 'PUT' if f['stoch'][-1]>p.stoch_high and f['rsi'][-1]>p.rsi_high else None
    if name=='sma_rsi':return 'CALL' if f['sma_fast'][-1]>f['sma_slow'][-1] and f['rsi'][-1]<p.rsi_low else 'PUT' if f['sma_fast'][-1]<f['sma_slow'][-1] and f['rsi'][-1]>p.rsi_high else None
    if name=='macd_cross':return side(f['macd'][-1],f['macd_signal'][-1])
    if name=='sma_rsi_macd_combo':
        first=rule_vote('sma_rsi',f,p);return first if first==rule_vote('macd_cross',f,p) else None
    if name in ('bollinger_bands','bollinger_breakout'):
        direction='PUT' if last<f['bb_lower'][-1] else 'CALL' if last>f['bb_upper'][-1] else None
        return {'PUT':'CALL','CALL':'PUT'}.get(direction) if name=='bollinger_bands' else direction
    if name=='adx_trend':return side(f['di_plus'][-1],f['di_minus'][-1]) if f['adx'][-1]>p.adx_min else None
    if name=='ichimoku_base_conversion':return side(f['tenkan'],f['kijun'])
    if name=='breakout':return 'CALL' if last>max(h[-p.breakout_period-1:-1]) else 'PUT' if last<min(l[-p.breakout_period-1:-1]) else None
    if name=='trend_follow':return side(f['ema_fast'][-1],f['ema_slow'][-1]) if f['adx'][-1]>p.adx_min else None
    if name=='stoch_rsi':return oscillator()
    if name=='stoch_rsi_reversal':return oscillator() if f['adx'][-1]>=p.adx_min else None
    if name=='heikin_ashi':return side(f['ha_close'],f['ha_open'])
    if name=='candle_reversal':
        body=abs(last-o[-1]);upper=h[-1]-max(last,o[-1]);lower=min(last,o[-1])-l[-1]
        bull=last>o[-1] and c[-2]<o[-2] and last>=o[-2] and o[-1]<=c[-2]
        bear=last<o[-1] and c[-2]>o[-2] and last<=o[-2] and o[-1]>=c[-2]
        hammer=body>0 and lower>=p.reversal_wick_ratio*body and upper<=p.reversal_short_wick*body
        star=body>0 and upper>=p.reversal_wick_ratio*body and lower<=p.reversal_short_wick*body
        return 'CALL' if bull or hammer else 'PUT' if bear or star else None
    if name=='atr_breakout':return 'CALL' if last>h[-2]+f['atr'][-1]*p.atr_multiplier else 'PUT' if last<l[-2]-f['atr'][-1]*p.atr_multiplier else None
    if name=='psar':return side(last,f['psar'][-1])
    if name=='ema_cross_adx':return crossed(f['ema_fast'],f['ema_open']) if f['adx'][-1]>=p.ema_cross_adx_min else None
    if name=='golden_death_cross':return crossed(f['sma_fast'],f['sma_slow'])
    if name=='squeeze_momentum_breakout':
        mid=f['kc_mid'][-1];rng=f['kc_range'][-1]*p.kc_multiplier
        if f['bb_upper'][-1]<mid+rng and f['bb_lower'][-1]>mid-rng:return None
        return 'CALL' if last>f['bb_upper'][-1] and f['rsi'][-1]>p.momentum_rsi_high and f['histogram'][-1]>f['histogram'][-2] else 'PUT' if last<f['bb_lower'][-1] and f['rsi'][-1]<p.momentum_rsi_low and f['histogram'][-1]<f['histogram'][-2] else None
    if name in ('multi_confirm','harmonic_rsi_divergence'):
        if f['vwap'] is None:return None
        if name=='multi_confirm':
            ema=smooth(c,p.sma_fast)
            bull=sum((f['rsi'][-1]<p.rsi_low,c[-2]<ema[-2] and last>ema[-1],f['macd'][-1]>f['macd_signal'][-1],last>o[-1],last>f['vwap']))
            bear=sum((f['rsi'][-1]>p.rsi_high,c[-2]>ema[-2] and last<ema[-1],f['macd'][-1]<f['macd_signal'][-1],last<o[-1],last<f['vwap']))
            return 'CALL' if bull>=3 else 'PUT' if bear>=3 else None
        near=abs(last-f['vwap'])/f['vwap']<p.vwap_near
        return 'PUT' if near and p.bear_zone_low<=last<=p.bear_zone_high and c[-6]>c[-11] and f['rsi'][-6]<f['rsi'][-11] else 'CALL' if near and p.bull_zone_low<=last<=p.bull_zone_high and c[-6]<c[-11] and f['rsi'][-6]>f['rsi'][-11] else None
    raise ValueError('Regra desconhecida.')


def decide(votes,config):
    calls=[v['rule'] for v in votes if v['direction']=='CALL'];puts=[v['rule'] for v in votes if v['direction']=='PUT'];direction=None
    if len(calls)>=config.quorum and len(puts)>=config.quorum:
        if config.conflict=='majority' and len(calls)!=len(puts):direction='CALL' if len(calls)>len(puts) else 'PUT'
        reason='Sinais em conflito; aguardando.' if direction is None else 'Maioria definida entre os sinais em conflito.'
    elif len(calls)>=config.quorum or len(puts)>=config.quorum:
        direction='CALL' if len(calls)>=config.quorum else 'PUT';reason='Mínimo de votos atingido.'
    else:reason='Sem consenso: mínimo de '+str(config.quorum)+' votos não atingido.'
    agreeing=calls if direction=='CALL' else puts if direction=='PUT' else []
    agreement=100*len(agreeing)/len(votes)
    if direction and agreement<config.min_agreement_percent:direction=None;reason='Concordância abaixo da porcentagem configurada.'
    return dict(direction=direction,reason=reason,votes=votes,call_count=len(calls),put_count=len(puts),quorum=config.quorum,selected=len(votes),agreement_percent=round(agreement,2),agreeing=agreeing if direction else [])


def unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('Campo JSON repetido.')
        result[key]=value
    return result

class ConsensusStrategy:
    kind='consensus'
    def __init__(self,config):
        self.config=config;self.source=config.model_dump();self.text=json.dumps(self.source,ensure_ascii=False,sort_keys=True,separators=(',',':'))
        self.sha=hashlib.sha256(self.text.encode()).hexdigest();self.required=config.history
        self.data_spec=DataSpec(config.timeframe_seconds,config.history,volume='reported' if config.engine_revision=='1.0.0' and any(RULE_BY_ID[k][3] for k in config.rules) else 'none',
            plots=tuple({'type':'sma','period':period} for period in (config.parameters.sma_fast,config.parameters.sma_slow)))
    @classmethod
    def parse(cls,raw):
        if len(raw)>48000:raise ValueError('Configuração excede 48 KB.')
        try:return cls(ConsensusInput.model_validate(json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique_object)))
        except (UnicodeError,RecursionError,TypeError):raise ValueError('Configuração de consenso inválida.') from None
    def check_ready(self):
        if self.config.engine_revision=='upstream-a3c79c4':
            from .reference_client import check_ready
            check_ready()
    def evaluate(self,rows):
        if len(rows)<self.required:raise ValueError('Histórico insuficiente para o consenso.')
        recent=closed_series(rows,self.data_spec.timeframe,self.required,rows[-1].epoch+self.data_spec.timeframe,self.data_spec.volume)
        if self.config.engine_revision=='upstream-a3c79c4':
            from .reference_client import evaluate
            result=evaluate(recent,self.data_spec.timeframe,RULE_BY_ID)
            for vote in result['votes']:vote['name']=RULE_BY_ID[vote['rule']][1]
            return result
        p=self.config.parameters
        try:f=features(recent,p)
        except (OverflowError,ZeroDivisionError):raise ValueError('Indicadores fora da faixa numérica válida. Nenhuma entrada autorizada.') from None
        for value in f.values():
            if any(v is not None and not math.isfinite(v) for v in (value if isinstance(value,list) else [value])):raise ValueError('Indicadores não finitos. Nenhuma entrada autorizada.')
        votes=[]
        for name in self.config.rules:
            if RULE_BY_ID[name][3] and f['vwap'] is None:vote=None;note='VWAP exige o início completo do dia UTC e volume positivo.'
            else:
                vote=rule_vote(name,f,p);note=''
                if vote not in ('CALL','PUT',None):raise ValueError('Voto inválido.')
            votes.append(dict(rule=name,name=RULE_BY_ID[name][1],direction=vote,note=note))
        result=decide(votes,self.config)
        result.update(observations=from_series(f),indicator_epoch=recent[-1].epoch)
        return result
    def signal(self,rows,settings=None):return self.evaluate(rows)['direction']


def catalog():
    defaults=ConsensusInput().model_dump()
    original={**defaults,'engine_revision':'upstream-a3c79c4','rules':list(RULE_BY_ID),'conflict':'origin_first','description':'Funções e coletor originais isolados; dependências fixadas. Rentabilidade não comprovada.'}
    return dict(origin=ORIGIN,origin_commit=ORIGIN_COMMIT,engine_revision=ENGINE_REVISION,defaults=defaults,original_defaults=original,
        rules=[dict(id=k,name=n,description=d,requires_volume=v) for k,n,d,v in RULES],
        parameters=Parameters.model_json_schema()['properties'],timeframes=list(TIMEFRAMES))


def rule_statistics(journal,strategy_id,decay=.5,sha256=None):
    scope,params=journal.scope();stats={k:dict(rule=k,wins=0,losses=0,ties=0,score=.5,samples=0) for k in RULE_BY_ID}
    if sha256 is not None:scope+=' AND o.strategy_sha256=?';params=(*params,sha256)
    rows=journal.db.execute("SELECT o.id,o.profit,v.details FROM orders o JOIN consensus_votes v ON v.order_id=o.id WHERE o.status='settled' AND o.strategy_id=?"+scope+' ORDER BY o.settled DESC,o.id DESC LIMIT 1000',(strategy_id,*params)).fetchall()
    for row in reversed(rows):
        payload=json.loads(row['details']);agreeing=payload.get('agreeing',[]);factor=1+.1*max(0,len(agreeing)-1)
        for key in set(agreeing)&stats.keys():
            s=stats[key];profit=row['profit'];s['samples']+=1
            if profit==0:s['ties']+=1;continue
            s['wins' if profit>0 else 'losses']+=1;s['score']=max(0.,min(1.,s['score']+((1 if profit>0 else 0)-s['score'])*(1-decay)*factor))
    return dict(orders=len(rows),limit=1000,rules=[{**s,'score':round(s['score'],6)} for s in stats.values()],note='Pontuação retrospectiva de participação nos últimos 1.000 contratos desta conta/versão; não é probabilidade de acerto e não altera entradas.')
