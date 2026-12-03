"""Public weekly calendar export, bounded/cached server-side; custom feed remains supported."""
import asyncio
import json
import time
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
import httpx
from pydantic import BaseModel, ConfigDict, Field

PUBLIC_FEED='https://nfs.faireconomy.media/ff_calendar_thisweek.json'

class Event(BaseModel):
    model_config=ConfigDict(extra='forbid')
    title:str=Field(min_length=1,max_length=160)
    at:int=Field(gt=0)
    symbols:list[str]=Field(default_factory=list,max_length=100)
    currency:str=Field(default='',max_length=8)
    impact:str=Field(default='',max_length=20)
    forecast:str=Field(default='',max_length=80)
    previous:str=Field(default='',max_length=80)

class Feed(BaseModel):
    model_config=ConfigDict(extra='forbid')
    updated_at:int=Field(gt=0)
    events:list[Event]=Field(max_length=5000)

class Calendar:
    def __init__(self,url='',*,automatic=False,journal=None):
        self.automatic=automatic and not url
        self.url=url or (PUBLIC_FEED if self.automatic else '')
        self.feed=None;self.last_try=0;self.error='';self.lock=asyncio.Lock();self.journal=journal
        self.interval=3600 if self.automatic else 60
        if journal:
            cached=journal.integration('economic_calendar_cache',{})
            if cached.get('url')==self.url:
                try:
                    self.last_try=float(cached.get('last_try',0));self.error=cached.get('error','')
                    if cached.get('feed'):self.feed=Feed.model_validate(cached['feed'])
                except (ValueError,TypeError):self.feed=None;self.last_try=0

    def parse_public(self,rows,now):
        if not isinstance(rows,list) or not rows or len(rows)>5000:raise ValueError('Formato inválido.')
        events=[];dates=[]
        for row in rows:
            at=datetime.fromisoformat(row['date'].replace('Z','+00:00'))
            if at.tzinfo is None:raise ValueError('Data sem fuso.')
            epoch=int(at.timestamp());dates.append(epoch)
            if row.get('impact') not in ('High','Medium'):continue
            currency=row['country']
            if currency not in ('USD','EUR','GBP','CHF','JPY','AUD','CAD','NZD','CNY'):continue
            events.append(Event(title=row['title'],at=epoch,currency=currency,impact=row['impact'],
                                forecast=str(row.get('forecast','')),previous=str(row.get('previous',''))))
        # The export is a Sunday-based week in New York. A Friday from the
        # previous week must not be relabelled as fresh data on Monday.
        local=datetime.fromtimestamp(now,ZoneInfo('America/New_York'))
        week_start=(local-timedelta(days=(local.weekday()+1)%7)).replace(hour=0,minute=0,second=0,microsecond=0)
        week_end=week_start+timedelta(days=7)
        if not dates or not any(week_start.timestamp()<=at<week_end.timestamp() for at in dates) or max(dates)-min(dates)>9*86400:
            raise ValueError('Semana desatualizada.')
        return Feed(updated_at=int(now),events=sorted(events,key=lambda e:e.at))

    async def refresh(self):
        async with self.lock:
            now=time.time()
            if self.last_try and now-self.last_try<self.interval:return
            self.last_try=now
            if not self.url:self.error='Fonte externa não configurada.';return
            if urlsplit(self.url).scheme!='https':self.error='A fonte deve usar HTTPS.';return
            try:
                async with httpx.AsyncClient(timeout=10,follow_redirects=False) as c:
                    async with c.stream('GET',self.url) as r:
                        r.raise_for_status();buf=b''
                        async for chunk in r.aiter_bytes():
                            buf+=chunk
                            if len(buf)>2_000_000:raise ValueError('Feed excede limite.')
                feed=self.parse_public(json.loads(buf),now) if self.automatic else Feed.model_validate_json(buf)
                if not -30<=now-feed.updated_at<=21600:raise ValueError('Feed desatualizado.')
                self.feed,self.error=feed,''
            except Exception:
                self.error='Calendário indisponível ou desatualizado. A fonte pode estar fora do ar ou limitar consultas; nova tentativa após o intervalo de cache.'
                if not self.automatic:self.feed=None
            if self.journal:
                self.journal.save_integration('economic_calendar_cache',dict(url=self.url,last_try=self.last_try,error=self.error,feed=self.feed.model_dump() if self.feed else None))

    def reason(self,symbol,now):
        if not self.feed or self.error or not -30<=now-self.feed.updated_at<=21600:
            return 'Filtro externo ativo, mas o calendário está indisponível ou desatualizado.'
        for event in self.feed.events:
            if event.currency:
                code=symbol.removeprefix('frx').upper()
                matches=symbol.startswith('frx') and len(code)==6 and (event.currency in (code[:3],code[3:]) or event.currency=='CNY' and 'CNH' in code)
            else:matches=not event.symbols or symbol in event.symbols
            if matches and abs(event.at-now)<=900:return 'Pausa por evento econômico: '+event.title
        return None

    def status(self):
        now=time.time();stale=bool(self.feed and not -30<=now-self.feed.updated_at<=21600)
        return dict(configured=bool(self.url),updated_at=self.feed.updated_at if self.feed else None,
            events=len(self.feed.events) if self.feed else 0,error=self.error or ('Calendário desatualizado.' if stale else ''),
            source='Forex Factory · exportação semanal' if self.automatic else 'Fonte HTTPS personalizada',
            source_url='https://www.forexfactory.com/calendar' if self.automatic else '',automatic=self.automatic,
            next_try=self.last_try+self.interval if self.last_try else None,
            items=[e.model_dump() for e in (self.feed.events if self.feed else [])],
            note='Eventos de impacto alto/médio; consulta a cada hora. Pausa 15 minutos antes/depois na moeda afetada. Não prevê direção nem fornece resultado publicado em tempo real.' if self.automatic else 'Pausa 15 minutos antes/depois. Não prevê direção de notícias.')
