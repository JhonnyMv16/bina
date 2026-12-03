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
from .operations import OperationStore
from .cycles import OperationCycles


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
        journal.mode=getattr(broker,"mode",journal.mode)
        if broker.account:journal.account=broker.account
        self.strategies=StrategyStore(journal)
        self.operations=OperationStore(journal,self.strategies)
        self.cycles=OperationCycles(journal,lambda symbol,cid,reason:self.notify('limits',f'{symbol} · ciclo {cid}: {reason} Novas entradas deste par interrompidas.',key=f'cycle-stop:{cid}'))
        self.analysis={};self.cursor=0;self.contract_checks={}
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
        self.phase='consulta da conta'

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

    def reset_analysis(self):
        self.analysis={};self.cursor=0;self.contract_checks.clear();self.candles=[];self.last_candle=None;self.last_signal=None
    def operation_rows(self):
        out=[]
        for asset in self.operations.get():
            try:meta=self.strategies.metadata(asset.strategy_id,asset.config(self.journal.config()))
            except ValueError:meta=dict(id=asset.strategy_id,name='Estratégia/configuração inválida',version='?',error=True)
            cycle=self.cycles.status(asset);analysis=dict(self.analysis.get(asset.symbol,dict(reason='Aguardando análise.' if asset.enabled else 'Par desativado.',candles=[],signal=None,analyzed_at=None)))
            if cycle['stopped']:analysis['reason']=cycle['stop_reason']
            out.append({**asset.model_dump(),'strategy':meta,'cycle':cycle,'analysis':analysis})
        return out
    async def start(self,confirm_real=False):
        async with self.gate:
            if self.evaluating:raise ValueError('Aguarde a avaliação histórica terminar antes de iniciar.')
            if not self.connected:raise ValueError('Conecte a conta selecionada primeiro.')
            if getattr(self.broker,'auth_expired',False):raise ValueError('Autorização OAuth expirada. Autorize novamente em Contas Deriv.')
            if getattr(self.broker,'mode','demo')=='real' and not confirm_real:raise ValueError('Confirme explicitamente o início das operações em conta real.')
            rows=self.journal.unresolved()
            if any(r['status'] in ('pending','uncertain') or not r['contract_id'] or r['account']!=self.broker.account or r['mode']!=getattr(self.broker,'mode','demo') for r in rows):raise ValueError('Confira a compra incerta ou operação de outra conta antes de iniciar.')
            assets=[a for a in self.operations.get() if a.enabled];limits=self.journal.config()
            if not assets:raise ValueError('Adicione e ative pelo menos um par com sua estratégia em Operações.')
            assets=[a for a in assets if not self.cycles.status(a)['stopped']]
            if not assets:raise ValueError('Todos os pares estão parados pelos próprios limites. Inicie um Novo ciclo no par desejado.')
            validator=getattr(self.broker,'validate_symbols',None)
            if validator:
                try:await validator([a.symbol for a in assets])
                except BrokerError as exc:
                    self.reason=str(exc);self.journal.log(self.reason)
                    raise
            for asset in assets:
                asset.config(limits);custom=self.strategies.get(asset.strategy_id)
                if getattr(custom,'kind','json')=='python':await asyncio.to_thread(custom.check_ready)
            self.running=True;self.reason=f'Analisando {len(assets)} pares, cada um com sua estratégia.'
            self.journal.log(self.reason+' '+', '.join(a.symbol+' → '+a.strategy_id for a in assets))
            self.notify('connection',self.reason+' Estratégias experimentais; entradas fixas, sem martingale.')

    async def stop(self):
        self.running = False  # immediately prevents a buy after an in-flight proposal
        async with self.gate:
            self.reason = 'Novas entradas interrompidas. Contratos abertos continuam até a liquidação.'
            self.journal.log(self.reason)
            self.notify('connection',self.reason)

    async def settle(self):
        for row in self.journal.unresolved():
            if row['account'] != self.broker.account or row['mode']!=getattr(self.broker,'mode','demo') or (self.broker.currency and row['currency'] and row['currency']!=self.broker.currency):
                self.halt('Há operação pendente de outra conta. Restaure a configuração original para conferir.')
                return
            self.cycles.current(row['symbol'])
            if not row['contract_id']:
                self.halt('Compra com confirmação incerta. Confira o extrato Deriv; não haverá reenvio automático.')
                return
            last_check=self.contract_checks.get(row['contract_id'])
            if last_check is not None and time.monotonic()-last_check<10:continue
            self.contract_checks[row['contract_id']]=time.monotonic()
            data = await self.broker.contract(row['contract_id'])
            if data.get('is_sold') in (1, True, '1'):
                profit = float(data['profit'])
                if not math.isfinite(profit):
                    raise ValueError('Resultado inválido da Deriv.')
                self.journal.update(row['id'], status='settled', profit=profit, settled=time.time())
                self.contract_checks.pop(row['contract_id'],None)
                if row['symbol'] in self.analysis:self.analysis[row['symbol']]['reason']='Contrato liquidado. Aguardando o próximo sinal.'
                self.journal.log(f"Contrato {row['contract_id']} liquidado: {profit:+.2f} {self.broker.currency}.")
                outcome='GANHO' if profit>0 else 'PERDA' if profit<0 else 'EMPATE/DEVOLUÇÃO'
                self.notify('results',f"{outcome} · {row['symbol']} · contrato {row['contract_id']}\nResultado líquido: {profit:+.2f} {self.broker.currency}",key=f"settled:{row['id']}")
                self.last_heartbeat=0

    async def cycle(self):
        async with self.gate:
            if not self.connected:return
            if time.time()-self.last_heartbeat>=30:
                self.phase='consulta do saldo'
                await self.broker.balance();self.last_heartbeat=time.time();self.last_balance_at=self.last_heartbeat;self.journal.currency=self.broker.currency
                self.journal.db.execute("UPDATE orders SET currency=? WHERE account=? AND mode=? AND currency=''",(self.broker.currency,self.broker.account,getattr(self.broker,'mode','demo')));self.journal.db.commit()
            self.phase='consulta dos contratos';await self.settle()
            if self.running and getattr(self.broker,'auth_expired',False):
                self.halt('Autorização OAuth expirada. Novas entradas paradas; renove em Contas Deriv.','connection');return
            limits=self.journal.config();assets=[a for a in self.operations.get() if a.enabled]
            eligible=[]
            for asset in assets:
                cycle=self.cycles.status(asset)
                if cycle['stopped']:self.analysis.setdefault(asset.symbol,{})['reason']=cycle['stop_reason']
                else:eligible.append(asset)
            if not self.running:return
            if not eligible:
                self.halt('Todos os pares foram parados pelos limites individuais. Use Novo ciclo no par desejado.','limits');return
            assets=eligible
            if any(a.news_filter for a in assets) and time.time()-self.calendar.last_try>60:await self.calendar.refresh()
            self.phase='consulta do relógio da Deriv';server_time=float((await self.broker.rpc({'time':1}))['time'])
            if not math.isfinite(server_time) or abs(server_time-time.time())>10:self.halt('Relógio da VPS fora de sincronia. Confira NTP.');return
            ordered=assets[self.cursor:]+assets[:self.cursor];self.cursor=(self.cursor+1)%len(assets)
            for asset in ordered:
                if not self.running:break
                await self.analyze_asset(asset,limits,server_time)
            if self.running:self.reason=f'Analisando {len(assets)} pares · {self.journal.exposure()["count"]} contratos em aberto.'

    async def analyze_asset(self,asset,limits,server_time):
        state=self.analysis.setdefault(asset.symbol,dict(candles=[],signal=None,last_candle=None,analyzed_at=None,reason='Aguardando análise.'));config=asset.config(limits)
        cycle=self.cycles.status(asset)
        if cycle['stopped']:state['reason']=cycle['stop_reason'];return
        if datetime.fromtimestamp(time.time(),TZ).hour not in asset.allowed_hours:state['reason']='Fora do horário configurado para este par.';return
        try:custom=self.strategies.get(asset.strategy_id);meta=self.strategies.metadata(asset.strategy_id,config)
        except ValueError:state['reason']='Estratégia ausente ou inválida.';self.halt(state['reason']+' Corrija o par em Operações.');return
        if config.news_filter:
            reason=self.calendar.reason(asset.symbol,time.time())
            if reason:state['reason']=reason;return
        if state.get('last_candle')==int(server_time)//60*60-60:return
        self.phase='histórico de '+asset.symbol
        raw=await self.broker.candles(asset.symbol);rows=sorted((c for c in raw if c.epoch+60<=server_time),key=lambda c:c.epoch)
        state['candles']=[c.model_dump() for c in rows[-100:]];state['analyzed_at']=time.time();required=custom.required if custom else config.slow*3+2
        if len(rows)<required:state['reason']='Histórico insuficiente para esta estratégia.';return
        recent=rows[-required:]
        if any(b.epoch-a.epoch!=60 for a,b in zip(recent,recent[1:])):state['reason']='Histórico com interrupções; aguardando sequência contínua.';return
        candle=rows[-1].epoch
        if not 0<=time.time()-candle-60<=12:state['reason']='Aguardando próxima vela; entrada atrasada descartada.';return
        if state.get('last_candle')==candle:return
        state['last_candle']=candle
        try:
            if getattr(custom,'kind','json')=='python':direction=await asyncio.to_thread(custom.signal,rows,config)
            else:direction=custom.signal(rows,config) if custom else signal(rows,config)
        except ValueError:state['reason']='Falha ou limite de execução da estratégia.';self.halt(state['reason']+' Confira o script e o serviço de estratégias.');return
        state['signal']=dict(candle=candle,direction=direction,strategy_id=asset.strategy_id,strategy_name=meta['name'])
        if not direction:state['reason']='Sem sinal da estratégia deste par.';return
        if not self.running:return
        reason=self.journal.capacity_reason(config) or self.cycles.entry_reason(asset)
        if reason:state['reason']=reason;return
        scope,params=self.journal.scope();last=self.journal.db.execute("SELECT MAX(created) FROM orders WHERE status IN ('open','settled') AND symbol=?"+scope,(asset.symbol,*params)).fetchone()[0]
        if last and time.time()-last<config.cooldown_seconds:state['reason']='Intervalo mínimo deste par em andamento.';return
        self.phase='saldo antes da entrada de '+asset.symbol;await self.broker.balance()
        if not math.isfinite(self.broker.balance_value) or self.broker.balance_value<config.stake:state['reason']='Saldo insuficiente ou inválido.';self.halt(state['reason']);return
        self.phase='proposta de '+asset.symbol;proposal=await self.broker.proposal(config,direction);ask,payout=float(proposal['ask_price']),float(proposal['payout'])
        if not all(math.isfinite(x) for x in (ask,payout)) or not 0<ask<=config.stake:state['reason']='Proposta inválida ou acima da entrada autorizada.';return
        if (payout-ask)/ask<config.min_payout:state['reason']='Pagamento abaixo do mínimo.';return
        if not self.running:return
        if time.time()-candle-60>12 or (config.news_filter and self.calendar.reason(asset.symbol,time.time())):state['reason']='Entrada descartada após conferir atraso/calendário.';return
        reason=self.journal.capacity_reason(config) or self.cycles.entry_reason(asset)
        if reason:state['reason']=reason;return
        try:oid=self.journal.reserve(self.broker.account,config,candle,direction,strategy=meta,cycle_id=self.cycles.current(asset.symbol)['id'])
        except Exception:state['reason']='Entrada já registrada ou falha no diário.';self.halt(state['reason']+' Nenhuma compra reenviada.');return
        try:
            result=await self.broker.buy(proposal['id'],config.stake);cid=str(int(result['contract_id']));actual=float(result.get('buy_price',ask))
            if int(cid)<=0 or not math.isfinite(actual) or not 0<actual<=config.stake:raise ValueError('Compra inválida.')
            self.journal.update(oid,status='open',contract_id=cid,stake=actual);state['reason']='Operação aberta; aguardando liquidação.'
            self.journal.log(f'Compra {asset.symbol} {direction}, contrato {cid}, estratégia {meta["name"]} v{meta["version"]}, {actual:.2f} {self.broker.currency}.')
            self.notify('entries',f'ENTRADA · {asset.symbol} · {direction}\nEstratégia: {meta["name"]} v{meta["version"]}\nValor: {actual:.2f} {self.broker.currency} · vencimento {config.duration_minutes} min\nContrato {cid}',key=f'buy:{oid}')
        except BrokerError:self.journal.update(oid,status='rejected');state['reason']='Compra rejeitada pela Deriv.';self.halt(state['reason'])
        except Exception:self.journal.update(oid,status='uncertain');state['reason']='Resposta de compra perdida ou inválida.';self.halt(state['reason']+' Confira o extrato; todas as novas entradas estão bloqueadas.')

    async def run(self):
        while True:
            try:
                if self.reconnect_needed and not self.connected and time.time()>=self.reconnect_at:
                    try:
                        async with self.gate:
                            await self.broker.open()
                            self.reconnect_needed=False
                            self.reconnect_attempts=0
                            self.last_heartbeat=0;self.contract_checks.clear()
                            self.reason='Conexão recuperada. Robô permanece parado; contratos conhecidos serão conferidos.'
                            self.journal.log(self.reason)
                            self.notify('connection',self.reason)
                    except Exception:
                        self.reconnect_attempts+=1
                        self.reconnect_at=time.time()+min(300,5*2**min(6,self.reconnect_attempts))
                await self.cycle()
            except asyncio.CancelledError:
                raise
            except BrokerError as exc:
                # A response refusing market data is not a lost connection. Keep
                # the socket available to monitor known contracts, without resuming buys.
                reason=str(exc)+' Novas entradas paradas; confira o par e as condições da conta.'
                if self.running or self.reason!=reason:self.halt(reason)
            except Exception as exc:
                self.halt(f'Falha durante {self.phase} ({type(exc).__name__}). Entradas paradas; reconexão será tentada sem reiniciar compras.')
                self.notify('connection','Conexão com a Deriv perdida. Novas entradas interrompidas; reconexão será tentada sem retomar compras.',key='disconnect:'+self.broker.account)
                await self.broker.close()
                self.reconnect_needed=True
                self.reconnect_at=time.time()+5
            await asyncio.sleep(3)
