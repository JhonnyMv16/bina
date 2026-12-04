"""Bounded local IPC; this process never imports upstream TA dependencies."""
import httpx
REVISION='upstream-a3c79c4'
SOURCE_SHA='7f9548fda4e9021732081273a0b794fa2ced6afa3c569ff650002705a553a956'

def request(path,payload=None):
    try:
        with httpx.Client(transport=httpx.HTTPTransport(uds='/run/bina-reference/engine.sock'),base_url='http://reference',timeout=8,trust_env=False) as client:
            response=client.get(path) if payload is None else client.post(path,json=payload)
            response.raise_for_status();data=response.json()
        if data.get('revision')!=REVISION or data.get('source_sha256')!=SOURCE_SHA:raise ValueError('Revisão do serviço original incompatível.')
        return data
    except (httpx.HTTPError,OSError,ValueError):raise ValueError('Motor original indisponível ou resposta inválida. Atualize os containers e teste novamente; nenhuma entrada autorizada.') from None

def check_ready():
    if not request('/health').get('ok'):raise ValueError('Verificação do código original falhou.')

def evaluate(rows,timeframe,rule_ids):
    data=request('/evaluate',dict(candles=[r.model_dump() for r in rows],timeframe_seconds=timeframe))
    votes=data.get('votes',[])
    if len(votes)!=20 or [v.get('rule') for v in votes]!=list(rule_ids) or any(v.get('direction') not in ('CALL','PUT',None) for v in votes):raise ValueError('Votos originais inválidos.')
    calls=sum(v['direction']=='CALL' for v in votes);puts=sum(v['direction']=='PUT' for v in votes);direction='CALL' if calls>=4 else 'PUT' if puts>=4 else None
    epoch=data.get('evaluated_epoch')
    if data.get('input_epoch')!=rows[-1].epoch or (epoch is not None and epoch not in {r.epoch for r in rows}) or data.get('direction')!=direction or data.get('call_count')!=calls or data.get('put_count')!=puts:raise ValueError('Resultado original inconsistente.')
    data.update(quorum=4,selected=20,agreeing=[v['rule'] for v in votes if direction and v['direction']==direction],agreement_percent=5*(calls if direction=='CALL' else puts if direction=='PUT' else 0))
    return data
