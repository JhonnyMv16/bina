"""Explicit assignments for at most five currency pairs; shared account limits."""
from pydantic import BaseModel,ConfigDict,Field,model_validator
from .core import Settings
from .strategies import BUILTIN

class AssetOperation(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    symbol:str=Field(pattern=r'^\w{2,30}$')
    strategy_id:str=Field(min_length=1,max_length=80)
    stake:float=Field(default=1,ge=.35,le=100)
    duration_minutes:int=Field(default=5,ge=1,le=60)
    fast:int=Field(default=9,ge=2,le=50)
    slow:int=Field(default=21,ge=3,le=100)
    enabled:bool=True
    @model_validator(mode='after')
    def valid(self):
        if self.fast>=self.slow:raise ValueError('EMA rápida deve ser menor que a lenta.')
        return self
    def config(self,limits):
        if self.stake>min(limits.daily_loss_limit,limits.max_open_stake):raise ValueError(f'{self.symbol}: a entrada supera o limite diário ou o total permitido em aberto.')
        values=limits.model_dump();values.update(self.model_dump(exclude={'strategy_id','enabled'}))
        return Settings.model_validate(values)

class OperationPlan(BaseModel):
    model_config=ConfigDict(extra='forbid')
    assets:list[AssetOperation]=Field(max_length=5)
    @model_validator(mode='after')
    def unique(self):
        symbols=[a.symbol.casefold() for a in self.assets]
        if len(symbols)!=len(set(symbols)):raise ValueError('Cada par pode aparecer uma única vez.')
        return self

class LimitsInput(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    daily_loss_limit:float=Field(default=5,ge=.35,le=10000)
    daily_profit_limit:float=Field(default=5,gt=0,le=10000)
    max_trades:int=Field(default=10,ge=1,le=500)
    max_consecutive_losses:int=Field(default=3,ge=1,le=20)
    min_payout:float=Field(default=.8,ge=.1,le=2)
    news_filter:bool=False
    allowed_hours:list[int]=Field(default_factory=lambda:list(range(24)),min_length=1,max_length=24)
    cooldown_seconds:int=Field(default=60,ge=0,le=86400)
    max_open_trades:int=Field(default=5,ge=1,le=5)
    max_open_stake:float=Field(default=5,ge=.35,le=500)

class OperationStore:
    def __init__(self,journal,strategies):
        self.journal=journal;self.strategies=strategies
        for mode in ('demo','real'):
            if journal.integration('operations_'+mode) is not None:continue
            row=journal.db.execute('SELECT value FROM config WHERE id=?',(1 if mode=='demo' else 2,)).fetchone()
            legacy=journal.integration('strategy_'+mode)
            history=journal.db.execute('SELECT 1 FROM orders WHERE mode=? LIMIT 1',(mode,)).fetchone()
            assets=[]
            if row or legacy or history:
                c=Settings.model_validate_json(row['value']) if row else Settings()
                assets=[AssetOperation(symbol=c.symbol,strategy_id=legacy or BUILTIN,stake=c.stake,duration_minutes=c.duration_minutes,fast=c.fast,slow=c.slow).model_dump()]
            journal.save_integration('operations_'+mode,assets)
    def get(self,mode=None):
        return OperationPlan(assets=self.journal.integration('operations_'+(mode or self.journal.mode),[])).assets
    def save(self,plan,mode=None):
        mode=mode or self.journal.mode
        if mode==self.journal.mode:limits=self.journal.config()
        else:
            row=self.journal.db.execute('SELECT value FROM config WHERE id=?',(1 if mode=='demo' else 2,)).fetchone()
            limits=Settings.model_validate_json(row['value']) if row else Settings()
        for asset in plan.assets:self.strategies.get(asset.strategy_id);asset.config(limits)
        self.journal.save_integration('operations_'+mode,[a.model_dump() for a in plan.assets])
    def asset(self,symbol):
        for asset in self.get():
            if asset.symbol==symbol:return asset
        raise ValueError('Escolha um par cadastrado em Operações para avaliar seu histórico.')
    def uses(self,identifier):
        return [dict(mode=m,symbol=a.symbol) for m in ('demo','real') for a in self.get(m) if a.strategy_id==identifier]
