NAME = 'CRT M1 — tendência SMA20'
VERSION = '1.0.0'
DESCRIPTION = 'Adaptação CRT M1: padrão de duas velas mais fechamento e inclinação da SMA20 a favor. Somente velas fechadas, sem ZigZag retrospectivo. Vencimento sugerido 1 min. Sem reentrada forçada C4; martingale do painel no próximo sinal. Filtro não comprova melhoria ou lucro.'
DATA_PROTOCOL = 2
MIN_CANDLES = 21
TIMEFRAME_SECONDS = 60
VOLUME_REQUIRED = 'none'
PLOTS = [{'type': 'sma', 'period': 20}]

# Reimplementation of the CRT rules described by u/MelonLord2283:
# https://www.reddit.com/r/binaryoptions/comments/1sk0lox/
# Only C1/C2 closed candles are used. The engine decides at C3 opening.
# Strict inside close; reject a candle sweeping both sides as ambiguous.
# Stake/expiry are controlled by BINA, not by this script.


def crt_direction(c1, c2):
    if c2['epoch'] - c1['epoch'] != 60:
        return None
    if not (c1['high'] > max(c1['open'], c1['close']) and
            c1['low'] < min(c1['open'], c1['close'])):
        return None
    if not c1['low'] < c2['close'] < c1['high']:
        return None
    above = c2['high'] > c1['high']
    below = c2['low'] < c1['low']
    if above and below:
        return None
    if c1['close'] > c1['open'] and above and c2['close'] < c2['open']:
        return 'PUT'
    if c1['close'] < c1['open'] and below and c2['close'] > c2['open']:
        return 'CALL'
    return None


def analyze(candles, parameters):
    if len(candles) < MIN_CANDLES:
        return None
    direction = crt_direction(candles[-2], candles[-1])
    closes = [c['close'] for c in candles]
    current = sum(closes[-20:]) / 20
    previous = sum(closes[-21:-1]) / 20
    if direction == 'CALL' and closes[-1] > current > previous:
        return 'CALL'
    if direction == 'PUT' and closes[-1] < current < previous:
        return 'PUT'
    return None
