"""Bounded local IPC; this process never imports upstream TA dependencies."""
import httpx
from .observations import clean_observations
REVISION='upstream-a3c79c4'
SOURCE_SHA='7f9548fda4e9021732081273a0b794fa2ced6afa3c569ff650002705a553a956'

COLLECTOR_SHA='b9f8d58f9159ae6e5bfda447d0fcbec9c3a6180a945d48d7ecdf265f8cf26c48'

def request(path,payload=None):
    try:
        with httpx.Client(transport=httpx.HTTPTransport(uds='/run/bina-reference/engine.sock'),base_url='http://reference',timeout=8,trust_env=False) as client:
            response=client.get(path) if payload is None else client.post(path,json=payload)
            response.raise_for_status();data=response.json()
        if not isinstance(data,dict) or data.get('revision')!=REVISION or data.get('source_sha256')!=SOURCE_SHA or data.get('collector_sha256')!=COLLECTOR_SHA:raise ValueError('Revisão do serviço original incompatível.')
        return data
    except (httpx.HTTPError,OSError,ValueError):raise ValueError('Motor original indisponível ou resposta inválida. Atualize os containers e teste novamente; nenhuma entrada autorizada.') from None

def check_ready():
    data=request('/health')
    if not data.get('ok') or data.get('numpy')!='1.23.5' or data.get('pandas')!='2.3.0' or data.get('talib') is not False:raise ValueError('Verificação do código/dependências originais falhou.')

def evaluate(rows,timeframe,rule_ids):
    data=request('/evaluate',dict(candles=[r.model_dump() for r in rows],timeframe_seconds=timeframe))
    votes=data.get('votes',[])
    if not isinstance(votes,list) or len(votes)!=20 or any(not isinstance(v,dict) for v in votes) or [v.get('rule') for v in votes]!=list(rule_ids) or any(v.get('direction') not in ('CALL','PUT',None) for v in votes):raise ValueError('Votos originais inválidos.')
    calls=sum(v['direction']=='CALL' for v in votes);puts=sum(v['direction']=='PUT' for v in votes);direction='CALL' if calls>=4 else 'PUT' if puts>=4 else None
    epoch=data.get('evaluated_epoch')
    if data.get('input_epoch')!=rows[-1].epoch or (epoch is not None and epoch not in {r.epoch for r in rows}) or data.get('direction')!=direction or data.get('call_count')!=calls or data.get('put_count')!=puts:raise ValueError('Resultado original inconsistente.')
    data.update(quorum=4,selected=20,agreeing=[v['rule'] for v in votes if direction and v['direction']==direction],agreement_percent=5*(calls if direction=='CALL' else puts if direction=='PUT' else 0))
    observed=data.get('indicator_epoch',epoch)
    data['observations']=clean_observations(data.get('observations')) if type(observed)==int and observed in {r.epoch for r in rows} else {}
    data['indicator_epoch']=observed if data['observations'] else None
    return data
