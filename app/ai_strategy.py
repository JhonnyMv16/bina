"""Optional bounded AI directions; provider never receives credentials or trading controls."""
import asyncio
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
    provider:Literal["openai","gemini","groq"]="openai"
    enabled:bool=False
    api_key:str=Field(default='',max_length=4096)
    model:str=Field(default='gpt-6.2-sol',min_length=1,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+(?:/[A-Za-z0-9_.:-]+)?$')
    prompt:str=Field(default=DEFAULT_PROMPT,min_length=10,max_length=4000)
    max_calls_day:int=Field(default=50,ge=1,le=2000)

class AIMarker:
    kind='ai';required=100


def ai_metadata(journal):
    c=journal.integration('ai',{})
    public=dict(provider=c.get('provider','openai'),model=c.get('model','gpt-6.2-sol'),prompt=c.get('prompt',DEFAULT_PROMPT),window=100,protocol=2)
    provider_name={'groq':'Groq','gemini':'Google Gemini','openai':'OpenAI'}.get(public['provider'],'IA')
    return dict(id=AI_ID,name='Análise por IA · '+provider_name+' · '+public['model'],version='1',
        provider=public['provider'],provider_name=provider_name,model=public['model'],enabled=bool(c.get('enabled')),key_configured=bool(c.get('key_encrypted')),
        sha256=hashlib.sha256(json.dumps(public,sort_keys=True).encode()).hexdigest(),builtin=True,
        format='ai',required_candles=100,description='Direção experimental sugerida por IA; limites e compras continuam sob controle do BINA.')

class AIAdvisor:
    def __init__(self,journal,vault):
        self.journal,self.vault=journal,vault;self.last_reason='';self.last_error='';self.probe_lock=asyncio.Lock();self.blocked_signature=None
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
    def resolve_config(self,data):
        previous=self.config();c=data.model_dump(exclude={'api_key'});keys=dict(previous.get('keys_encrypted',{}))
        if previous.get('key_encrypted'):keys[previous.get('provider','openai')]=previous['key_encrypted']
        if data.api_key.strip():keys[data.provider]=self.vault.encrypt(data.api_key.strip())
        c['keys_encrypted']=keys;c['key_encrypted']=keys.get(data.provider,'')
        if data.provider!='groq' and '/' in data.model:raise ValueError('O identificador com / é suportado somente para modelos Groq.')
        if data.provider=='gemini' and not data.model.startswith('gemini-'):raise ValueError('Escolha um modelo Gemini para o provedor Google.')
        return c
    def save(self,data):
        c=self.resolve_config(data)
        if c['enabled'] and not c['key_encrypted']:raise ValueError('Cadastre uma chave do provedor selecionado para ativar a IA. Chaves de outro provedor não são reaproveitadas.')
        self.journal.save_integration('ai',c);self.remember_version();self.last_error='';self.blocked_signature=None
    def remember_version(self):
        c=self.config();meta=ai_metadata(self.journal)
        source=json.dumps(dict(provider=c.get('provider','openai'),model=c.get('model','gpt-6.2-sol'),prompt=c.get('prompt',DEFAULT_PROMPT),window=100,protocol=2),sort_keys=True)
        self.journal.db.execute('INSERT OR IGNORE INTO ai_versions(sha256,source,created) VALUES(?,?,?)',(meta['sha256'],source,time.time()));self.journal.db.commit()
    def config_identity(self,c):
        public=dict(provider=c.get('provider','openai'),model=c.get('model','gpt-6.2-sol'),prompt=c.get('prompt',DEFAULT_PROMPT))
        try:public['key']=self.vault.decrypt(c['key_encrypted']) if c.get('key_encrypted') else ''
        except ValueError:public['key']='unreadable:'+c.get('key_encrypted','')
        return hashlib.sha256(json.dumps(public,sort_keys=True).encode()).hexdigest()
    def ready(self):
        c=self.config()
        if not c.get('enabled') or not c.get('key_encrypted'):raise ValueError('Configure e ative a IA na página Inteligência artificial antes de iniciar este par.')
        if self.blocked_signature==self.config_identity(c):raise ValueError('IA: consultas pausadas após falha do provedor. Abra Inteligência artificial, use Testar IA e corrija a configuração antes de iniciar novamente a moeda.')
        self.check_budget(c)
    def check_budget(self,c):
        if self.used()>=c.get('max_calls_day',50):raise ValueError('Limite diário de chamadas de IA atingido. Nenhuma nova consulta será enviada hoje.')
    def reserve_call(self,c,symbol,candle,status='attempted'):
        cur=self.journal.db.execute('INSERT INTO ai_calls(created,symbol,candle,model,status) VALUES(?,?,?,?,?)',(time.time(),symbol,candle,c['model'],status))
        self.journal.db.commit();return cur.lastrowid
    def finish_call(self,call_id,status):
        self.journal.db.execute('UPDATE ai_calls SET status=? WHERE id=?',(status,call_id));self.journal.db.commit()
    @staticmethod
    def safe_error(exc):
        return str(exc) if isinstance(exc,ValueError) and str(exc).startswith('IA:') else 'IA: falha, tempo esgotado ou resposta inválida. Nenhuma ordem foi autorizada por esta consulta.'
    async def signal(self,rows,config):
        self.ready();self.remember_version();c=self.config()
        call_id=self.reserve_call(c,config.symbol,rows[-1].epoch)
        snapshot={'symbol':config.symbol,'timeframe_seconds':60,'expiry_minutes':config.duration_minutes,
                  'columns':['epoch','open','high','low','close'],
                  'candles':[[x.epoch,x.open,x.high,x.low,x.close] for x in rows[-100:]]}
        try:
            decision=await self.request_direction(c,snapshot)
            self.last_reason=decision['reason'][:240];self.last_error='';self.finish_call(call_id,'completed')
            return None if decision['direction']=='NONE' else decision['direction']
        except Exception as exc:
            message=self.safe_error(exc)
            if self.config_identity(c)==self.config_identity(self.config()):
                self.last_error=message;self.blocked_signature=self.config_identity(c)
            self.finish_call(call_id,'failed');raise ValueError(message) from None
    async def test(self,data,*,market=None):
        if self.probe_lock.locked():raise ValueError('Já existe um teste de IA em andamento. Aguarde o resultado.')
        async with self.probe_lock:
            c=self.resolve_config(data)
            if not c['key_encrypted']:raise ValueError('Informe a chave do provedor escolhido para testar a IA. Você pode testar antes de habilitar a estratégia.')
            # Draft settings cannot raise the saved daily allowance or change trading configuration.
            self.check_budget(self.config())
            last=self.journal.db.execute("SELECT MAX(created) FROM ai_calls WHERE symbol IN ('BINA_DIAGNOSTIC','BINA_MARKET_PREVIEW')").fetchone()[0]
            if last is not None and time.time()-last<30:raise ValueError('Aguarde 30 segundos entre testes de IA para preservar sua cota.')
            call_id=self.reserve_call(c,'BINA_MARKET_PREVIEW' if market is not None else 'BINA_DIAGNOSTIC',0,'preview_attempted' if market is not None else 'test_attempted');started=time.monotonic()
            snapshot={'diagnostic':True,'note':'Teste técnico com dados artificiais. Não é análise de mercado nem ordem. Responda NONE e confirme o recebimento.',
                'symbol':'BINA_DIAGNOSTIC','timeframe_seconds':60,'expiry_minutes':15,
                'columns':['epoch','open','high','low','close'],'candles':[[i*60,1,1,1,1] for i in range(100)]}
            if market is not None:snapshot=market
            try:
                decision=await self.request_direction(c,snapshot)
                self.finish_call(call_id,'preview_completed' if market is not None else 'test_completed')
                if self.blocked_signature==self.config_identity(c)==self.config_identity(self.config()):
                    self.blocked_signature=None;self.last_error=''
            except Exception as exc:
                self.finish_call(call_id,'preview_failed' if market is not None else 'test_failed');raise ValueError(self.safe_error(exc)) from None
            result={'ok':True,'provider':c['provider'],'model':c['model'],'latency_ms':max(0,round((time.monotonic()-started)*1000)),
                    'calls_today':self.used(),'max_calls_day':self.config().get('max_calls_day',50),
                    'message':'Conexão e resposta da IA verificadas com dados de exemplo. Nenhuma entrada foi enviada.',
                    'note':'Este teste confirma o funcionamento técnico; não mede acertos nem rentabilidade. As configurações da análise não foram alteradas.'}
            if market is not None:
                evidence={k:market[k] for k in ('provider','symbol','timeframe_seconds','closed_at')}
                evidence.update(candle_count=len(market['candles']),input_sha256=hashlib.sha256(json.dumps(market,sort_keys=True,separators=(',',':')).encode()).hexdigest())
                result.update(direction=decision['direction'],reason=decision['reason'],market=evidence,message='Resposta recebida para 100 candles M1 fechados da corretora. Nenhuma entrada foi enviada.',note='Prévia somente para conferência. Não ativa análises ou entradas e não comprova rentabilidade.')
            return result
    async def request_direction(self,c,snapshot):
        schema={'type':'object','properties':{'direction':{'type':'string','enum':['CALL','PUT','NONE']},'reason':{'type':'string'}},'required':['direction','reason'],'additionalProperties':False}
        payload={'model':c['model'],'store':False,'max_output_tokens':800,
            'input':[{'role':'developer','content':'Você avalia dados de mercado, não executa ordens. Use somente as velas fechadas fornecidas; CALL=alta, PUT=baixa, NONE=aguardar. Responda no esquema indicado. Motivo curto em português. Não invente preços, não altere valores ou limites. '+c['prompt']},
                     {'role':'user','content':json.dumps(snapshot,separators=(',',':'))}],
            'text':{'format':{'type':'json_schema','name':'bina_direction','strict':True,'schema':schema}}}
        if c['model'].startswith('gpt-6'):payload['reasoning']={'effort':'low'}
        key=self.vault.decrypt(c['key_encrypted'])
        gemini=c.get('provider','openai')=='gemini';groq=c.get('provider')=='groq'
        if gemini:
            url='https://generativelanguage.googleapis.com/v1beta/models/'+c['model']+':generateContent'
            headers={'x-goog-api-key':key}
            payload={'systemInstruction':{'parts':[{'text':payload['input'][0]['content']}]},
                'contents':[{'role':'user','parts':[{'text':json.dumps(snapshot,separators=(',',':'))}]}],
                'generationConfig':{'maxOutputTokens':800}}
            # Standard generateContent JSON-schema fields work across supported model generations.
            payload['generationConfig'].update(responseMimeType='application/json',responseJsonSchema=schema)
            if c['model']=='gemini-3.5-flash-lite':payload['generationConfig']['thinkingConfig']={'thinkingLevel':'MINIMAL'}
        elif groq:
            url='https://api.groq.com/openai/v1/chat/completions';headers={'Authorization':'Bearer '+key}
            payload={'model':c['model'],'messages':[{'role':'system','content':payload['input'][0]['content']},payload['input'][1]],
                'max_completion_tokens':2048,'stream':False,
                'response_format':{'type':'json_schema','json_schema':{'name':'bina_direction','strict':True,'schema':schema}}}
            if c['model'] in ('openai/gpt-oss-20b','openai/gpt-oss-120b'):payload['reasoning_effort']='low'
        else:url='https://api.openai.com/v1/responses';headers={'Authorization':'Bearer '+key}
        async with httpx.AsyncClient(timeout=8,follow_redirects=False) as client:
            r=await client.post(url,headers=headers,json=payload)
        if r.status_code!=200 or len(r.content)>500_000:raise ValueError(self.provider_error(r,c['provider']))
        data=r.json()
        if gemini:
            candidates=data.get('candidates',[])
            if len(candidates)!=1 or candidates[0].get('finishReason')!='STOP':raise ValueError('IA: resposta incompleta. Nenhuma entrada autorizada.')
            parts=[part['text'] for part in candidates[0].get('content',{}).get('parts',[]) if isinstance(part.get('text'),str) and not part.get('thought')]
        elif groq:
            choices=data.get('choices',[])
            if not isinstance(choices,list) or len(choices)!=1 or choices[0].get('finish_reason')!='stop':raise ValueError('IA: resposta incompleta. Nenhuma entrada autorizada.')
            message=choices[0].get('message',{})
            if message.get('refusal') or message.get('tool_calls') or message.get('role')!='assistant' or not isinstance(message.get('content'),str):raise ValueError('IA: resposta inválida; nenhuma entrada autorizada.')
            parts=[message['content']]
        else:
            if data.get('status')!='completed':raise ValueError('IA: resposta incompleta. Nenhuma entrada autorizada.')
            parts=[part['text'] for item in data.get('output',[]) if item.get('type')=='message' for part in item.get('content',[]) if part.get('type')=='output_text']
        decision=json.loads(''.join(parts))
        if (not isinstance(decision,dict) or set(decision)!={'direction','reason'} or decision['direction'] not in ('CALL','PUT','NONE')
                or not isinstance(decision['reason'],str) or len(decision['reason'])>1000):raise ValueError('IA: resposta inválida; nenhuma entrada autorizada.')
        return decision

    @staticmethod
    def provider_error(response,provider):
        name={'gemini':'Google Gemini','groq':'Groq','openai':'OpenAI'}.get(provider,'Provedor');status=response.status_code;code='';param=''
        allowed_codes={'json_validate_failed','invalid_api_key','context_length_exceeded','model_decommissioned','invalid_request_error','unsupported_parameter','invalid_json_schema','invalid_value','model_not_found','insufficient_quota','rate_limit_exceeded','billing_hard_limit_reached','INVALID_ARGUMENT','PERMISSION_DENIED','UNAUTHENTICATED','NOT_FOUND','RESOURCE_EXHAUSTED','UNAVAILABLE','INTERNAL','FAILED_PRECONDITION'}
        allowed_params={'response_format','response_format.json_schema','max_completion_tokens','messages','reasoning_effort','model','reasoning','reasoning.effort','max_output_tokens','text.format','text.format.schema','input','generationConfig.responseFormat','generationConfig.responseFormat.text.schema','generationConfig.responseJsonSchema','generationConfig.responseMimeType','generationConfig.thinkingConfig','generationConfig.thinkingConfig.thinkingLevel','generationConfig.maxOutputTokens','contents','systemInstruction'}
        try:
            error=response.json().get('error',{})
            if isinstance(error,dict):
                candidate=error.get('status') or error.get('code') or error.get('type')
                if candidate in allowed_codes:code=candidate
                if error.get('param') in allowed_params:param=error['param']
        except Exception:pass
        context=f'HTTP {status}'+(' · '+code if code else '')+(' · campo '+param if param else '')
        if status==401:help_text='A chave de API foi recusada. Confira a chave e o provedor escolhido.'
        elif status==403:help_text='Confira permissões da chave, acesso do projeto e disponibilidade regional no provedor.'
        elif status==404:help_text='Modelo indisponível para este projeto. Confira o nome do modelo e seu acesso nas configurações avançadas.'
        elif status==402 or code in ('insufficient_quota','billing_hard_limit_reached'):help_text='Confira créditos, cota e faturamento da API de IA. Isso não é o saldo da conta Deriv.'
        elif status==429:help_text='Cota ou limite de uso da IA atingido. Aguarde ou confira os limites no provedor.'
        elif status==400:help_text='O provedor não aceitou os parâmetros da consulta. Confira o modelo e a compatibilidade com resposta estruturada nas configurações avançadas.'
        elif status>=500:help_text='O serviço de IA está indisponível ou com falha temporária. Aguarde e use Testar IA antes de reiniciar a moeda.'
        else:help_text='Confira o modelo, o acesso e a compatibilidade com resposta estruturada. Use Testar IA para verificar a configuração.'
        return f'IA: {name} recusou a consulta ({context}). '+help_text
