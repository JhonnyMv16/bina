"""Account registry and independent engines, within the single ASGI worker.

Only Deriv implements the execution protocol. Never route its contracts to a
different broker. Credentials, plans, budgets and statistics stay account-scoped.
"""
import asyncio
import contextlib
import hashlib
import json
from .core import Journal
from .engine import Engine
from pathlib import Path
from .brokers import registry


def account_key(mode, account, provider='deriv'):
    # Preserve every existing Deriv namespace and financial record.
    return provider+'-'+hashlib.sha256((mode+':'+account).encode()).hexdigest()[:24]


class Fleet:
    def __init__(self, root, vault, notifier, ai):
        self.root,self.vault,self.notifier,self.ai=root,vault,notifier,ai
        self.engines={};self.tasks={};self.started=False;self.activation_lock=asyncio.Lock()
        # Deriv buckets can be shared by the same authenticated user across accounts.
        # A conservative installation-wide budget also survives credential renewal.
        self.request_windows=root.broker.request_windows
        self.registry=root.journal.integration('trading_accounts',{})
        for mode in ('demo','real'):
            c=root.journal.integration('account_'+mode,{})
            if c.get('token_encrypted'):
                key=account_key(mode,c['account_id'])
                self.registry.setdefault(key,{**c,'mode':mode,'provider':'deriv','legacy':True})
        self.persist()

    def persist(self):self.root.journal.save_integration('trading_accounts',self.registry)

    def public(self):
        return [dict(key=k,provider=c.get('provider','deriv'),mode=c['mode'],account_id=c['account_id'],currency=c.get('currency',''),
                     auth_type=c.get('auth_type','pat'),expires_at=c.get('expires_at'),token_configured=True)
                for k,c in self.registry.items()]

    def existing(self,key):return self.engines.get(key)

    async def save(self,mode,value):
        key=account_key(mode,value['account_id']);e=self.existing(key)
        if e:
            async with e.gate:
                old=self.registry[key]
                renewal=old.get('app_id')==value['app_id'] and old.get('auth_type','pat')==value.get('auth_type','pat')
                if e.running or e.evaluating or (e.journal.unresolved() and not renewal):
                    raise ValueError('Pare as análises desta conta antes de renovar. Para trocar aplicativo ou método, aguarde os contratos desta conta.')
                await e.broker.close();e.broker=self.broker(mode,value)
                e.reconnect_needed=False;e.last_balance_at=None;e.reset_analysis()
        old=self.registry.get(key,{})
        self.registry[key]={**value,'mode':mode,'provider':'deriv','legacy':old.get('legacy',not any(c['mode']==mode for c in self.registry.values()))};self.persist()
        return key

    def broker(self,mode,c):
        provider=c.get('provider','deriv')
        b=registry.create(provider,{**c,'mode':mode},self.vault.decrypt(c['token_encrypted']))
        if provider=='deriv':b.request_windows=self.request_windows
        return b

    async def activate(self):
        async with self.activation_lock:
            if not self.started:
                # Migrate once; never run the legacy engine alongside its account engine.
                if self.root.running or self.root.evaluating:
                    raise ValueError('Pare as análises antigas antes de abrir o centro multicontas pela primeira vez.')
                self.root.suspended=True;self.root.stop_generation+=1
                async with self.root.gate:
                    await self.root.broker.close();self.root.reconnect_needed=False;self.started=True
            for key,c in self.registry.items():
                if registry.supports(c.get('provider','deriv')):self.get(key)

    def get(self,key):
        if not self.started:raise ValueError('Abra Operações para carregar o centro multicontas antes de selecionar a conta.')
        if key not in self.registry:raise ValueError('Conta não vinculada. Abra Multicontas e conclua a seleção da conta retornada pelo OAuth.')
        if key in self.engines:return self.engines[key]
        c=self.registry[key];provider=c.get('provider','deriv')
        if not registry.supports(provider):raise ValueError('Esta corretora ainda não possui adaptador autorizado instalado.')
        path=self.root.journal.path
        if provider!='deriv':
            folder=Path(path).parent/'trading';folder.mkdir(mode=0o700,exist_ok=True)
            path=str(folder/(provider+'.sqlite3'))
        j=Journal(path,shared=self.root.journal if provider!='deriv' else None,provider=provider);j.namespace=key;j.isolated=True
        j.mode=c['mode'];j.account=c['account_id'];j.currency=c.get('currency','')
        if j.integration('account_config') is None:
            old=self.root.journal.integration('account_'+c['mode'],{})
            matches=provider=='deriv' and c.get('legacy') and old.get('account_id')==c['account_id']
            config=self.root.journal.db.execute('SELECT value FROM config WHERE id=?',(1 if c['mode']=='demo' else 2,)).fetchone() if matches else None
            j.save_integration('account_config',json.loads(config['value']) if config else {})
            j.save_integration('reconnection',self.root.journal.integration('reconnection',{}))
            j.save_integration('operations_'+c['mode'],self.root.journal.integration('operations_'+c['mode'],[]) if matches else [])
        engine=Engine(j,self.broker(c['mode'],c),self.root.calendar,self.notifier,ai=self.ai)
        self.engines[key]=engine;self.tasks[key]=asyncio.create_task(engine.run())
        return engine

    def resolve(self,key=''):
        if key:return self.get(key)
        current=account_key(self.root.broker.mode,self.root.broker.account or '')
        return self.get(current) if self.started and current in self.registry else self.root

    def uses(self,identifier):
        out=[]
        for key,c in self.registry.items():
            assets=self.root.journal.integration(key+':operations_'+c['mode'])
            if assets is None and c.get('legacy'):assets=self.root.journal.integration('operations_'+c['mode'],[])
            out.extend(dict(account=c['account_id'],mode=c['mode'],symbol=a['symbol']) for a in assets or [] if a['strategy_id']==identifier)
        return out

    async def close(self):
        for e in self.engines.values():e.running=False
        for task in self.tasks.values():task.cancel()
        for task in self.tasks.values():
            with contextlib.suppress(asyncio.CancelledError,Exception):await task
        for e in self.engines.values():
            with contextlib.suppress(Exception):
                async with asyncio.timeout(5):await e.broker.close()
            e.journal.db.close()
