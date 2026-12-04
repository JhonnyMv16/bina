import socket
import unittest
from unittest.mock import AsyncMock,patch
from browser_agent.security import public_url,public_addresses,open_public_connection


def addr(ip):return (socket.AF_INET,socket.SOCK_STREAM,6,'',(ip,0))


class EgressTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_local_credentials_ports_and_schemes_are_blocked(self):
        for url in ['http://localhost/','http://metadata.google.internal/','file:///etc/passwd','data:text/html,test','https://user:pass@public.example/','https://public.example:18080/']:
            self.assertFalse(await public_url(url))
        for ip in ['127.0.0.1','10.0.0.1','192.168.1.1','169.254.169.254','::1','::ffff:127.0.0.1']:
            with patch('asyncio.BaseEventLoop.getaddrinfo',new=AsyncMock(return_value=[addr(ip)])):
                self.assertFalse(await public_url('https://broker.example/'))
    async def test_mixed_dns_is_rejected_and_numeric_validated_ip_is_pinned(self):
        with patch('asyncio.BaseEventLoop.getaddrinfo',new=AsyncMock(return_value=[addr('8.8.8.8'),addr('127.0.0.1')])):
            self.assertFalse(await public_addresses('broker.example'))
        connector=AsyncMock(return_value=('reader','writer'))
        with patch('asyncio.BaseEventLoop.getaddrinfo',new=AsyncMock(return_value=[addr('8.8.8.8')])),patch('asyncio.open_connection',new=connector):
            self.assertEqual(await open_public_connection('broker.example',443),('reader','writer'))
            connector.assert_awaited_once_with('8.8.8.8',443)
            self.assertTrue(await public_url('wss://broker.example/stream'))
    async def test_forbidden_target_never_opens_a_socket(self):
        with patch('asyncio.open_connection',new=AsyncMock()) as connect:
            with self.assertRaises(ValueError):await open_public_connection('public.example',18080)
            with patch('asyncio.BaseEventLoop.getaddrinfo',new=AsyncMock(return_value=[addr('127.0.0.1')])):
                with self.assertRaises(ValueError):await open_public_connection('rebind.example',443)
            connect.assert_not_awaited()
