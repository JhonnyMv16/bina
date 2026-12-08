from __future__ import annotations
import asyncio
import json
import math
import random
import contextlib
import time
from urllib.parse import urlsplit
from pydantic import BaseModel, Field, ConfigDict
import httpx
from .broker import BrokerError,BrokerRequestError,BrokerTransportError,BrokerAuthError,BrokerRateLimitError,BrokerDataError,BrokerDegradedError
from .core import Journal, Settings, signal
from datetime import datetime
from .core import TZ
from .strategies import StrategyStore
from .operations import OperationStore
from .cycles import OperationCycles
from .market_data import spec_for,check_capabilities,fetch_market,MarketDataError,chart_indicators
from .trade_review import capture_decision,record_observation,ensure_loss_review
from .cleanup import pair_counters


from .economic_calendar import Calendar,Event,Feed


def contract_facts(data):
    result={}
    for field,keys in [('entry_price',('entry_spot','entry_tick')),('exit_price',('exit_spot','exit_tick')),('broker_started_at',('date_start',)),('broker_expiry_at',('date_expiry',)),('broker_settled_at',('sell_time',))]:
        value=next((data[k] for k in keys if data.get(k) is not None),None)
        if isinstance(value,bool):continue
        try:value=float(value)
        except (TypeError,ValueError,OverflowError):continue
        if math.isfinite(value) and value>0:result[field]=value
    return result


class Engine:
    def __init__(self, journal: Journal, broker, calendar=None, notifier=None,ai=None):
        self.ai=ai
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
        self.suspended = False
        self.active_symbols = None  # None only for the legacy start-all API; never persisted
        self.stop_generation=0;self.pair_stop_generation={}
        self.resume_plan=None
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
        self.throttle_until=0
        self.journal.db.execute('CREATE TABLE IF NOT EXISTS connection_events(id INTEGER PRIMARY KEY,account TEXT NOT NULL,mode TEXT NOT NULL,created REAL NOT NULL,kind TEXT NOT NULL,phase TEXT NOT NULL,attempt INTEGER NOT NULL)')
        self.journal.db.commit()

    def notify(self,category,message,key=None):
        if self.notifier:
            mode=getattr(self.broker,'mode','demo').upper()
            provider=getattr(self.broker,'provider','deriv')
            self.notifier.emit(category,f'{message}\n{provider} · {mode} · {self.broker.account}',provider+':'+self.broker.account+':'+key if key else None)

    @property
    def connected(self):
        return getattr(self.broker,'authenticated',getattr(self.broker,'authenticated_demo',False))

    def halt(self, reason,category='errors'):
        self.resume_plan=None
        self.stop_generation+=1
        self.running = False
        self.reason = reason
        self.journal.log(reason)
        self.notify(category,reason,key=f'{self.broker.account}:{reason}')

    def reset_analysis(self):
        self.resume_plan=None
        self.stop_generation+=1
        self.analysis={};self.cursor=0;self.contract_checks.clear();self.candles=[];self.last_candle=None;self.last_signal=None
    def operation_rows(self):
        out=[]
        for asset in self.operations.get():
            try:meta=self.strategies.metadata(asset.strategy_id,asset.config(self.journal.config()))
            except ValueError:meta=dict(id=asset.strategy_id,name='Estratégia/configuração inválida',version='?',error=True)
            cycle=self.cycles.status(asset);analysis=dict(self.analysis.get(asset.symbol,dict(reason='Aguardando análise.' if asset.enabled else 'Par desativado.',candles=[],signal=None,analyzed_at=None)))
            if cycle['stopped']:analysis['reason']=cycle['stop_reason']
            out.append({**asset.model_dump(),'strategy':meta,'cycle':cycle,'history':self.journal.visible_pair_history(asset.symbol),'counters':pair_counters(self.journal,cycle),'analysis':analysis,
                        'active':self.is_active(asset.symbol) and not cycle['stopped']})
        return out
    def is_active(self,symbol):
        return self.running and (self.active_symbols is None or symbol in self.active_symbols)

    async def start(self,confirm_real=False,symbol=None,expected=None,stop_token=None,expected_asset=None,symbols=None,expected_assets=None):
        pair_epoch=lambda:self.pair_stop_generation.get(symbol,0) if symbol else sum(self.pair_stop_generation.get(s,0) for s in symbols) if symbols is not None else sum(self.pair_stop_generation.values())
        stop_token=stop_token or (self.stop_generation,pair_epoch())
        async with self.gate:
            if self.suspended:raise ValueError('Use a moeda e a conta em Operações no centro multicontas.')
            if expected and expected!=(self.broker.mode,self.broker.account):raise ValueError('A conta mudou. Recarregue as operações.')
            if self.evaluating:raise ValueError('Aguarde a avaliação histórica terminar antes de iniciar.')
            if not self.connected:raise ValueError('Conecte a conta selecionada primeiro.')
            if getattr(self.broker,'auth_expired',False):raise ValueError('Autorização OAuth expirada. Autorize novamente em Multicontas.')
            if getattr(self.broker,'mode','demo')=='real' and not confirm_real:raise ValueError('Confirme explicitamente o início das operações em conta real.')
            rows=self.journal.unresolved()
            if self.journal.uncertain_any():raise ValueError("Confira a compra incerta antes de iniciar qualquer conta.")
            if any(r['status'] in ('pending','uncertain') or not r['contract_id'] or r['account']!=self.broker.account or r['mode']!=getattr(self.broker,'mode','demo') for r in rows):raise ValueError('Confira a compra incerta ou operação de outra conta antes de iniciar.')
            assets=[a for a in self.operations.get() if a.enabled and (a.symbol in symbols if symbols is not None else symbol is None or a.symbol==symbol)];limits=self.journal.config()
            if not assets:raise ValueError('Adicione e ative pelo menos um par com sua estratégia em Operações.')
            if expected_assets is not None and {a.symbol:a.model_dump() for a in assets}!=expected_assets:raise ValueError('Configuração alterada durante o início em lote. Refaça a seleção.')
            if expected_asset is not None and (len(assets)!=1 or assets[0].model_dump()!=expected_asset):raise ValueError('Configuração alterada; inicie este par manualmente.')
            assets=[a for a in assets if not self.cycles.status(a)['stopped']]
            if not assets:raise ValueError('Todos os pares estão parados pelos próprios limites. Inicie um Novo ciclo no par desejado.')
            validator=getattr(self.broker,'validate_symbols',None)
            if validator:
                try:await validator([a.symbol for a in assets])
                except BrokerError as exc:
                    self.reason=str(exc);self.journal.log(self.reason)
                    raise
            for asset in assets:
                asset.config(limits,stake_override=self.cycles.status(asset)['next_stake']);custom=self.strategies.get(asset.strategy_id)
                required=custom.required if custom else asset.slow*3+2
                try:check_capabilities(self.broker,asset.symbol,spec_for(custom,required))
                except MarketDataError as exc:
                    self.analysis.setdefault(asset.symbol,{})['reason']=str(exc)
                    self.reason=asset.symbol+': '+str(exc);self.journal.log(self.reason)
                    raise
                if getattr(custom,'kind','json') in ('python','consensus'):await asyncio.to_thread(custom.check_ready)
                if getattr(custom,'kind','json')=='ai':
                    if not self.ai:raise ValueError('Configure a IA no painel antes de iniciar este par.')
                    self.ai.ready()
            contract_validator=getattr(self.broker,'validate_contracts',None)
            if contract_validator:await contract_validator(assets)
            if stop_token!=(self.stop_generation,pair_epoch()):
                raise ValueError('Início cancelado por uma solicitação de parada. Use Iniciar novamente quando desejar.')
            if symbols is not None:
                previous={a.symbol for a in self.operations.get() if a.enabled and not self.cycles.status(a)['stopped']} if self.running and self.active_symbols is None else (self.active_symbols or set()) if self.running else set()
                self.active_symbols=set(previous)|{a.symbol for a in assets}
            elif symbol is not None:
                if not self.running:self.active_symbols=set()
                elif self.active_symbols is None:self.active_symbols={a.symbol for a in self.operations.get() if a.enabled and not self.cycles.status(a)['stopped']}
                self.active_symbols.add(symbol)
            else:self.active_symbols=None
            self.running=True;self.reason=f'Análise iniciada: '+', '.join(a.symbol for a in assets)+'.'
            self.journal.log(self.reason+' '+', '.join(a.symbol+' → '+a.strategy_id for a in assets))
            self.notify('analysis_started',self.reason)

    async def stop(self):
        self.resume_plan=None
        self.stop_generation+=1
        self.running = False  # immediately prevents a buy after an in-flight proposal
        async with self.gate:
            self.reason = 'Novas entradas interrompidas. Contratos abertos continuam até a liquidação.'
            self.journal.log(self.reason)
            self.notify('connection',self.reason)

    async def stop_pair(self,symbol):
        self.operations.asset(symbol)  # immediate, before waiting behind any proposal
        self.pair_stop_generation[symbol]=self.pair_stop_generation.get(symbol,0)+1
        if self.resume_plan:self.resume_plan['assets'].pop(symbol,None)
        if self.running and self.active_symbols is None:
            self.active_symbols={a.symbol for a in self.operations.get() if a.enabled}
        if self.active_symbols is not None:self.active_symbols.discard(symbol)
        if self.active_symbols is not None and not self.active_symbols:self.running=False
        self.analysis.setdefault(symbol,{})['reason']='Análise e novas entradas deste par paradas. Contratos existentes continuam.'
        self.journal.log(f'{symbol}: análise parada, mantendo histórico e orçamento do ciclo.')

    def reconnection(self):
        return {'auto_resume':bool(self.journal.integration('reconnection',{}).get('auto_resume',True)),
                'waiting':list(self.resume_plan['assets']) if self.resume_plan else []}

    def capture_resume(self):
        if not self.reconnection()['auto_resume'] or self.journal.exposure()['uncertain']:return None
        if not self.running:return self.resume_plan
        return dict(account=self.broker.account,mode=getattr(self.broker,'mode','demo'),currency=self.broker.currency,
                    tokens={a.symbol:self.pair_stop_generation.get(a.symbol,0) for a in self.operations.get()},
                    assets={a.symbol:a.model_dump() for a in self.operations.get() if a.enabled and self.is_active(a.symbol)})

    async def restore_after_connection(self):
        plan=self.resume_plan
        if not plan or not self.reconnection()['auto_resume']:self.resume_plan=None;return
        generation=self.stop_generation
        async with self.gate:
            if (plan['account']!=self.broker.account or plan['mode']!=getattr(self.broker,'mode','demo')
                    or plan['currency']!=self.broker.currency or self.journal.exposure()['uncertain']):
                self.resume_plan=None;self.journal.log('Retomada cancelada: conta, moeda ou pendência precisa de conferência.');return
            await self.settle()
        if self.resume_plan is not plan or generation!=self.stop_generation:return
        self.resume_plan=None;restored=[]
        for symbol,saved in list(plan['assets'].items()):
            if generation!=self.stop_generation or not self.reconnection()['auto_resume']:break
            if plan['tokens'].get(symbol)!=self.pair_stop_generation.get(symbol,0):continue
            try:
                asset=self.operations.asset(symbol)
                if asset.model_dump()!=saved or self.cycles.status(asset)['stopped']:continue
                await self.start(plan['mode']=='real',symbol,expected=(plan['mode'],plan['account']),
                                 stop_token=(generation,plan['tokens'].get(symbol,0)),expected_asset=saved)
                restored.append(symbol)
            except (ValueError,BrokerError):
                self.journal.log(f'{symbol}: retomada recusada pelos controles. Confira o par antes de iniciar manualmente.')
        if restored:
            self.reason='Conexão recuperada; análises e entradas autorizadas retomadas: '+', '.join(restored)+'.'
            self.journal.log(self.reason);self.notify('connection',self.reason)

    async def settle(self):
        for row in self.journal.unresolved():
            if row['account'] != self.broker.account or row['mode']!=getattr(self.broker,'mode','demo') or (self.broker.currency and row['currency'] and row['currency']!=self.broker.currency):
                self.halt('Há operação pendente de outra conta. Restaure a configuração original para conferir.')
                return
            self.cycles.current(row['symbol'])
            if not row['contract_id']:
                self.halt('Compra com confirmação incerta. Confira o extrato da corretora; não haverá reenvio automático.')
                return
            last_check=self.contract_checks.get(row['contract_id'])
            if last_check is not None and time.monotonic()-last_check<10:continue
            self.contract_checks[row['contract_id']]=time.monotonic()
            data = await self.broker.contract(row['contract_id'])
            facts=contract_facts(data)
            if data.get('is_sold') not in (1,True,'1') and facts:self.journal.update(row['id'],**facts)
            try:record_observation(self.journal,row['id'],data)
            except Exception:
                with contextlib.suppress(Exception):self.journal.db.rollback()
                with contextlib.suppress(Exception):self.journal.log('Amostra de acompanhamento indisponível; conferência financeira continua.')
            if data.get('is_sold') in (1, True, '1'):
                profit = float(data['profit'])
                if not math.isfinite(profit):
                    raise ValueError('Resultado inválido da corretora.')
                self.journal.update(row['id'], status='settled', profit=profit, settled=time.time(),**contract_facts(data))
                if profit<0:
                    try:
                        fresh=self.journal.db.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone()
                        ensure_loss_review(self.journal,fresh)
                    except Exception:
                        with contextlib.suppress(Exception):self.journal.db.rollback()
                        with contextlib.suppress(Exception):self.journal.log('Revisão da perda indisponível; resultado preservado e motor mantido.')
                self.contract_checks.pop(row['contract_id'],None)
                if row['symbol'] in self.analysis:self.analysis[row['symbol']]['reason']='Contrato liquidado. Aguardando o próximo sinal.'
                self.journal.log(f"Contrato {row['contract_id']} liquidado: {profit:+.2f} {self.broker.currency}.")
                outcome='GANHO' if profit>0 else 'PERDA' if profit<0 else 'EMPATE/DEVOLUÇÃO'
                self.notify('results',f"{outcome} · {row['symbol']}\n{profit:+.2f} {self.broker.currency}",key=f"settled:{row['id']}")
                self.last_heartbeat=0

    async def cycle(self):
        async with self.gate:
            if not self.connected:return
            heartbeat=getattr(self.broker,'heartbeat',None)
            if heartbeat:await heartbeat()
            sync=getattr(self.broker,'sync_market',None)
            if sync:await sync([a.symbol for a in self.operations.get() if a.enabled])
            if time.time()-self.last_heartbeat>=30:
                self.phase='consulta do saldo'
                await self.broker.balance();self.last_heartbeat=time.time();self.last_balance_at=self.last_heartbeat;self.journal.currency=self.broker.currency
                self.journal.db.execute("UPDATE orders SET currency=? WHERE account=? AND mode=? AND currency=''",(self.broker.currency,self.broker.account,getattr(self.broker,'mode','demo')));self.journal.db.commit()
            self.phase='consulta dos contratos';await self.settle()
            if self.running and getattr(self.broker,'auth_expired',False):
                self.halt('Autorização OAuth expirada. Novas entradas paradas; renove em Multicontas.','connection');return
            limits=self.journal.config();assets=[a for a in self.operations.get() if a.enabled and self.is_active(a.symbol)]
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
            self.phase='consulta do relógio da corretora'
            clock=getattr(self.broker,'server_time',None)
            server_time=float(await clock() if clock else (await self.broker.rpc({'time':1}))['time'])
            if not math.isfinite(server_time) or abs(server_time-time.time())>10:self.halt('Relógio da VPS fora de sincronia. Confira NTP.');return
            ordered=assets[self.cursor:]+assets[:self.cursor];self.cursor=(self.cursor+1)%len(assets)
            for asset in ordered:
                if not self.running:break
                try:await self.analyze_asset(asset,limits,server_time)
                except (MarketDataError,BrokerDataError) as exc:
                    custom=self.strategies.get(asset.strategy_id);period=spec_for(custom,custom.required if custom else asset.slow*3+2).timeframe
                    self.market_data_failure(asset,period,int(server_time)//period*period,exc)
            if self.running:
                waiting=sum(bool(self.analysis.get(a.symbol,{}).get('market_closed')) for a in assets)
                self.reason=f'Analisando {len(assets)-waiting} pares'+(f' · {waiting} aguardando mercado' if waiting else '')+f' · {self.journal.exposure()["count"]} contratos em aberto.'

    def market_data_failure(self,asset,period,close_at,exc):
        state=self.analysis.setdefault(asset.symbol,{})
        count=state.get('data_retry_count',0)+1 if state.get('data_error_bar')==close_at else 1
        state.update(data_waiting=True,data_retry_count=count,data_error_bar=close_at,signal=None,timeframe_seconds=period,data_failure_reason=str(exc))
        retry=0<=time.time()-close_at<9 and count<3
        state['data_window_closed']=not retry
        state['data_retry_at']=time.time()+3 if retry else close_at+period
        state['reason']=str(exc)+(' Nova coleta automática em 3 segundos; nenhuma entrada enviada.' if retry else ' Aguardando próxima vela para nova coleta automática; nenhuma entrada enviada.')
        if state.get('data_logged_bar')!=close_at:
            self.journal.log(asset.symbol+': '+state['reason']);state['data_logged_bar']=close_at

    async def market_allows_entry(self,asset,*,entry=False,before_buy=False):
        state=self.analysis[asset.symbol]
        checker=getattr(self.broker,'entry_market_status',None) if entry else None
        if checker:availability=await checker(asset.symbol,before_buy=before_buy)
        else:
            checker=getattr(self.broker,'market_status',None)
            if not checker:return True  # Legacy test adapters; production Deriv provides both checks.
            availability=await checker(asset.symbol)
        if not isinstance(availability,dict) or availability.get('open') is not True:
            status=availability if isinstance(availability,dict) else {}
            state.update(market_closed=True,market_state=status.get('state','unknown'),signal=None,data_waiting=False,
                         reason=status.get('reason') or 'Disponibilidade do mercado não confirmada. Nenhuma entrada enviada.')
            state.pop('consensus',None)
            return False
        if state.pop('market_closed',False):
            state.pop('fetch_bar',None);state['data_waiting']=False;state['data_retry_count']=0
            self.journal.log(asset.symbol+': mercado disponível; coleta de OHLC será validada antes de novas entradas.')
        return True

    async def analyze_asset(self,asset,limits,server_time):
        if not self.is_active(asset.symbol):return
        state=self.analysis.setdefault(asset.symbol,dict(candles=[],signal=None,last_candle=None,analyzed_at=None,reason='Aguardando análise.'))
        cycle=self.cycles.status(asset)
        if cycle['stopped']:state['reason']=cycle['stop_reason'];return
        try:config=asset.config(limits,stake_override=cycle['next_stake'])
        except ValueError as exc:
            await self.stop_pair(asset.symbol);state['reason']='Próxima entrada bloqueada: '+str(exc);return
        if datetime.fromtimestamp(time.time(),TZ).hour not in asset.allowed_hours:state['reason']='Fora do horário configurado para este par.';return
        if not await self.market_allows_entry(asset):return
        try:custom=self.strategies.get(asset.strategy_id);meta=self.strategies.metadata(asset.strategy_id,config)
        except ValueError:state['reason']='Estratégia ausente ou inválida.';self.halt(state['reason']+' Corrija o par em Operações.');return
        if config.news_filter:
            reason=self.calendar.reason(asset.symbol,time.time())
            if reason:state['reason']=reason;return
        required=custom.required if custom else config.slow*3+2
        spec=spec_for(custom,required);period=spec.timeframe;close_at=int(server_time)//period*period
        if state.get('last_candle')==close_at-period:return
        fetch_bar=int(server_time)//period
        if state.get('fetch_bar')==fetch_bar:
            if state.get('data_waiting') and time.time()-close_at>=9 and not state.get('data_window_closed'):
                state['data_window_closed']=True;state['data_retry_at']=close_at+period
                state['reason']=state.get('data_failure_reason','Dados OHLC inválidos.')+' Janela desta entrada encerrada. Aguardando próxima vela para nova coleta automática.'
            if not (state.get('data_waiting') and time.time()>=state.get('data_retry_at',0) and 0<=time.time()-close_at<9 and state.get('data_retry_count',0)<3):return
        state['fetch_bar']=fetch_bar
        self.phase='histórico de '+asset.symbol
        market=None
        if spec.legacy:
            raw=await self.broker.candles(asset.symbol);rows=sorted((c for c in raw if c.epoch+period<=server_time),key=lambda c:c.epoch)
            state['candles']=[c.model_dump(exclude_none=True) for c in rows[-120:]];state['analyzed_at']=time.time()
            if len(rows)<required:raise MarketDataError('Histórico insuficiente para esta estratégia.')
            recent=rows[-required:]
            if any(c.epoch%period for c in recent):raise MarketDataError('OHLC desalinhado ao timeframe. Entrada bloqueada.')
            if any(b.epoch-a.epoch!=period for a,b in zip(recent,recent[1:])):raise MarketDataError('Histórico com interrupções; aguardando sequência contínua.')
            chart_rows=rows
        else:
            # Never fetch context at wall-clock "now" after this decision's close.
            # Every timeframe is pinned to the same historical cutoff.
            try:rows,market,chart_rows=await fetch_market(self.broker,asset.symbol,spec,close_at)
            except MarketDataError as exc:
                self.market_data_failure(asset,period,close_at,exc);return
            state['candles']=[c.model_dump(exclude_none=True) for c in chart_rows[-120:]];state['analyzed_at']=time.time()
        if state.pop('data_waiting',False):self.journal.log(asset.symbol+': OHLC válido recuperado. Análise autorizada retomada, respeitando a janela de entrada.')
        state['data_retry_count']=0
        state['timeframe_seconds']=period
        state['indicators']=chart_indicators(chart_rows,spec.plots,period)
        candle=rows[-1].epoch
        if not 0<=time.time()-candle-period<=12:state['reason']='Aguardando próxima vela; entrada atrasada descartada.';return
        if state.get('last_candle')==candle:return
        state['last_candle']=candle
        if getattr(custom,'kind','json')=='ai' and time.time()-candle-60>3:
            state['reason']='IA aguardando próxima vela: janela insuficiente para consultar e validar uma entrada recente.';return
        try:
            if getattr(custom,'kind','json')=='ai':
                direction=await self.ai.signal(rows,config);state['ai_reason']=self.ai.last_reason
                if not self.ai.config().get('enabled') or self.strategies.metadata(asset.strategy_id,config)['sha256']!=meta['sha256']:
                    state['reason']='Orientação da IA alterada durante a consulta. Aguardando próxima vela.';return
            elif getattr(custom,'kind','json')=='consensus':
                evaluation=await asyncio.to_thread(custom.evaluate,rows)
                evaluation.update(candle=candle,timeframe_seconds=period,engine_revision=custom.config.engine_revision,profile_sha256=meta['sha256'])
                state['consensus']=evaluation;direction=evaluation['direction']
            elif getattr(custom,'kind','json')=='python':
                if market is None:direction=await asyncio.to_thread(custom.signal,rows,config)
                else:direction=await asyncio.to_thread(custom.signal,rows,config,market)
            else:direction=custom.signal(rows,config) if custom else signal(rows,config)
        except ValueError as exc:
            if getattr(custom,'kind','json')=='ai':
                reason=str(exc)
                await self.stop_pair(asset.symbol)
                state['reason']=reason+' A análise por IA desta moeda foi pausada; as outras estratégias continuam.'
                if not self.running:self.reason=state['reason']
                self.journal.log(asset.symbol+': '+state['reason'])
                self.notify('errors',asset.symbol+': '+state['reason'],key='ai-error:'+self.broker.account+':'+asset.symbol)
            elif getattr(custom,'kind','json')=='consensus':
                await self.stop_pair(asset.symbol);state['reason']='Consenso pausado: '+str(exc)
                self.journal.log(asset.symbol+': '+state['reason'])
            else:
                state['reason']='Falha ou limite de execução da estratégia. Confira o script e o serviço de estratégias.'
                self.halt(state['reason'])
            return
        state['signal']=dict(candle=candle,direction=direction,strategy_id=asset.strategy_id,strategy_name=meta['name'])
        if direction in ('CALL','PUT'):
            markers=state.setdefault('signals',[])
            if not any(m['epoch']==candle for m in markers):markers.append({'epoch':candle,'direction':direction})
            state['signals']=markers[-120:]
        if not direction:state['reason']='IA: '+self.ai.last_reason if getattr(custom,'kind','json')=='ai' else state['consensus']['reason'] if getattr(custom,'kind','json')=='consensus' else 'Sem sinal da estratégia deste par.';return
        if not self.is_active(asset.symbol):return
        reason=self.journal.capacity_reason(config) or self.cycles.entry_reason(asset)
        if reason:state['reason']=reason;return
        scope,params=self.journal.scope();last=self.journal.db.execute("SELECT MAX(created) FROM orders WHERE status IN ('open','settled') AND symbol=?"+scope,(asset.symbol,*params)).fetchone()[0]
        if last and time.time()-last<config.cooldown_seconds:state['reason']='Intervalo mínimo deste par em andamento.';return
        health=getattr(self.broker,'health_reason',lambda:None)
        if reason:=health():state['reason']=reason;return
        self.phase='saldo antes da entrada de '+asset.symbol;await self.broker.balance()
        if not math.isfinite(self.broker.balance_value) or self.broker.balance_value<config.stake:state['reason']='Saldo insuficiente ou inválido.';self.halt(state['reason']);return
        if not await self.market_allows_entry(asset,entry=True):return
        if not self.is_active(asset.symbol):return
        self.phase='proposta de '+asset.symbol
        try:proposal=await self.broker.proposal(config,direction)
        except BrokerRateLimitError:raise
        except BrokerRequestError as exc:
            state['reason']=str(exc);self.journal.reject_entry(asset,candle,direction,'proposal',str(exc))
            self.journal.log(asset.symbol+': sinal recusado na proposta. '+str(exc));return
        ask,payout=float(proposal['ask_price']),float(proposal['payout'])
        if not all(math.isfinite(x) for x in (ask,payout)) or not 0<ask<=config.stake:state['reason']='Proposta inválida ou acima da entrada autorizada.';return
        if (payout-ask)/ask<config.min_payout:state['reason']='Pagamento abaixo do mínimo.';return
        if not self.is_active(asset.symbol):return
        if time.time()-candle-period>12 or (config.news_filter and self.calendar.reason(asset.symbol,time.time())):state['reason']='Entrada descartada após conferir atraso/calendário.';return
        if getattr(custom,'kind','json')=='ai' and (not self.ai.config().get('enabled') or self.strategies.metadata(asset.strategy_id,config)['sha256']!=meta['sha256']):
            state['reason']='Configuração da IA alterada antes da compra. Aguardando próxima vela.';return
        if not await self.market_allows_entry(asset,entry=True,before_buy=True):return
        if not self.is_active(asset.symbol):return
        if time.time()-candle-period>12 or (config.news_filter and self.calendar.reason(asset.symbol,time.time())):
            state['reason']='Entrada descartada após conferir disponibilidade e atraso/calendário.';return
        if getattr(custom,'kind','json')=='ai' and (not self.ai.config().get('enabled') or self.strategies.metadata(asset.strategy_id,config)['sha256']!=meta['sha256']):
            state['reason']='Configuração da IA alterada antes da compra. Aguardando próxima vela.';return
        reason=self.journal.capacity_reason(config) or self.cycles.entry_reason(asset)
        if reason:state['reason']=reason;return
        if reason:=health():state['reason']=reason;return
        try:
            details={'analysis':state['consensus']} if getattr(custom,'kind','json')=='consensus' else {}
            details['execution']={**asset.sizing(cycle['consecutive_losses']),'requested_stake':config.stake,'expiry_minutes':config.duration_minutes,
                'martingale_multiplier':asset.martingale_multiplier,'martingale_steps':asset.martingale_steps,
                'profit_target':asset.profit_target,'max_loss':asset.max_loss,'max_consecutive_losses':asset.max_consecutive_losses,
                'provider':getattr(self.broker,'provider','deriv')}

            try:evidence=capture_decision(asset,custom,meta,rows,period,state,getattr(self.broker,'provider','deriv'))
            except Exception:evidence=None  # Optional diagnostics never alter a valid signal.
            oid=self.journal.reserve(self.broker.account,config,candle,direction,strategy=meta,cycle_id=self.cycles.current(asset.symbol)['id'],evidence=evidence,**details)
        except Exception:state['reason']='Entrada já registrada ou falha no diário.';self.halt(state['reason']+' Nenhuma compra reenviada.');return
        try:
            self.phase='compra de '+asset.symbol
            result=await self.broker.buy(proposal['id'],config.stake);cid=str(int(result['contract_id']));actual=float(result.get('buy_price',ask))
            if int(cid)<=0 or not math.isfinite(actual) or not 0<actual<=config.stake:raise ValueError('Compra inválida.')
            self.journal.update(oid,status='open',contract_id=cid,stake=actual,opened_at=time.time());state['reason']='Operação aberta; aguardando liquidação.'
            self.journal.log(f'Compra {asset.symbol} {direction}, contrato {cid}, estratégia {meta["name"]} v{meta["version"]}, {actual:.2f} {self.broker.currency}.')
            self.notify('entries',f'ENTRADA · {asset.symbol} · {direction}\n{actual:.2f} {self.broker.currency} · {config.duration_minutes} min',key=f'buy:{oid}')
        except BrokerTransportError as exc:
            self.journal.update(oid,status='uncertain' if exc.sent else 'rejected')
            if exc.sent:
                state['reason']='Resposta de compra perdida. Confira o extrato; nenhuma compra será reenviada.'
                self.halt(state['reason'])
            await self.connection_failure(exc)
        except BrokerError as exc:
            self.journal.update(oid,status='rejected');state['reason']=('Compra rejeitada pela corretora. ' if isinstance(exc,BrokerRequestError) else 'Compra não enviada/autorizada. ')+str(exc)
            if isinstance(exc,BrokerRequestError):self.journal.reject_entry(asset,candle,direction,'buy',state['reason'])
            self.halt(state['reason'])
        except Exception:self.journal.update(oid,status='uncertain');state['reason']='Resposta de compra perdida ou inválida.';self.halt(state['reason']+' Confira o extrato; todas as novas entradas estão bloqueadas.')

    def connection_event(self,kind):
        db=self.journal.db
        db.execute('INSERT INTO connection_events(account,mode,created,kind,phase,attempt) VALUES(?,?,?,?,?,?)',
                   (self.broker.account,self.broker.mode,time.time(),kind,self.phase[:120],self.reconnect_attempts))
        db.execute('DELETE FROM connection_events WHERE id < (SELECT COALESCE(MAX(id),0)-1000 FROM connection_events)')
        db.commit()

    def connection_status(self):
        events=[dict(r) for r in self.journal.db.execute('SELECT created,kind,phase,attempt FROM connection_events WHERE account=? AND mode=? ORDER BY id DESC LIMIT 20',(self.broker.account,self.broker.mode))]
        health=getattr(self.broker,'diagnostics',lambda:{})()
        return {**health,'reconnect_attempts':self.reconnect_attempts,'retry_at':self.reconnect_at if self.reconnect_needed else None,
                'rate_limited_until':self.throttle_until if self.throttle_until>time.time() else None,'failures':events}

    async def connection_failure(self,exc):
        plan=self.capture_resume()
        self.halt(f'Falha durante {self.phase} ({type(exc).__name__}). Entradas suspensas; '+('retomada será validada após reconectar.' if plan else 'reconexão sem reiniciar compras.'))
        self.resume_plan=plan
        self.connection_event('transport')
        self.notify('connection','Conexão interrompida. Recuperação automática com conferência de contratos e da autorização anterior.',key='disconnect:'+self.broker.account)
        # Even a broken adapter close must not terminate its supervisor.
        with contextlib.suppress(Exception):
            async with asyncio.timeout(5):await self.broker.close()
        self.reconnect_needed=True
        self.reconnect_at=time.time()+5+random.uniform(0,1)

    async def run(self):
        while True:
            if self.suspended:
                await asyncio.sleep(3);continue
            try:
                if time.time()<self.throttle_until:
                    await asyncio.sleep(min(3,self.throttle_until-time.time()));continue
                reader=getattr(self.broker,'reader',None)
                if reader and reader.done() and not self.reconnect_needed:
                    raise BrokerTransportError('Leitor WebSocket encerrado.')
                if self.reconnect_needed and not self.connected and time.time()>=self.reconnect_at:
                    try:
                        self.phase='reconexão e novo OTP'
                        async with self.gate:
                            await self.broker.open()
                            self.reconnect_needed=False
                            self.connection_event('recovered')
                            self.reconnect_attempts=0
                            self.last_heartbeat=0;self.contract_checks.clear()
                            self.reason='Conexão recuperada. Validando retomada autorizada dos pares.' if self.resume_plan else 'Conexão recuperada. Robô permanece parado; contratos conhecidos serão conferidos.'
                            self.journal.log(self.reason);self.notify('connection',self.reason)
                        await self.restore_after_connection()
                    except (BrokerAuthError,BrokerDataError):raise
                    except BrokerRateLimitError:raise
                    except Exception as exc:
                        self.reconnect_needed=True
                        self.reconnect_attempts+=1
                        self.reconnect_at=time.time()+min(300,5*2**min(6,self.reconnect_attempts))+random.uniform(0,2)
                        self.connection_event('reconnect_failed')
                        self.reason=f'Reconexão não concluída ({type(exc).__name__}). Nova tentativa automática agendada.'
                        self.journal.log(self.reason)
                await self.cycle()
            except asyncio.CancelledError:raise
            except BrokerTransportError as exc:
                await self.connection_failure(exc)
            except BrokerRateLimitError as exc:
                self.throttle_until=time.time()+exc.retry_after
                self.reason='Consultas temporariamente limitadas. Análises autorizadas serão verificadas na próxima janela; compras não são reenviadas.'
                self.connection_event('rate_limit');self.journal.log(self.reason)
            except BrokerDegradedError as exc:
                self.reason=str(exc);self.connection_event('latency');self.journal.log(self.reason)
            except BrokerAuthError as exc:
                self.reconnect_needed=False;self.halt(str(exc),'connection');self.connection_event('authorization')
                # Leave an existing socket available for known-contract reconciliation.
            except BrokerError as exc:
                reason=str(exc)+' Novas entradas paradas; confira o par e as condições da conta.'
                self.reconnect_needed=False
                if self.running or self.reason!=reason:self.halt(reason)
            except Exception as exc:
                await self.connection_failure(exc)
            await asyncio.sleep(3)
