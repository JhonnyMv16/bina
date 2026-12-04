NAME = 'CRT M1 — duas velas'
VERSION = '1.0.0'
DESCRIPTION = 'CRT: C1 com duas sombras; C2 varre uma extremidade e fecha dentro, com corpo de reversão; sinal na abertura C3. M1, vencimento sugerido 1 min. Rejeita varredura dupla. Sem reentrada forçada C4; martingale do painel vale no próximo sinal. Experimental, sem lucro comprovado.'
DATA_PROTOCOL = 2
MIN_CANDLES = 20
TIMEFRAME_SECONDS = 60
VOLUME_REQUIRED = 'none'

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
    return crt_direction(candles[-2], candles[-1])
