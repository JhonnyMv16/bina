"""Deriv official Options API: one reader, correlated RPCs, supervised streams."""
import asyncio
from collections import deque
import contextlib
import json
import math
import re
import time
from datetime import datetime,timezone
from urllib.parse import urlsplit, parse_qs
import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed
from .core import Candle,TZ

REST = 'https://api.derivws.com'
PUBLIC_WS = 'wss://api.derivws.com/trading/v1/options/ws/public'


class BrokerError(Exception):
    """A safe, operator-facing refusal; never carries raw provider payloads."""


class BrokerRequestError(BrokerError):
    """An explicit correlated refusal. No successful purchase was acknowledged."""


class BrokerTransportError(BrokerError):
    def __init__(self, message='Conexão interrompida ou resposta não recebida.', *, sent=False):
        super().__init__(message)
        self.sent = sent


class BrokerAuthError(BrokerError): pass
class BrokerDataError(BrokerError): pass
class BrokerDegradedError(BrokerError): pass


class BrokerRateLimitError(BrokerRequestError):
    def __init__(self, message='Limite preventivo de consultas atingido. Aguardando liberação, sem repetir compras.', *, retry_after=60):
        super().__init__(message)
        self.retry_after = max(1, min(300, float(retry_after)))


def demo_url(url: str) -> str:
    return account_url(url, 'demo')


def account_url(url: str, mode: str) -> str:
    p = urlsplit(url)
    if (mode not in ('demo', 'real') or p.scheme != 'wss' or p.netloc != 'api.derivws.com' or
        p.path != '/trading/v1/options/ws/' + mode or p.fragment or
        not parse_qs(p.query).get('otp')):
        raise BrokerAuthError('Conexão bloqueada: o tipo de conta retornado pela Deriv difere do selecionado.')
    return url


class Deriv:
    provider = 'deriv'
    name = 'Deriv'
    def __init__(self, app_id='', token='', account='', mode='demo', *, auth_type='pat', expires_at=None):
        self.app_id, self.token, self.account = app_id, token, account
        self.auth_type, self.expires_at = auth_type, expires_at
        self.ws = None
        self.authenticated_demo = self.authenticated = False
        self.mode = mode
        self.lock = asyncio.Lock()
        self.req_id = 0
        self.request_windows = {'data': deque(), 'trade': deque(), 'history':deque()}
        self.currency = ''
        self.balance_value = None
        self.reader = None
        self.pending = {}
        self.multiplex = False
        self.market = {}
        self.stream_ids = {}
        self.stream_requested = set()
        self.stream_times = {}
        self.stream_errors = set()
        self.last_response_at = None
        self.latency_ms = None
        self.last_ping = 0
        self.market_catalog={};self.market_catalog_at=0;self.market_closed_hints={}
        self.market_catalog_lock=asyncio.Lock()
        self.clock_offset = None
        self.connected_at = None

    @property
    def configured(self): return bool(self.app_id and self.token and self.account)

    @property
    def auth_expired(self):
        return self.auth_type == 'oauth' and (not self.expires_at or time.time() >= self.expires_at)

    def check_authorization(self):
        if self.auth_expired:
            raise BrokerAuthError('Autorização OAuth expirada. Abra Multicontas e autorize novamente. Novas compras bloqueadas.')

    def diagnostics(self):
        return dict(latency_ms=self.latency_ms, last_response_at=self.last_response_at,
                    connected_at=self.connected_at, clock_offset_seconds=self.clock_offset,
                    market_streams=len(self.stream_ids), transport='WebSocket oficial')

    def health_reason(self):
        if not self.authenticated: return 'Conta desconectada.'
        if self.last_response_at is None or time.time() - self.last_response_at > 45:
            return 'Conexão sem resposta recente. Entrada descartada.'
        if self.latency_ms is None or self.latency_ms > 3000:
            return 'Latência da corretora acima de 3 segundos. Entrada descartada.'
        return None

    async def open(self):
        await self.close()
        self.check_authorization()
        if not self.configured or not re.fullmatch(r'[A-Za-z0-9_-]{2,80}', self.account):
            raise BrokerAuthError('Configure a autorização e a conta em Multicontas no dashboard antes de conectar.')
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                headers = {'Authorization': 'Bearer ' + self.token}
                if self.auth_type == 'pat': headers['Deriv-App-ID'] = self.app_id
                r = await client.post(f'{REST}/trading/v1/options/accounts/{self.account}/otp', headers=headers)
                if r.status_code == 429:
                    raw = r.headers.get('retry-after', '60')
                    raise BrokerRateLimitError(retry_after=float(raw) if raw.isdigit() else 60)
                if r.status_code >= 500:
                    raise BrokerTransportError(f'Deriv temporariamente indisponível no acesso OTP (HTTP {r.status_code}).')
                if r.status_code != 200:
                    raise BrokerAuthError(f'Autorização da conta {self.mode} recusada (HTTP {r.status_code}). Confira Multicontas e a habilitação do produto de opções na Deriv.')
                url = account_url(r.json()['data']['url'], self.mode)
            self.ws = await connect(url, open_timeout=15, ping_interval=20, ping_timeout=20, close_timeout=3, max_size=2**22)
            self.multiplex = True
            self.authenticated_demo = self.mode == 'demo'
            self.authenticated = True
            self.connected_at = time.time()
            self.reader = asyncio.create_task(self._read_messages())
            await self.balance()
            await self.heartbeat()
        except BrokerError:
            await self.close()
            raise
        except (httpx.TransportError, OSError, TimeoutError, ConnectionClosed):
            await self.close()
            raise BrokerTransportError('Falha de rede ao conectar à Deriv. Uma nova URL OTP será solicitada na recuperação.') from None
        except Exception:
            await self.close()
            raise BrokerDataError('Resposta de autenticação/conexão inválida. Confira a autorização em Multicontas.') from None

    async def close(self):
        self.authenticated_demo = self.authenticated = False
        ws, reader = self.ws, self.reader
        self.ws = self.reader = None
        self.multiplex = False
        self.last_ping = 0
        self.market_catalog.clear();self.market_catalog_at=0;self.market_closed_hints.clear()
        self.market.clear(); self.stream_ids.clear(); self.stream_requested.clear(); self.stream_times.clear(); self.stream_errors.clear()
        for future in self.pending.values():
            if not future.done(): future.set_exception(BrokerTransportError(sent=True))
        self.pending.clear()
        if reader and reader is not asyncio.current_task():
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception): await reader
        if ws:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(4): await ws.close()

    async def _read_messages(self):
        try:
            while True:
                data = json.loads(await self.ws.recv())
                if not isinstance(data, dict): raise ValueError()
                self.last_response_at = time.time()
                self._stream_update(data)
                future = self.pending.get(data.get('req_id'))
                if future is not None and not future.done(): future.set_result(data)
        except asyncio.CancelledError: raise
        except Exception:
            self.authenticated = self.authenticated_demo = False
            for future in list(self.pending.values()):
                if not future.done(): future.set_exception(BrokerTransportError('Leitura do WebSocket interrompida. Reconexão necessária.', sent=True))

    def _stream_update(self, data):
        raw = data.get('ohlc')
        if not isinstance(raw, dict): return
        symbol = raw.get('symbol') or raw.get('underlying_symbol')
        sid=data.get('subscription',{}).get('id')
        if isinstance(symbol,str) and symbol in self.stream_requested and isinstance(sid,str):self.stream_ids[symbol]=sid
        if not isinstance(symbol,str) or symbol not in self.market: return
        try:
            if int(raw.get('granularity', 60)) != 60: raise ValueError()
            candle = Candle.model_validate({**raw, 'epoch': int(raw.get('open_time', int(raw['epoch']) // 60 * 60))})
            rows = {c.epoch: c for c in self.market[symbol]}
            # Delayed frames cannot replace candles already used by a newer bar.
            if rows and candle.epoch < max(rows): return
            rows[candle.epoch] = candle
            self.market[symbol] = [rows[k] for k in sorted(rows)[-500:]]
            self.stream_times[symbol] = time.monotonic()
            sid = data.get('subscription', {}).get('id')
            if isinstance(sid, str): self.stream_ids[symbol] = sid
            self.stream_errors.discard(symbol)
        except (ValueError, TypeError, KeyError): self.stream_errors.add(symbol)

    async def rpc(self, payload):
        if not self.ws or not self.authenticated:
            raise BrokerTransportError('Conta desconectada. Aguardando recuperação.')
        async with self.lock:
            if 'proposal' in payload or 'buy' in payload: self.check_authorization()
            return await self._request(self.ws, payload)

    def _refusal(self, data, payload, *, account_connection=True):
        error = data.get('error')
        if not error: return
        code = re.sub(r'[^A-Za-z0-9_-]', '', str(error.get('code', 'Desconhecido')))[:80]
        if code in ('RateLimit', 'TooManyRequests'): raise BrokerRateLimitError()
        if code in ('AuthorizationRequired', 'InvalidToken', 'TokenExpired', 'InvalidSession'):
            if account_connection:self.authenticated = self.authenticated_demo = False
            raise BrokerAuthError('Deriv recusou a autorização (' + code + '). Renove em Multicontas.')
        operation = next((key for key in ('ticks_history','active_symbols','contracts_for','time','balance','ping','proposal','buy','proposal_open_contract') if key in payload), 'solicitação')
        symbol = payload.get('ticks_history') or payload.get('underlying_symbol') or payload.get('contracts_for')
        context = ' (' + symbol + ')' if isinstance(symbol, str) and re.fullmatch(r'\w{2,30}', symbol) else ''
        # Only classify recognized provider errors; never echo arbitrary raw text.
        message=str(error.get('message',''))[:1000]
        if code=='MarketIsClosed' or (code=='ContractBuyValidationError' and 'market is presently closed' in message.casefold()):
            reason='Mercado fechado'+(' para '+symbol if context else '')+'.'
            opening=re.search(r'Market will open at (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})',message,re.IGNORECASE)
            if opening:
                try:reason+=' Abertura informada pela Deriv: '+datetime.strptime(opening[1],'%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc).astimezone(TZ).strftime('%d/%m/%Y às %H:%M')+' (horário do painel).'
                except ValueError:pass
            if context:self.market_closed_hints[symbol]=(time.monotonic()+60,reason)
            raise BrokerRequestError(reason+' As análises autorizadas aguardam a abertura.')
        help_text = {'InsufficientBalance':'Saldo insuficiente na conta. Reduza a entrada ou confira o saldo.',
            'MarketIsClosed':'Mercado fechado. Aguarde a abertura.',
            'ContractBuyValidationError':'Confira vencimento, valor e disponibilidade do contrato para esta conta.',
            'InvalidContractProposal':'Cotação expirada ou indisponível. Aguarde um novo sinal.'}.get(code, 'Confira ativo, vencimento e permissões do produto na conta Deriv.')
        raise BrokerRequestError(f'Deriv recusou {operation}{context}: {code}. ' + help_text)

    async def _request(self, ws, payload):
        if 'ticks_history' in payload:
            horizon=payload.get('count',1000)*payload.get('granularity',1)
            end=payload.get('end','latest')
            deep=horizon>60*86400 or (str(end).isdigit() and int(end)<time.time()-60*86400)
            if deep:
                history=self.request_windows.setdefault('history',deque());stamp=time.monotonic()
                while history and history[0]<=stamp-60:history.popleft()
                if len(history)>=25:raise BrokerRateLimitError('Limite preventivo de histórico longo atingido. Aguarde a próxima janela.',retry_after=60-(stamp-history[0]))
                history.append(stamp)
        bucket = 'trade' if any(k in payload for k in ('proposal','proposal_open_contract','buy','sell')) else 'data'
        # Documented application ping/forget are exempt from these API buckets.
        if not any(k in payload for k in ('ping','forget','forget_all')):
            window = self.request_windows[bucket]; now = time.monotonic()
            while window and window[0] <= now - 60: window.popleft()
            if len(window) >= (70 if bucket == 'trade' else 200):
                raise BrokerRateLimitError(retry_after=60-(now-window[0]))
            window.append(now)
        self.req_id += 1; rid = self.req_id
        started = time.monotonic(); sent = False; future = None
        try:
            if self.multiplex and ws is self.ws:
                future = asyncio.get_running_loop().create_future(); self.pending[rid] = future
            sent = True  # send can partially transmit before it raises: conservative for buys
            await ws.send(json.dumps({**payload, 'req_id': rid}))
            async with asyncio.timeout(15):
                if future is not None: data = await future
                else:
                    while True:
                        data = json.loads(await ws.recv())
                        if data.get('req_id') == rid: break
            if not isinstance(data, dict): raise ValueError()
            if ws is self.ws:
                self.last_response_at = time.time()
                self.latency_ms = round((time.monotonic()-started)*1000, 1)
            self._refusal(data, payload, account_connection=ws is self.ws)
            return data
        except BrokerError: raise
        except (TimeoutError, OSError, ConnectionClosed, httpx.TransportError):
            if ws is self.ws:self.authenticated = self.authenticated_demo = False
            raise BrokerTransportError('Resposta da Deriv não recebida no prazo ou conexão interrompida.', sent=sent) from None
        except (ValueError, TypeError, KeyError):
            # A malformed purchase response must be reconciled, never called rejected.
            raise BrokerTransportError('Resposta inválida da Deriv; confirmação não confiável.', sent=sent) from None
        finally:
            self.pending.pop(rid, None)
            if future is not None and not future.done(): future.cancel()

    async def heartbeat(self):
        if time.monotonic()-self.last_ping < 30: return
        data = await self.rpc({'ping': 1})
        if data.get('ping') != 'pong': raise BrokerDataError('Heartbeat inválido da Deriv.')
        self.last_ping = time.monotonic()

    async def server_time(self):
        local = time.time(); started = time.monotonic()
        value = float((await self.rpc({'time': 1}))['time'])
        elapsed = time.monotonic()-started
        if not math.isfinite(value): raise BrokerDataError('Relógio inválido retornado pela corretora.')
        if elapsed > 3: raise BrokerDegradedError('Consulta de relógio demorou mais de 3 segundos. Aguardando conexão estável, sem entrar atrasado.')
        self.clock_offset = round(value-(local+elapsed/2), 3)
        # Engine still performs the independent VPS clock guard at receipt time.
        return value+elapsed/2

    async def balance(self):
        try:
            data = (await self.rpc({'balance': 1}))['balance']
            currency = data['currency']; value = float(data['balance'])
            if not isinstance(currency, str) or not re.fullmatch(r'[A-Z]{3,8}', currency) or not math.isfinite(value) or value < 0: raise ValueError()
            self.currency = currency; self.balance_value = value
            return data
        except (ValueError, TypeError, KeyError): raise BrokerDataError('Saldo/moeda inválidos retornados pela Deriv.') from None

    async def candles(self, symbol):
        stream = self.multiplex
        if stream and symbol in self.market and self.market[symbol] and symbol not in self.stream_errors and time.monotonic()-self.stream_times.get(symbol, 0) <= 15:
            return list(self.market[symbol])
        if stream and symbol in self.stream_ids:
            await self.rpc({'forget': self.stream_ids.pop(symbol)})
            self.stream_requested.discard(symbol)
        subscribe=stream and symbol not in self.stream_requested
        if subscribe:
            if len(self.stream_requested)>=100:raise BrokerDataError('Limite de 100 assinaturas por conta. Remova análises ou reconecte antes de adicionar outras.')
            # Register before awaiting so a pushed OHLC cannot race initial history.
            self.stream_requested.add(symbol);self.market.setdefault(symbol,[])
        if stream:self.market[symbol]=[]
        try:
            data = await self.rpc({'ticks_history': symbol, 'style': 'candles', 'granularity': 60, 'count': 500, 'end': 'latest', **({'subscribe': 1} if subscribe else {})})
        except BrokerRequestError:
            if subscribe:self.stream_requested.discard(symbol)
            raise
        try:
            rows = data['candles']
            if not isinstance(rows, list) or not rows: raise ValueError()
            candles,_ = self._history_rows(rows,60,500)
            if stream:
                combined={c.epoch:c for c in candles}
                # A live frame received during the history request is newer than its snapshot.
                latest=max(combined)
                combined.update({c.epoch:c for c in self.market.get(symbol,[]) if c.epoch>=latest})
                candles=[combined[k] for k in sorted(combined)[-500:]]
                self.market[symbol] = candles; self.stream_times[symbol] = time.monotonic(); self.stream_errors.discard(symbol)
                sid = data.get('subscription', {}).get('id')
                if isinstance(sid, str): self.stream_ids[symbol] = sid
            return candles
        except (ValueError, TypeError, KeyError):
            raise BrokerDataError('A Deriv retornou velas inválidas para o par selecionado. Novas entradas interrompidas.') from None

    async def sync_market(self, symbols):
        removed=(set(self.market)|set(self.stream_ids)|self.stream_requested)-set(symbols)
        for symbol in removed:
            sid = self.stream_ids.pop(symbol, None)
            if sid:
                await self.rpc({'forget': sid});self.stream_requested.discard(symbol)
            # An acknowledged stream with no ID yet stays counted until its first
            # pushed ID arrives or reconnect clears it. Never create duplicate subscriptions.
            self.market.pop(symbol, None); self.stream_times.pop(symbol, None); self.stream_errors.discard(symbol)

    def market_capabilities(self,symbol):
        # The documented Options OHLC feed does not supply traded/tick volume.
        from .market_data import TIMEFRAMES
        return {'timeframes':list(TIMEFRAMES),'volume_types':[],'source':'Deriv Options official OHLC'}

    @staticmethod
    def _history_rows(rows,timeframe,limit):
        if not isinstance(rows,list) or len(rows)>limit:raise ValueError('Tamanho de histórico inválido')
        unique={}
        for raw in rows:
            candle=Candle.model_validate(raw)
            if candle.epoch in unique and unique[candle.epoch]!=candle:raise BrokerDataError(f'OHLC duplicado com valores conflitantes (epoch {candle.epoch}). Entrada bloqueada.')
            unique[candle.epoch]=candle
        ordered=[unique[k] for k in sorted(unique)];dropped=False
        # A provider window may begin halfway through its oldest candle. Discard
        # that fragment; never round its timestamp or use its partial prices.
        if ordered and ordered[0].epoch%timeframe:
            if len(ordered)>1 and ordered[1].epoch==(ordered[0].epoch//timeframe+1)*timeframe:
                ordered=ordered[1:];dropped=True
        for candle in ordered:
            if candle.epoch%timeframe:raise BrokerDataError(f'OHLC desalinhado ao timeframe de {timeframe//60} min (epoch {candle.epoch}). Entrada bloqueada.')
        return ordered,dropped

    async def history(self,symbol,timeframe,count,*,end):
        from .market_data import TIMEFRAMES,MAX_HISTORY
        if timeframe not in TIMEFRAMES or type(count) is not int or not 1<=count<=MAX_HISTORY+2:raise BrokerDataError('Timeframe ou quantidade de histórico fora dos limites suportados.')
        if type(end) is not int or end<0:raise BrokerDataError('Fechamento de histórico inválido.')
        response=await self.rpc({'ticks_history':symbol,'style':'candles','granularity':timeframe,'count':count,'end':str(end)})
        try:
            rows,dropped=self._history_rows(response['candles'],timeframe,count)
            if dropped and rows and rows[0].epoch>=timeframe:
                # Some Deriv responses cap at 2000 bars. Re-fetch the preceding
                # COMPLETE candle rather than starving a 2000-bar strategy.
                before=rows[0].epoch
                extra=await self.rpc({'ticks_history':symbol,'style':'candles','granularity':timeframe,'count':4,'end':str(before-1)})
                previous,_=self._history_rows(extra['candles'],timeframe,4)
                match=[c for c in previous if c.epoch+timeframe==before]
                if match:rows=[match[-1],*rows]
            return rows
        except (ValueError,TypeError,KeyError):raise BrokerDataError('Histórico OHLC nativo inválido retornado pela corretora.') from None

    async def market_status(self,symbol,*,max_age=60):
        now=time.monotonic();hint=self.market_closed_hints.get(symbol)
        if hint and hint[0]>now:return {'open':False,'state':'closed','reason':hint[1]}
        async with self.market_catalog_lock:
            if not self.market_catalog or time.monotonic()-self.market_catalog_at>=max_age:
                data=await self.rpc({'active_symbols':'brief'});rows=data.get('active_symbols')
                if not isinstance(rows,list) or not rows:raise BrokerDataError('Disponibilidade do mercado não pôde ser verificada.')
                catalog={code:r for r in rows if isinstance(r,dict) and isinstance(code:=r.get('underlying_symbol') or r.get('symbol'),str)}
                if not catalog:raise BrokerDataError('Disponibilidade do mercado não pôde ser verificada.')
                self.market_catalog=catalog;self.market_catalog_at=time.monotonic()
        row=self.market_catalog.get(symbol,{})
        if row.get('is_trading_suspended') in (1,True,'1'):return {'open':False,'state':'suspended','reason':'Negociação suspensa pela Deriv. Aguardando liberação do mercado.'}
        if row.get('exchange_is_open') in (0,False,'0'):return {'open':False,'state':'closed','reason':'Mercado fechado na Deriv. Aguardando abertura; disponibilidade consultada automaticamente a cada 60 segundos.'}
        if row.get('exchange_is_open') in (1,True,'1'):return {'open':True,'state':'open','reason':''}
        return {'open':None,'state':'unknown','reason':'Disponibilidade deste ativo não confirmada pela Deriv. Aguardando atualização do catálogo; nenhuma entrada enviada.'}

    async def entry_market_status(self,symbol,*,before_buy=False):
        # A slow strategy/proposal may cross a session boundary. Refresh before
        # buy even if the minute's history came from a previously open market.
        return await self.market_status(symbol,max_age=0 if before_buy else 5)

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
                hint=f' O menor vencimento retornado é {minimum/60:g} minutos. Edite Vencimento (minutos) deste par.' if minimum is not None else ' A Deriv não retornou contratos CALL/PUT com limites de duração para este ativo nesta conta. Trocar apenas os minutos pode não resolver; confira disponibilidade e horário de negociação na Deriv.'
                raise BrokerError(f'{asset.symbol}: vencimento de {asset.duration_minutes} minutos indisponível para alta/baixa na Deriv.'+hint)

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
                    market=x.get('market', ''), suspended=x.get('is_trading_suspended') in (1,True,'1'),
                    open=True if x.get('exchange_is_open') in (1,True,'1') else False if x.get('exchange_is_open') in (0,False,'0') else None)
                    for x in data['active_symbols']]
        except Exception:
            raise BrokerError('Não foi possível carregar os ativos disponíveis na Deriv.') from None
