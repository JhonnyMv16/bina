"""Local post-trade evidence and advisory review. No model, network or orders."""
import json
import hashlib
import math
import sqlite3
import time
from .core import ema
from .observations import clean_observations,from_series,finite

REVISION=1


def positive(value):
    if isinstance(value,bool):return None
    try:value=float(value)
    except (ValueError,TypeError,OverflowError):return None
    return value if math.isfinite(value) and value>0 else None


def contract_now(broker):
    now=time.time();offset=getattr(broker,'clock_offset',None)
    return now+offset if finite(offset) and abs(offset)<=10 else now


def countdown(row,now):
    if row.get('status') in ('pending','uncertain') or not row.get('contract_id'):
        return dict(expires_at=None,server_now=now,source='unknown',state='unconfirmed',seconds_remaining=None)
    expires=positive(row.get('broker_expiry_at'));source='broker'
    if expires is None:
        try:x=row['execution_details'] if isinstance(row.get('execution_details'),dict) else json.loads(row.get('execution_details') or '{}')
        except (ValueError,TypeError):x={}
        minutes=positive(x.get('expiry_minutes')) if isinstance(x,dict) else None
        opened=positive(row.get('opened_at'))
        expires=opened+minutes*60 if opened and minutes and minutes<=60 else None;source='estimated'
    left=max(0,math.ceil(expires-now)) if expires else None
    return dict(expires_at=expires,server_now=now,source=source if expires else 'unknown',
                state='awaiting_result' if left==0 else 'running' if left is not None else 'unknown',seconds_remaining=left)


def capture_decision(asset,custom,meta,rows,period,state,provider):
    analysis=state.get('consensus') or {};observations=clean_observations(analysis.get('observations'))
    kind=getattr(custom,'kind','builtin') if custom is not None else 'builtin'
    if kind=='builtin':
        close=[r.close for r in rows];moves=[b-a for a,b in zip(close[-15:-1],close[-14:])]
        gain=sum(max(x,0) for x in moves)/14;loss=sum(max(-x,0) for x in moves)/14
        rsi=50 if gain==loss==0 else 100 if loss==0 else 100-100/(1+gain/loss)
        observations=from_series(dict(ema_fast=ema(close,asset.fast),ema_slow=ema(close,asset.slow),rsi=rsi,close=close))
    snapshot=dict(revision=1,provider=provider,symbol=asset.symbol,strategy={k:meta[k] for k in ('id','name','version','sha256','format') if k in meta},
                  timeframe_seconds=period,decision_closed_at=rows[-1].epoch+period,input_epoch=rows[-1].epoch,
                  indicator_epoch=analysis.get('indicator_epoch',rows[-1].epoch),bars_received=len(rows),
                  bars=[r.model_dump(exclude_none=True) for r in rows[-240:]],observations=observations,
                  profile=custom.source if kind in ('consensus','json') else None,settings=asset.model_dump(),
                  plots=state.get('indicators',[])[:3],truncated=len(rows)>240)
    if len(json.dumps(snapshot,allow_nan=False,separators=(',',':')).encode())>150000:
        snapshot['plots']=[];snapshot['bars']=snapshot['bars'][-80:];snapshot['truncated']=True
    return snapshot


def record_observation(journal,order_id,data,now=None):
    spot=positive(data.get('current_spot'))
    if spot is None:return
    now=time.time() if now is None else now
    stored=journal.db.execute('SELECT samples FROM trade_observations WHERE order_id=?',(order_id,)).fetchone()
    samples=json.loads(stored['samples']) if stored else []
    sample=dict(received_at=now,spot=spot,spot_at=positive(data.get('current_spot_time')))
    if samples and samples[-1]==sample:return
    samples=[*samples[-499:],sample]
    journal.db.execute('INSERT INTO trade_observations VALUES(?,?) ON CONFLICT(order_id) DO UPDATE SET samples=excluded.samples',
                       (order_id,json.dumps(samples,allow_nan=False,separators=(',',':'))));journal.db.commit()


def read_json(row,key,default):
    if not row:return default
    try:return json.loads(row[key])
    except (ValueError,TypeError):return default


def build_review(order,evidence=None,analysis=None,samples=None):
    """Findings describe recorded conditions, never prove a causal indicator error."""
    if order['status']!='settled' or not finite(order.get('profit')) or order['profit']>=0:return None
    evidence=evidence if isinstance(evidence,dict) else {};analysis=analysis if isinstance(analysis,dict) else {}
    findings=[];recommendations=[];limitations=[]
    direction=order['direction'];name=order.get('strategy_name') or 'Estratégia registrada'
    entry=positive(order.get('entry_price'));exit=positive(order.get('exit_price'))
    def finding(code,title,text):findings.append(dict(code=code,title=title,text=text))
    if entry and exit:
        adverse=(exit<entry if direction=='CALL' else exit>entry)
        if adverse:
            outcome=f'O preço final ({exit:g}) ficou '+('abaixo' if direction=='CALL' else 'acima')+f' da entrada ({entry:g}), contra a direção '+('CALL' if direction=='CALL' else 'PUT')+'.'
            finding('adverse_exit','Movimento contrário na liquidação',outcome)
        else:
            outcome='Houve perda financeira registrada, mas os preços disponíveis não explicam sozinhos esse resultado.'
            finding('result_check','Conferir resultado e regras do contrato',outcome)
            recommendations.append('Confira o extrato, o tipo do contrato e os preços de liquidação antes de concluir que houve erro da estratégia.')
    else:
        outcome='A perda foi confirmada; faltam preços de entrada/saída para explicar o movimento final.'
        limitations.append('Preços de entrada e saída não foram registrados; não foram estimados pelo gráfico.')
    votes=[v for v in analysis.get('votes',[]) if isinstance(v,dict) and v.get('direction') in ('CALL','PUT',None)] if isinstance(analysis.get('votes',[]),list) else []
    agreeing=[v for v in votes if v.get('direction')==direction];opposed=[v for v in votes if v.get('direction') in ('CALL','PUT') and v['direction']!=direction]
    neutral=[v for v in votes if v.get('direction') is None]
    if votes:
        finding('votes','Critérios registrados do consenso',f'{len(agreeing)} de {len(votes)} regras concordaram com {direction}; {len(opposed)} votaram contra e {len(neutral)} se abstiveram. Isso não é uma probabilidade de acerto.')
        quorum=analysis.get('quorum')
        if isinstance(quorum,int) and not isinstance(quorum,bool) and quorum>0 and len(opposed)>=quorum and len(agreeing)>=quorum:
            finding('conflict','Os dois lados atingiram o quórum','O perfil permitiu uma entrada mesmo com quórum também na direção oposta. Essa condição existia antes da compra; não comprova a causa da perda.')
            recommendations.append('Compare em demo um perfil que aguarda conflitos, mantendo a versão original separada para avaliação.')
        elif opposed:
            recommendations.append('Confira as regras que votaram contra e compare o histórico desta versão e moeda antes de alterar o quórum.')
    else:limitations.append('Não há votos de consenso registrados nesta entrada; não foi reexecutada a estratégia atual como se fosse a versão antiga.')
    tf=evidence.get('timeframe_seconds',analysis.get('timeframe_seconds'));input_epoch=evidence.get('input_epoch',analysis.get('input_epoch',analysis.get('candle')));evaluated=analysis.get('evaluated_epoch',evidence.get('indicator_epoch'))
    if finite(input_epoch) and finite(evaluated) and evaluated<input_epoch:
        seconds=int(input_epoch-evaluated)
        finding('older_evaluation','Vela avaliada anterior à última recebida',f'O cálculo registrado avaliou uma vela {seconds//60} minuto(s) anterior à última recebida. A preparação do código original pode reduzir a janela; isso não demonstra por si só a causa da perda.')
        recommendations.append('Confira o horário da vela avaliada no modo original e compare a adaptação em demo, sem modificar silenciosamente o perfil original.')
    observations=clean_observations(evidence.get('observations') or analysis.get('observations'))
    profile=evidence.get('profile') if isinstance(evidence.get('profile'),dict) else {}
    parameters=profile.get('parameters') if isinstance(profile.get('parameters'),dict) else {}
    def value(*names):
        for key in names:
            if key in observations:return observations[key]['value']
        return None
    macd=value('macd','MACD_12_26_9');macd_signal=value('macd_signal','MACDs_12_26_9')
    if macd is not None and macd_signal is not None and ((direction=='CALL' and macd<macd_signal) or (direction=='PUT' and macd>macd_signal)):
        finding('macd_opposed','MACD em sentido contrário',f'No candle avaliado, MACD {macd:g} versus sinal {macd_signal:g} estava contra {direction}. Outras regras puderam autorizar a entrada; não é prova de defeito do MACD.')
    adx=value('adx','ADX_14');minimum=parameters.get('adx_min')
    if adx is not None and finite(minimum) and adx<minimum:
        finding('adx_below','ADX abaixo do parâmetro do perfil',f'ADX registrado: {adx:g}; parâmetro ADX mínimo: {minimum:g}. Esse filtro não é obrigatório para todas as regras do consenso.')
        recommendations.append('Revise quais regras formaram o quórum sem o filtro ADX e teste uma mudança por vez em backtest e demo.')
    upper=value('bb_upper','BBU_20_2.0');lower=value('bb_lower','BBL_20_2.0');close=value('close')
    if close is not None and ((upper is not None and close>upper) or (lower is not None and close<lower)):
        finding('outside_bands','Fechamento fora das bandas',f'O fechamento avaliado ({close:g}) estava '+('acima da banda superior' if upper is not None and close>upper else 'abaixo da banda inferior')+'. Rompimento e retorno às bandas podem produzir votos opostos; a condição não determina o próximo preço.')
        rules=set(profile.get('rules',[]))
        if {'bollinger_bands','bollinger_breakout'}<=rules:recommendations.append('Compare perfis de rompimento e reversão separadamente, em vez de presumir que as duas regras confirmam a mesma hipótese.')
    if not evidence.get('bars'):
        limitations.append('Esta ordem não possui snapshot completo dos candles da decisão. Não é possível reconstruir com segurança o gráfico antigo usando dados ou parâmetros atuais.')
        if evidence.get('profile_from_hash'):limitations.append('O perfil foi recuperado pela correspondência exata do hash da entrada, sem reexecutar a estratégia sobre preços atuais.')
    elif not observations:limitations.append('Os valores dos indicadores não foram registrados para este tipo de estratégia; a análise limita-se aos dados disponíveis.')
    if analysis.get('dummy_volume'):limitations.append('O modo original usou placeholder interno zero para volume ausente; isso não é volume real da corretora.')
    if evidence.get('truncated'):limitations.append('O gráfico conserva até 240 candles anteriores; a janela completa usada no cálculo não é reconstruída. Os indicadores são os valores capturados na decisão.')
    points=[]
    for sample in samples or []:
        if isinstance(sample,dict) and positive(sample.get('spot')) and positive(sample.get('received_at')):
            points.append(sample)
    if points:
        finding('observed_path','Acompanhamento do preço',f'{len(points)} cotações foram recebidas durante as consultas do contrato. São amostras, não todos os ticks nem candles reconstituídos.')
    else:limitations.append('Não há amostras de acompanhamento disponíveis; o movimento durante o contrato não foi inventado.')
    if not recommendations:recommendations.append('Compare uma amostra maior desta mesma versão e moeda em Desempenho de estratégias; uma perda isolada não identifica uma regra defeituosa.')
    summary=f'{name}: {outcome}'
    if opposed:summary+=f' O consenso registrou {len(opposed)} voto(s) na direção oposta.'
    summary+=' Não há causa técnica comprovada apenas pelo resultado.'
    return dict(revision=REVISION,status='available' if evidence.get('bars') else 'limited',summary=summary,profile_name=name,
                strategy_id=order.get('strategy_id'),strategy_sha256=order.get('strategy_sha256'),
                findings=findings,recommendations=list(dict.fromkeys(recommendations))[:4],limitations=limitations,
                votes=votes,observations=observations,indicator_epoch=evidence.get('indicator_epoch',analysis.get('indicator_epoch',analysis.get('evaluated_epoch'))),
                timeframe_seconds=tf,bars=evidence.get('bars',[]),plots=evidence.get('plots',[]),samples=points,
                entry_price=entry,exit_price=exit,profile=profile,
                note='Revisão retrospectiva local. Condições observadas e hipóteses não provam causalidade; não altera estratégias, valores ou operações.')


def ensure_loss_review(journal,order):
    order=dict(order)
    if order.get('status')!='settled' or not finite(order.get('profit')) or order['profit']>=0:return None
    saved=journal.db.execute('SELECT revision,review FROM loss_reviews WHERE order_id=?',(order['id'],)).fetchone()
    if saved and saved['revision']==REVISION:return read_json(saved,'review',None)
    evidence=read_json(journal.db.execute('SELECT evidence FROM trade_evidence WHERE order_id=?',(order['id'],)).fetchone(),'evidence',{})
    if not evidence:
        # A matching immutable revision is useful for old losses, but it cannot
        # replace the absent historical price/indicator snapshot.
        db=(journal.shared or journal).db
        for table in ('strategy_revisions','strategies'):
            try:source=db.execute('SELECT source FROM '+table+' WHERE '+('strategy_id' if table=='strategy_revisions' else 'id')+'=? AND sha256=?',(order['strategy_id'],order['strategy_sha256'])).fetchone()
            except sqlite3.Error:continue
            if source and hashlib.sha256(source['source'].encode()).hexdigest()==order['strategy_sha256']:
                try:profile=json.loads(source['source'])
                except (ValueError,TypeError):continue
                if isinstance(profile,dict):evidence={'profile':profile,'profile_from_hash':True}
                break
    analysis=read_json(journal.db.execute('SELECT details FROM consensus_votes WHERE order_id=?',(order['id'],)).fetchone(),'details',{})
    samples=read_json(journal.db.execute('SELECT samples FROM trade_observations WHERE order_id=?',(order['id'],)).fetchone(),'samples',[])
    result=build_review(order,evidence,analysis,samples)
    if result:
        journal.db.execute('INSERT INTO loss_reviews VALUES(?,?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET revision=excluded.revision,summary=excluded.summary,review=excluded.review,created=excluded.created',
            (order['id'],REVISION,result['summary'],json.dumps(result,allow_nan=False,separators=(',',':')),time.time()));journal.db.commit()
    return result
