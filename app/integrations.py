"""Encrypted credentials and durable, non-blocking Telegram notification outbox."""
import asyncio
import os
import time
from pathlib import Path
from typing import Literal
import httpx
from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field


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
    limits: bool=True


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

    async def _send(self,message):
        c=self.config()
        if not c.get('enabled') or not c.get('token_encrypted') or not c.get('chat_id'):
            raise ValueError('Ative e salve a configuração do Telegram primeiro.')
        token=self.vault.decrypt(c['token_encrypted'])
        try:
            async with httpx.AsyncClient(timeout=10,follow_redirects=False) as client:
                r=await client.post(f'https://api.telegram.org/bot{token}/sendMessage',
                    json={'chat_id':c['chat_id'],'text':message[:4000]})
                if r.status_code!=200 or r.json().get('ok') is not True:
                    raise ValueError('Envio recusado.')
            self.last_error=''
        except Exception:
            self.last_error='Falha ao enviar pelo Telegram. Confira token, Chat ID, /start e conexão da VPS.'
            raise ValueError(self.last_error) from None

    async def test(self):
        await self._send('Robô Deriv: teste de alertas recebido. Esta mensagem não envia nenhuma operação.')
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
