from __future__ import annotations
import asyncio
import json
import math
import time
from urllib.parse import urlsplit
from pydantic import BaseModel, Field, ConfigDict
import httpx
from .broker import BrokerError
from .core import Journal, Settings, signal
from datetime import datetime
from .core import TZ
from .strategies import StrategyStore


class Event(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=160)
    at: int = Field(gt=0)
    symbols: list[str] = Field(default_factory=list, max_length=100)


class Feed(BaseModel):
    model_config = ConfigDict(extra='forbid')
    updated_at: int = Field(gt=0)
    events: list[Event] = Field(max_length=5000)


class Calendar:
    """Optional external normalized JSON feed. Disabled means no macro analysis."""
    def __init__(self, url=''):
        self.url = url
        self.feed = None
        self.last_try = 0
        self.error = ''

    async def refresh(self):
        self.last_try = time.time()
        if not self.url:
            self.error = 'Fonte externa não configurada.'
            return
        if urlsplit(self.url).scheme != 'https':
            self.error = 'A fonte deve usar HTTPS.'
            return
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
                async with c.stream('GET', self.url) as r:
                    r.raise_for_status()
                    buf = b''
                    async for chunk in r.aiter_bytes():
                        buf += chunk
                        if len(buf) > 2_000_000:
                            raise ValueError('Feed excede limite.')
            feed = Feed.model_validate_json(buf)
            age = time.time() - feed.updated_at
            if not -30 <= age <= 21600:
                raise ValueError('Feed desatualizado.')
            self.feed, self.error = feed, ''
        except Exception:
            self.feed = None
            self.error = 'Falha ou dados inválidos/desatualizados na fonte externa.'

    def reason(self, symbol, now):
        if not self.feed or self.error or not -30 <= now - self.feed.updated_at <= 21600:
            return 'Filtro externo ativo, mas o calendário está indisponível ou desatualizado.'
        for event in self.feed.events:
            if (not event.symbols or symbol in event.symbols) and abs(event.at-now) <= 15*60:
                return 'Pausa por evento econômico: '+event.title
        return None

    def status(self):
        return dict(configured=bool(self.url), updated_at=self.feed.updated_at if self.feed else None,
                    events=len(self.feed.events) if self.feed else 0, error=self.error,
                    note='Bloqueia 15 minutos antes e depois dos eventos. Não prevê direção de notícias.')


class Engine:
    def __init__(self, journal: Journal, broker, calendar=None, notifier=None):
        self.journal, self.broker = journal, broker
        self.strategies=StrategyStore(journal)
        self.evaluating=False
        self.calendar = calendar or Calendar()
        self.running = False
        self.reason = 'Parado. Conecte a conta de demonstração para começar.'
        self.candles = []
        self.last_candle = None
        self.last_signal = None
        self.gate = asyncio.Lock()
        self.notifier=notifier
        self.last_heartbeat=0
        self.last_balance_at=None
        self.reconnect_needed=False
        self.reconnect_at=0
        self.reconnect_attempts=0

    def notify(self,category,message,key=None):
        if self.notifier:
            mode=getattr(self.broker,'mode','demo').upper()
            self.notifier.emit(category,f'BINA · {mode} · {self.broker.account}\n{message}',key)

    @property
    def connected(self):
        return getattr(self.broker,'authenticated',self.broker.authenticated_demo)

    def halt(self, reason,category='errors'):
        self.running = False
        self.reason = reason
        self.journal.log(reason)
        self.notify(category,reason,key=f'{self.broker.account}:{reason}')

    async def start(self,confirm_real=False):
        async with self.gate:
            if self.evaluating:raise ValueError('Aguarde a avaliação histórica terminar antes de iniciar.')
            self.strategies.get(self.strategies.selected())
            if not self.connected:
                raise ValueError('Conecte a conta selecionada primeiro.')
            if getattr(self.broker,'mode','demo')=='real' and not confirm_real:
                raise ValueError('Confirme explicitamente o início das operações em conta real.')
            if self.journal.unresolved():
                raise ValueError('Aguarde a liquidação ou confira a operação pendente antes de iniciar.')
            config = self.journal.config()
            reason = self.journal.risk_reason(config)
            if reason:
                raise ValueError(reason)
            self.running = True
            self.reason = 'Aguardando fechamento de vela e sinal da estratégia experimental.'
            self.journal.log(f'Robô iniciado em {getattr(self.broker,"mode","demo")}. Estratégia {self.strategies.metadata(self.strategies.selected(),config)["name"]}; experimental, sem martingale.')
            self.notify('connection','Robô iniciado. Estratégia experimental; valor fixo, sem martingale.')

    async def stop(self):
        self.running = False  # immediately prevents a buy after an in-flight proposal
        async with self.gate:
            self.reason = 'Novas entradas interrompidas. Contratos abertos continuam até a liquidação.'
            self.journal.log(self.reason)
            self.notify('connection',self.reason)

    async def settle(self):
        for row in self.journal.unresolved():
            if row['account'] != self.broker.account:
                self.halt('Há operação pendente de outra conta. Restaure a configuração original para conferir.')
                return
            if not row['contract_id']:
                self.halt('Compra com confirmação incerta. Confira o extrato Deriv; não haverá reenvio automático.')
                return
            data = await self.broker.contract(row['contract_id'])
            if data.get('is_sold') in (1, True, '1'):
                profit = float(data['profit'])
                if not math.isfinite(profit):
                    raise ValueError('Resultado inválido da Deriv.')
                self.journal.update(row['id'], status='settled', profit=profit, settled=time.time())
                self.journal.log(f"Contrato {row['contract_id']} liquidado: {profit:+.2f} {self.broker.currency}.")
                outcome='GANHO' if profit>0 else 'PERDA' if profit<0 else 'EMPATE/DEVOLUÇÃO'
                self.notify('results',f"{outcome} · {row['symbol']} · contrato {row['contract_id']}\nResultado líquido: {profit:+.2f} {self.broker.currency}",key=f"settled:{row['id']}")
                self.last_heartbeat=0

    async def cycle(self):
        async with self.gate:
            if not self.connected:
                return
            if time.time()-self.last_heartbeat>=30:
                await self.broker.balance()
                self.last_heartbeat=time.time()
                self.last_balance_at=self.last_heartbeat
                self.journal.currency=self.broker.currency
                self.journal.db.execute("UPDATE orders SET currency=? WHERE account=? AND mode=? AND currency=''",(self.broker.currency,self.broker.account,getattr(self.broker,'mode','demo')))
                self.journal.db.commit()
            await self.settle()
            if not self.running:
                return
            config = self.journal.config()
            reason = self.journal.risk_reason(config)
            if reason:
                self.reason = reason
                if not self.journal.unresolved():
                    self.halt(reason,'limits')
                return
            if datetime.fromtimestamp(time.time(),TZ).hour not in config.allowed_hours:
                self.reason='Fora dos horários de entrada configurados (Bahia).'
                return
            scope,params=self.journal.scope()
            last=self.journal.db.execute("SELECT MAX(created) FROM orders WHERE status IN ('open','settled')"+scope,params).fetchone()[0]
            if last and time.time()-last<config.cooldown_seconds:
                self.reason='Intervalo mínimo entre entradas em andamento.'
                return
            if config.news_filter:
                if time.time() - self.calendar.last_try > 60:
                    await self.calendar.refresh()
                reason = self.calendar.reason(config.symbol, time.time())
                if reason:
                    self.reason = reason
                    return
            # Deriv time bounds clock skew; strategy only sees complete candles.
            server_time = float((await self.broker.rpc({'time': 1}))['time'])
            if abs(server_time-time.time()) > 10:
                self.halt('Relógio da VPS fora de sincronia. Confira NTP antes de reiniciar.')
                return
            raw = await self.broker.candles(config.symbol)
            rows = sorted((c for c in raw if c.epoch+60 <= server_time), key=lambda c:c.epoch)
            self.candles = [c.model_dump() for c in rows[-100:]]
            strategy_id=self.strategies.selected()
            try:
                custom=self.strategies.get(strategy_id)
                strategy_meta=self.strategies.metadata(strategy_id,config)
            except ValueError:
                self.halt('Estratégia ausente ou inválida. Corrija a seleção na biblioteca antes de reiniciar.')
                return
            required=custom.required if custom else config.slow*3+2
            if len(rows) < required:
                self.reason = 'Histórico insuficiente para avaliar a estratégia.'
                return
            recent = rows[-required:]
            if any(b.epoch-a.epoch != 60 for a,b in zip(recent,recent[1:])):
                self.reason = 'Histórico com interrupções. Aguardando sequência contínua de velas.'
                return
            candle = rows[-1].epoch
            if not 0 <= time.time()-candle-60 <= 12:
                self.reason = 'Aguardando próxima vela; entradas atrasadas são descartadas.'
                return
            if candle == self.last_candle:
                return
            self.last_candle = candle
            direction = custom.signal(rows,config) if custom else signal(rows, config)
            self.last_signal = dict(candle=candle, direction=direction,strategy_id=strategy_id,strategy_name=strategy_meta['name'])
            if not direction:
                self.reason = 'Sem sinal da estratégia selecionada. Aguardando.'
                return
            self.reason = 'Sinal detectado. Conferindo saldo e pagamento na Deriv.'
            await self.broker.balance()
            if not math.isfinite(self.broker.balance_value) or self.broker.balance_value < config.stake:
                self.halt('Saldo da conta insuficiente ou inválido.')
                return
            proposal = await self.broker.proposal(config, direction)
            ask, payout = float(proposal['ask_price']), float(proposal['payout'])
            if not all(math.isfinite(x) for x in [ask, payout]) or not 0 < ask <= config.stake:
                self.reason = 'Preço da proposta inválido ou acima do valor autorizado.'
                return
            if (payout-ask)/ask < config.min_payout:
                self.reason = 'Pagamento oferecido abaixo do mínimo configurado.'
                return
            if not self.running:
                return
            if time.time()-candle-60 > 12 or (config.news_filter and self.calendar.reason(config.symbol,time.time())):
                self.reason = 'Entrada descartada após nova conferência de atraso/calendário.'
                return
            if self.journal.risk_reason(config):
                return
            try:
                order_id = self.journal.reserve(self.broker.account, config, candle, direction,strategy=strategy_meta)
            except Exception:
                self.halt('Entrada já registrada ou falha no diário. Nenhuma compra reenviada.')
                return
            try:
                # From this point, ANY lost/malformed response stays unresolved across restarts.
                result = await self.broker.buy(proposal['id'], config.stake)
                contract_id = str(int(result['contract_id']))
                actual=float(result.get('buy_price',ask))
                if not math.isfinite(actual) or not 0<actual<=config.stake:
                    raise ValueError('Preço de compra fora do limite.')
                self.journal.update(order_id, status='open', contract_id=contract_id,stake=actual)
                self.reason = 'Operação aberta. Aguardando liquidação.'
                self.journal.log(f'Compra {direction}, contrato {contract_id}, valor {actual:.2f} {self.broker.currency}.')
                self.notify('entries',f'ENTRADA · {config.symbol} · {direction}\nEstratégia: {strategy_meta["name"]} · v{strategy_meta["version"]}\nValor: {actual:.2f} {self.broker.currency} · vencimento {config.duration_minutes} min\nContrato {contract_id}',key=f'buy:{order_id}')
            except BrokerError:
                self.journal.update(order_id, status='rejected')
                self.halt('Compra rejeitada pela Deriv. Verifique o tipo de contrato e as condições do ativo.')
            except Exception:
                self.journal.update(order_id, status='uncertain')
                self.halt('Resposta de compra perdida ou inválida. Confira o extrato Deriv; reenvio bloqueado.')

    async def run(self):
        while True:
            try:
                if self.reconnect_needed and not self.connected and time.time()>=self.reconnect_at:
                    try:
                        async with self.gate:
                            await self.broker.open()
                            self.reconnect_needed=False
                            self.reconnect_attempts=0
                            self.last_heartbeat=0
                            self.reason='Conexão recuperada. Robô permanece parado; contratos conhecidos serão conferidos.'
                            self.journal.log(self.reason)
                            self.notify('connection',self.reason)
                    except Exception:
                        self.reconnect_attempts+=1
                        self.reconnect_at=time.time()+min(300,5*2**min(6,self.reconnect_attempts))
                await self.cycle()
            except asyncio.CancelledError:
                raise
            except Exception:
                self.halt('Falha de conexão ou dados inesperados. Reconecte e confira as operações pendentes.')
                self.notify('connection','Conexão com a Deriv perdida. Novas entradas interrompidas; reconexão será tentada sem retomar compras.',key='disconnect:'+self.broker.account)
                await self.broker.close()
                self.reconnect_needed=True
                self.reconnect_at=time.time()+5
            await asyncio.sleep(3)
