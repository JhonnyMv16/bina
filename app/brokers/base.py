"""Adapter contract; providers are installed in trusted server code, never uploads."""
from dataclasses import dataclass
from typing import Protocol, runtime_checkable
import re


@runtime_checkable
class BrokerAdapter(Protocol):
    provider: str
    mode: str
    account: str
    currency: str
    authenticated: bool
    balance_value: float | None
    configured: bool
    auth_expired: bool
    auth_type: str
    expires_at: float | None

    async def open(self): ...
    async def close(self): ...
    async def balance(self): ...
    async def server_time(self): ...
    async def heartbeat(self): ...
    async def candles(self, symbol): ...
    # Optional native OHLC(V) capability is checked separately for multi-timeframe scripts.
    async def symbols(self): ...
    async def market_status(self, symbol): ...
    async def entry_market_status(self, symbol, *, before_buy=False): ...
    async def validate_symbols(self, symbols): ...
    async def validate_contracts(self, assets): ...
    async def proposal(self, config, direction): ...
    async def buy(self, proposal_id, stake): ...
    async def contract(self, contract_id): ...
    def health_reason(self): ...
    def diagnostics(self): ...


@dataclass(frozen=True)
class AdapterRegistration:
    factory: object
    method: str
    contract_tested: bool
    real_supported: bool
    permission_reference: str
    demo_validation_reference: str | None


class BrokerRegistry:
    def __init__(self): self._adapters = {}

    def register(self, provider, factory, *, method, permission_reference, contract_tested=False, real_supported=False, demo_validation_reference=None, preserve_existing_real=False):
        if not re.fullmatch(r'[a-z][a-z0-9-]{1,30}', provider) or provider in self._adapters:
            raise ValueError('Identificador de adaptador inválido ou já cadastrado.')
        if not callable(factory) or method not in ('official_api', 'authorized_websocket', 'authorized_browser'):
            raise ValueError('Adaptador sem fábrica ou método autorizado.')
        if not isinstance(permission_reference,str) or not permission_reference.startswith('https://'):
            raise ValueError('Registre a referência verificável de permissão do provedor.')
        if preserve_existing_real and provider!='deriv':raise ValueError('Somente a integração Deriv existente pode preservar a liberação anterior.')
        if real_supported and (not contract_tested or (not demo_validation_reference and not preserve_existing_real)):
            raise ValueError('Conta real exige validação prévia do adaptador demo.')
        self._adapters[provider] = AdapterRegistration(factory, method, contract_tested, real_supported, permission_reference, demo_validation_reference)

    def supports(self, provider): return provider in self._adapters

    def create(self, provider, config, token):
        registration = self._adapters.get(provider)
        if not registration:
            raise ValueError('Corretora sem adaptador de execução autorizado instalado. Nenhuma conexão de negociação criada.')
        if config['mode'] not in ('demo', 'real') or (config['mode'] == 'real' and not registration.real_supported):
            raise ValueError('Execução real não liberada neste adaptador.')
        adapter=registration.factory(config, token)
        if not isinstance(adapter,BrokerAdapter) or adapter.provider!=provider or adapter.mode!=config['mode'] or adapter.account!=config['account_id']:
            raise ValueError('Adaptador incompatível com o protocolo ou contexto da conta.')
        return adapter

    def capabilities(self, provider):
        r = self._adapters.get(provider)
        return dict(execution=bool(r), demo_supported=bool(r), real_supported=bool(r and r.real_supported),
                    method=r.method if r else None)
