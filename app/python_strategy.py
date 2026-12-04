"""Python plugins run only in the isolated strategy service; never exec in the web app."""
import ast
import hashlib
import os
import re
import httpx
from .market_data import DataSpec,MAX_HISTORY,closed_series

class PythonStrategy:
    kind='python'
    def __init__(self,text):
        self.text=text.replace('\r\n','\n')
        try:tree=ast.parse(self.text)
        except (SyntaxError,ValueError,RecursionError):raise ValueError('Script Python inválido.') from None
        constants={}
        assignments={n.targets[0].id:n.value for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)}
        def read_constant(key):
            try:return ast.literal_eval(assignments[key])
            except (ValueError,TypeError):raise ValueError('Metadados Python devem ser constantes literais.') from None
        for key in ('NAME','VERSION','DESCRIPTION','MIN_CANDLES','DATA_PROTOCOL'):
            if key in assignments:constants[key]=read_constant(key)
        self.protocol=constants.get('DATA_PROTOCOL',1)
        if type(self.protocol) is not int or self.protocol not in (1,2):raise ValueError('DATA_PROTOCOL deve ser 1 (legado) ou 2 (OHLCV).')
        if self.protocol==2:
            for key in ('TIMEFRAME_SECONDS','CONTEXT_TIMEFRAMES','VOLUME_REQUIRED','VOLUME_TIMEFRAMES','PLOTS'):
                if key in assignments:constants[key]=read_constant(key)
        for key,lo,hi in [('NAME',3,80),('VERSION',1,32),('DESCRIPTION',0,600)]:
            value=constants.get(key)
            if not isinstance(value,str) or len(value.strip())<lo or len(value)>hi or any(ord(c)<32 for c in value):raise ValueError(f'Metadado Python {key} inválido.')
        if not re.fullmatch(r'[A-Za-z0-9._-]+',constants['VERSION']):raise ValueError('Versão Python inválida.')
        required=constants.get('MIN_CANDLES')
        if type(required) is not int or not 20<=required<=(MAX_HISTORY if self.protocol==2 else 480):raise ValueError('MIN_CANDLES deve estar entre 20 e 480 no legado, ou até 2.000 com DATA_PROTOCOL = 2.')
        functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='analyze']
        if len(functions)!=1 or len(functions[0].args.args)!=2 or functions[0].args.posonlyargs or functions[0].args.vararg or functions[0].args.kwarg or functions[0].args.kwonlyargs:raise ValueError('Defina analyze(candles, parameters) com dois argumentos.')
        self.data_spec=DataSpec.from_constants(constants)
        self.uses_market_contract=self.protocol==2
        self.required=required;self.source=dict(name=constants['NAME'],version=constants['VERSION'],description=constants['DESCRIPTION'])
        self.sha=hashlib.sha256(self.text.encode()).hexdigest()
    @classmethod
    def parse(cls,raw):
        if len(raw)>48000:raise ValueError('Script excede 48 KB.')
        try:return cls(raw.decode('utf-8-sig'))
        except (UnicodeError,TypeError,RecursionError):raise ValueError('Envie um script Python UTF-8 no formato base.') from None
    def request(self,path,body=None):
        socket=os.getenv('STRATEGY_RUNNER_SOCKET','/run/bina-strategies/runner.sock')
        try:
            with httpx.Client(transport=httpx.HTTPTransport(uds=socket),timeout=4) as client:
                response=client.get('http://strategy'+path) if body is None else client.post('http://strategy'+path,json=body)
                result=response.json()
                if response.status_code!=200 or result.get('error'):raise ValueError('Falha ou limite de execução do script Python.')
                return result
        except (httpx.HTTPError,OSError,ValueError):raise ValueError('Estratégia Python indisponível ou inválida. Confira o serviço isolado strategy-runner e o script.') from None
    def check_ready(self):
        health=self.request('/health')
        if health.get('service')!='bina-strategy-runner':raise ValueError('Serviço de estratégias inválido.')
        if self.required>health.get('max_candles',480):raise ValueError('Atualize o strategy-runner junto com o BINA: este script exige mais histórico que o serviço instalado aceita.')
    def signal(self,candles,settings=None,market=None):
        if len(candles)<self.required:return None
        if self.uses_market_contract and market is None:
            if self.data_spec.contexts:raise ValueError('Esta estratégia precisa de contextos fechados fornecidos pelo motor OHLCV.')
            market=dict(provider='supplied_ohlc',symbol=getattr(settings,'symbol',''),timeframe_seconds=self.data_spec.timeframe,closed_at=candles[-1].epoch+self.data_spec.timeframe,contexts={},volume_required=self.data_spec.volume)
        if market is not None:
            cutoff=market.get('closed_at')
            if type(cutoff) is not int or market.get('timeframe_seconds')!=self.data_spec.timeframe:raise ValueError('Contexto de mercado inválido para o script.')
            closed_series(candles,self.data_spec.timeframe,self.required,cutoff,self.data_spec.volume_for(self.data_spec.timeframe))
            for tf,count in self.data_spec.contexts.items():closed_series(market.get('contexts',{}).get(str(tf),[]),tf,count,cutoff,self.data_spec.volume_for(tf))
        body=dict(code=self.text,candles=[c.model_dump(exclude_none=True) for c in candles[-self.required:]],parameters=settings.model_dump() if settings else {})
        if market is not None:body['parameters']['market']=market
        result=self.request('/signal',body).get('direction')
        if result not in ('CALL','PUT',None):raise ValueError('O script Python deve retornar CALL, PUT ou None.')
        return result
