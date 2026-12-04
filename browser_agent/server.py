"""Human-controlled Chromium, isolated from trading credentials and the app DB.
No broker scraping, automated logins, signals or order clicks live here.
"""
import asyncio
from collections import deque
from contextlib import asynccontextmanager, suppress
import os
from pathlib import Path
import re
import time
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
from .security import public_url,EgressProxy

# Fixed starting pages; callers cannot turn this service into an arbitrary URL proxy.
SITES = {
    'casatrade':'https://casatrade.com/pt/', 'deriv':'https://deriv.com/',
    'iqoption':'https://iqoption.com/', 'quotex':'https://qxbroker.com/',
    'pocketoption':'https://pocketoption.com/', 'exnova':'https://exnova.com/pt/',
    'bullex':'https://www.bullex.com.br/', 'expertoption':'https://expertoption.com/',
    'binolla':'https://binolla.com/', 'olymptrade':'https://olymptrade.com/',
}
PROFILE_DIR = Path(os.getenv('BROWSER_PROFILE_DIR','/profiles'))
MAX_ACTIVE = 2
ID = re.compile(r'^[a-f0-9]{32}$')
KEYS = {'Enter','Tab','Backspace','Delete','Escape','ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Home','End','PageUp','PageDown','Control+A','Meta+A','Shift+Tab'}


class Start(BaseModel):
    model_config=ConfigDict(extra='forbid')
    provider:str
    mobile:bool=False


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    event_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    frame_id:int=Field(ge=1)
    kind:str=Field(pattern=r'^(click|text|key|scroll)$')
    x:float=Field(default=0,ge=0,le=1280)
    y:float=Field(default=0,ge=0,le=800)
    text:str=Field(default='',max_length=4000)
    key:str=Field(default='',max_length=20)
    delta:int=Field(default=0,ge=-1500,le=1500)




class Session:
    def __init__(self, context, provider):
        self.context=context;self.provider=provider;self.lock=asyncio.Lock()
        self.frames=0;self.last_frame=0;self.events=deque(maxlen=500)
        size=context.pages[0].viewport_size if context.pages else {'width':1280,'height':800}
        self.width,self.height=size['width'],size['height']
        self.last_used=time.monotonic()

    async def page(self):
        pages=[p for p in self.context.pages if not p.is_closed()]
        if not pages:raise HTTPException(409,'Navegador fechado. Abra novamente; nenhum comando foi repetido.')
        return pages[-1]


class Browsers:
    def __init__(self,playwright):self.playwright=playwright;self.sessions={};self.lock=asyncio.Lock()

    async def route(self,route):
        if await public_url(route.request.url): await route.continue_()
        else: await route.abort('blockedbyclient')

    async def websocket(self,route):
        if await public_url(route.url): await route.connect_to_server()
        else: await route.close()

    async def open(self,identifier,provider,mobile):
        async with self.lock:
            if identifier in self.sessions:
                existing=self.sessions[identifier]
                try:await existing.page();return existing
                except HTTPException:await self.close(identifier)
            if len(self.sessions)>=MAX_ACTIVE:raise HTTPException(409,'Feche um navegador antes de abrir outro. Limite de 2 sessões Chromium ativas nesta VPS.')
            folder=PROFILE_DIR/identifier;folder.mkdir(parents=True,mode=0o700,exist_ok=True);folder.chmod(0o700)
            context=await self.playwright.chromium.launch_persistent_context(str(folder),headless=True,
                viewport={'width':390 if mobile else 1280,'height':800},accept_downloads=False,
                service_workers='block',proxy={'server':'http://127.0.0.1:3128'},
                args=['--disable-dev-shm-usage','--proxy-bypass-list=<-loopback>','--disable-quic','--force-webrtc-ip-handling-policy=disable_non_proxied_udp'])
            try:
                await context.route('**/*',self.route)
                await context.route_web_socket('**/*',self.websocket)
                context.set_default_timeout(7000)
                async def limit_pages(page):
                    if len(context.pages)>4:await page.close()
                context.on('page',limit_pages)
                page=context.pages[0] if context.pages else await context.new_page()
                session=Session(context,provider);self.sessions[identifier]=session
                # Navigate only to a fixed official entry; redirects still pass the public-address guard.
                try:await page.goto(SITES[provider],wait_until='domcontentloaded',timeout=20000)
                except Exception:pass  # render the actual browser/error state, never a fake logged-in page
                return session
            except BaseException:
                self.sessions.pop(identifier,None)
                await context.close();raise

    async def close(self,identifier):
        session=self.sessions.pop(identifier,None)
        if session:
            with suppress(Exception):await session.context.close()

    async def reap(self):
        while True:
            await asyncio.sleep(60)
            for identifier,session in list(self.sessions.items()):
                if time.monotonic()-session.last_used>1800:await self.close(identifier)


@asynccontextmanager
async def lifespan(app):
    PROFILE_DIR.mkdir(parents=True,mode=0o700,exist_ok=True)
    os.umask(0o077)
    proxy=EgressProxy();await proxy.start()
    async with async_playwright() as p:
        app.state.browsers=Browsers(p);task=asyncio.create_task(app.state.browsers.reap())
        try:yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):await task
            for identifier in list(app.state.browsers.sessions):await app.state.browsers.close(identifier)
            await proxy.close()


app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)


def valid(identifier):
    if not ID.fullmatch(identifier):raise HTTPException(404,'Sessão inexistente.')


def session(identifier):
    valid(identifier);s=app.state.browsers.sessions.get(identifier)
    if not s:raise HTTPException(409,'Navegador inativo. Abra novamente para recuperar o perfil; o login pode precisar ser renovado.')
    s.last_used=time.monotonic();return s


@app.get('/health')
async def health():return {'ok':True,'manual_only':True,'active':len(app.state.browsers.sessions),'max_active':MAX_ACTIVE}


@app.post('/sessions/{identifier}')
async def start(identifier:str,data:Start):
    valid(identifier)
    if data.provider not in SITES:raise HTTPException(400,'Corretora não cadastrada.')
    try:s=await app.state.browsers.open(identifier,data.provider,data.mobile)
    except HTTPException:raise
    except Exception:raise HTTPException(503,'Chromium indisponível. Verifique recursos do serviço browser-agent.') from None
    return {'ok':True,'manual_only':True,'width':s.width,'height':s.height}


@app.get('/sessions/{identifier}/frame')
async def frame(identifier:str):
    s=session(identifier)
    try:
        async with s.lock:
            page=await s.page();body=await page.screenshot(type='jpeg',quality=65,timeout=7000)
            s.frames+=1;s.last_frame=time.monotonic()
            parsed=urlsplit(page.url)
            origin=parsed.scheme+'://'+parsed.hostname if parsed.scheme in ('https','http') and parsed.hostname else 'about:blank'
            return Response(body,media_type='image/jpeg',headers={'Cache-Control':'no-store','X-Frame-Id':str(s.frames),'X-Browser-Origin':origin})
    except HTTPException:raise
    except Exception:raise HTTPException(409,'Não foi possível ler o navegador. Abra novamente; nenhum comando foi repetido.') from None


@app.post('/sessions/{identifier}/input')
async def control(identifier:str,data:Input):
    s=session(identifier)
    async with s.lock:
        if data.event_id in s.events:return {'ok':True,'duplicate_ignored':True}
        if time.monotonic()-s.last_frame>15 or not max(1,s.frames-4)<=data.frame_id<=s.frames:
            raise HTTPException(409,'Imagem antiga. Atualize a visualização antes de controlar o navegador.')
        if data.kind=='key' and data.key not in KEYS:raise HTTPException(400,'Tecla não permitida.')
        if data.kind=='click' and (data.x>s.width or data.y>s.height):raise HTTPException(400,'Posição fora da imagem.')
        s.events.append(data.event_id)  # never replay an uncertain human action
        try:
            page=await s.page()
            if data.kind=='click':await page.mouse.click(data.x,data.y)
            elif data.kind=='text':await page.keyboard.insert_text(data.text)
            elif data.kind=='key':await page.keyboard.press(data.key)
            else:await page.mouse.wheel(0,data.delta)
        except HTTPException:raise
        except Exception:raise HTTPException(409,'Ação sem confirmação. Confira a tela antes de agir novamente; não há repetição automática.') from None
    return {'ok':True}


@app.delete('/sessions/{identifier}')
async def close(identifier:str):
    valid(identifier);await app.state.browsers.close(identifier)
    return {'ok':True,'profile_preserved':True}
