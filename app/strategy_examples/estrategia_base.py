"""BINA Python v1. Executado no container strategy-runner; sem acesso à conta."""
NAME = 'Bollinger — exemplo Python'
VERSION = '1.0.0'
DESCRIPTION = 'Retorno para dentro das bandas de Bollinger. Exemplo experimental, sem rentabilidade comprovada.'
MIN_CANDLES = 60


def analyze(candles, parameters):
    """OHLC fechado em ordem; retorna CALL, PUT ou None. Biblioteca padrão Python disponível."""
    from statistics import mean, pstdev
    closes = [c['close'] for c in candles]
    period = 20
    previous = closes[-period-1:-1]
    current = closes[-period:]
    old_middle, middle = mean(previous), mean(current)
    old_deviation, deviation = pstdev(previous), pstdev(current)
    if closes[-2] < old_middle - 2 * old_deviation and closes[-1] >= middle - 2 * deviation:
        return 'CALL'
    if closes[-2] > old_middle + 2 * old_deviation and closes[-1] <= middle + 2 * deviation:
        return 'PUT'
    return None
