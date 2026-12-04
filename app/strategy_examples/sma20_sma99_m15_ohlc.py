"""Exemplo OHLC para BINA 3.7+. Não substitui a versão com filtro H1/volume."""
NAME = 'Exemplo SMA20/SMA99 M15 — sem filtro H1'
VERSION = '1.0.0'
DESCRIPTION = 'Exemplo de cruzamento SMA20/SMA99 em M15 fechado, com médias e sinais no gráfico. Não implementa confirmação H1/volume e não é a estratégia completa originalmente solicitada. Sem rentabilidade comprovada.'
DATA_PROTOCOL = 2
MIN_CANDLES = 100
TIMEFRAME_SECONDS = 900
PLOTS = [{'type': 'sma', 'period': 20}, {'type': 'sma', 'period': 99}]


def analyze(candles, parameters):
    if len(candles)<100:
        return None
    closes=[c['close'] for c in candles]
    old_fast=sum(closes[-21:-1])/20
    old_slow=sum(closes[-100:-1])/99
    fast=sum(closes[-20:])/20
    slow=sum(closes[-99:])/99
    if old_fast<=old_slow and fast>slow:
        return 'CALL'
    if old_fast>=old_slow and fast<slow:
        return 'PUT'
    return None
