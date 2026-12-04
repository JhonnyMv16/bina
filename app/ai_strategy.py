"""Optional bounded AI directions; provider never receives credentials or trading controls."""
import hashlib
import json
import time
from datetime import datetime
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field
import httpx
from .core import TZ

AI_ID='builtin:ai'
DEFAULT_PROMPT='Analise tendência, volatilidade e confirmação nas velas fechadas. Responda NONE quando houver dúvida, lateralização ou evidência insuficiente. Não prometa lucro.'

class AIInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    provider:Literal["openai","gemini"]="openai"
    enabled:bool=False
    api_key:str=Field(default='',max_length=4096)
    model:str=Field(default='gpt-6.2-sol',min_length=1,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    prompt:str=Field(default=DEFAULT_PROMPT,min_length=10,max_length=4000)
    max_calls_day:int=Field(default=50,ge=1,le=2000)

class AIMarker:
    kind='ai';required=100


def ai_metadata(journal):
    c=journal.integration('ai',{})
    public=dict(provider=c.get('provider','openai'),model=c.get('model','gpt-6.2-sol'),prompt=c.get('prompt',DEFAULT_PROMPT),window=100,protocol=2)
    return dict(id=AI_ID,name='Análise por IA · '+public['model'],version='1',
        sha256=hashlib.sha256(json.dumps(public,sort_keys=True).encode()).hexdigest(),builtin=True,
        format='ai',required_candles=100,description='Direção experimental sugerida por IA; limites e compras continuam sob controle do BINA.')

class AIAdvisor:
    def __init__(self,journal,vault):
        self.journal,self.vault=journal,vault;self.last_reason='';self.last_error=''
        journal.db.execute('CREATE TABLE IF NOT EXISTS ai_calls(id INTEGER PRIMARY KEY,created REAL NOT NULL,symbol TEXT NOT NULL,candle INTEGER NOT NULL,model TEXT NOT NULL,status TEXT NOT NULL)')
        journal.db.execute('CREATE TABLE IF NOT EXISTS ai_versions(sha256 TEXT PRIMARY KEY,source TEXT NOT NULL,created REAL NOT NULL)')
        journal.db.commit()
    def config(self):return self.journal.integration('ai',{})
    def used(self):
        start=datetime.fromtimestamp(time.time(),TZ).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
        return self.journal.db.execute('SELECT COUNT(*) FROM ai_calls WHERE created>=?',(start,)).fetchone()[0]
    def public(self):
        stored=self.config();c=AIInput().model_dump(exclude={'api_key'})
        if not stored:c.update(provider='gemini',model='gemini-3.5-flash-lite')
        c.update({k:v for k,v in stored.items() if k not in ('key_encrypted','keys_encrypted')})
        return {**c,'key_configured':bool(stored.get('key_encrypted')),'calls_today':self.used(),'last_error':self.last_error}
    def save(self,data):
        previous=self.config();c=data.model_dump(exclude={'api_key'});keys=dict(previous.get('keys_encrypted',{}))
        if previous.get('key_encrypted'):keys[previous.get('provider','openai')]=previous['key_encrypted']
        if data.api_key.strip():keys[data.provider]=self.vault.encrypt(data.api_key.strip())
        c['keys_encrypted']=keys;c['key_encrypted']=keys.get(data.provider,'')
        if c['enabled'] and not c['key_encrypted']:raise ValueError('Cadastre uma chave do provedor selecionado para ativar a IA. Chaves de outro provedor não são reaproveitadas.')
        if data.provider=='gemini' and not data.model.startswith('gemini-'):raise ValueError('Escolha um modelo Gemini para o provedor Google.')
        self.journal.save_integration('ai',c);self.remember_version();self.last_error=''
    def remember_version(self):
        c=self.config();meta=ai_metadata(self.journal)
        source=json.dumps(dict(provider=c.get('provider','openai'),model=c.get('model','gpt-6.2-sol'),prompt=c.get('prompt',DEFAULT_PROMPT),window=100,protocol=2),sort_keys=True)
        self.journal.db.execute('INSERT OR IGNORE INTO ai_versions(sha256,source,created) VALUES(?,?,?)',(meta['sha256'],source,time.time()));self.journal.db.commit()
    def ready(self):
        c=self.config()
        if not c.get('enabled') or not c.get('key_encrypted'):raise ValueError('Configure e ative a IA na página Inteligência artificial antes de iniciar este par.')
        if self.used()>=c.get('max_calls_day',50):raise ValueError('Limite diário de chamadas de IA atingido. Nenhuma nova consulta será enviada hoje.')
    async def signal(self,rows,config):
        self.ready();self.remember_version();c=self.config();candle=rows[-1].epoch
        # Count and commit every attempt before calling the paid provider; no automatic retry.
        cur=self.journal.db.execute('INSERT INTO ai_calls(created,symbol,candle,model,status) VALUES(?,?,?,?,?)',(time.time(),config.symbol,candle,c['model'],'attempted'))
        self.journal.db.commit();call_id=cur.lastrowid
        snapshot={'symbol':config.symbol,'timeframe_seconds':60,'expiry_minutes':config.duration_minutes,
                  'columns':['epoch','open','high','low','close'],
                  'candles':[[x.epoch,x.open,x.high,x.low,x.close] for x in rows[-100:]]}
        schema={'type':'object','properties':{'direction':{'type':'string','enum':['CALL','PUT','NONE']},'reason':{'type':'string'}},'required':['direction','reason'],'additionalProperties':False}
        payload={'model':c['model'],'store':False,'max_output_tokens':800,
            'input':[{'role':'developer','content':'Você avalia dados de mercado, não executa ordens. Use somente as velas fechadas fornecidas; CALL=alta, PUT=baixa, NONE=aguardar. Responda no esquema indicado. Motivo curto em português. Não invente preços, não altere valores ou limites. '+c['prompt']},
                     {'role':'user','content':json.dumps(snapshot,separators=(',',':'))}],
            'text':{'format':{'type':'json_schema','name':'bina_direction','strict':True,'schema':schema}}}
        if c['model'].startswith('gpt-6'):payload['reasoning']={'effort':'low'}
        try:
            key=self.vault.decrypt(c['key_encrypted'])
            gemini=c.get('provider','openai')=='gemini'
            if gemini:
                url='https://generativelanguage.googleapis.com/v1beta/models/'+c['model']+':generateContent'
                headers={'x-goog-api-key':key}
                payload={'systemInstruction':{'parts':[{'text':payload['input'][0]['content']}]},
                    'contents':[{'role':'user','parts':[{'text':json.dumps(snapshot,separators=(',',':'))}]}],
                    'generationConfig':{'maxOutputTokens':800}}
                if c['model'].startswith(('gemini-3','gemini-4')):
                    payload['generationConfig'].update(responseFormat={'text':{'mimeType':'APPLICATION_JSON','schema':schema}},thinkingConfig={'thinkingLevel':'MINIMAL'})
                else:payload['generationConfig'].update(responseMimeType='application/json',responseJsonSchema=schema)
            else:url='https://api.openai.com/v1/responses';headers={'Authorization':'Bearer '+key}
            async with httpx.AsyncClient(timeout=8,follow_redirects=False) as client:
                r=await client.post(url,headers=headers,json=payload)
            if r.status_code==401:raise ValueError('IA: chave de API recusada. Confira a chave na página Inteligência artificial.')
            if r.status_code==403:raise ValueError('IA: projeto sem acesso, região indisponível ou chave sem permissão. Confira o projeto no provedor.')
            if r.status_code==404:raise ValueError('IA: modelo indisponível para este projeto. Confira o nome e o acesso ao modelo nas configurações avançadas.')
            if r.status_code==429:raise ValueError('IA: quota ou limite de uso do provedor atingido. Confira o uso da API; entradas deste motor foram pausadas.')
            if r.status_code!=200 or len(r.content)>500_000:raise ValueError('IA: provedor recusou a consulta. Confira modelo, acesso e compatibilidade com resposta estruturada.')
            data=r.json()
            if gemini:
                candidates=data.get('candidates',[])
                if len(candidates)!=1 or candidates[0].get('finishReason')!='STOP':raise ValueError('IA: resposta incompleta. Nenhuma entrada autorizada.')
                parts=[part['text'] for part in candidates[0].get('content',{}).get('parts',[]) if isinstance(part.get('text'),str) and not part.get('thought')]
            else:
                if data.get('status')!='completed':raise ValueError('IA: resposta incompleta. Nenhuma entrada autorizada.')
                parts=[part['text'] for item in data.get('output',[]) if item.get('type')=='message' for part in item.get('content',[]) if part.get('type')=='output_text']
            decision=json.loads(''.join(parts))
            if (not isinstance(decision,dict) or set(decision)!={'direction','reason'} or decision['direction'] not in ('CALL','PUT','NONE')
                    or not isinstance(decision['reason'],str) or len(decision['reason'])>1000):raise ValueError('IA: resposta inválida; nenhuma entrada autorizada.')
            self.last_reason=decision['reason'][:240];self.last_error=''
            self.journal.db.execute("UPDATE ai_calls SET status='completed' WHERE id=?",(call_id,));self.journal.db.commit()
            return None if decision['direction']=='NONE' else decision['direction']
        except Exception as exc:
            message=str(exc) if isinstance(exc,ValueError) and str(exc).startswith('IA:') else 'IA: falha, tempo esgotado ou resposta inválida. Nenhuma ordem foi autorizada por esta consulta.'
            self.last_error=message;self.journal.db.execute("UPDATE ai_calls SET status='failed' WHERE id=?",(call_id,));self.journal.db.commit()
            raise ValueError(message) from None
