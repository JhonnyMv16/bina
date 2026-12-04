"""Authenticated gateway to the isolated manual browser, never used by Engine."""
from pathlib import Path
import time
import uuid
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from .brokers.catalog import BY_ID

SOCKET='/run/bina-browser/browser.sock'
SERVICE_ERRORS={
    'Feche um navegador antes de abrir outro. Limite de 2 sessões Chromium ativas nesta VPS.',
    'Navegador fechado. Abra novamente; nenhum comando foi repetido.',
    'Navegador inativo. Abra novamente para recuperar o perfil; o login pode precisar ser renovado.',
    'Não foi possível ler o navegador. Abra novamente; nenhum comando foi repetido.',
    'Imagem antiga. Atualize a visualização antes de controlar o navegador.',
    'Ação sem confirmação. Confira a tela antes de agir novamente; não há repetição automática.',
    'Tecla não permitida.', 'Posição fora da imagem.',
}


class BrowserStart(BaseModel):
    model_config=ConfigDict(extra='forbid')
    new_profile:bool=False
    mobile:bool=False
    profile_id:str|None=Field(default=None,pattern=r'^[a-f0-9]{32}$')


class BrowserInput(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    event_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    frame_id:int=Field(ge=1)
    kind:Literal['click','text','key','scroll']
    x:float=Field(default=0,ge=0,le=1280)
    y:float=Field(default=0,ge=0,le=800)
    text:str=Field(default='',max_length=4000)
    key:str=Field(default='',max_length=20)
    delta:int=Field(default=0,ge=-1500,le=1500)


class BrowserSessions:
    def __init__(self,journal):self.journal=journal

    def profiles(self):return self.journal.integration('browser_profiles',{})

    def profile(self,identifier):
        row=self.profiles().get(identifier)
        if not row:raise ValueError('Perfil de navegador não cadastrado.')
        return row

    async def call(self,method,path,body=None,timeout=12):
        try:
            transport=httpx.AsyncHTTPTransport(uds=SOCKET)
            async with httpx.AsyncClient(transport=transport,base_url='http://bina-browser',timeout=timeout) as client:
                response=await client.request(method,path,json=body)
        except (httpx.TransportError,OSError):
            raise HTTPException(503,'Navegador indisponível. Confira o serviço browser-agent com docker compose ps. As conexões de negociação continuam independentes.') from None
        if response.status_code!=200:
            # Only this local service's fixed error messages, never raw request bodies.
            messages={400:'Comando de navegador inválido.',409:'Navegador inativo, imagem antiga ou ação sem confirmação. Atualize a visualização; não repita uma entrada sem conferir a corretora.',503:'Chromium indisponível ou sem recursos. Confira o serviço browser-agent.'}
            try:detail=response.json().get('detail')
            except (ValueError,AttributeError):detail=None
            safe=detail if isinstance(detail,str) and detail in SERVICE_ERRORS else messages.get(response.status_code,'Serviço de navegador indisponível.')
            raise HTTPException(response.status_code if response.status_code in messages else 503,safe)
        return response

    async def health(self):
        try:
            result=(await self.call('GET','/health',timeout=1.5)).json()
            return {**result,'available':True}
        except HTTPException:return {'available':False,'active':None,'max_active':2,'manual_only':True}

    async def open(self,provider,data):
        if provider not in BY_ID:raise ValueError('Corretora não cadastrada.')
        profiles=self.profiles()
        identifier=next((k for k,p in profiles.items() if p['provider']==provider),None) if not data.new_profile else None
        if data.profile_id:
            row=self.profile(data.profile_id)
            if row['provider']!=provider or data.new_profile:raise ValueError('Perfil e corretora incompatíveis.')
            identifier=data.profile_id
        if not identifier:
            if len(profiles)>=20:raise ValueError('Limite de 20 perfis salvos. Reutilize um perfil existente.')
            identifier=uuid.uuid4().hex
            profiles[identifier]={'provider':provider,'created_at':time.time(),'label':BY_ID[provider]['name']+' · perfil '+str(1+sum(p['provider']==provider for p in profiles.values()))}
            self.journal.save_integration('browser_profiles',profiles)
        result=(await self.call('POST','/sessions/'+identifier,{'provider':provider,'mobile':data.mobile},timeout=40)).json()
        return {**result,'id':identifier,'profile':profiles[identifier]}


def routes(administrator):
    router=APIRouter(dependencies=[Depends(administrator)])

    @router.post('/api/brokers/{provider}/browser')
    async def open_browser(provider:str,data:BrowserStart,request:Request):
        return await request.app.state.browser_sessions.open(provider,data)

    @router.get('/api/broker-browser/{identifier}/frame')
    async def frame(identifier:str,request:Request):
        manager=request.app.state.browser_sessions;manager.profile(identifier)
        result=await manager.call('GET','/sessions/'+identifier+'/frame')
        return Response(result.content,media_type='image/jpeg',headers={'X-Frame-Id':result.headers.get('X-Frame-Id','0'),'X-Browser-Origin':result.headers.get('X-Browser-Origin',''),'Cache-Control':'no-store'})

    @router.post('/api/broker-browser/{identifier}/input')
    async def control(identifier:str,data:BrowserInput,request:Request):
        manager=request.app.state.browser_sessions;manager.profile(identifier)
        return (await manager.call('POST','/sessions/'+identifier+'/input',data.model_dump())).json()

    @router.delete('/api/broker-browser/{identifier}')
    async def close(identifier:str,request:Request):
        manager=request.app.state.browser_sessions;manager.profile(identifier)
        return (await manager.call('DELETE','/sessions/'+identifier)).json()

    return router
