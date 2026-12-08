"""Experimental rules and durable order journal. No claim of profitability."""
from __future__ import annotations
import csv
import io
import json
import math
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator

TZ = ZoneInfo('America/Bahia')


class Settings(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    symbol: str = Field(default='frxEURUSD', pattern=r'^\w{2,30}$')
    stake: float = Field(default=1, ge=0.35, le=100)
    fast: int = Field(default=9, ge=2, le=50)
    slow: int = Field(default=21, ge=3, le=100)
    duration_minutes: int = Field(default=5, ge=1, le=60)
    daily_loss_limit: float = Field(default=5, ge=0.35, le=10000)
    daily_profit_limit: float = Field(default=5, gt=0, le=10000)
    max_trades: int = Field(default=10, ge=1, le=500)
    max_consecutive_losses: int = Field(default=3, ge=1, le=20)
    min_payout: float = Field(default=0.8, ge=0.1, le=2)
    news_filter: bool = False
    allowed_hours: list[int] = Field(default_factory=lambda:list(range(24)), min_length=1, max_length=24)
    cooldown_seconds: int = Field(default=60, ge=0, le=86400)
    max_open_trades:int=Field(default=5,ge=1,le=5)
    max_open_stake:float=Field(default=5,ge=.35,le=500)

    @model_validator(mode='after')
    def coherent(self):
        if self.fast >= self.slow:
            raise ValueError('A média rápida deve ser menor que a lenta.')
        if self.stake > self.daily_loss_limit:
            raise ValueError('O valor da entrada supera o limite de perdas.')
        if len(set(self.allowed_hours)) != len(self.allowed_hours) or any(h < 0 or h > 23 for h in self.allowed_hours):
            raise ValueError('Horários devem ser horas únicas de 0 a 23.')
        return self


class Candle(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    epoch: int = Field(ge=0)
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)

    volume: float | None = Field(default=None,ge=0)
    volume_type: str | None = Field(default=None,pattern=r'^(real|tick)$')

    @field_validator('epoch','open','high','low','close','volume',mode='before')
    @classmethod
    def numeric_not_boolean(cls,value):
        if isinstance(value,bool):raise ValueError('Valores OHLCV devem ser números, não booleanos.')
        return value

    @field_validator('volume','volume_type',mode='before')
    @classmethod
    def blank_volume(cls,value):return None if value=='' else value

    @model_validator(mode='after')
    def coherent(self):
        if (self.volume is None)!=(self.volume_type is None):raise ValueError('Volume exige quantidade e tipo explícitos; não é presumido pelo OHLC.')
        if self.low > min(self.open, self.close) or self.high < max(self.open, self.close) or self.low > self.high:
            raise ValueError('OHLC inconsistente.')
        return self


def ema(values: list[float], length: int) -> list[float]:
    if not values:
        return []
    out = [values[0]]
    alpha = 2 / (length + 1)
    for value in values[1:]:
        out.append(alpha * value + (1 - alpha) * out[-1])
    return out


def signal(candles: list[Candle], settings: Settings) -> str | None:
    """EMA crossing confirmed on a CLOSED minute, with 14-period RSI filter."""
    if len(candles) < settings.slow * 3 + 2:
        return None
    closes = [c.close for c in candles]
    fast, slow = ema(closes, settings.fast), ema(closes, settings.slow)
    moves = [b - a for a, b in zip(closes[-15:-1], closes[-14:])]
    gains = sum(max(x, 0) for x in moves) / 14
    losses = sum(max(-x, 0) for x in moves) / 14
    rsi = 50 if gains == losses == 0 else (100 if losses == 0 else 100 - 100 / (1 + gains / losses))
    if fast[-2] <= slow[-2] and fast[-1] > slow[-1] and 50 < rsi < 70:
        return 'CALL'
    if fast[-2] >= slow[-2] and fast[-1] < slow[-1] and 30 < rsi < 50:
        return 'PUT'
    return None


def day_start(now: float) -> float:
    return datetime.fromtimestamp(now, TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


class Journal:
    def __init__(self, path: str, *, shared=None, provider="deriv"):
        self.provider = provider
        self.shared = shared
        self.path = path
        self.namespace = None
        self.isolated = False
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS orders(
          id INTEGER PRIMARY KEY, account TEXT NOT NULL, symbol TEXT NOT NULL,
          candle INTEGER NOT NULL, direction TEXT NOT NULL, stake REAL NOT NULL,
          created REAL NOT NULL, status TEXT NOT NULL, contract_id TEXT,
          profit REAL, settled REAL, UNIQUE(account,symbol,candle));
        CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY, created REAL NOT NULL, message TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, created REAL NOT NULL, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS consensus_votes(order_id INTEGER PRIMARY KEY,details TEXT NOT NULL);
        CREATE UNIQUE INDEX IF NOT EXISTS unique_contract ON orders(contract_id) WHERE contract_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS integrations(name TEXT PRIMARY KEY, value TEXT NOT NULL);
        ''')
        self.db.execute('CREATE TABLE IF NOT EXISTS history_hidden(order_id INTEGER PRIMARY KEY)')
        self.db.execute('CREATE TABLE IF NOT EXISTS counter_hidden(order_id INTEGER PRIMARY KEY)')
        self.db.execute("CREATE TABLE IF NOT EXISTS counter_resets(account TEXT NOT NULL,mode TEXT NOT NULL,currency TEXT NOT NULL,symbol TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(account,mode,currency,symbol))")
        self.db.execute('CREATE TABLE IF NOT EXISTS trade_evidence(order_id INTEGER PRIMARY KEY,evidence TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS trade_observations(order_id INTEGER PRIMARY KEY,samples TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS loss_reviews(order_id INTEGER PRIMARY KEY,revision INTEGER NOT NULL,summary TEXT NOT NULL,review TEXT NOT NULL,created REAL NOT NULL)')
        columns = {r['name'] for r in self.db.execute('PRAGMA table_info(orders)')}
        for name, declaration in [('mode',"TEXT NOT NULL DEFAULT 'demo'"),('currency',"TEXT NOT NULL DEFAULT ''"),('strategy_id',"TEXT NOT NULL DEFAULT 'builtin:ema-rsi'"),('strategy_name',"TEXT NOT NULL DEFAULT 'EMA + RSI integrada'"),('strategy_version',"TEXT NOT NULL DEFAULT '1'"),('strategy_sha256',"TEXT NOT NULL DEFAULT 'builtin'"),('cycle_id',"INTEGER NOT NULL DEFAULT 0"),('execution_details',"TEXT NOT NULL DEFAULT '{}'"),('opened_at','REAL'),('entry_price','REAL'),('exit_price','REAL'),('broker_started_at','REAL'),('broker_expiry_at','REAL'),('broker_settled_at','REAL')]:
            if name not in columns:
                self.db.execute(f'ALTER TABLE orders ADD COLUMN {name} {declaration}')
        self.db.execute('CREATE INDEX IF NOT EXISTS orders_pending_scope ON orders(status,account,mode)')
        self.db.execute('CREATE INDEX IF NOT EXISTS orders_history_scope ON orders(account,mode,created)')
        self.db.execute('CREATE INDEX IF NOT EXISTS orders_pair_scope ON orders(account,mode,symbol,id)')
        self.db.execute('CREATE INDEX IF NOT EXISTS orders_account_results ON orders(account,mode,status,settled,id)')
        self.db.execute('CREATE INDEX IF NOT EXISTS orders_cycle_scope ON orders(cycle_id,account,mode,symbol,settled,id)')
        # Existing saved configurations keep their previous single-position exposure.
        for row in self.db.execute('SELECT id,value FROM config').fetchall():
            value=json.loads(row['value'])
            if 'max_open_trades' not in value:
                value.update(max_open_trades=1,max_open_stake=value.get('stake',1))
                self.db.execute('UPDATE config SET value=? WHERE id=?',(json.dumps(value),row['id']))
        self.account = None
        self.mode = 'demo'
        self.currency = ''
        self.db.execute("CREATE TABLE IF NOT EXISTS entry_rejections(id INTEGER PRIMARY KEY,account TEXT NOT NULL,mode TEXT NOT NULL,currency TEXT NOT NULL,symbol TEXT NOT NULL,candle INTEGER NOT NULL,direction TEXT NOT NULL,stake REAL NOT NULL,stage TEXT NOT NULL,reason TEXT NOT NULL,created REAL NOT NULL,UNIQUE(account,mode,symbol,candle,stage))")
        self.db.commit()

    def reject_entry(self,asset,candle,direction,stage,reason):
        self.db.execute("INSERT OR IGNORE INTO entry_rejections(account,mode,currency,symbol,candle,direction,stake,stage,reason,created) VALUES(?,?,?,?,?,?,?,?,?,?)",(self.account,self.mode,self.currency,asset.symbol,candle,direction,asset.stake,stage,reason[:500],time.time()))
        self.db.commit()

    def rejections(self,limit=50):
        return [dict(r) for r in self.db.execute("SELECT * FROM entry_rejections WHERE account=? AND mode=? ORDER BY id DESC LIMIT ?",(self.account,self.mode,limit))]

    def config(self) -> Settings:
        if self.namespace:
            return Settings.model_validate(self.integration("account_config",{}))
        row = self.db.execute('SELECT value FROM config WHERE id=?',(2 if self.mode == 'real' else 1,)).fetchone()
        return Settings.model_validate_json(row['value']) if row else Settings()

    def save_config(self, config: Settings):
        if self.namespace:
            self.save_integration("account_config",config.model_dump());return
        self.db.execute('INSERT OR REPLACE INTO config VALUES(?,?)', (2 if self.mode == 'real' else 1,config.model_dump_json()))
        self.db.commit()

    def log(self, message: str):
        self.db.execute('INSERT INTO logs(created,message) VALUES(?,?)', (time.time(), message))
        self.db.execute('DELETE FROM logs WHERE id < (SELECT COALESCE(MAX(id),0)-1000 FROM logs)')
        self.db.commit()

    def uncertain_any(self):
        if self.isolated:
            linked={(c['account_id'],c['mode']) for c in self.integration('trading_accounts',{}).values() if c.get('provider','deriv')==self.provider}
            if any((r['account'],r['mode']) not in linked for r in self.db.execute("SELECT account,mode FROM orders WHERE status IN ('pending','open','uncertain')")):return True
        return bool(self.db.execute("SELECT 1 FROM orders WHERE status IN ('pending','uncertain') OR (status='open' AND contract_id IS NULL) LIMIT 1").fetchone())

    def unresolved(self):
        if self.isolated:
            return [dict(x) for x in self.db.execute("SELECT * FROM orders WHERE status IN ('pending','open','uncertain') AND account=? AND mode=? ORDER BY id",(self.account,self.mode))]
        return [dict(x) for x in self.db.execute("SELECT * FROM orders WHERE status IN ('pending','open','uncertain') ORDER BY id")]

    def reserve(self, account, config, candle, direction, strategy=None,cycle_id=0,analysis=None,execution=None,evidence=None):
        strategy=strategy or {'id':'builtin:ema-rsi','name':'EMA + RSI integrada','version':'1','sha256':'builtin'}
        cur = self.db.execute('''INSERT INTO orders(account,symbol,candle,direction,stake,created,status,mode,currency,strategy_id,strategy_name,strategy_version,strategy_sha256,cycle_id)
            VALUES(?,?,?,?,?,?,'pending',?,?,?,?,?,?,?)''', (account, config.symbol, candle, direction, config.stake, time.time(),self.mode,self.currency,strategy['id'],strategy['name'],strategy['version'],strategy['sha256'],cycle_id))
        if execution is not None:
            try:self.db.execute('UPDATE orders SET execution_details=? WHERE id=?',(json.dumps(execution,allow_nan=False,separators=(',',':')),cur.lastrowid))
            except Exception:self.db.rollback();raise
        if analysis is not None:
            try:self.db.execute('INSERT INTO consensus_votes(order_id,details) VALUES(?,?)',(cur.lastrowid,json.dumps(analysis,allow_nan=False,separators=(',',':'))))
            except Exception:self.db.rollback();raise
        if evidence is not None:
            try:
                raw=json.dumps(evidence,allow_nan=False,separators=(',',':'))
                if len(raw.encode())>160000:raise ValueError('Snapshot excedeu o limite.')
                self.db.execute('INSERT INTO trade_evidence(order_id,evidence) VALUES(?,?)',(cur.lastrowid,raw))
            except Exception:self.db.rollback();raise
        self.db.commit()  # intent AND vote snapshot BEFORE any buy request; survives termination
        return cur.lastrowid

    def update(self, order_id, **kwargs):
        if not kwargs or not set(kwargs) <= {'status', 'contract_id', 'profit', 'settled','stake','opened_at','entry_price','exit_price','broker_started_at','broker_expiry_at','broker_settled_at'}:
            raise ValueError('Campos inválidos.')
        self.db.execute('UPDATE orders SET ' + ','.join(k+'=?' for k in kwargs) + ' WHERE id=?', (*kwargs.values(), order_id))
        self.db.commit()

    def metrics(self, now=None):
        start = day_start(now if now is not None else time.time())
        scope, params = self.scope()
        rows = [dict(x) for x in self.db.execute("SELECT * FROM orders WHERE status='settled'"+scope+" ORDER BY settled DESC,id DESC",params)]
        today = [r for r in rows if r['settled'] >= start]
        loss_run = 0
        for row in rows:
            if row['profit'] < 0:
                loss_run += 1
            else:
                break
        attempts = self.db.execute("SELECT COUNT(*) FROM orders WHERE created>=? AND status!='rejected'"+scope, (start,*params)).fetchone()[0]
        confirmed = self.db.execute("SELECT COALESCE(SUM(stake),0) FROM orders WHERE created>=? AND status IN ('open','settled')"+scope,(start,*params)).fetchone()[0]
        return dict(pnl=round(sum(r['profit'] for r in today), 4),
                    gross_loss=round(sum(-min(r['profit'], 0) for r in today), 4),
                    trades=attempts, settled=len(today), wins=sum(r['profit'] > 0 for r in today),
                    losses=sum(r['profit'] < 0 for r in today), ties=sum(r['profit'] == 0 for r in today),
                    staked=round(confirmed,4), gross_gain=round(sum(max(r['profit'],0) for r in today),4),
                    returned=round(sum(r['stake']+r['profit'] for r in today),4), consecutive_losses=loss_run)

    def scope(self):
        if self.account is None:
            return '', ()
        return ' AND account=? AND mode=?', (self.account,self.mode)

    def integration(self, name, default=None):
        if self.namespace and (name in ("account_config","reconnection") or name.startswith("operations_") or name.startswith("strategy_")):
            name=self.namespace+":"+name
        row=(self.shared.db if self.shared else self.db).execute('SELECT value FROM integrations WHERE name=?',(name,)).fetchone()
        return json.loads(row['value']) if row else default

    def save_integration(self,name,value):
        if self.namespace and (name in ("account_config","reconnection") or name.startswith("operations_") or name.startswith("strategy_")):
            name=self.namespace+":"+name
        db=self.shared.db if self.shared else self.db
        db.execute('INSERT OR REPLACE INTO integrations VALUES(?,?)',(name,json.dumps(value)))
        db.commit()

    def exposure(self):
        rows=self.unresolved()
        current=[r for r in rows if (self.account is None or r['account']==self.account) and r['mode']==self.mode and (not self.currency or not r['currency'] or r['currency']==self.currency)]
        mixed=len({r['currency'] for r in current if r['currency']})>1
        return dict(count=len(current),stake=0 if mixed else round(sum(r['stake'] for r in current),6),foreign=len(current)!=len(rows) or mixed,
                    uncertain=self.uncertain_any() or len(current)!=len(rows) or mixed or any(r['status'] in ('pending','uncertain') or not r['contract_id'] for r in rows))
    def limit_reason(self,config,now=None):
        m=self.metrics(now)
        if m['gross_loss']>=config.daily_loss_limit-1e-9:return 'Limite diário de perdas atingido.'
        if m['pnl']>=config.daily_profit_limit:return 'Meta diária atingida; novas entradas suspensas.'
        if m['trades']>=config.max_trades:return 'Quantidade máxima de operações do dia atingida.'
        if m['consecutive_losses']>=config.max_consecutive_losses:return 'Limite de perdas consecutivas atingido.'
        return None
    def capacity_reason(self,config):
        if self.uncertain_any():return "Existe compra sem confirmação. Todas as novas entradas estão bloqueadas."
        rows=self.unresolved()
        if any(r['status'] in ('pending','uncertain') or not r['contract_id'] for r in rows):return 'Existe compra sem confirmação. Todas as novas entradas estão bloqueadas.'
        if any((self.account is not None and r['account']!=self.account) or r['mode']!=self.mode or (self.currency and r['currency'] and r['currency']!=self.currency) for r in rows):return 'Há operação de outra conta, modo ou moeda aguardando conferência.'
        if any(r['symbol']==config.symbol for r in rows):return 'Já existe uma operação aberta neste par.'
        if len(rows)>=config.max_open_trades:return 'Máximo de operações simultâneas da conta atingido.'
        if sum(r['stake'] for r in rows)+config.stake>config.max_open_stake+1e-9:return 'Capacidade total em operações abertas atingida.'
        return None

    def risk_reason(self,config,now=None):
        rows=self.unresolved()
        if any(r['status'] in ('pending','uncertain') or not r['contract_id'] for r in rows):return 'Existe compra sem confirmação. Confira o extrato; novas entradas bloqueadas.'
        if any((self.account is not None and r['account']!=self.account) or r['mode']!=self.mode or (self.currency and r['currency'] and r['currency']!=self.currency) for r in rows):return 'Existe operação de outra conta, modo ou moeda aguardando conferência.'
        reason=self.limit_reason(config,now)
        if reason:return reason
        if any(r['symbol']==config.symbol for r in rows):return 'Já existe uma operação aberta neste par.'
        if len(rows)>=config.max_open_trades:return 'Máximo de operações simultâneas atingido.'
        exposure=sum(r['stake'] for r in rows)
        if exposure+config.stake>config.max_open_stake+1e-9:return 'Limite de valor total em operações abertas atingido.'
        if self.metrics(now)['gross_loss']+exposure+config.stake>config.daily_loss_limit+1e-9:return 'Orçamento diário de perdas insuficiente: inclui entradas ainda abertas.'
        return None

    def history(self, limit=100, offset=0,start=None,end=None,status=None,symbol=None,count_only=False,visible_only=False):
        scope,params=self.scope()
        where=' WHERE 1=1'+scope;values=list(params)
        if visible_only:where+=' AND NOT EXISTS(SELECT 1 FROM history_hidden h WHERE h.order_id=orders.id)'
        for condition,value in [('created>=?',start),('created<?',end),('status=?',status),('symbol=?',symbol)]:
            if value is not None:where+=' AND '+condition;values.append(value)
        if count_only:return self.db.execute('SELECT COUNT(*) FROM orders'+where,values).fetchone()[0]
        return [dict(x) for x in self.db.execute('SELECT orders.*,EXISTS(SELECT 1 FROM consensus_votes WHERE order_id=orders.id) AS consensus_available,(SELECT summary FROM loss_reviews WHERE order_id=orders.id) AS loss_review_summary FROM orders'+where+' ORDER BY id DESC LIMIT ? OFFSET ?',(*values,limit,offset))]

    def clear_visible_history(self,symbol=None):
        scope,params=self.scope();where=" WHERE status IN ('settled','rejected')"+scope;values=list(params)
        if symbol:where+=' AND symbol=?';values.append(symbol)
        before=self.db.total_changes
        self.db.execute('INSERT OR IGNORE INTO history_hidden(order_id) SELECT id FROM orders'+where,values);self.db.commit()
        return self.db.total_changes-before

    def visible_pair_history(self,symbol):
        scope,params=self.scope()
        cleared=bool(self.db.execute('SELECT 1 FROM orders JOIN history_hidden h ON h.order_id=orders.id WHERE symbol=?'+scope+' LIMIT 1',(symbol,*params)).fetchone())
        if self.currency:scope+=' AND currency=?';params=(*params,self.currency)
        row=self.db.execute("""SELECT COALESCE(SUM(CASE WHEN status='settled' THEN profit ELSE 0 END),0) pnl,
          COALESCE(SUM(status<>'rejected'),0) trades,COALESCE(SUM(status='settled' AND profit>0),0) wins,
          COALESCE(SUM(status='settled' AND profit<0),0) losses,COALESCE(SUM(status='settled' AND profit=0),0) ties
          FROM orders WHERE symbol=?"""+scope+" AND NOT EXISTS(SELECT 1 FROM history_hidden h WHERE h.order_id=orders.id)",(symbol,*params)).fetchone()
        return dict(cleared=cleared,**dict(row))

    def analytics(self, days=30, now=None,display_counters=False):
        now=time.time() if now is None else now
        start=day_start(now)-(days-1)*86400
        scope,params=self.scope()
        presentation=" AND NOT EXISTS(SELECT 1 FROM counter_hidden h WHERE h.order_id=orders.id)" if display_counters else ''
        rows=[dict(x) for x in self.db.execute("SELECT * FROM orders WHERE status='settled' AND settled>=?"+scope+presentation+' ORDER BY settled,id',(start,*params))]
        # Never add monetary amounts from different currencies. Legacy blank currencies are separate.
        if self.currency:
            rows=[r for r in rows if r['currency']==self.currency]
        currencies={r['currency'] for r in rows}
        if len(currencies)>1:
            raise ValueError('Selecione uma conta e moeda antes de agregar resultados.')
        hours=[dict(hour=h,trades=0,wins=0,losses=0,ties=0,staked=0.0,pnl=0.0) for h in range(24)]
        equity,peak,drawdown=0.0,0.0,0.0
        daily={}
        for r in rows:
            h=hours[datetime.fromtimestamp(r['created'],TZ).hour]
            h['trades']+=1;h['staked']+=r['stake'];h['pnl']+=r['profit']
            h['wins' if r['profit']>0 else 'losses' if r['profit']<0 else 'ties']+=1
            equity+=r['profit'];peak=max(peak,equity);drawdown=max(drawdown,peak-equity)
            day=datetime.fromtimestamp(r['settled'],TZ).strftime('%Y-%m-%d')
            d=daily.setdefault(day,dict(day=day,pnl=0.0,trades=0,equity=0.0))
            d['pnl']+=r['profit'];d['trades']+=1;d['equity']=round(equity,4)
        for h in hours:
            h['pnl']=round(h['pnl'],4);h['staked']=round(h['staked'],4)
            h['roi']=round(100*h['pnl']/h['staked'],2) if h['staked'] else 0
            h['win_rate']=round(100*h['wins']/h['trades'],2) if h['trades'] else 0
            h['eligible']=h['trades']>=20
        eligible=[h for h in hours if h['eligible'] and h['pnl']>0]
        best=max(eligible,key=lambda h:(h['roi'],h['trades'])) if eligible else None
        groups={}
        for r in rows:
            g=groups.setdefault(r['symbol'],dict(symbol=r['symbol'],trades=0,wins=0,losses=0,ties=0,staked=0.0,pnl=0.0))
            g['trades']+=1;g['staked']+=r['stake'];g['pnl']+=r['profit'];g['wins' if r['profit']>0 else 'losses' if r['profit']<0 else 'ties']+=1
        for g in groups.values():g.update(roi=round(100*g['pnl']/g['staked'],2) if g['staked'] else 0,pnl=round(g['pnl'],4),staked=round(g['staked'],4))
        stake=sum(r['stake'] for r in rows)
        return dict(days=days,account=self.account,mode=self.mode,currency=self.currency or (next(iter(currencies)) if currencies else ''),
            trades=len(rows),wins=sum(r['profit']>0 for r in rows),losses=sum(r['profit']<0 for r in rows),ties=sum(r['profit']==0 for r in rows),
            staked=round(stake,4),pnl=round(equity,4),gross_gain=round(sum(max(r['profit'],0) for r in rows),4),
            gross_loss=round(sum(-min(r['profit'],0) for r in rows),4),returned=round(stake+equity,4),roi=round(100*equity/stake,2) if stake else 0,
            max_drawdown=round(drawdown,4),by_symbol=list(groups.values()),hours=hours,best_hour=best,daily=list(daily.values()),
            note='Horário de entrada na Bahia. Ranking descritivo por ROI; mínimo 20 operações liquidadas por hora e resultado positivo. Não prevê ganhos futuros. Empates incluem devoluções sem lucro.')


def parse_csv(text: str) -> list[Candle]:
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    rows = [Candle.model_validate(r) for r in reader]
    if not 200 <= len(rows) <= 100000:
        raise ValueError('Envie entre 200 e 100.000 velas de um minuto.')
    if any(b.epoch - a.epoch != 60 for a, b in zip(rows, rows[1:])):
        raise ValueError('O CSV deve estar em ordem, sem duplicações ou lacunas de um minuto. Separe sessões com interrupções.')
    if any(c.epoch % 60 for c in rows):
        raise ValueError('Os horários devem marcar o início de cada minuto (epoch em segundos).')
    return rows


def backtest(rows: list[Candle], config: Settings, payout: float = 0.8, decision=None, warmup=None, history_limit=500,sizing_policy=None) -> dict:
    """Fixed rules, final 30% holdout, next-bar entry. A simplified model, NOT broker fills."""
    if not math.isfinite(payout) or not 0.1 <= payout <= 2:
        raise ValueError('Pagamento simulado inválido.')
    start = max(int(len(rows) * 0.7), (warmup if warmup is not None else config.slow * 3 + 2))
    deals, next_entry = [], start
    loss_run=0;simulated_pnl=0.;stop_reason=None
    for i in range(start, len(rows) - config.duration_minutes + 1):
        if i < next_entry:
            continue
        sizing=sizing_policy(loss_run) if sizing_policy else {'next_stake':config.stake,'martingale_step':0}
        amount=sizing['next_stake'];decision_config=config
        if sizing_policy:
            if (amount>min(100,config.daily_loss_limit,config.max_open_stake) or simulated_pnl-amount < -config.daily_loss_limit-1e-9
                    or len(deals)>=config.max_trades or loss_run>=config.max_consecutive_losses or simulated_pnl>=config.daily_profit_limit):
                stop_reason='Limite financeiro/quantidade/perdas atingido na simulação com martingale.';break
            decision_config=config.model_copy(update={'stake':amount})
        direction = (decision or signal)(rows[max(0, i-history_limit):i], decision_config)
        if not direction:
            continue
        entry = rows[i].open
        exit_price = rows[i + config.duration_minutes - 1].close
        move = exit_price - entry
        won = move > 0 if direction == 'CALL' else move < 0
        profit = 0.0 if move == 0 else amount * (payout if won else -1)
        deal=dict(epoch=rows[i].epoch, direction=direction, profit=round(profit, 6))
        if sizing_policy:deal.update(stake=amount,martingale_step=sizing['martingale_step'])
        deals.append(deal);simulated_pnl+=profit;loss_run=loss_run+1 if profit<0 else 0
        next_entry = i + config.duration_minutes
    wins = sum(d['profit'] > 0 for d in deals)
    losses = sum(d['profit'] < 0 for d in deals)
    n = wins + losses
    p = wins / n if n else 0
    z = 1.96
    lower = ((p + z*z/(2*n) - z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))) / (1+z*z/n)) if n else 0
    equity, peak, drawdown = 0.0, 0.0, 0.0
    for d in deals:
        equity += d['profit']; peak = max(peak, equity); drawdown = max(drawdown, peak-equity)
    return dict(strategy='EMA + RSI experimental', validation='Não comprovada',
                model=('Aproximação OHLC com martingale e limites do ciclo; ' if sizing_policy else 'Aproximação OHLC sem limites do ciclo; ')+'sem filtro de notícias, pagamento fixo, entrada na abertura seguinte, sem atraso; empate devolve a entrada.',
                holdout_start=rows[start].epoch if start < len(rows) else None,
                candles=len(rows), holdout_fraction=0.3, trades=len(deals), wins=wins, losses=losses,
                ties=len(deals)-n, win_rate=round(p*100, 2),
                break_even=round(100/(1+payout), 2), wilson_lower=round(lower*100, 2),
                confidence_note='Wilson 95% descritivo; operações podem ser dependentes. Não demonstra lucro futuro.',
                payout=payout, stake=config.stake, pnl=round(equity, 4), max_drawdown=round(drawdown,4),
                deals=deals[-200:], settings=config.model_dump(),martingale_simulated=bool(sizing_policy),stop_reason=stop_reason)
