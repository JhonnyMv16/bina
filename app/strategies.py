"""Versioned declarative strategies. JSON is interpreted, never executed as Python/JS."""
from __future__ import annotations
import hashlib
import json
import math
import re
import time
import secrets
from .core import ema
from .market_data import DataSpec,TIMEFRAMES
from .python_strategy import PythonStrategy
from .consensus import ConsensusStrategy
from .ai_strategy import AI_ID,AIMarker,ai_metadata

BUILTIN='builtin:ema-rsi'
MAX_BYTES=48_000
PRICES={'open','high','low','close'}
OPS={'gt','gte','lt','lte','eq','crosses_above','crosses_below'}


def fail(message):raise ValueError('Script de estratégia inválido: '+message)


def exact(value,keys):
    if not isinstance(value,dict) or set(value)!=set(keys):fail('campos inesperados ou ausentes.')


def integer(value,low,high):
    if type(value) is not int or not low<=value<=high:fail(f'use inteiro entre {low} e {high}.')


def no_duplicates(pairs):
    out={}
    for key,value in pairs:
        if key in out:fail('chaves JSON duplicadas.')
        out[key]=value
    return out


class Strategy:
    kind="json"
    def __init__(self,source):
        exact(source,{'schema_version','name','version','description','timeframe_seconds','min_candles','indicators','entry'})
        integer(source['schema_version'],1,1);integer(source['timeframe_seconds'],60,86400)
        if source['timeframe_seconds'] not in TIMEFRAMES:fail('timeframe_seconds não suportado.')
        integer(source['min_candles'],20,480)
        for key,minimum,maximum in [('name',3,80),('description',0,600),('version',1,32)]:
            value=source[key]
            if not isinstance(value,str) or (len(value.strip())<minimum or len(value)>maximum) or any(ord(c)<32 for c in value):fail(f'{key} inválido.')
        if not re.fullmatch(r'[A-Za-z0-9._-]+',source['version']):fail('versão inválida.')
        indicators=source['indicators']
        if not isinstance(indicators,dict) or len(indicators)>12:fail('use até 12 indicadores.')
        periods=[1]
        for name,indicator in indicators.items():
            if not re.fullmatch(r'[a-z][a-z0-9_]{0,31}',name) or name in PRICES:fail('nome de indicador inválido ou reservado.')
            exact(indicator,{'type','period','source'})
            if indicator['type'] not in ('ema','sma','rsi') or indicator['source'] not in PRICES:fail('indicador ou série não suportado.')
            integer(indicator['period'],2,150);periods.append(indicator['period'])
        self.required=max(source['min_candles'],max(periods)*3+12)
        self.data_spec=DataSpec(source['timeframe_seconds'],self.required,plots=tuple({'type':p['type'],'period':p['period']} for p in indicators.values() if p['type'] in ('sma','ema') and p['source']=='close')[:4])
        exact(source['entry'],{'call','put'})
        self.nodes=0;self.names=PRICES|set(indicators)
        for rule in source['entry'].values():self.validate_rule(rule,0)
        self.source=json.loads(json.dumps(source,allow_nan=False))
        self.text=json.dumps(self.source,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
        if len(self.text.encode())>MAX_BYTES:fail('arquivo excede 48 KB.')
        self.sha=hashlib.sha256(self.text.encode()).hexdigest()

    @classmethod
    def parse(cls,raw):
        if len(raw)>MAX_BYTES:fail('arquivo excede 48 KB.')
        try:
            source=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=no_duplicates)
            return cls(source)
        except (UnicodeError,RecursionError,TypeError,KeyError,json.JSONDecodeError):
            fail('envie JSON UTF-8 no formato do arquivo base.')

    def operand(self,value):
        if not isinstance(value,dict):fail('operando deve ser um objeto.')
        if set(value)=={'value'}:
            n=value['value']
            if type(n) not in (int,float) or abs(n)>1e9 or not math.isfinite(n):fail('constante numérica inválida.')
        else:
            exact(value,{'series','offset'})
            if not isinstance(value['series'],str) or value['series'] not in self.names:fail('série desconhecida.')
            integer(value['offset'],0,10)

    def validate_rule(self,rule,depth):
        self.nodes+=1
        if depth>6 or self.nodes>80:fail('limite de profundidade/quantidade de regras excedido.')
        if isinstance(rule,dict) and (set(rule)=={'all'} or set(rule)=={'any'}):
            children=next(iter(rule.values()))
            if not isinstance(children,list) or not 1<=len(children)<=12:fail('grupo deve ter de 1 a 12 regras.')
            for child in children:self.validate_rule(child,depth+1)
        else:
            exact(rule,{'left','op','right'})
            if not isinstance(rule['op'],str) or rule['op'] not in OPS:fail('comparação não suportada.')
            self.operand(rule['left']);self.operand(rule['right'])

    def signal(self,candles,settings=None):
        if len(candles)<self.required:return None
        rows=candles[-self.required:]
        series={name:[getattr(c,name) for c in rows] for name in PRICES}
        for name,spec in self.source['indicators'].items():
            values=series[spec['source']];period=spec['period'];kind=spec['type']
            if kind=='ema':out=ema(values,period)
            else:
                total=[0.0];gains=[0.0];losses=[0.0]
                for i,v in enumerate(values):
                    total.append(total[-1]+v)
                    if i:
                        move=v-values[i-1];gains.append(gains[-1]+max(move,0));losses.append(losses[-1]+max(-move,0))
                out=[]
                for i in range(len(values)):
                    if kind=='sma':out.append((total[i+1]-total[max(0,i-period+1)])/min(period,i+1))
                    elif i<period:out.append(None)
                    else:
                        gain=gains[i]-gains[i-period];loss=losses[i]-losses[i-period]
                        out.append(50 if gain==loss==0 else 100 if loss==0 else 100-100/(1+gain/loss))
            series[name]=out
        def value(operand,previous=0):
            return operand['value'] if 'value' in operand else series[operand['series']][-1-operand['offset']-previous]
        def matches(rule):
            if 'all' in rule:return all(matches(r) for r in rule['all'])
            if 'any' in rule:return any(matches(r) for r in rule['any'])
            a,b=value(rule['left']),value(rule['right']);op=rule['op']
            if a is None or b is None:return False
            if op=='crosses_above':return value(rule['left'],1)<=value(rule['right'],1) and a>b
            if op=='crosses_below':return value(rule['left'],1)>=value(rule['right'],1) and a<b
            return {'gt':lambda:a>b,'gte':lambda:a>=b,'lt':lambda:a<b,'lte':lambda:a<=b,'eq':lambda:a==b}[op]()
        call,put=(matches(self.source['entry'][key]) for key in ('call','put'))
        return ('CALL' if call else 'PUT') if call!=put else None


def parse_strategy(raw,kind):
    if kind=='python':return PythonStrategy.parse(raw)
    if kind=='consensus':return ConsensusStrategy.parse(raw)
    if kind!='json':raise ValueError('Formato de estratégia inválido.')
    # JSON exports from the dashboard remain importable, without executable code.
    try:source=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=no_duplicates)
    except (ValueError,UnicodeError,RecursionError):return Strategy.parse(raw)
    return ConsensusStrategy.parse(raw) if isinstance(source,dict) and source.get('engine')=='alexis-consensus' else Strategy.parse(raw)


class StrategyStore:
    def __init__(self,journal):
        self.journal=journal;self.db=journal.shared.db if journal.shared else journal.db
        self.db.execute('CREATE TABLE IF NOT EXISTS strategies(id TEXT PRIMARY KEY,source TEXT NOT NULL,sha256 TEXT NOT NULL UNIQUE,created REAL NOT NULL)')
        columns={r['name'] for r in self.db.execute('PRAGMA table_info(strategies)')}
        if 'kind' not in columns:self.db.execute("ALTER TABLE strategies ADD COLUMN kind TEXT NOT NULL DEFAULT 'json'")
        self.db.execute('CREATE TABLE IF NOT EXISTS strategy_revisions(strategy_id TEXT NOT NULL,sha256 TEXT NOT NULL,source TEXT NOT NULL,archived REAL NOT NULL,PRIMARY KEY(strategy_id,sha256))')
        self.db.execute('CREATE TABLE IF NOT EXISTS strategy_visibility(strategy_id TEXT PRIMARY KEY,hidden INTEGER NOT NULL CHECK(hidden IN (0,1)))')
        self.db.commit()

    def is_hidden(self,identifier):
        row=self.db.execute('SELECT hidden FROM strategy_visibility WHERE strategy_id=?',(identifier,)).fetchone()
        return bool(row and row['hidden'])

    def set_hidden(self,identifier,hidden):
        self.get(identifier)
        self.db.execute('INSERT INTO strategy_visibility(strategy_id,hidden) VALUES(?,?) ON CONFLICT(strategy_id) DO UPDATE SET hidden=excluded.hidden',(identifier,int(hidden)))
        self.db.commit()
        return self.metadata(identifier,self.journal.config())

    def edit_consensus(self,identifier,config):
        old=self.get(identifier)
        if not isinstance(old,ConsensusStrategy):raise ValueError('Escolha um consenso.')
        new=ConsensusStrategy(config)
        if new.sha==old.sha:return self.metadata(identifier,self.journal.config())
        for row in self.db.execute('SELECT id FROM strategies WHERE id<>?',(identifier,)).fetchall():
            other=self.get(row['id'])
            if other.sha==new.sha or (other.source['name'].casefold()==new.source['name'].casefold() and other.source['version']==new.source['version']):raise ValueError('Outro perfil já usa essa configuração ou nome/versão.')
        try:
            self.db.execute('INSERT OR IGNORE INTO strategy_revisions(strategy_id,sha256,source,archived) VALUES(?,?,?,?)',(identifier,old.sha,old.text,time.time()))
            self.db.execute('UPDATE strategies SET source=?,sha256=? WHERE id=?',(new.text,new.sha,identifier));self.db.commit()
        except Exception:self.db.rollback();raise
        return self.metadata(identifier,self.journal.config())

    def selected(self,mode=None):
        return self.journal.integration('strategy_'+(mode or self.journal.mode),BUILTIN)

    def get(self,identifier):
        if identifier==BUILTIN:return None
        if identifier==AI_ID:return AIMarker()
        row=self.db.execute('SELECT source,sha256,kind FROM strategies WHERE id=?',(identifier,)).fetchone()
        if not row:raise ValueError('Estratégia não encontrada. Selecione uma estratégia válida.')
        strategy=parse_strategy(row['source'].encode(),row['kind'])
        if strategy.sha!=row['sha256']:raise ValueError('Integridade do script inválida. Operação bloqueada.')
        return strategy

    def metadata(self,identifier,config):
        if identifier==AI_ID:return {**ai_metadata(self.journal),'hidden':self.is_hidden(identifier)}
        strategy=self.get(identifier)
        if strategy is None:return dict(id=BUILTIN,name='EMA + RSI integrada',version='1',sha256='builtin',builtin=True,hidden=self.is_hidden(identifier),required_candles=config.slow*3+2,format='builtin',description='EMA configurável e RSI simples de 14 períodos. Experimental.')
        return dict(id=identifier,name=strategy.source['name'],version=strategy.source['version'],sha256=strategy.sha,builtin=False,hidden=self.is_hidden(identifier),format=strategy.kind,required_candles=strategy.required,description=strategy.source['description'],data_requirements=strategy.data_spec.public())

    def list(self):
        config=self.journal.config()
        return [self.metadata(BUILTIN,config)]+[{**self.metadata(row['id'],config),'created':row['created']} for row in self.db.execute('SELECT id,created FROM strategies ORDER BY created DESC')]+[self.metadata(AI_ID,config)]

    def add(self,raw,kind='json'):
        if kind not in ('json','python','consensus'):raise ValueError('Formato de estratégia inválido.')
        strategy=parse_strategy(raw,kind);kind=strategy.kind
        if self.db.execute('SELECT 1 FROM strategies WHERE sha256=?',(strategy.sha,)).fetchone():raise ValueError('Esse script já foi cadastrado.')
        for row in self.db.execute('SELECT id FROM strategies').fetchall():
            existing=self.get(row['id']).source
            if existing['name'].casefold()==strategy.source['name'].casefold() and existing['version']==strategy.source['version']:
                raise ValueError('Esse nome e versão já existem. Incremente a versão ao alterar regras.')
        if self.db.execute('SELECT COUNT(*) FROM strategies').fetchone()[0]>=100:raise ValueError('Limite de 100 scripts. Remova uma versão sem uso antes de cadastrar outra.')
        identifier='script:'+strategy.sha[:24]
        if self.db.execute('SELECT 1 FROM strategies WHERE id=?',(identifier,)).fetchone():identifier+=':'+secrets.token_hex(6)
        self.db.execute('INSERT INTO strategies(id,source,sha256,created,kind) VALUES(?,?,?,?,?)',(identifier,strategy.text,strategy.sha,time.time(),kind));self.db.commit()
        return self.metadata(identifier,self.journal.config())

    def select(self,identifier,mode):
        self.get(identifier)
        self.journal.save_integration('strategy_'+mode,identifier)

    def references(self,identifier):
        registry=self.journal.integration('trading_accounts',{});out=[]
        migrated=set()
        for key,c in registry.items():
            assets=self.journal.integration(key+':operations_'+c['mode'])
            if assets is not None:
                old=self.journal.integration('account_'+c['mode'],{})
                if old.get('account_id')==c['account_id']:migrated.add(c['mode'])
            elif c.get('legacy'):assets=self.journal.integration('operations_'+c['mode'],[])
            out.extend(dict(account=c['account_id'],mode=c['mode'],symbol=a['symbol']) for a in assets or [] if a['strategy_id']==identifier)
        if not self.journal.namespace:
            for mode in ('demo','real'):
                if mode not in migrated:
                    assets=self.journal.integration('operations_'+mode)
                    if assets is None and self.selected(mode)==identifier:out.append(dict(mode=mode,symbol='legado'))
                    out.extend(dict(mode=mode,symbol=a['symbol']) for a in assets or [] if a['strategy_id']==identifier)
        return out

    def remove(self,identifier):
        if identifier in (BUILTIN,AI_ID):raise ValueError('A estratégia integrada não pode ser removida.')
        self.get(identifier)
        if self.references(identifier):raise ValueError('Troque a estratégia dos pares que usam esta versão em Operações antes de removê-la.')
        self.db.execute('DELETE FROM strategies WHERE id=?',(identifier,))
        self.db.execute('DELETE FROM strategy_visibility WHERE strategy_id=?',(identifier,));self.db.commit()
