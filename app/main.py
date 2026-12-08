from __future__ import annotations
import asyncio
import contextlib
import csv
import fcntl
import io
import json
import math
import os
import time
from contextlib import asynccontextmanager
from datetime import date,datetime,timedelta
from pathlib import Path
from typing import Literal
from fastapi import FastAPI,Depends,HTTPException,Request,UploadFile,File,Form,Query,Path as APIPath
from fastapi.responses import FileResponse,HTMLResponse,JSONResponse,RedirectResponse,Response
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel,ConfigDict,Field
from .broker import Deriv,BrokerError,BrokerTransportError
from .brokers import registry as broker_registry
from .brokers.catalog import CATALOG
from .browser_sessions import BrowserSessions,routes as browser_routes
from .core import Journal,Settings,parse_csv,backtest,TZ
from .engine import Engine,Calendar
from .integrations import Vault,Telegram,TelegramInput,AccountInput
from .pages import PAGE_BY_PATH,render_page
from .performance import async_report as strategy_performance,bindings as performance_bindings,identity as performance_identity
from .trade_review import countdown,ensure_loss_review,contract_now
from .cleanup import CleanupInput,reset_counters,reset_at
from .strategies import Strategy,MAX_BYTES,parse_strategy
from .python_strategy import PythonStrategy
from .packaged_strategies import register_packaged
from .consensus import ConsensusInput,ConsensusStrategy,catalog as consensus_catalog,rule_statistics
from .market_data import backtest_market,MarketDataError,closed_series
from .operations import OperationPlan,LimitsInput,AssetOperation,MAX_ASSETS
from .fleet import Fleet,account_key as trading_key
from .validation import CapacityConflict,field_errors
from .ai_strategy import AIAdvisor,AIInput
from .auth import Auth,COOKIE,LoginInput,PasswordInput,CreateUserInput,UpdateUserInput,ResetUserPasswordInput,UserNotFound
from .deriv_auth import DerivLink,PATInput,OAuthInput,SelectionInput,discover_accounts,CALLBACK,FLOW_COOKIE

ROOT=Path(__file__).parent
DATA=Path(os.getenv('DATA_DIR','data'))


def secure_cookie(): return os.getenv('COOKIE_SECURE','true').lower()!='false'


async def authenticated(request:Request):
    user=request.app.state.auth.user(request.cookies.get(COOKIE))
    if not user: raise HTTPException(401,'Entre na sua conta para continuar.')
    return user


async def administrator(user=Depends(authenticated)):
    if user['role']!='admin':raise HTTPException(403,'Somente administradores podem realizar essa ação.')
    return user


def make_broker(journal,vault,mode):
    c=journal.integration('account_'+mode,{})
    broker=Deriv(c.get('app_id',''),vault.decrypt(c['token_encrypted']) if c.get('token_encrypted') else '',c.get('account_id',''),mode,
                 auth_type=c.get('auth_type','pat'),expires_at=c.get('expires_at'))
    journal.mode=mode;journal.account=broker.account;journal.currency=c.get('currency','')
    return broker


@asynccontextmanager
async def lifespan(app):
    DATA.mkdir(parents=True,exist_ok=True)
    lock=(DATA/'instance.lock').open('w')
    try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: raise RuntimeError('Use somente um processo/worker por banco.') from None
    journal=Journal(str(DATA/'robot.sqlite3'));vault=Vault(DATA)
    mode=journal.integration('selected_mode','demo')
    if mode not in ('demo','real'): mode='demo'
    broker=make_broker(journal,vault,mode)
    app.state.vault=vault
    app.state.auth=Auth(journal)
    app.state.deriv_link=DerivLink(journal,vault,app.state.auth)
    app.state.telegram=Telegram(journal,vault)
    app.state.ai=AIAdvisor(journal,vault)
    app.state.engine=Engine(journal,broker,Calendar(os.getenv('CALENDAR_URL',''),automatic=True,journal=journal),app.state.telegram,ai=app.state.ai)
    register_packaged(app.state.engine.strategies)
    app.state.browser_sessions=BrowserSessions(journal)
    app.state.fleet=Fleet(app.state.engine,vault,app.state.telegram,app.state.ai)
    journal.log(f'BINA iniciado em {mode}. Operações paradas por padrão.')
    tasks=[asyncio.create_task(app.state.engine.run()),asyncio.create_task(app.state.telegram.run())]
    try: yield
    finally:
        await app.state.fleet.close()
        app.state.engine.running=False
        for task in tasks:task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):await task
        await app.state.engine.broker.close()
        journal.db.close();lock.close()


app=FastAPI(title='BINA · Centro de operações',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)

app.include_router(browser_routes(administrator))


@app.middleware('http')
async def protect(request:Request,call_next):
    if request.url.path==CALLBACK:
        request.state.oauth_params=dict(request.query_params)
        request.scope['query_string']=b''  # prevent authorization codes in ASGI access logs
    if request.method in {'POST','PUT','DELETE','PATCH'} and request.headers.get('X-Robot-Request')!='1':
        return JSONResponse({'detail':'Requisição inválida.'},status_code=403)
    try: length=int(request.headers.get('content-length','0') or '0')
    except ValueError:return JSONResponse({'detail':'Tamanho inválido.'},status_code=400)
    if length>9_000_000:return JSONResponse({'detail':'Limite de upload excedido.'},status_code=413)
    response=await call_next(request)
    response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'same-origin',
      'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; form-action 'self'"})
    if request.url.path==CALLBACK:response.headers['Referrer-Policy']='no-referrer'
    if secure_cookie():response.headers['Strict-Transport-Security']='max-age=31536000'
    return response


@app.exception_handler(BrokerError)
async def broker_error(request,exc):return JSONResponse({'detail':str(exc)},status_code=400)


@app.exception_handler(ValueError)
async def bad_value(request,exc):
    if isinstance(exc,CapacityConflict):
        field='max_open_stake' if request.url.path=='/api/limits' else 'stake'
        return JSONResponse({'detail':str(exc),'field_errors':[{'field':field,'message':str(exc)}]},status_code=400)
    return JSONResponse({'detail':str(exc)[:400]},status_code=400)


@app.exception_handler(RequestValidationError)
async def invalid_fields(request,exc):
    if request.url.path.startswith(('/api/operations','/api/limits','/api/settings','/api/telegram','/api/ai')):
        errors=field_errors(exc.errors(),telegram=request.url.path.startswith('/api/telegram'))
        return JSONResponse({'detail':' '.join(e['message'] for e in errors[:3]),'field_errors':errors},status_code=422)
    return JSONResponse({'detail':'Parâmetros inválidos. Confira os campos e intervalos.'},status_code=422)


@app.get('/health')
async def health():return {'ok':True,'version':'3.12.0'}


@app.get('/login')
async def login_page():return FileResponse(ROOT/'static/login.html')


@app.get('/')
@app.get('/settings')
@app.get('/brokers')
@app.get('/ai')
@app.get('/telegram')
@app.get('/users')
@app.get('/profile')
@app.get('/market')
@app.get('/operations')
@app.get('/limits')
@app.get('/consensus')
@app.get('/strategies')
@app.get('/entry')
@app.get('/history')
@app.get('/analytics')
@app.get('/performance')
@app.get('/backtest')
@app.get('/activity')
async def page(request:Request):
    user=app.state.auth.user(request.cookies.get(COOKIE))
    if not user:return RedirectResponse('/login',status_code=303)
    if PAGE_BY_PATH[request.url.path][4] and user['role']!='admin':return RedirectResponse('/profile',status_code=303)
    return HTMLResponse(render_page(request.url.path,user['role']))


@app.get('/strategy')
async def old_parameters(request:Request):return RedirectResponse('/limits' if app.state.auth.user(request.cookies.get(COOKIE)) else '/login',status_code=303)


@app.post('/api/auth/login')
async def login(data:LoginInput,request:Request):
    try:token=app.state.auth.login(data.username,data.password,request.client.host if request.client else 'unknown')
    except ValueError as exc:
        return JSONResponse({'detail':str(exc)},status_code=429 if str(exc).startswith('Muitas') else 401)
    response=JSONResponse({'ok':True})
    response.set_cookie(COOKIE,token,httponly=True,secure=secure_cookie(),samesite='strict',max_age=43200,path='/')
    app.state.engine.journal.log('Login realizado no painel administrativo.')
    return response


@app.post('/api/auth/logout')
async def logout(request:Request):
    app.state.auth.logout(request.cookies.get(COOKIE));response=JSONResponse({'ok':True});response.delete_cookie(COOKIE,path='/');return response


@app.get('/api/auth/me')
async def me(user=Depends(authenticated)):return user


@app.put('/api/auth/password')
async def change_password(data:PasswordInput,user=Depends(authenticated)):
    app.state.auth.password(user['id'],data.current_password,data.new_password)
    app.state.engine.journal.log(f"Senha do usuário {user['username']} alterada; sessões anteriores invalidadas.")
    response=JSONResponse({'ok':True});response.delete_cookie(COOKIE,path='/');return response


@app.exception_handler(UserNotFound)
async def missing_user(request,exc):return JSONResponse({'detail':str(exc)},status_code=404)


@app.get('/api/users')
async def users(user=Depends(administrator)):
    return app.state.auth.users()


@app.post('/api/users',status_code=201)
async def create_user(data:CreateUserInput,user=Depends(administrator)):
    created=app.state.auth.create_user(data.username,data.password,data.role)
    app.state.engine.journal.log(f"Usuário {created['username']} criado por {user['username']} com perfil {data.role}.")
    return created


@app.put('/api/users/{user_id}')
async def update_user(data:UpdateUserInput,user_id:int=APIPath(ge=1),user=Depends(administrator)):
    updated=app.state.auth.update_user(user_id,data.role,data.active,user['id'])
    app.state.engine.journal.log(f"Acesso de {updated['username']} atualizado por {user['username']}: perfil {data.role}, ativo={data.active}.")
    return updated


@app.put('/api/users/{user_id}/password')
async def reset_user_password(data:ResetUserPasswordInput,user_id:int=APIPath(ge=1),user=Depends(administrator)):
    if user_id==user['id']:raise ValueError('Para mudar sua própria senha, informe a senha atual em Minha senha.')
    target=app.state.auth.public_user(user_id)
    app.state.auth.reset_password(user_id,data.new_password)
    app.state.engine.journal.log(f"Senha de {target['username']} redefinida por {user['username']}; sessões invalidadas.")
    return {'ok':True}


@app.get('/api/status',dependencies=[Depends(authenticated)])
async def status(account_key:str=Query('',max_length=64)):
    return engine_status(app.state.fleet.resolve(account_key))

def engine_status(e):
    logs=[dict(x) for x in e.journal.db.execute('SELECT created,message FROM logs ORDER BY id DESC LIMIT 30')]
    saved_report=latest_report(e.journal)
    now=contract_now(e.broker)
    open_orders=[{**o,'timing':countdown(o,now)} for o in e.journal.unresolved()]
    return dict(version='3.12.0',mode=e.broker.mode,account=e.broker.account,running=e.running,connected=e.connected,
        auth_type=e.broker.auth_type,auth_expires_at=e.broker.expires_at,auth_expired=e.broker.auth_expired,
        available_modes={m:bool(e.journal.integration('account_'+m,{}).get('token_encrypted')) for m in ('demo','real')},
        reconnection=e.reconnection(),connection=e.connection_status(),provider=getattr(e.broker,'provider','deriv'),
        configured=e.broker.configured,reason=e.reason,balance=e.broker.balance_value,currency=e.broker.currency or e.journal.currency,
        last_balance_at=e.last_balance_at,reconnecting=e.reconnect_needed,
        operations=e.operation_rows(),exposure=e.journal.exposure(),open_orders=open_orders,evaluating=e.evaluating,config=e.journal.config().model_dump(),metrics=e.journal.metrics(),
        trades=e.journal.history(),rejections=e.journal.rejections(),calendar=e.calendar.status(),logs=logs,
        unresolved=len(e.journal.unresolved()),report=saved_report)


@app.get('/api/fleet',dependencies=[Depends(authenticated)])
async def fleet_status():
    f=app.state.fleet
    await f.activate()
    rows=[]
    for c in f.public():
        if not broker_registry.supports(c['provider']):continue
        e=f.get(c['key']);data=engine_status(e)
        for a in data['operations']:
            for field in ('candles','indicators','signals'):a['analysis'].pop(field,None)
        rows.append({**c,**data})
    known={(c['account_id'],c['mode']) for c in f.registry.values() if c.get('provider','deriv')=='deriv'}
    orphans=[r for r in f.root.journal.unresolved() if (r['account'],r['mode']) not in known]
    return {'accounts':rows,'orphan_orders':orphans,'max_assets':MAX_ASSETS,'providers':[{**c,**broker_registry.capabilities(c['id']),'enabled':broker_registry.supports(c['id'])} for c in CATALOG]}


@app.post('/api/fleet/{account_key}/check',dependencies=[Depends(administrator)])
async def check_account(account_key:str):
    await app.state.fleet.activate()
    e=app.state.fleet.get(account_key)
    async with e.gate:
        if e.broker.auth_expired:raise ValueError('Autorização OAuth expirada. Conecte novamente em Multicontas.')
        if e.resume_plan:return {'ok':False,'message':'Reconexão automática em andamento. Aguarde a recuperação e a conferência dos contratos.'}
        try:
            if not e.connected:await e.broker.open()
            await e.broker.balance()
        except BrokerTransportError as exc:
            await e.connection_failure(exc);raise
        e.journal.currency=e.broker.currency;e.last_balance_at=time.time()
        c=app.state.fleet.registry[account_key];c['currency']=e.broker.currency;app.state.fleet.persist()
        e.reconnect_needed=False
    return {'ok':True,'message':f'Conta {e.broker.mode} verificada · {e.broker.currency} · saldo {e.broker.balance_value:.2f}. Nenhuma entrada iniciada.'}


@app.get('/api/brokers',dependencies=[Depends(administrator)])
async def brokers_status():
    fleet=await fleet_status()
    return {**fleet,'browser':await app.state.browser_sessions.health(),
            'browser_profiles':app.state.browser_sessions.profiles()}


@app.post('/api/fleet/{account_key}/disconnect',dependencies=[Depends(administrator)])
async def disconnect_account(account_key:str):
    await app.state.fleet.activate();e=app.state.fleet.get(account_key)
    async with e.gate:
        if e.running or e.evaluating or e.journal.unresolved():
            raise ValueError('Pause as análises desta conta e aguarde a conferência dos contratos antes de desconectar.')
        e.resume_plan=None;e.stop_generation+=1;e.reconnect_needed=False
        await e.broker.close();e.reason='Conta desconectada manualmente. Nenhuma retomada automática.'
        e.connection_event('manual_disconnect');e.journal.log(e.reason)
    return {'ok':True,'message':'Conta desconectada. Credenciais e histórico preservados.'}


@app.get('/api/accounts',dependencies=[Depends(administrator)])
async def accounts():
    j=app.state.engine.journal
    return {mode:{k:v for k,v in {**j.integration('account_'+mode,{}),'token_configured':bool(j.integration('account_'+mode,{}).get('token_encrypted'))}.items() if k!='token_encrypted'} for mode in ('demo','real')}


@app.put('/api/accounts/{mode}',dependencies=[Depends(administrator)])
async def account_save(mode:Literal['demo','real'],data:AccountInput):
    e=app.state.engine;j=e.journal
    async with e.gate:
        old=j.integration('account_'+mode,{})
        pending=j.unresolved()
        # Restore an unconfigured legacy account to inspect its existing orders, without switching it.
        restoring=bool(pending) and not old and not e.broker.configured and e.broker.mode==mode and all(
            row['account']==data.account_id and row['mode']==mode for row in pending)
        if e.running or e.evaluating or (pending and not restoring):raise ValueError('Pare o robô, aguarde avaliações e liquide as operações antes de alterar contas.')
        if old.get('auth_type')=='oauth' and not data.token:
            raise ValueError('Esta conta usa OAuth. Autorize novamente ou informe um PAT novo e o App ID do aplicativo PAT para trocar o método.')
        changed=old.get('app_id')!=data.app_id or old.get('account_id')!=data.account_id
        if not data.token and (changed or not old.get('token_encrypted')):raise ValueError('Informe o token ao configurar ou trocar uma conta.')
        value=dict(app_id=data.app_id,account_id=data.account_id,token_encrypted=app.state.vault.encrypt(data.token) if data.token else old['token_encrypted'])
        if not changed:value['currency']=old.get('currency','')
        await app.state.fleet.save(mode,{**value,'auth_type':'pat'})
        j.save_integration('account_'+mode,value)
        if mode==e.broker.mode:
            await e.broker.close();e.broker=make_broker(j,app.state.vault,mode)
            e.reconnect_needed=False;e.reset_analysis();e.last_balance_at=None
            e.reason='Conta salva. Clique em Conectar Deriv.'
        j.log(f'Configuração da conta {mode} atualizada. Token protegido e oculto no painel.')
    return {'ok':True}


def link_owner(request):
    return app.state.auth.digest(request.cookies.get(COOKIE,''))


def require_link_idle(allow_pending=False):
    e=app.state.engine
    if e.running or e.evaluating or (e.journal.unresolved() and not allow_pending):
        raise ValueError('Pare o robô, aguarde avaliações e liquide/confira as operações antes de vincular uma conta.')


@app.get('/api/deriv/link',dependencies=[Depends(administrator)])
async def link_status(request:Request):
    return app.state.deriv_link.public(link_owner(request))


@app.post('/api/deriv/pat',dependencies=[Depends(administrator)])
async def link_pat(data:PATInput,request:Request):
    e=app.state.engine
    async with e.gate:
        rows=await discover_accounts(data.token,data.app_id)
        owner=link_owner(request)
        app.state.deriv_link.clear_owner(owner)
        return app.state.deriv_link.stage(owner,data.token,data.app_id,'pat',rows)


@app.put('/api/deriv/oauth',dependencies=[Depends(administrator)])
async def oauth_config(data:OAuthInput):
    async with app.state.engine.gate:
        app.state.engine.journal.save_integration('deriv_oauth',data.model_dump())
        app.state.deriv_link.flows.clear();app.state.deriv_link.stages.clear()
    return {'ok':True}


@app.post('/api/deriv/oauth/start',dependencies=[Depends(administrator)])
async def oauth_start(request:Request):
    from urllib.parse import urlsplit
    async with app.state.engine.gate:
        config=app.state.engine.journal.integration('deriv_oauth',{})
        p=urlsplit(config.get('redirect_uri',''))
        if p.netloc.lower()!=request.headers.get('host','').lower() or (p.scheme!='https' and secure_cookie()):
            raise ValueError('A URL de retorno deve usar o domínio deste BINA com HTTPS. Salve a URL indicada na página.')
        url,browser=app.state.deriv_link.begin(link_owner(request))
    response=JSONResponse({'url':url})
    response.set_cookie(FLOW_COOKIE,browser,httponly=True,secure=secure_cookie(),samesite='lax',max_age=600,path=CALLBACK)
    return response


@app.get(CALLBACK)
async def oauth_callback(request:Request):
    # Main session stays SameSite=Strict. A separate Lax, short-lived cookie binds
    # this cross-site callback to the browser; final save requires the original admin session.
    ok=await app.state.deriv_link.complete(request.state.oauth_params,request.cookies.get(FLOW_COOKIE,''))
    # A new same-origin document is needed before navigating to /settings:
    # a cross-site HTTP redirect chain may keep the Strict session withheld.
    target='/settings?deriv='+('authorized' if ok else 'failed')
    response=HTMLResponse('<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Retorno Deriv · BINA</title><script src="/static/deriv-return.js" defer></script>'
        '<p>Autorização processada. <a id="derivReturn" href="'+target+'">Voltar ao BINA</a></p></html>')
    response.delete_cookie(FLOW_COOKIE,path=CALLBACK)
    return response


@app.post('/api/deriv/select',dependencies=[Depends(administrator)])
async def link_select(data:SelectionInput,request:Request):
    f=app.state.fleet;e=app.state.engine;j=e.journal
    value=app.state.deriv_link.selection(link_owner(request),data)
    key=trading_key(data.mode,value['account_id'])
    async with e.gate:
        old=j.integration('account_'+data.mode,{})
        same_root=e.broker.mode==data.mode and e.broker.account==value['account_id']
        if not f.started and e.broker.mode==data.mode and not e.broker.configured and j.unresolved():
            raise ValueError('Há operações pendentes. Restaure a conta original antes de vincular outra neste modo.')
        if same_root:
            renewal=(old.get('app_id')==value['app_id'] and old.get('auth_type','pat')==value['auth_type'])
            if e.running or e.evaluating or (j.unresolved() and not renewal):
                raise ValueError('Pare as análises desta conta antes de renovar. Aguarde contratos antes de trocar o aplicativo ou método.')
        await f.save(data.mode,value)
        if not old or old.get('account_id')==value['account_id']:
            j.save_integration('account_'+data.mode,value)
        if data.mode==e.broker.mode and not f.started and (same_root or not e.broker.configured):
            await e.broker.close();e.broker=make_broker(j,app.state.vault,data.mode)
            e.reconnect_needed=False;e.reset_analysis();e.last_balance_at=None
        j.log(f'Conta {data.mode} vinculada em Multicontas. Nenhuma operação iniciada.')
    return {'ok':True,'key':key,'mode':data.mode,'account_id':value['account_id']}


class ModeInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    mode:Literal['demo','real']


@app.post('/api/mode',dependencies=[Depends(authenticated)])
async def switch_mode(data:ModeInput):
    e=app.state.engine
    async with e.gate:
        if e.running or e.journal.unresolved():raise ValueError('Pare o robô e liquide/confira as operações antes de trocar a conta.')
        if not e.journal.integration('account_'+data.mode):raise ValueError('Conta '+data.mode+' ainda não vinculada ao BINA. Abra Multicontas, autorize pelo OAuth e vincule uma conta desse tipo. Se a Deriv não listar uma conta real de opções, confira sua ativação no site dela.')
        await e.broker.close()
        e.broker=make_broker(e.journal,app.state.vault,data.mode)
        e.journal.save_integration('selected_mode',data.mode)
        e.reconnect_needed=False;e.reset_analysis();e.last_balance_at=None
        e.reason=f'Conta {data.mode} selecionada. Conecte para consultar o saldo; o robô permanece parado.'
        e.journal.log(e.reason);e.notify('connection',e.reason)
    return {'mode':data.mode}


@app.post('/api/connect',dependencies=[Depends(authenticated)])
async def connect():
    e=app.state.engine
    async with e.gate:
        if e.running:raise ValueError('Pare o robô antes de reconectar.')
        if e.connected and not e.broker.auth_expired:return {'connected':True,'already_connected':True}
        try:await e.broker.open()
        except BrokerError:
            e.notify('errors','Falha ao conectar à conta. Confira credenciais e rede.',key='connect-error:'+e.broker.account)
            raise
        e.reconnect_needed=False;e.last_heartbeat=0;e.contract_checks.clear();e.last_balance_at=time.time();e.journal.currency=e.broker.currency
        save_account_currency(e)
        e.reason=f'Conta {e.broker.mode} conectada. O robô está parado.'
        e.journal.log(e.reason);e.notify('connection',e.reason)
        await e.settle()
    return {'connected':True}


def save_account_currency(e):
    f=app.state.fleet;key=trading_key(e.broker.mode,e.broker.account)
    if key in f.registry:
        f.registry[key]['currency']=e.broker.currency;f.persist()
    saved=e.journal.integration('account_'+e.broker.mode,{})
    if saved.get('account_id')==e.broker.account:
        saved['currency']=e.broker.currency;e.journal.save_integration('account_'+e.broker.mode,saved)


@app.get('/api/symbols',dependencies=[Depends(authenticated)])
async def symbols(account_key:str=Query('',max_length=64)):return await app.state.fleet.resolve(account_key).broker.symbols()


@app.get('/api/calendar',dependencies=[Depends(authenticated)])
async def economic_calendar(account_key:str=Query('',max_length=64)):
    await app.state.engine.calendar.refresh()
    return app.state.engine.calendar.status()


class ReconnectionInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    auto_resume:bool=True


@app.put('/api/reconnection',dependencies=[Depends(administrator)])
async def reconnection_save(data:ReconnectionInput,account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key)
    e.journal.save_integration('reconnection',data.model_dump())
    if not data.auto_resume:e.resume_plan=None;e.stop_generation+=1
    e.journal.log('Retomada após reconexão '+('ativada para entradas previamente autorizadas.' if data.auto_resume else 'desativada.'))
    return e.reconnection()


@app.put('/api/settings',dependencies=[Depends(administrator)])
async def settings(config:Settings):
    e=app.state.engine
    async with e.gate:
        if e.running or e.evaluating or e.journal.unresolved():raise ValueError('Pare o robô e aguarde contratos e avaliação antes de alterar limites.')

        for asset in e.operations.get():asset.config(config)
        e.journal.save_config(config);e.reset_analysis();e.journal.log(f'Limites da conta {e.broker.mode} atualizados.')
    return config


def strategy_idle(engine):
    for child in app.state.fleet.engines.values():
        if child is not engine and (child.running or child.evaluating or child.journal.unresolved()):
            raise ValueError("Pare as análises e aguarde os contratos das contas antes de alterar a biblioteca de estratégias.")
    if engine.running or engine.evaluating or engine.journal.unresolved():
        raise ValueError('Pare o robô e aguarde a liquidação/conferência e a avaliação histórica antes de alterar estratégias.')


@app.get('/api/ai',dependencies=[Depends(administrator)])
async def ai_config():return app.state.ai.public()


@app.put('/api/ai',dependencies=[Depends(administrator)])
async def ai_save(data:AIInput):
    e=app.state.engine
    async with e.gate:
        app.state.ai.save(data)
        e.journal.log('Configuração da IA atualizada no painel. Nenhuma consulta ou compra foi enviada ao salvar.')
    return app.state.ai.public()


@app.post('/api/ai/test',dependencies=[Depends(administrator)])
async def ai_test(data:AIInput):
    return await app.state.ai.test(data)


@app.post('/api/ai/preview',dependencies=[Depends(administrator)])
async def ai_preview(data:AIInput,account_key:str=Query(...,min_length=1,max_length=64),symbol:str=Query(...,min_length=1,max_length=40)):
    advisor=app.state.ai
    draft=advisor.resolve_config(data)
    if not draft['key_encrypted']:raise ValueError('Informe a chave do provedor escolhido antes de analisar candles reais.')
    advisor.check_budget(advisor.config())
    e=app.state.fleet.resolve(account_key)
    # Only the selected account's configured market; never connect/start/buy here.
    async with e.gate:
        asset=e.operations.asset(symbol)
        if not e.connected or not e.broker.authenticated:raise ValueError('Conecte esta conta em Multicontas antes de analisar candles reais.')
        try:
            async with asyncio.timeout(8):
                server_time=float(await e.broker.server_time())
                if not math.isfinite(server_time) or abs(server_time-time.time())>10:raise ValueError('Relógio fora de sincronia. Confira a conexão e o NTP antes de analisar.')
                cutoff=int(server_time)//60*60
                rows=closed_series(await e.broker.candles(asset.symbol),60,100,cutoff)
                reason=e.broker.health_reason()
                if reason:raise ValueError('Conexão indisponível para análise: '+reason)
                if not 0<=time.time()-cutoff<=70:raise ValueError('Os candles ficaram desatualizados durante a consulta. Tente novamente.')
        except BrokerError:raise ValueError('Não foi possível consultar candles válidos desta conta. Verifique a conexão em Multicontas.') from None
        except TimeoutError:raise ValueError('Consulta de candles excedeu o tempo. Nenhuma chamada de IA ou entrada foi enviada.') from None
        snapshot={'preview':True,'provider':getattr(e.broker,'provider','deriv'),'symbol':asset.symbol,
            'timeframe_seconds':60,'expiry_minutes':asset.duration_minutes,'closed_at':cutoff,
            'note':'Prévia manual de análise de candles fechados, sem autorização para executar ordens. Volume não é fornecido neste payload; não o presuma.',
            'columns':['epoch','open','high','low','close'],
            'candles':[[c.epoch,c.open,c.high,c.low,c.close] for c in rows]}
    return await app.state.ai.test(data,market=snapshot)


@app.get('/api/operations',dependencies=[Depends(authenticated)])
async def operation_plan(account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key)
    return dict(mode=e.broker.mode,account=e.broker.account,assets=e.operation_rows())

@app.put('/api/operations')
async def save_operation_plan(data:OperationPlan,mode:Literal['demo','real']=Query(...),account:str=Query('',max_length=80),user=Depends(administrator),account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key)
    async with e.gate:
        strategy_idle(e)
        if mode!=e.broker.mode or account!=e.broker.account:raise ValueError('A conta mudou. Recarregue antes de salvar.')
        e.operations.save(data);e.reset_analysis();e.journal.log(f"Plano de {len(data.assets)} pares em {mode} salvo por {user['username']}. Robô parado.")
    return await operation_plan(account_key)

class CycleRestartInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    confirm_real:bool=False


def check_operation_context(e,mode,account):
    if mode!=e.broker.mode or account!=e.broker.account:raise ValueError('A conta mudou. Recarregue as operações.')


def asset_editable(e,symbol):
    if e.evaluating or e.journal.exposure()['uncertain']:
        raise ValueError('Aguarde a avaliação e confira compras incertas antes de alterar pares.')
    if any(a.symbol==symbol for a in e.operations.get()) and e.is_active(symbol):raise ValueError('Pare a análise deste par antes de editar ou remover. Os demais podem continuar.')
    if any(r['symbol']==symbol for r in e.journal.unresolved()):
        raise ValueError('Aguarde a liquidação/conferência do contrato deste par antes de editar ou remover.')


@app.post('/api/operations/asset',status_code=201)
async def add_operation(data:AssetOperation,mode:Literal['demo','real']=Query(...),account:str=Query('',max_length=80),user=Depends(administrator),account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key)
    async with e.gate:
        check_operation_context(e,mode,account);asset_editable(e,data.symbol)
        assets=e.operations.get()
        if any(a.symbol.casefold()==data.symbol.casefold() for a in assets):raise ValueError('Este par já está cadastrado. Use Editar na lista.')
        if len(assets)>=MAX_ASSETS:raise ValueError(f'Limite de {MAX_ASSETS} moedas por conta. A capacidade de contratos é configurada separadamente.')
        e.operations.save(OperationPlan(assets=[*assets,data]));e.analysis.pop(data.symbol,None)
        # Adding a row never adds it to a currently running legacy start-all plan.
        if e.running and e.active_symbols is None:e.active_symbols={a.symbol for a in assets if a.enabled}
        e.journal.log(f'{data.symbol}: par cadastrado por {user["username"]}; análise permanece parada.')
    return await operation_plan(account_key)


@app.put('/api/operations/asset/{symbol}')
async def edit_operation(symbol:str,data:AssetOperation,mode:Literal['demo','real']=Query(...),account:str=Query('',max_length=80),user=Depends(administrator),account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key)
    async with e.gate:
        check_operation_context(e,mode,account);asset_editable(e,symbol);e.operations.asset(symbol)
        if data.symbol!=symbol:raise ValueError('O par não pode mudar ao editar. Cadastre outra moeda separadamente.')
        e.operations.save(OperationPlan(assets=[data if a.symbol==symbol else a for a in e.operations.get()]))
        e.analysis.pop(symbol,None);e.journal.log(f'{symbol}: configuração alterada por {user["username"]}; ciclo e histórico preservados.')
    return await operation_plan(account_key)


@app.delete('/api/operations/asset/{symbol}')
async def delete_operation(symbol:str,mode:Literal['demo','real']=Query(...),account:str=Query('',max_length=80),user=Depends(administrator),account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key)
    async with e.gate:
        check_operation_context(e,mode,account);asset_editable(e,symbol);e.operations.asset(symbol)
        e.operations.save(OperationPlan(assets=[a for a in e.operations.get() if a.symbol!=symbol]))
        e.analysis.pop(symbol,None);e.journal.log(f'{symbol}: removido do plano por {user["username"]}; histórico preservado.')
    return await operation_plan(account_key)


class BatchTarget(BaseModel):
    model_config=ConfigDict(extra='forbid')
    account_key:str=Field(max_length=64)
    mode:Literal['demo','real']
    account:str=Field(max_length=80)
    symbol:str=Field(pattern=r'^\w{2,30}$')

class OperationBatch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['start','stop','delete']
    targets:list[BatchTarget]=Field(min_length=1,max_length=2000)
    confirm_real:bool=False

@app.post('/api/operations/batch')
async def operation_batch(data:OperationBatch,user=Depends(authenticated)):
    if data.action=='delete' and user['role']!='admin':raise HTTPException(403,'Somente administradores podem remover operações.')
    results=[];groups={};seen=set()
    for target in data.targets:
        identity=(target.account_key,target.symbol)
        if identity in seen:continue
        seen.add(identity);item={**target.model_dump(),'ok':False};results.append(item)
        try:
            e=app.state.fleet.resolve(target.account_key);check_operation_context(e,target.mode,target.account);asset=e.operations.asset(target.symbol)
            if data.action=='delete':
                async with e.gate:
                    check_operation_context(e,target.mode,target.account);asset_editable(e,target.symbol)
                    e.operations.save(OperationPlan(assets=[a for a in e.operations.get() if a.symbol!=target.symbol]))
                    e.analysis.pop(target.symbol,None);e.journal.log(f'{target.symbol}: removido em lote por {user["username"]}; histórico preservado.')
                item.update(ok=True,status='deleted');continue
            if data.action=='stop':
                await e.stop_pair(target.symbol);item.update(ok=True,status='stopped');continue
            if target.mode=='real' and not data.confirm_real:raise ValueError('Confirme o início em conta real para as operações selecionadas.')
            if not asset.enabled:raise ValueError('Operação desabilitada; habilite no cadastro antes de iniciar.')
            if e.is_active(target.symbol):item.update(ok=True,status='already_running');continue
            if e.cycles.status(asset)['stopped']:raise ValueError('Ciclo encerrado pelos limites. Use Novo ciclo individualmente; início em lote não zera limites.')
            group=groups.setdefault(target.account_key,{'engine':e,'targets':[],'expected':{},'generation':e.stop_generation,'tokens':{}})
            group['targets'].append((target,item));group['expected'][asset.symbol]=asset.model_dump();group['tokens'][asset.symbol]=e.pair_stop_generation.get(asset.symbol,0)
        except (ValueError,BrokerError) as exc:item.update(status='failed',message=str(exc))
    for group in groups.values():
        e=group['engine'];targets=group['targets'];symbols=[t.symbol for t,_ in targets];first=targets[0][0]
        token=(group['generation'],sum(group['tokens'].values()))
        try:
            async with e.gate:
                check_operation_context(e,first.mode,first.account)
                if token!=(e.stop_generation,sum(e.pair_stop_generation.get(s,0) for s in symbols)):raise ValueError('Início em lote cancelado por uma parada mais recente.')
                if e.evaluating:raise ValueError('Aguarde a avaliação histórica desta conta.')
                if not e.connected:
                    await e.broker.open();e.reconnect_needed=False;e.last_heartbeat=0;e.contract_checks.clear();e.journal.currency=e.broker.currency;save_account_currency(e)
            await e.start(data.confirm_real,expected=(first.mode,first.account),symbols=symbols,stop_token=token,expected_assets=group['expected'])
            for target,item in targets:item.update(ok=e.is_active(target.symbol),status='started' if e.is_active(target.symbol) else 'failed',message='' if e.is_active(target.symbol) else 'Não iniciada; confira os limites e o estado do par.')
        except (ValueError,BrokerError) as exc:
            for _,item in targets:item.update(status='failed',message=str(exc))
        except Exception:
            for target,item in targets:
                try:await e.stop_pair(target.symbol)
                except Exception:pass
                item.update(status='failed',message='Falha ao concluir o início. Entradas destes pares foram interrompidas; confira a conta.')
    return {'ok':all(i['ok'] for i in results),'results':results,'succeeded':sum(i['ok'] for i in results),'failed':sum(not i['ok'] for i in results)}


@app.post('/api/operations/{symbol}/start')
async def start_operation(symbol:str,data:CycleRestartInput,mode:Literal['demo','real']=Query(...),account:str=Query('',max_length=80),user=Depends(authenticated),account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key);check_operation_context(e,mode,account)
    stop_token=(e.stop_generation,e.pair_stop_generation.get(symbol,0))
    if mode=='real' and not data.confirm_real:raise ValueError('Confirme explicitamente o início deste par em conta real.')
    # Connecting cannot place a trade. Recheck the expected account under the gate.
    async with e.gate:
        check_operation_context(e,mode,account)
        if e.evaluating:raise ValueError('Aguarde a avaliação histórica.')
        e.operations.asset(symbol)
        if not e.connected:
            await e.broker.open();e.reconnect_needed=False;e.last_heartbeat=0;e.contract_checks.clear()
            e.journal.currency=e.broker.currency;e.last_balance_at=time.time()
            save_account_currency(e)
    # start() owns the gate and verifies mode again via this outer expected context.
    await e.start(data.confirm_real,symbol,expected=(mode,account),stop_token=stop_token)
    return {'ok':True,'symbol':symbol}


@app.post('/api/operations/{symbol}/stop')
async def stop_operation(symbol:str,mode:Literal['demo','real']=Query(...),account:str=Query('',max_length=80),user=Depends(authenticated),account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key);check_operation_context(e,mode,account);await e.stop_pair(symbol)
    return {'ok':True,'symbol':symbol}


@app.post('/api/operations/{symbol}/pause')
async def pause_pair(symbol:str,mode:Literal['demo','real']=Query(...),account:str=Query('',max_length=80),user=Depends(authenticated),account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key)
    # Synchronous stop on the DB event loop: do not wait behind an in-flight proposal.
    # analyze_asset rechecks this durable stop immediately before reserving/sending buy.
    check_operation_context(e,mode,account);asset=e.operations.asset(symbol)
    result=e.cycles.stop(asset.symbol,'manual','Operação parada manualmente.')
    e.journal.log(f"{symbol} parado por {user['username']}; contratos continuam até a liquidação.")
    return result


@app.post('/api/operations/{symbol}/restart')
async def restart_pair(symbol:str,data:CycleRestartInput,mode:Literal['demo','real']=Query(...),account:str=Query('',max_length=80),user=Depends(administrator),account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key)
    async with e.gate:
        check_operation_context(e,mode,account)
        if e.evaluating or e.journal.exposure()['uncertain']:raise ValueError('Aguarde a avaliação e confira compras incertas antes de iniciar outro ciclo.')
        if mode=='real' and not data.confirm_real:raise ValueError('Confirme explicitamente o novo ciclo em conta real.')
        asset=e.operations.asset(symbol);asset.config(e.journal.config());result=e.cycles.restart(asset)
        e.analysis.pop(symbol,None)
        e.journal.log(f"Novo ciclo de {symbol} solicitado por {user['username']}. Motor {'ativo' if e.running else 'parado'}.")
    return result


@app.get('/api/limits',dependencies=[Depends(authenticated)])
async def operation_limits(account_key:str=Query('',max_length=64)):return LimitsInput.model_validate(app.state.fleet.resolve(account_key).journal.config().model_dump(include=set(LimitsInput.model_fields)))

@app.put('/api/limits')
async def save_operation_limits(data:LimitsInput,mode:Literal['demo','real']=Query(...),account:str=Query('',max_length=80),user=Depends(administrator),account_key:str=Query('',max_length=64)):
    e=app.state.fleet.resolve(account_key)
    async with e.gate:
        strategy_idle(e)
        if mode!=e.broker.mode or account!=e.broker.account:raise ValueError('A conta mudou. Recarregue antes de salvar.')
        values=e.journal.config().model_dump();values.update(data.model_dump())
        config=Settings.model_validate(values)
        for asset in e.operations.get():asset.config(config)
        e.journal.save_config(config);e.reset_analysis();e.journal.log(f"Capacidade de {mode} alterada por {user['username']}.")
    return data

@app.get('/api/strategies',dependencies=[Depends(administrator)])
async def strategy_list():
    e=app.state.engine
    return {'items':[{**item,'used_by':e.strategies.references(item['id'])} for item in e.strategies.list()],'mode':e.broker.mode}


class StrategyVisibilityInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    hidden:bool=Field(strict=True)


@app.put('/api/strategies/{strategy_id}/visibility')
async def strategy_visibility(strategy_id:str,data:StrategyVisibilityInput,user=Depends(administrator)):
    e=app.state.engine
    async with e.gate:
        item=e.strategies.set_hidden(strategy_id,data.hidden)
        e.journal.log(f'{item["name"]}: '+('oculta' if data.hidden else 'visível')+f' no seletor de novas operações por {user["username"]}. Vínculos e execução preservados.')
    return item


@app.get('/api/strategies/template',dependencies=[Depends(administrator)])
async def strategy_template(format:Literal['json','python']='json',example:Literal['default','sma_m15','crt_m1','crt_m1_sma20']='default'):
    if example!='default' and format!='python':raise ValueError('Este exemplo usa o formato Python.')
    name=(example+'.py') if example in ('crt_m1','crt_m1_sma20') else 'sma20_sma99_m15_ohlc.py' if example=='sma_m15' else ('estrategia_base.py' if format=='python' else 'estrategia_base.json')
    return FileResponse(ROOT/'strategy_examples'/name,filename=name,media_type='text/x-python' if format=='python' else 'application/json')


@app.get('/api/strategies/guide',dependencies=[Depends(administrator)])
async def strategy_guide(format:Literal['json','python']='json'):
    name='FORMATO_PYTHON.md' if format=='python' else 'FORMATO_ESTRATEGIA.md'
    return FileResponse(ROOT/'strategy_examples'/name,filename=name,media_type='text/markdown')


async def strategy_upload(file):
    suffix=Path(file.filename or '').suffix.lower()
    if suffix not in ('.json','.py'):raise ValueError('Envie .json BINA ou .py seguindo os arquivos base. Outros formatos precisam ser adaptados.')
    return await file.read(MAX_BYTES+1),'python' if suffix=='.py' else 'json'

@app.post('/api/strategies/validate',dependencies=[Depends(administrator)])
async def strategy_validate(file:UploadFile=File(...)):
    raw,kind=await strategy_upload(file)
    strategy=parse_strategy(raw,kind)
    return {'valid':True,'name':strategy.source['name'],'version':strategy.source['version'],'required_candles':strategy.required,'sha256':strategy.sha,'format':strategy.kind,'data_requirements':strategy.data_spec.public()}


@app.post('/api/strategies',status_code=201)
async def strategy_add(file:UploadFile=File(...),user=Depends(administrator)):
    raw,kind=await strategy_upload(file);e=app.state.engine
    async with e.gate:
        strategy_idle(e)
        item=e.strategies.add(raw,kind)
        e.journal.log(f"Estratégia {item['name']} v{item['version']} cadastrada por {user['username']}. Nenhuma seleção alterada.")
    return item


@app.get('/api/consensus',dependencies=[Depends(administrator)])
async def consensus_config():
    e=app.state.engine
    items=[{**i,'used_by':app.state.fleet.uses(i['id'])} for i in e.strategies.list() if i['format']=='consensus']
    return {**consensus_catalog(),'profiles':items}


@app.post('/api/consensus',status_code=201)
async def consensus_create(data:ConsensusInput,user=Depends(administrator)):
    e=app.state.engine
    async with e.gate:
        item=e.strategies.add(ConsensusStrategy(data).text.encode(),'consensus')
        e.journal.log('Perfil de consenso '+item['name']+' v'+item['version']+' criado por '+user['username']+'. Nenhuma operação iniciada.')
    return item


@app.put('/api/consensus/{strategy_id}')
async def consensus_edit(strategy_id:str,data:ConsensusInput,expected_sha256:str=Query(...,pattern=r'^[a-f0-9]{64}$'),user=Depends(administrator)):
    root=app.state.engine
    async with root.gate:
        current=root.strategies.get(strategy_id)
        if not isinstance(current,ConsensusStrategy):raise ValueError('Escolha um consenso.')
        if current.sha!=expected_sha256:raise ValueError('Perfil alterado em outra sessão. Reabra o editor.')
        affected=[]
        for engine in [root,*app.state.fleet.engines.values()]:
            targets=[a.symbol for a in engine.operations.get() if a.strategy_id==strategy_id] if not engine.suspended else []
            if targets and (engine.evaluating or (engine is not root and engine.gate.locked())):raise ValueError('Aguarde a avaliação/início da conta que usa este consenso.')
            if any(engine.is_active(symbol) or (engine.resume_plan and symbol in engine.resume_plan['assets']) for symbol in targets):raise ValueError('Pause os pares que usam este consenso antes de editar. Os demais podem continuar.')
            if engine.journal.db.execute("SELECT 1 FROM orders WHERE strategy_id=? AND status IN ('pending','open','uncertain') LIMIT 1",(strategy_id,)).fetchone():raise ValueError('Aguarde a liquidação/conferência dos contratos deste consenso.')
            affected.extend((engine,symbol) for symbol in targets)
        item=root.strategies.edit_consensus(strategy_id,data)
        for engine,symbol in affected:
            engine.analysis.pop(symbol,None);engine.pair_stop_generation[symbol]=engine.pair_stop_generation.get(symbol,0)+1
        root.journal.log('Consenso '+item['name']+' editado por '+user['username']+'; perfil e vínculos preservados. Revisão anterior arquivada.')
    return item


@app.get('/api/consensus/{strategy_id}',dependencies=[Depends(administrator)])
async def consensus_profile(strategy_id:str,include_metadata:bool=False):
    strategy=app.state.engine.strategies.get(strategy_id)
    if not isinstance(strategy,ConsensusStrategy):raise ValueError('Escolha um perfil de consenso.')
    return {'config':strategy.source,'sha256':strategy.sha} if include_metadata else strategy.source


@app.get('/api/consensus/{strategy_id}/statistics',dependencies=[Depends(administrator)])
async def consensus_statistics(strategy_id:str,account_key:str=Query(...,min_length=1,max_length=64)):
    e=app.state.fleet.resolve(account_key);strategy=e.strategies.get(strategy_id)
    if not isinstance(strategy,ConsensusStrategy):raise ValueError('Escolha um perfil de consenso.')
    return rule_statistics(e.journal,strategy_id,strategy.config.confidence_decay,sha256=strategy.sha)


@app.put('/api/strategies/selection/{mode}',dependencies=[Depends(administrator)])
async def old_strategy_selection(mode:Literal['demo','real']):raise HTTPException(410,'Escolha a estratégia de cada par em Operações. Não há mais estratégia padrão por modo.')

@app.get('/api/strategies/{strategy_id}/source',dependencies=[Depends(administrator)])
async def strategy_source(strategy_id:str):
    strategy=app.state.engine.strategies.get(strategy_id)
    if getattr(strategy,'kind','')=='ai':raise ValueError('A IA é configurada na página Inteligência artificial; não é um script JSON/Python para download.')
    if strategy is None:raise ValueError('A integrada está implementada em app/core.py. Baixe o arquivo base para criar uma versão própria.')
    return Response(strategy.text,media_type='text/x-python' if strategy.kind=='python' else 'application/json',headers={'Content-Disposition':'attachment; filename=estrategia.'+('py' if strategy.kind=='python' else 'json')})


@app.delete('/api/strategies/{strategy_id}')
async def strategy_remove(strategy_id:str,user=Depends(administrator)):
    e=app.state.engine
    async with e.gate:
        if app.state.fleet.uses(strategy_id):raise ValueError('Estratégia associada a uma operação. Remova a associação antes de excluir.')
        e.strategies.remove(strategy_id)
        e.journal.log(f"Estratégia {strategy_id} removida por {user['username']}. Ordens e relatórios preservados.")
    return {'ok':True}


class StartInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    confirm_real:bool=False


@app.post('/api/start',dependencies=[Depends(authenticated)])
async def start(data:StartInput=StartInput()):
    if app.state.fleet.started:raise ValueError('Use Iniciar na moeda e conta desejadas em Operações.')
    await app.state.engine.start(confirm_real=data.confirm_real);return {'running':True}


@app.post('/api/stop',dependencies=[Depends(authenticated)])
async def stop():
    for engine in [app.state.engine,*app.state.fleet.engines.values()]:await engine.stop()
    return {'running':False}


@app.get('/api/analytics',dependencies=[Depends(authenticated)])
async def analytics(days:int=Query(default=30,ge=1,le=365),account_key:str=Query('',max_length=64),display_counters:bool=False):
    journal=app.state.fleet.resolve(account_key).journal
    return {**journal.analytics(days,display_counters=display_counters),'counters_reset_at':reset_at(journal) if display_counters else None}


@app.get('/api/performance',dependencies=[Depends(authenticated)])
async def performance(account_key:str=Query(...,min_length=1,max_length=64),days:int=Query(30,ge=1,le=365),
                      min_trades:int=Query(20,ge=1,le=500),currency:str|None=Query(None,max_length=12,pattern=r'^[A-Z0-9]*$'),
                      strategy_id:str|None=Query(None,max_length=160),version:str|None=Query(None,max_length=100),sha256:str|None=Query(None,max_length=100)):
    values=(strategy_id,version,sha256)
    if any(v is not None for v in values) and not all(values):raise ValueError('Informe estratégia, versão e hash para consultar os detalhes.')
    e=app.state.fleet.resolve(account_key)
    result=await strategy_performance(e,days,min_trades,currency,detail=values if all(values) else None)
    if all(values) and not result['strategies']:raise HTTPException(404,'Esta versão não tem resultados ou vínculos no período e na moeda selecionados.')
    return dict(account_key=account_key,**result)


class PerformanceTarget(BaseModel):
    model_config=ConfigDict(extra='forbid')
    strategy_id:str=Field(min_length=1,max_length=160)
    version:str=Field(min_length=1,max_length=100)
    sha256:str=Field(min_length=1,max_length=100)
    symbols:list[str]|None=Field(None,min_length=1,max_length=100)


class PerformanceStop(BaseModel):
    model_config=ConfigDict(extra='forbid')
    account_key:str=Field(min_length=1,max_length=64)
    account:str=Field(min_length=1,max_length=80)
    mode:Literal['demo','real']
    currency:str=Field(min_length=1,max_length=12)
    targets:list[PerformanceTarget]=Field(min_length=1,max_length=2000)


@app.post('/api/performance/stop')
async def performance_stop(data:PerformanceStop,user=Depends(authenticated)):
    e=app.state.fleet.resolve(data.account_key);check_operation_context(e,data.mode,data.account)
    if data.currency!=e.journal.currency:raise ValueError('A moeda da conta mudou ou o relatório é de uma moeda histórica. Atualize o desempenho antes de pausar.')
    # Match current immutable identity synchronously before stop_pair invalidates
    # in-flight starts/resume generations. Never pause a newly edited profile.
    links,_=performance_bindings(e);symbols=set();unmatched=0;active=set()
    for target in data.targets:
        link=links.get(performance_identity(target.strategy_id,target.version,target.sha256))
        matches=[a for a in link['assets'] if target.symbols is None or a['symbol'] in target.symbols] if link else []
        if not matches:unmatched+=1
        for a in matches:
            symbols.add(a['symbol'])
            if a['active'] or a['resuming']:active.add(a['symbol'])
    for symbol in sorted(symbols):await e.stop_pair(symbol)
    if symbols:e.journal.log(f'Desempenho: {len(symbols)} pares pausados por {user["username"]}; contratos, ciclos e histórico preservados.')
    return dict(ok=True,matched=len(symbols),stopped=len(active),symbols=sorted(symbols),unmatched=unmatched,
                message=f'{len(symbols)} pares pausados. Contratos existentes continuam sendo acompanhados.' if symbols else 'Nenhum par usa atualmente as versões selecionadas. Atualize o relatório.')


@app.get('/api/orders',dependencies=[Depends(authenticated)])
async def orders(limit:int=Query(100,ge=1,le=200),offset:int=Query(0,ge=0),account_key:str=Query('',max_length=64)):
    return app.state.fleet.resolve(account_key).journal.history(limit,offset)


@app.post('/api/history/clear',dependencies=[Depends(administrator)])
async def clear_history(account_key:str=Query('',max_length=64),symbol:str|None=Query(None,max_length=30)):
    journal=app.state.fleet.resolve(account_key).journal
    count=journal.clear_visible_history(symbol)
    journal.log('Histórico exibido limpo'+(' de '+symbol if symbol else '')+'; registros financeiros e limites preservados.')
    return {'ok':True,'cleared':count,'history':journal.visible_pair_history(symbol) if symbol else None}


@app.post('/api/cleanup')
async def cleanup(data:CleanupInput,account_key:str=Query(...,min_length=1,max_length=64),mode:Literal['demo','real']=Query(...),
                  account:str=Query(...,min_length=1,max_length=80),currency:str=Query(...,max_length=12),user=Depends(administrator)):
    e=app.state.fleet.resolve(account_key);check_operation_context(e,mode,account)
    if currency!=e.journal.currency or currency!=(e.broker.currency or e.journal.currency):raise ValueError('A moeda da conta mudou. Atualize a tela antes de limpar.')
    if data.action=='history':
        count=e.journal.clear_visible_history(data.symbol)
        message='Histórico exibido limpo. Contadores e limites preservados.'
    elif data.action=='counters':
        count=reset_counters(e.journal,data.symbol)
        message='Contadores visuais zerados. Histórico, meta, perda máxima e martingale preservados.'
    else:
        if not data.symbol:raise ValueError('Selecione um par específico para reiniciar seu ciclo.')
        async with e.gate:
            check_operation_context(e,mode,account)
            if currency!=e.journal.currency or currency!=(e.broker.currency or e.journal.currency):raise ValueError('A moeda da conta mudou. Atualize a tela.')
            if e.evaluating or e.journal.exposure()['uncertain']:raise ValueError('Aguarde a avaliação e confira compras incertas antes de reiniciar um ciclo.')
            if e.is_active(data.symbol) or data.symbol in (e.resume_plan or {}).get('assets',{}):raise ValueError('Pause este par antes de reiniciar seu ciclo; a retomada automática também precisa estar cancelada.')
            asset=e.operations.asset(data.symbol);asset.config(e.journal.config())
            if data.expected_cycle_id!=e.cycles.current(data.symbol)['id']:raise ValueError('O ciclo mudou. Atualize a tela antes de reiniciar; nenhuma repetição foi aplicada.')
            if mode=='real' and not data.confirm_real:raise ValueError('Confirme explicitamente o reinício dos limites em conta real.')
            cycle=e.cycles.restart(asset);e.analysis.pop(data.symbol,None)
        count=1;message='Novo ciclo criado. Meta, perda máxima, contagem de entradas e sequência do martingale reiniciadas; par permanece parado.'
    e.journal.log(f'Limpeza {data.action} solicitada por {user["username"]}'+(' · '+data.symbol if data.symbol else ' · todos os pares da conta')+'.')
    return dict(ok=True,action=data.action,cleared=count,symbol=data.symbol,message=message,cycle=cycle if data.action=='cycle' else None)


@app.get('/api/history',dependencies=[Depends(authenticated)])
async def detailed_history(limit:int=Query(50,ge=1,le=200),offset:int=Query(0,ge=0),date_from:date|None=None,date_to:date|None=None,
    status:Literal['pending','open','uncertain','rejected','settled']|None=None,symbol:str|None=Query(None,max_length=30),account_key:str=Query('',max_length=64)):
    if date_to==date.max:raise ValueError('Escolha uma data final anterior ao ano 9999.')
    if date_from and date_to and date_to<date_from:raise ValueError('A data final deve ser igual ou posterior à inicial.')
    start=datetime.combine(date_from,datetime.min.time(),tzinfo=TZ).timestamp() if date_from else None
    end=datetime.combine(date_to+timedelta(days=1),datetime.min.time(),tzinfo=TZ).timestamp() if date_to else None
    journal=app.state.fleet.resolve(account_key).journal;filters=dict(start=start,end=end,status=status,symbol=symbol or None,visible_only=True)
    return dict(items=journal.history(limit,offset,**filters),total=journal.history(count_only=True,**filters),limit=limit,offset=offset,timezone='America/Bahia')


@app.get('/api/orders/{order_id}',dependencies=[Depends(authenticated)])
async def detailed_order(order_id:int=APIPath(...,ge=1,le=9223372036854775807),account_key:str=Query('',max_length=64)):
    engine=app.state.fleet.resolve(account_key);journal=engine.journal;scope,params=journal.scope()
    row=journal.db.execute('SELECT * FROM orders WHERE id=?'+scope,(order_id,*params)).fetchone()
    if not row:raise HTTPException(404,'Entrada não encontrada nesta conta.')
    result=dict(row)
    try:result['execution_details']=json.loads(result.get('execution_details') or '{}')
    except (ValueError,TypeError):result['execution_details']={}
    vote=journal.db.execute('SELECT details FROM consensus_votes WHERE order_id=?',(order_id,)).fetchone()
    result['consensus']=json.loads(vote['details']) if vote else None;result['timezone']='America/Bahia'
    result['timing']=countdown(result,contract_now(engine.broker)) if result['status'] in ('open','pending','uncertain') else None
    try:result['loss_review']=ensure_loss_review(journal,result)
    except Exception:
        with contextlib.suppress(Exception):journal.db.rollback()
        result['loss_review']={'status':'unavailable','summary':'Não foi possível concluir a revisão desta perda. O resultado financeiro permanece preservado.'}
    return result


@app.get('/api/orders/{order_id}/consensus',dependencies=[Depends(authenticated)])
async def consensus_order(order_id:int=APIPath(...,ge=1,le=9223372036854775807),account_key:str=Query('',max_length=64)):
    journal=app.state.fleet.resolve(account_key).journal;scope,params=journal.scope()
    row=journal.db.execute('SELECT o.id,o.strategy_name,o.strategy_version,o.strategy_sha256,v.details FROM orders o JOIN consensus_votes v ON v.order_id=o.id WHERE o.id=?'+scope,(order_id,*params)).fetchone()
    if not row:raise HTTPException(404,'Votos não encontrados para esta ordem e conta.')
    return dict(order_id=row['id'],strategy=row['strategy_name'],version=row['strategy_version'],sha256=row['strategy_sha256'],analysis=json.loads(row['details']))


@app.get('/api/export',dependencies=[Depends(authenticated)])
async def export(account_key:str=Query('',max_length=64)):
    stream=io.StringIO();fields=['id','created','account','mode','currency','symbol','direction','stake','status','profit','contract_id','settled','strategy_id','strategy_name','strategy_version','strategy_sha256','cycle_id']
    writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore');writer.writeheader()
    for row in app.state.fleet.resolve(account_key).journal.history(100000):writer.writerow(row)
    return Response('\ufeff'+stream.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=bina-operacoes.csv'})


@app.get('/api/telegram',dependencies=[Depends(administrator)])
async def telegram_config():return app.state.telegram.public()


@app.put('/api/telegram',dependencies=[Depends(administrator)])
async def telegram_save(data:TelegramInput):
    app.state.telegram.save(data);app.state.engine.journal.log('Preferências do Telegram atualizadas.');return app.state.telegram.public()


@app.post('/api/telegram/test',dependencies=[Depends(administrator)])
async def telegram_test():await app.state.telegram.test();return {'ok':True}


@app.post('/api/telegram/check',dependencies=[Depends(administrator)])
async def telegram_check():return await app.state.telegram.check()


@app.post('/api/backtest',dependencies=[Depends(authenticated)])
async def test(file:UploadFile=File(...),symbol:str=Form(...),payout:float=Form(0.8),account_key:str=Query('',max_length=64)):
    raw=await file.read(8_000_001)
    if len(raw)>8_000_000:raise ValueError('CSV excede 8 MB.')
    e=app.state.fleet.resolve(account_key)
    async with e.gate:
        strategy_idle(e)
        asset=e.operations.asset(symbol);config=asset.config(e.journal.config());mode=e.broker.mode;account=e.broker.account
        identifier=asset.strategy_id;custom=e.strategies.get(identifier)
        if getattr(custom,'kind','')=='ai':raise ValueError('A estratégia por IA não possui backtest CSV offline. Valide em demo; esta página não envia consultas pagas ao provedor.')
        metadata=e.strategies.metadata(identifier,config)
        e.evaluating=True
    try:
        try:rows=parse_csv(raw.decode('utf-8-sig'))
        except Exception:raise ValueError('CSV inválido. Use epoch,open,high,low,close; de 200 a 100.000 velas M1 contínuas. Volume opcional exige volume e volume_type (real/tick), sem valores negativos ou inválidos.') from None
        if len(rows)<metadata['required_candles']+config.duration_minutes:raise ValueError('CSV insuficiente para o histórico exigido pela estratégia selecionada.')
        decision=custom.signal if custom else None
        warmup=metadata['required_candles'];history_limit=500
        if custom and (getattr(custom,'kind','json') in ('python','consensus') or custom.data_spec.timeframe!=60):
            spec=custom.data_spec
            if getattr(custom,'kind','json') in ('python','consensus') and max(0,len(rows)-spec.minute_warmup)//(spec.timeframe//60)>2000:raise ValueError('Avaliações Python/consenso aceitam até 2.000 janelas do timeframe principal por arquivo.')
            if spec.volume!='none' and any(c.volume is None or c.volume_type is None or (spec.volume!='reported' and c.volume_type!=spec.volume) for c in rows):raise ValueError('O CSV não contém o volume declarado e exigido por esta estratégia. Informe volume e volume_type (real/tick).')
            warmup=spec.minute_warmup;history_limit=max(500,spec.minute_window)
            if len(rows)<=warmup+config.duration_minutes:raise ValueError('CSV M1 insuficiente para o histórico e timeframes exigidos por esta estratégia.')
            deadline=time.monotonic()+30
            def decision(history,settings):
                if time.monotonic()>deadline:raise ValueError('Avaliação do algoritmo excedeu 30 segundos. Reduza o arquivo ou simplifique o algoritmo.')
                if spec.legacy:return custom.signal(history,settings)
                cutoff=history[-1].epoch+60
                if cutoff%spec.timeframe:return None
                try:base,market=backtest_market(history,spec,cutoff)
                except MarketDataError as exc:
                    # Missing volume must be explicit, never silently remove a required filter.
                    if spec.volume!='none':raise
                    return None
                return custom.signal(base,settings,market) if getattr(custom,'kind','json')=='python' else custom.signal(base,settings)
        work=asyncio.create_task(asyncio.to_thread(backtest,rows,config,payout,decision,warmup,history_limit,asset.sizing if asset.martingale_enabled else None))
        try:report=await asyncio.shield(work)
        except asyncio.CancelledError:
            await work
            raise
        report.update(strategy=metadata['name'],strategy_info=metadata,symbol=asset.symbol,mode=mode,account=account)
        e.journal.db.execute('INSERT INTO reports(created,value) VALUES(?,?)',(time.time(),json.dumps(report)));e.journal.db.commit()
        return report
    finally:e.evaluating=False


def latest_report(journal):
    for row in journal.db.execute('SELECT value FROM reports ORDER BY id DESC'):
        data=json.loads(row['value'])
        if data.get('account')==journal.account and data.get('mode')==journal.mode:return data
    return None


@app.get('/api/report',dependencies=[Depends(authenticated)])
async def report(account_key:str=Query('',max_length=64)):
    data=latest_report(app.state.fleet.resolve(account_key).journal)
    if data is None:raise HTTPException(404,'Nenhuma avaliação realizada nesta conta.')
    return JSONResponse(data,headers={'Content-Disposition':'attachment; filename=avaliacao.json'})


app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
