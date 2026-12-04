# OHLC(V) e estratégias — BINA 3.7

O motor agora recebe o timeframe e os requisitos de histórico de cada estratégia. Scripts antigos continuam recebendo M1 no mesmo formato. Não há conversão automática de Pine/MQL ou promessa de executar qualquer algoritmo/linguagem: dados, dependências e recursos continuam sendo requisitos reais.

## O que muda

- Python com `DATA_PROTOCOL = 2`: M1, M2, M3, M5, M10, M15, M30, H1, H2, H4, H8 e D1, conforme a corretora.
- Até 2.000 velas fechadas principais, até três contextos maiores e 4.000 velas somadas. Não são 2.000 minutos quando o timeframe é M15: são 2.000 velas M15.
- JSON aceita os mesmos timeframes nativos; sua gramática de indicadores/condições continua a mesma, sem contextos adicionais.
- Volume opcional com quantidade e tipo explícitos: `real` (quantidade negociada) ou `tick` (volume de ticks declarado pela fonte). Ausência é `None`, não zero. Os tipos não são intercambiáveis.
- As séries adicionais são consultadas com o mesmo limite temporal da decisão principal. No fechamento de M15 às 10:15, a confirmação H1 usa no máximo o H1 que terminou às 10:00; nunca o H1 ainda formando às 10:15.
- SMA/EMA declaradas em `PLOTS` e sinais observados aparecem no gráfico OHLC. Setas representam sinais, não confirmação de compra. Histórico financeiro continua registrando somente ordens e resultados reais do adaptador.

Não houve migração destrutiva de banco, reescrita de scripts ou alteração automática dos planos. Credenciais, limites, ciclos e ordens anteriores permanecem. Reiniciar continua deixando as entradas paradas. Cada ordem preserva o hash da versão da estratégia, que inclui seus requisitos declarados.

## Contrato Python v2

```python
NAME = 'Minha estratégia M15'
VERSION = '1.0.0'
DESCRIPTION = 'Descreva as regras e as fontes necessárias.'
DATA_PROTOCOL = 2
MIN_CANDLES = 100
TIMEFRAME_SECONDS = 900
CONTEXT_TIMEFRAMES = {3600: 2}
VOLUME_REQUIRED = 'real'
VOLUME_TIMEFRAMES = [3600]
PLOTS = [{'type': 'sma', 'period': 20}, {'type': 'sma', 'period': 99}]


def analyze(candles, parameters):
    # candles: exatamente a janela de M15 fechada exigida.
    # O motor já validou ordem, alinhamento, fechamento e recência.
    h1 = parameters['market']['contexts']['3600']
    # Implemente suas condições usando os dados disponíveis.
    return None
```

Esse trecho é um contrato de dados, não uma estratégia pronta nem confirmação de rentabilidade. Os metadados devem ser literais. `DATA_PROTOCOL` ausente significa legado, com M1 e histórico de 20–480 velas. Constantes próprias de scripts legados chamadas TIMEFRAME_SECONDS/PLOTS não são reinterpretadas; a mudança de semântica exige adesão explícita ao protocolo 2.

`MIN_CANDLES` no protocolo 2 aceita 20–2.000. `TIMEFRAME_SECONDS` seleciona um dos intervalos listados. `CONTEXT_TIMEFRAMES` mapeia segundos para quantidade de velas: cada intervalo deve ser maior e múltiplo do principal. São no máximo três séries.

`VOLUME_REQUIRED` aceita `none`, `real`, `tick` ou `reported` (aceita um tipo declarado pela fonte, sem misturar tipos na mesma série). `VOLUME_TIMEFRAMES` é opcional: quando ausente/vazio, a exigência vale para todas as séries; no exemplo, volume é necessário somente no H1. Um tipo não pode ser inferido apenas porque um JSON tem um campo chamado volume. A fonte deve documentar o significado, e o adaptador deve normalizá-lo explicitamente.

`PLOTS` aceita até quatro médias `sma`/`ema`, período de 2 até o histórico declarado, no máximo 500. São descrições estáticas, calculadas a partir de OHLC pelo motor; não executam Python no web nem inserem HTML retornado pelo script. Os sinais confirmados observados são mantidos em memória, até 120, e não são inventados retroativamente. Recarregar/reiniciar pode limpar essas marcações; o histórico financeiro é persistente.

A função mantém o retorno `CALL`, `PUT` ou `None`, sem poder enviar ordens, alterar limites ou acessar credenciais. `parameters['market']` inclui provider, símbolo, timeframe_seconds, closed_at, contexts e exigências de volume, sem ID de conta ou tokens. O runner continua isolado, sem rede, com CPU/memória/tempo limitados; pacote externo não instalado não é suportado automaticamente. A mensagem do runner informa sua capacidade; scripts que excedam um runner antigo exigem atualizar o serviço junto com o web.

## Origem e integridade

Na Deriv, o adaptador solicita histórico nativo pelo endpoint oficial `ticks_history`, com granularity correspondente e `end` limitado ao fechamento da decisão. Não agrega 32 candles M15 de uma janela M1 curta e não chama isso de SMA 99 válida. Histórico insuficiente, desordenado, duplicado, desalinhado, com lacunas ou antigo bloqueia o sinal. Não há preenchimento de buracos. Sessões de mercado com interrupções podem exigir nova janela contínua; o sistema não presume que um buraco corresponde a mercado fechado.

[Referência oficial dos timeframes](https://developers.deriv.com/docs/data/ticks-history/) e [limites](https://developers.deriv.com/docs/limits/). O orçamento conservador de dados/trading continua compartilhado por conta de usuário/app na instalação; histórico longo tem orçamento preventivo separado de 25/min, abaixo da referência de 30/min, além do orçamento geral. Isso não garante disponibilidade/capacidade de todos os símbolos, períodos ou históricos numa VPS.

**O feed de opções Deriv atualmente integrado fornece OHLC, sem volume real ou volume de ticks documentado no contrato usado.** O BINA declara essa ausência. Estratégia que exija volume é recusada antes de iniciar, com motivo na operação. Nem tamanho do candle, número de velas ou volume de outra corretora substituem o volume ausente. OTC só usa os dados do adaptador da própria corretora. Este trabalho não habilita execução CasaTrade nem remove sua limitação atual de integração.

A decisão é agendada no fechamento do timeframe principal; sinais atrasados continuam descartados após 12 segundos. Existe latência de rede/cálculo, portanto não é garantido executar no milissegundo exato da abertura. Proposta, saldo, exposição, meta/perda, parada, autorização e compra incerta continuam sendo conferidos. O mesmo sinal confirmado não é recalculado a cada minuto dentro de uma vela M15.

## CSV e avaliação histórica

O arquivo base de avaliação continua M1, ordenado, sem duplicações/lacunas, até 100 mil linhas e 8 MB:

```csv
epoch,open,high,low,close,volume,volume_type
1796304000,1.10,1.12,1.09,1.11,1234,tick
```

As duas últimas colunas são opcionais juntas. Quantidade zero é válida se a fonte a informar; vazio é ausência. Para uma estratégia que exija volume, o CSV precisa conter o tipo correto. O BINA não presume que o volume do CSV equivale ao da corretora.

O avaliador agrega somente grupos M1 completos: open do primeiro, high máximo, low mínimo, close do último; volume é somado apenas se todas as partes o informarem com o mesmo tipo. Não usa OHLC do fim do H1 para uma decisão que ocorreu antes. Expiração continua medida em minutos e é independente do timeframe da análise. A entrada é aproximada pela abertura M1 seguinte, sem custo/latência real.

Python tem limite de até 2.000 janelas de avaliação além do aquecimento e orçamento de 30 segundos; arquivos aceitos podem não concluir nesse tempo conforme o script. M15 com SMA 99 exige ao menos 100 velas M15 para comparar o cruzamento, equivalentes a 1.500 velas M1 completas, mais margem de alinhamento e avaliação. Um histórico diário longo pode ultrapassar a capacidade do CSV; não há promessa de backtest ilimitado.

## Exemplo para conferir o suporte M15

Na Biblioteca → Modelos e documentação, **Exemplo SMA M15 · sem H1** baixa `sma20_sma99_m15_ohlc.py`. Ele calcula SMA 20/SMA 99 no fechamento M15 e marca cruzamentos, sem SL/TP/RSI/MACD. É explicitamente uma variante **sem filtro H1/volume**, para testar o contrato OHLC; não substitui silenciosamente a estratégia completa pedida pelo usuário.

Para concluir a estratégia com confirmação de preço e volume, falta definir a regra matemática exata de “estar a favor” e escolher uma fonte que realmente forneça o volume exigido. Não foi ativado um filtro arbitrário ou ignorado um requisito em silêncio.

## Atualizar

Na instalação existente, pause as entradas e aguarde as pendências. Preserve .env, data, app.key e volumes:

```bash
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
```

O web e o strategy-runner devem ser atualizados juntos. Apache e porta 18080 não mudam. Não use down -v.
