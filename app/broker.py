"""Deriv NEW API. Exact endpoint mode must match the operator selection."""
import asyncio
from collections import deque
import json
import re
import time
from urllib.parse import urlsplit, parse_qs
import httpx
from websockets.asyncio.client import connect
from .core import Candle

REST = 'https://api.derivws.com'
PUBLIC_WS = 'wss://api.derivws.com/trading/v1/options/ws/public'


class BrokerError(Exception):
    pass


class BrokerRequestError(BrokerError):
    """A correlated API refusal, not evidence of a broken WebSocket."""
    pass


def demo_url(url: str) -> str:
    return account_url(url,'demo')


def account_url(url: str,mode: str) -> str:
    p = urlsplit(url)
    if (mode not in ('demo','real') or p.scheme != 'wss' or p.netloc != 'api.derivws.com' or
        p.path != '/trading/v1/options/ws/'+mode or p.fragment or
        not parse_qs(p.query).get('otp')):
        raise BrokerError('Conexão bloqueada: o tipo de conta retornado pela Deriv difere do selecionado.')
    return url


class Deriv:
    def __init__(self, app_id='', token='', account='',mode='demo', *, auth_type='pat', expires_at=None):
        self.app_id, self.token, self.account = app_id, token, account
        self.auth_type, self.expires_at = auth_type, expires_at
        self.ws = None
        self.authenticated_demo = False
        self.authenticated = False
        self.mode=mode
        self.lock = asyncio.Lock()
        self.req_id = 0
        self.request_windows={"data":deque(),"trade":deque()}
        self.currency = ''
        self.balance_value = None

    @property
    def configured(self):
        return bool(self.app_id and self.token and self.account)

    @property
    def auth_expired(self):
        return self.auth_type=='oauth' and (not self.expires_at or time.time()>=self.expires_at)

    def check_authorization(self):
        if self.auth_expired:
            raise BrokerError('Autorização OAuth expirada. Abra Multicontas e autorize novamente. Novas compras bloqueadas.')

    async def open(self):
        await self.close()
        self.check_authorization()
        if not self.configured or not re.fullmatch(r'[A-Za-z0-9_-]{2,80}', self.account):
            raise BrokerError('Abra Contas e segurança no dashboard e cadastre o App ID da Deriv, o ID da conta e o token PAT para a conta selecionada.')
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                headers={'Authorization':'Bearer '+self.token}
                if self.auth_type=='pat':headers['Deriv-App-ID']=self.app_id
                r = await client.post(f'{REST}/trading/v1/options/accounts/{self.account}/otp', headers=headers)
                if r.status_code != 200:
                    if self.auth_type=='oauth' and r.status_code==401:
                        raise BrokerError('Autorização OAuth recusada ou expirada. Autorize novamente em Multicontas.')
                    detail=' Em conta real, confira também se o produto de opções está habilitado na Deriv e autorizado para seu cadastro.' if self.mode=='real' else ''
                    raise BrokerError(f'Autenticação da conta {self.mode} recusada pela Deriv (HTTP {r.status_code}). Confira a autorização e a conta selecionada no painel.'+detail)
                url = account_url(r.json()['data']['url'],self.mode)
            self.ws = await connect(url, open_timeout=15, ping_interval=20, ping_timeout=20, max_size=2**22)
            self.authenticated_demo = self.mode=='demo'
            self.authenticated = True
            await self.balance()
        except BrokerError:
            await self.close(); raise
        except Exception:
            await self.close()
            raise BrokerError('Não foi possível conectar à conta selecionada. Verifique rede, conta e credenciais.') from None

    async def close(self):
        self.authenticated_demo = False
        self.authenticated = False
        if self.ws:
            await self.ws.close()
        self.ws = None

    async def rpc(self, payload):
        if not self.ws or not self.authenticated:
            raise BrokerError('Conta desconectada.')
        async with self.lock:
            if 'proposal' in payload or 'buy' in payload:self.check_authorization()
            return await self._request(self.ws, payload)

    async def _request(self, ws, payload):
        bucket='trade' if any(k in payload for k in ('proposal','proposal_open_contract','buy','sell')) else 'data'
        window=self.request_windows[bucket];now=time.monotonic()
        while window and window[0]<=now-60:window.popleft()
        if len(window)>=(70 if bucket=='trade' else 200):
            raise BrokerError('Limite preventivo de chamadas da API atingido. Reduza análises/consultas desta conta e aguarde um minuto; nenhuma solicitação reenviada.')
        window.append(now)
        self.req_id += 1
        rid = self.req_id
        await ws.send(json.dumps({**payload, 'req_id': rid}))
        async with asyncio.timeout(15):
            while True:
                data = json.loads(await ws.recv())
                if data.get('req_id') != rid:
                    continue
                if data.get('error'):
                    code = str(data['error'].get('code', 'Desconhecido'))
                    safe = re.sub(r'[^A-Za-z0-9_-]', '', code)[:80]
                    operation=next((key for key in ('ticks_history','active_symbols','contracts_for','time','balance','proposal','buy','proposal_open_contract') if key in payload),'solicitação')
                    symbol=payload.get('ticks_history') or payload.get('underlying_symbol') or payload.get('contracts_for')
                    context=' ('+symbol+')' if isinstance(symbol,str) and re.fullmatch(r'\w{2,30}',symbol) else ''
                    help_text={'InsufficientBalance':'Saldo insuficiente na conta. Reduza a entrada ou confira o saldo.',
                        'MarketIsClosed':'Mercado fechado. Aguarde a abertura.',
                        'ContractBuyValidationError':'Confira vencimento, valor e disponibilidade do contrato para esta conta.',
                        'InvalidContractProposal':'Cotação expirada ou indisponível. Aguarde um novo sinal.',
                        'RateLimit':'Limite da API atingido. Reduza a quantidade de consultas e aguarde.',
                        'AuthorizationRequired':'Renove a autorização em Multicontas.',
                        'InvalidToken':'Renove a autorização em Multicontas.'}.get(safe,'Confira ativo, vencimento e permissões do produto na conta Deriv.')
                    raise BrokerRequestError(f'Deriv recusou {operation}{context}: {safe}. '+help_text)
                return data

    async def balance(self):
        data = (await self.rpc({'balance': 1}))['balance']
        self.currency = data['currency']
        self.balance_value = float(data['balance'])
        return data

    async def candles(self, symbol):
        data = await self.rpc({'ticks_history': symbol, 'style': 'candles', 'granularity': 60, 'count': 500, 'end': 'latest'})
        try:
            rows=data['candles']
            if not isinstance(rows,list):raise ValueError()
            return [Candle.model_validate(c) for c in rows]
        except (ValueError,TypeError,KeyError):
            raise BrokerError('A Deriv retornou velas inválidas para o par selecionado. Novas entradas interrompidas.') from None

    async def validate_symbols(self, symbols):
        """Use the provider catalog; never guess or silently change a configured asset."""
        data=await self.rpc({'active_symbols':'brief'})
        rows=data.get('active_symbols') if isinstance(data,dict) else None
        if not isinstance(rows,list) or not rows:
            raise BrokerError('Catálogo de ativos indisponível. Não foi possível validar os pares antes de iniciar.')
        catalog={code:row for row in rows if isinstance(row,dict)
                 and isinstance(code:=row.get('underlying_symbol') or row.get('symbol'),str)}
        for symbol in symbols:
            if symbol not in catalog:
                aliases=[code for code in catalog if isinstance(code,str) and
                         (code.removeprefix('frx').casefold()==symbol.casefold() or code.casefold()==symbol.casefold())]
                suggestion=' Código oficial: '+aliases[0]+'.' if len(aliases)==1 else ''
                raise BrokerError(f'Par {symbol} não reconhecido pela Deriv (InvalidSymbol).'+suggestion+
                                  ' Em Operações, carregue os pares da Deriv, selecione o código oficial e salve antes de iniciar.')
            if catalog[symbol].get('is_trading_suspended') in (1,True,'1'):
                raise BrokerError(f'Par {symbol} com negociação suspensa na Deriv. Desative esse par antes de iniciar.')

    async def validate_contracts(self,assets):
        def seconds(value):
            match=re.fullmatch(r'(\d{1,8})([smhd])',str(value))
            return int(match[1])*{'s':1,'m':60,'h':3600,'d':86400}[match[2]] if match else None
        for asset in assets:
            data=await self.rpc({'contracts_for':asset.symbol})
            available=data.get('contracts_for',{}).get('available',[])
            ranges=[];supported=set();wanted=asset.duration_minutes*60
            for row in available:
                if row.get('contract_type') not in ('CALL','PUT'):continue
                low,high=seconds(row.get('min_contract_duration')),seconds(row.get('max_contract_duration'))
                if low is None or high is None:continue
                ranges.append((low,high))
                if low<=wanted<=high:supported.add(row['contract_type'])
            if supported!={'CALL','PUT'}:
                minimum=min((low for low,high in ranges),default=None)
                hint=f' O menor vencimento retornado é {minimum/60:g} minutos.' if minimum is not None else ' Não foram retornados contratos de alta/baixa compatíveis.'
                raise BrokerError(f'{asset.symbol}: vencimento de {asset.duration_minutes} minutos indisponível para alta/baixa na Deriv.'+hint+' Edite Vencimento (minutos) deste par antes de iniciar.')

    async def proposal(self, config, direction):
        self.check_authorization()
        return (await self.rpc(dict(proposal=1, amount=config.stake, basis='stake',
            contract_type=direction, currency=self.currency, duration=config.duration_minutes,
            duration_unit='m', underlying_symbol=config.symbol)))['proposal']

    async def buy(self, proposal_id, stake):
        self.check_authorization()
        if not self.authenticated:
            raise BrokerError('A conta selecionada deve estar conectada antes da compra.')
        return (await self.rpc({'buy': str(proposal_id), 'price': stake}))['buy']

    async def contract(self, contract_id):
        return (await self.rpc({'proposal_open_contract': 1, 'contract_id': int(contract_id)}))['proposal_open_contract']

    async def symbols(self):
        # Public connection also works before a user configures their demo credentials.
        try:
            async with connect(PUBLIC_WS, open_timeout=12, max_size=2**22) as ws:
                data = await self._request(ws, {'active_symbols': 'brief'})
                return [dict(symbol=x.get('underlying_symbol') or x.get('symbol'),
                    name=x.get('underlying_symbol_name') or x.get('display_name') or x.get('underlying_symbol') or x.get('symbol'),
                    market=x.get('market', ''), suspended=bool(x.get('is_trading_suspended', 0)))
                    for x in data['active_symbols']]
        except Exception:
            raise BrokerError('Não foi possível carregar os ativos disponíveis na Deriv.') from None
