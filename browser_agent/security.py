"""Public-only, IP-pinned browser egress. No TLS interception or credentials logs."""
import asyncio
import ipaddress
import socket
from contextlib import suppress
from urllib.parse import urlsplit


async def public_addresses(host):
    host=host.lower().rstrip('.')
    if not host or host in ('localhost','metadata.google.internal') or host.endswith(('.localhost','.local','.internal')):return []
    try:
        rows=await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host,None,type=socket.SOCK_STREAM),3)
        ips=list(dict.fromkeys(row[4][0] for row in rows))
        return ips if ips and all(ipaddress.ip_address(ip).is_global for ip in ips) else []
    except (ValueError,OSError,TimeoutError):return []


async def public_url(url):
    try:
        p=urlsplit(url)
        return p.scheme in ('http','https','ws','wss') and not p.username and not p.password and p.port in (None,80,443) and bool(p.hostname) and bool(await public_addresses(p.hostname))
    except ValueError:return False


async def open_public_connection(host,port):
    if port not in (80,443):raise ValueError('Destination port blocked')
    ips=await public_addresses(host)
    if not ips:raise ValueError('Destination address blocked')
    # Pass the validated numeric address, so DNS cannot rebind between validation and connect.
    for ip in ips[:4]:
        try:return await asyncio.wait_for(asyncio.open_connection(ip,port),2)
        except (OSError,TimeoutError):continue
    raise OSError('Public destination unavailable')


class EgressProxy:
    def __init__(self):self.semaphore=asyncio.Semaphore(96);self.server=None
    async def start(self):
        self.server=await asyncio.start_server(self.handle,'127.0.0.1',3128,limit=32768)
    async def close(self):
        if self.server:self.server.close();await self.server.wait_closed()

    async def handle(self,reader,writer):
        upstream=None;tasks=[]
        try:
            async with self.semaphore:
                async with asyncio.timeout(10):header=await reader.readuntil(b'\r\n\r\n')
                if len(header)>32000:raise ValueError()
                line,*rest=header.split(b'\r\n');method,target,version=line.decode('ascii').split(' ')
                if method=='CONNECT':
                    p=urlsplit('//'+target);port=p.port or 443
                    if p.path or p.query or p.fragment or p.username or p.password:raise ValueError()
                    upstream,upwriter=await open_public_connection(p.hostname or '',port)
                    writer.write(b'HTTP/1.1 200 Connection Established\r\n\r\n');await writer.drain()
                else:
                    p=urlsplit(target)
                    if p.scheme not in ('http','ws') or p.username or p.password or p.fragment or not p.hostname:raise ValueError()
                    upstream,upwriter=await open_public_connection(p.hostname,p.port or 80)
                    path=p.path or '/'
                    if p.query:path+='?'+p.query
                    # HTTP target becomes origin-form. Keep payload uninspected; drop proxy credentials.
                    headers=[h for h in rest if h and h.split(b':',1)[0].lower() not in (b'proxy-authorization',b'proxy-connection')]
                    upwriter.write((method+' '+path+' '+version+'\r\n').encode()+b'\r\n'.join(headers)+b'\r\n\r\n');await upwriter.drain()
                async def pipe(source,destination):
                    while block:=await source.read(65536):destination.write(block);await destination.drain()
                tasks=[asyncio.create_task(pipe(reader,upwriter)),asyncio.create_task(pipe(upstream,writer))]
                await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
        except Exception:
            with suppress(Exception):writer.write(b'HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n');await writer.drain()
        finally:
            for task in tasks:task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError,Exception):await task
            if upstream is not None:
                with suppress(Exception):upwriter.close();await upwriter.wait_closed()
            writer.close()
            with suppress(Exception):await writer.wait_closed()
