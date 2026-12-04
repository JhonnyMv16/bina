"""Encrypted credentials and durable, non-blocking Telegram notification outbox."""
import asyncio
import os
import time
from pathlib import Path
from typing import Literal
import httpx
from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field,field_validator


class AccountInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    app_id: str=Field(min_length=1,max_length=100,pattern=r'^[A-Za-z0-9_-]+$')
    account_id: str=Field(min_length=2,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    token: str=Field(default='',max_length=4096)


class TelegramInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    enabled: bool=False
    chat_id: str=Field(default='',max_length=80,pattern=r'^(-?\d+|@[A-Za-z0-9_]+)?$')
    token: str=Field(default='',max_length=512,pattern=r'^(\d{5,}:[A-Za-z0-9_-]{20,})?$')
    entries: bool=True
    results: bool=True
    errors: bool=True
    connection: bool=True
    analysis_started: bool=True
    limits: bool=True

    @field_validator('token','chat_id',mode='before')
    @classmethod
    def strip_paste(cls,value):return value.strip() if isinstance(value,str) else value


class TelegramError(ValueError):
    def __init__(self,message,*,permanent=False,retry_after=0):
        super().__init__(message);self.permanent=permanent;self.retry_after=retry_after


class Vault:
    def __init__(self,data_dir: Path):
        path=data_dir/'app.key'
        if not path.exists():
            try:
                fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
                with os.fdopen(fd,'wb') as f: f.write(Fernet.generate_key())
            except FileExistsError:
                pass
        self.cipher=Fernet(path.read_bytes().strip())

    def encrypt(self,value): return self.cipher.encrypt(value.encode()).decode()

    def decrypt(self,value):
        try: return self.cipher.decrypt(value.encode()).decode()
        except InvalidToken: raise ValueError('Chave de criptografia incompatível. Restaure data/app.key do backup.') from None


class Telegram:
    def __init__(self,journal,vault):
        self.journal,self.vault=journal,vault
        self.last_error=''
        journal.db.executescript('''CREATE TABLE IF NOT EXISTS notifications(
          id INTEGER PRIMARY KEY, created REAL NOT NULL, category TEXT NOT NULL,
          event_key TEXT NOT NULL, message TEXT NOT NULL, chat_id TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
          retry_at REAL NOT NULL DEFAULT 0);
        ''')
        journal.db.commit()

    def config(self): return self.journal.integration('telegram',{})

    def public(self):
        c=self.config();c={k:v for k,v in c.items() if k!='token_encrypted'}
        c['token_configured']=bool(self.config().get('token_encrypted'))
        c['last_error']=self.last_error
        c['queue']=self.journal.db.execute("SELECT COUNT(*) FROM notifications WHERE status='queued'").fetchone()[0]
        c['recent']=[dict(x) for x in self.journal.db.execute('SELECT created,category,status,attempts FROM notifications ORDER BY id DESC LIMIT 12')]
        return c

    def save(self,value: TelegramInput):
        previous=self.config()
        config=value.model_dump(exclude={'token'})
        config['token_encrypted']=self.vault.encrypt(value.token) if value.token else previous.get('token_encrypted','')
        if value.enabled and (not value.chat_id or not config['token_encrypted']):
            raise ValueError('Informe Chat ID e token do bot para ativar os alertas.')
        if previous.get('chat_id')!=value.chat_id or value.token or not value.enabled:
            self.journal.db.execute("UPDATE notifications SET status='cancelled' WHERE status='queued'")
        if not value.analysis_started:self.journal.db.execute("UPDATE notifications SET status='cancelled' WHERE status='queued' AND category='analysis_started'")
        self.journal.save_integration('telegram',config)
        self.last_error=''

    def emit(self,category,message,key=None):
        c=self.config()
        if not c.get('enabled') or not c.get(category,True): return
        key=key or message
        recent=self.journal.db.execute('SELECT id FROM notifications WHERE event_key=? AND created>?',(key,time.time()-60)).fetchone()
        if recent: return
        self.journal.db.execute('INSERT INTO notifications(created,category,event_key,message,chat_id) VALUES(?,?,?,?,?)',
            (time.time(),category,key,message[:4000],c['chat_id']))
        self.journal.db.commit()

    async def _call(self,method,payload=None,require_enabled=True):
        c=self.config()
        if (require_enabled and not c.get('enabled')) or not c.get('token_encrypted') or not c.get('chat_id'):
            raise ValueError('Salve o token do bot e o destino do Telegram. Ative alertas para envios automáticos.')
        token=self.vault.decrypt(c['token_encrypted'])
        try:
            async with httpx.AsyncClient(timeout=10,follow_redirects=False) as client:
                r=await client.post(f'https://api.telegram.org/bot{token}/{method}',json=payload or {})
            try:data=r.json()
            except ValueError:data={}
            if r.status_code!=200 or not isinstance(data,dict) or data.get('ok') is not True:
                code=data.get('error_code',r.status_code) if isinstance(data,dict) else r.status_code
                description=str(data.get('description','')).lower() if isinstance(data,dict) else ''
                if code in (401,404):raise TelegramError('Telegram recusou o token do bot. Copie o token completo do BotFather, sem URL; se foi revogado, gere outro e salve.',permanent=True)
                if code==429:
                    try:delay=max(1,min(3600,int(data.get('parameters',{}).get('retry_after',60))))
                    except (ValueError,TypeError,AttributeError):delay=60
                    raise TelegramError(f'Telegram limitou os envios. Aguarde {delay} segundos antes de tentar novamente.',retry_after=delay)
                if 'chat not found' in description or 'peer_id_invalid' in description:
                    raise TelegramError('Destino não encontrado pelo bot. Conversa privada exige Chat ID numérico e /start enviado ao seu bot; @usuário pessoal não serve. Para grupo/canal, adicione o bot e confira o ID.',permanent=True)
                if code==403 or 'not enough rights' in description or 'administrator' in description:
                    raise TelegramError('O bot não tem permissão para enviar neste destino. Desbloqueie-o e envie /start; em grupos/canais, adicione o bot e conceda permissão de publicação.',permanent=True)
                if 'migrat' in description:
                    raise TelegramError('O grupo foi migrado para supergrupo. Atualize o Chat ID para o novo identificador -100… e salve novamente.',permanent=True)
                raise TelegramError('Telegram recusou a solicitação. Confira o destino salvo, inicie a conversa com /start e use Verificar configuração.',permanent=code==400)
            self.last_error=''
            return data.get('result',{})
        except TelegramError as exc:
            self.last_error=str(exc);raise
        except httpx.TimeoutException:
            self.last_error='Tempo de resposta do Telegram esgotado. Confira a internet, DNS e saída HTTPS (porta 443) da VPS; isso não confirma erro no token.'
            raise TelegramError(self.last_error) from None
        except Exception:
            self.last_error='A VPS não conseguiu consultar api.telegram.org. Confira DNS, certificado e acesso de saída HTTPS na porta 443. Nenhum token ou detalhe bruto foi exposto.'
            raise TelegramError(self.last_error) from None

    async def _send(self,message):
        return await self._call('sendMessage',{'chat_id':self.config().get('chat_id'),'text':message[:4000]})

    async def check(self):
        await self._call('getMe',require_enabled=False)
        chat=await self._call('getChat',{'chat_id':self.config().get('chat_id')},require_enabled=False)
        return {'ok':True,'chat_type':chat.get('type',''),'message':'Token validado e destino localizado. O teste de envio confirma a permissão de publicação.'}

    async def test(self):
        await self._call('sendMessage',{'chat_id':self.config().get('chat_id'),'text':'Robô Deriv: teste de alertas recebido. Esta mensagem não envia nenhuma operação.'},require_enabled=False)
        self.journal.log('Mensagem de teste enviada ao Telegram.')

    async def deliver_one(self):
        c=self.config()
        if not c.get('enabled'): return
        row=self.journal.db.execute("SELECT * FROM notifications WHERE status='queued' AND retry_at<=? ORDER BY id LIMIT 1",(time.time(),)).fetchone()
        if not row: return
        if row['chat_id']!=c.get('chat_id') or not c.get(row['category'],True):
            self.journal.db.execute("UPDATE notifications SET status='cancelled' WHERE id=?",(row['id'],));self.journal.db.commit();return
        try:
            await self._send(row['message'])
            status,retry='sent',0
        except TelegramError as exc:
            status='failed' if exc.permanent or row['attempts']>=4 else 'queued'
            retry=time.time()+max(exc.retry_after,min(300,5*2**row['attempts']))
        except ValueError:
            status='failed' if row['attempts']>=4 else 'queued'
            retry=time.time()+min(300,5*2**row['attempts'])
        self.journal.db.execute('UPDATE notifications SET status=?,attempts=attempts+1,retry_at=? WHERE id=?',(status,retry,row['id']))
        self.journal.db.execute("DELETE FROM notifications WHERE status!='queued' AND id<(SELECT COALESCE(MAX(id),0)-2000 FROM notifications)")
        self.journal.db.commit()

    async def run(self):
        while True:
            try: await self.deliver_one()
            except asyncio.CancelledError: raise
            except Exception: self.last_error='Fila de alertas indisponível. Confira o serviço.'
            await asyncio.sleep(2)
