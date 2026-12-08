"""Explicit assignments and cycle limits for account-scoped pairs; shared account capacity."""
from pydantic import BaseModel,ConfigDict,Field,model_validator
from pydantic_core import PydanticCustomError
from decimal import Decimal,ROUND_HALF_UP
from .validation import CapacityConflict
from .core import Settings
from .strategies import BUILTIN

MAX_ASSETS=100

class AssetOperation(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    symbol:str=Field(pattern=r'^\w{2,30}$')
    strategy_id:str=Field(min_length=1,max_length=80)
    stake:float=Field(default=1,ge=.35,le=100)
    duration_minutes:int=Field(default=5,ge=1,le=60)
    fast:int=Field(default=9,ge=2,le=50)
    slow:int=Field(default=21,ge=3,le=100)
    enabled:bool=True
    martingale_enabled:bool=False
    martingale_multiplier:float=Field(default=2,gt=1,le=5)
    martingale_steps:int=Field(default=2,ge=1,le=5)
    profit_target:float=Field(default=5,gt=0,le=10000)
    max_loss:float=Field(default=5,ge=.35,le=10000)
    max_trades:int=Field(default=10,ge=1,le=500)
    max_consecutive_losses:int=Field(default=3,ge=1,le=20)
    min_payout:float=Field(default=.8,ge=.1,le=2)
    cooldown_seconds:int=Field(default=60,ge=0,le=86400)
    allowed_hours:list[int]=Field(default_factory=lambda:list(range(24)),min_length=1,max_length=24)
    news_filter:bool=False
    @model_validator(mode='after')
    def valid(self):
        if self.stake>self.max_loss:raise PydanticCustomError('asset_loss_budget','A entrada supera a perda máxima deste par.',{'stake':self.stake,'max_loss':self.max_loss})
        if len(self.allowed_hours)!=len(set(self.allowed_hours)) or any(h<0 or h>23 for h in self.allowed_hours):raise PydanticCustomError('asset_hours','Use horas únicas de 0 a 23.')
        if self.fast>=self.slow:raise PydanticCustomError('asset_ema_order','EMA rápida deve ser menor que a lenta.')
        return self
    def sizing(self,consecutive_losses=0):
        level=min(max(0,int(consecutive_losses)),self.martingale_steps) if self.martingale_enabled else 0
        amount=self.stake if not level else float((Decimal(str(self.stake))*Decimal(str(self.martingale_multiplier))**level).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
        return dict(base_stake=self.stake,next_stake=amount,martingale_step=level,martingale_enabled=self.martingale_enabled)
    def config(self,limits,stake_override=None):
        stake=self.stake if stake_override is None else stake_override
        if stake>limits.max_open_stake:raise CapacityConflict(self.symbol,stake,limits.max_open_stake)
        values=limits.model_dump();values.update(self.model_dump(exclude={'strategy_id','enabled','profit_target','max_loss','martingale_enabled','martingale_multiplier','martingale_steps'}))
        values.update(stake=stake,daily_loss_limit=self.max_loss,daily_profit_limit=self.profit_target)
        return Settings.model_validate(values)

class OperationPlan(BaseModel):
    model_config=ConfigDict(extra='forbid')
    assets:list[AssetOperation]=Field(max_length=MAX_ASSETS)
    @model_validator(mode='after')
    def unique(self):
        symbols=[a.symbol.casefold() for a in self.assets]
        if len(symbols)!=len(set(symbols)):raise ValueError('Cada par pode aparecer uma única vez.')
        return self

class LimitsInput(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    max_open_trades:int=Field(default=5,ge=1,le=5)
    max_open_stake:float=Field(default=5,ge=.35,le=500)

class OperationStore:
    def __init__(self,journal,strategies):
        self.journal=journal;self.strategies=strategies
        if journal.namespace:
            for mode in ("demo","real"):
                if journal.integration("operations_"+mode) is None:journal.save_integration("operations_"+mode,[])
            return
        for mode in ('demo','real'):
            existing=journal.integration('operations_'+mode)
            row=journal.db.execute('SELECT value FROM config WHERE id=?',(1 if mode=='demo' else 2,)).fetchone()
            legacy=journal.integration('strategy_'+mode)
            history=journal.db.execute('SELECT 1 FROM orders WHERE mode=? LIMIT 1',(mode,)).fetchone()
            assets=existing if existing is not None else []
            if existing is None and (row or legacy or history):
                c=Settings.model_validate_json(row['value']) if row else Settings()
                assets=[dict(symbol=c.symbol,strategy_id=legacy or BUILTIN,stake=c.stake,duration_minutes=c.duration_minutes,fast=c.fast,slow=c.slow,enabled=True)]
            old=Settings.model_validate_json(row['value']) if row else Settings()
            defaults=dict(profit_target=old.daily_profit_limit,max_loss=old.daily_loss_limit,max_trades=old.max_trades,max_consecutive_losses=old.max_consecutive_losses,min_payout=old.min_payout,cooldown_seconds=old.cooldown_seconds,allowed_hours=old.allowed_hours,news_filter=old.news_filter)
            for asset in assets:
                for key,value in defaults.items():asset.setdefault(key,value)
            journal.save_integration('operations_'+mode,assets)
    def get(self,mode=None):
        return OperationPlan(assets=self.journal.integration('operations_'+(mode or self.journal.mode),[])).assets
    def save(self,plan,mode=None):
        mode=mode or self.journal.mode
        if mode==self.journal.mode:limits=self.journal.config()
        else:
            row=self.journal.db.execute('SELECT value FROM config WHERE id=?',(1 if mode=='demo' else 2,)).fetchone()
            limits=Settings.model_validate_json(row['value']) if row else Settings()
        previous={a.symbol:a.strategy_id for a in self.get(mode)}
        for asset in plan.assets:
            self.strategies.get(asset.strategy_id);asset.config(limits)
            if self.strategies.is_hidden(asset.strategy_id) and previous.get(asset.symbol)!=asset.strategy_id:
                raise ValueError('Estratégia oculta para novas operações. Em Estratégias e consensos, use Mostrar nas operações antes de associá-la a outro par.')
        self.journal.save_integration('operations_'+mode,[a.model_dump() for a in plan.assets])
    def asset(self,symbol):
        for asset in self.get():
            if asset.symbol==symbol:return asset
        raise ValueError('Escolha um par cadastrado em Operações para avaliar seu histórico.')
    def uses(self,identifier):
        return [dict(mode=m,symbol=a.symbol) for m in ('demo','real') for a in self.get(m) if a.strategy_id==identifier]
