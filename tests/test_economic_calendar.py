"""Calendar export parsing, currency scope, rate limit and persisted cache. No network."""
import json
import time
import unittest
from datetime import datetime,timezone
from unittest.mock import patch,AsyncMock
import httpx
from app.core import Journal
from app.economic_calendar import Calendar,PUBLIC_FEED
from test_robot import NOW

def rows():
    return [dict(title='USD scheduled event',country='USD',date=datetime.fromtimestamp(NOW,timezone.utc).isoformat(),impact='High',forecast='1%',previous='0%'),
            dict(title='JPY scheduled event',country='JPY',date=datetime.fromtimestamp(NOW+3600,timezone.utc).isoformat(),impact='Medium'),
            dict(title='Low impact excluded',country='EUR',date=datetime.fromtimestamp(NOW,timezone.utc).isoformat(),impact='Low')]

class ExportTests(unittest.IsolatedAsyncioTestCase):
    async def test_parsing_timezone_impact_and_pair_scope(self):
        c=Calendar(automatic=True);c.feed=c.parse_public(rows(),NOW)
        self.assertEqual(len(c.feed.events),2)
        self.assertIn('USD scheduled',c.reason('frxEURUSD',NOW))
        self.assertIsNone(c.reason('frxEURGBP',NOW));self.assertIsNone(c.reason('R_100',NOW))
        self.assertEqual(c.status()['source'],'Forex Factory · exportação semanal')
        self.assertIsNotNone(c.reason('frxEURUSD',NOW+21601))

    async def test_stale_week_naive_dates_and_unbounded_data_rejected(self):
        c=Calendar(automatic=True)
        for data in [[],{},[dict(rows()[0],date='2000-01-01T00:00:00+00:00')],[dict(rows()[0],date='2026-12-03T10:00:00')]]:
            with self.assertRaises((ValueError,TypeError,KeyError)):c.parse_public(data,NOW)
        monday=datetime(2026,11,30,15,tzinfo=timezone.utc).timestamp()
        with self.assertRaises(ValueError):c.parse_public([dict(rows()[0],date='2026-11-27T15:00:00+00:00')],monday)

    async def test_auto_download_is_cached_once_per_hour_and_persisted(self):
        j=Journal(':memory:');c=Calendar(automatic=True,journal=j);calls=[]
        def handler(request):calls.append(request);return httpx.Response(200,json=rows())
        real=httpx.AsyncClient
        with patch('app.economic_calendar.time.time',return_value=NOW),patch('app.economic_calendar.httpx.AsyncClient',side_effect=lambda **kwargs:real(transport=httpx.MockTransport(handler),**kwargs)):
            await c.refresh();await c.refresh();restored=Calendar(automatic=True,journal=j);await restored.refresh()
        self.assertEqual(len(calls),1);self.assertEqual(str(calls[0].url),PUBLIC_FEED)
        self.assertEqual(len(restored.feed.events),2);self.assertEqual(restored.error,'');j.db.close()

    async def test_failure_is_visible_and_blocks_filter_without_hammering_source(self):
        c=Calendar(automatic=True);real=httpx.AsyncClient;count=[]
        def handler(r):count.append(1);return httpx.Response(429)
        with patch('app.economic_calendar.time.time',return_value=NOW),patch('app.economic_calendar.httpx.AsyncClient',side_effect=lambda **kwargs:real(transport=httpx.MockTransport(handler),**kwargs)):
            await c.refresh();await c.refresh();self.assertTrue(c.status()['error'])
        self.assertEqual(len(count),1);self.assertIsNotNone(c.reason('frxEURUSD',NOW));self.assertEqual(c.status()['items'],[])

    async def test_custom_source_keeps_legacy_broadcast_and_freshness_rules(self):
        c=Calendar('https://example.test/calendar');c.feed=c.parse_public(rows(),NOW)
        from app.economic_calendar import Feed,Event
        c.feed=Feed(updated_at=NOW,events=[Event(title='Custom scoped event',at=NOW,symbols=['R_100'])])
        self.assertIn('Custom',c.reason('R_100',NOW));self.assertIsNone(c.reason('frxEURUSD',NOW))
        self.assertFalse(c.automatic)
