"""Real Chromium against an intercepted fixture. No broker login or network."""
import asyncio
from pathlib import Path
import tempfile
from unittest.mock import patch
from websockets.asyncio.server import serve
from . import security
from playwright.async_api import async_playwright
from . import server

HTML='''<!doctype html><html><body><form onsubmit="event.preventDefault();localStorage.setItem('count',String(Number(localStorage.getItem('count')||0)+1));document.cookie='fixture_session=kept;Max-Age=3600;Secure;SameSite=Strict';document.cookie='fixture_ephemeral=active;Secure;SameSite=Strict';document.getElementById('state').textContent=localStorage.getItem('count')"><input id="text"><button>Salvar exemplo</button></form><p id="state"></p><script>document.getElementById('state').textContent=localStorage.getItem('count')||'0'</script></body></html>'''


async def main():
    with tempfile.TemporaryDirectory() as d:
        server.PROFILE_DIR=Path(d);server.SITES['casatrade']='https://broker-fixture.invalid/'
        async with async_playwright() as p:
            browsers=server.Browsers(p);server.app.state.browsers=browsers
            async def fixture(route):
                if route.request.url in ('https://broker-fixture.invalid/','http://broker-fixture.invalid/'):await route.fulfill(status=200,content_type='text/html',body=HTML)
                else:await route.abort()
            browsers.route=fixture
            identifier='a'*32
            try:
                result=await server.start(identifier,server.Start(provider='casatrade'))
                assert result['manual_only'] and result['width']==1280
                s=browsers.sessions[identifier];page=await s.page()
                frame=await server.frame(identifier)
                assert frame.headers['x-browser-origin']=='https://broker-fixture.invalid'
                assert frame.media_type=='image/jpeg' and bytes(frame.body).startswith(b'\xff\xd8')
                box=await page.locator('#text').bounding_box()
                await server.control(identifier,server.Input(event_id='b'*32,frame_id=s.frames,kind='click',x=box['x']+10,y=box['y']+10))
                await server.control(identifier,server.Input(event_id='c'*32,frame_id=s.frames,kind='text',text='manual fixture'))
                assert await page.locator('#text').input_value()=='manual fixture'
                event=server.Input(event_id='d'*32,frame_id=s.frames,kind='key',key='Enter')
                await server.control(identifier,event);duplicate=await server.control(identifier,event)
                assert duplicate['duplicate_ignored'] and await page.locator('#state').text_content()=='1'
                await server.close(identifier)
                await server.start(identifier,server.Start(provider='casatrade'))
                page=await browsers.sessions[identifier].page()
                assert await page.locator('#state').text_content()=='1'
                assert any(c['name']=='fixture_session' and c['value']=='kept' for c in await browsers.sessions[identifier].context.cookies())
                assert not any(c['name']=='fixture_ephemeral' for c in await browsers.sessions[identifier].context.cookies())
                # A stale screenshot and unsupported key must never reach Playwright.
                await server.frame(identifier);session=browsers.sessions[identifier];session.last_frame=0
                try:await server.control(identifier,server.Input(event_id='e'*32,frame_id=session.frames,kind='key',key='Enter'))
                except server.HTTPException as exc:assert exc.status_code==409
                else:raise AssertionError('Stale image action accepted')
                # Real browser WebSocket goes through the real proxy to a local
                # fixture. Only the test connector maps this reserved hostname.
                async def echo(ws):
                    async for message in ws:await ws.send(message)
                async with serve(echo,'127.0.0.1',0) as websocket_server:
                    port=websocket_server.sockets[0].getsockname()[1]
                    async def fixture_connect(host,target_port):
                        assert host=='market-fixture.invalid' and target_port==80
                        return await asyncio.open_connection('127.0.0.1',port)
                    proxy=server.EgressProxy();await proxy.start()
                    try:
                        with patch.object(security,'open_public_connection',side_effect=fixture_connect):
                            await page.goto('http://broker-fixture.invalid/')
                            result=await page.evaluate("""() => new Promise((resolve,reject)=>{const ws=new WebSocket('ws://market-fixture.invalid/');ws.onopen=()=>ws.send('structured-fixture');ws.onmessage=e=>{ws.close();resolve(e.data)};ws.onerror=()=>reject(Error('fixture websocket failed'))})""")
                            assert result=='structured-fixture'
                    finally:await proxy.close()
                print('Chromium: native WebSocket through isolated proxy, real JPEG, manual input, duplicate suppression, persistent isolated profile and stale-frame guard verified; intercepted fixture only.')
            finally:
                for key in list(browsers.sessions):await browsers.close(key)


if __name__=='__main__':asyncio.run(main())
