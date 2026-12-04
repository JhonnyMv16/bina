# Scripts de estratégia BINA v1

A base é **`app/strategy_examples/estrategia_base.json`**. No painel, abra **Biblioteca de estratégias → Baixar estrategia_base.json**. Copie esse arquivo, altere o nome, a versão, os indicadores e as regras, e envie o novo JSON na mesma página. A biblioteca é compartilhada pela instalação; somente administradores cadastram/removem scripts e associam versões aos pares em Operações.

Este guia descreve o formato JSON. Para algoritmos além desta gramática, use [`estrategia_base.py`](estrategia_base.py) e leia [`FORMATO_PYTHON.md`](FORMATO_PYTHON.md).

O arquivo é um programa declarativo de regras, interpretado por `app/strategies.py`. Não é Python, JavaScript, Pine Script, Lua ou XML da Deriv. Não existem imports, funções arbitrárias, loops, acesso à rede, banco, arquivos ou credenciais dentro do script. Converta estratégias de outras plataformas para o formato abaixo. Isso permite avaliar condições de entrada; não oferece programação de qualquer algoritmo arbitrário.

## Estrutura obrigatória

```json
{
  "schema_version": 1,
  "name": "Minha estratégia experimental",
  "version": "1.0.0",
  "description": "Descrição das regras e das limitações.",
  "timeframe_seconds": 60,
  "min_candles": 100,
  "indicators": {
    "media": {"type": "sma", "period": 20, "source": "close"}
  },
  "entry": {
    "call": {"left": {"series": "close", "offset": 0}, "op": "crosses_above", "right": {"series": "media", "offset": 0}},
    "put": {"left": {"series": "close", "offset": 0}, "op": "crosses_below", "right": {"series": "media", "offset": 0}}
  }
}
```

JSON não aceita comentários, vírgula final nem chaves repetidas. Arquivos devem ser UTF-8, com até 48.000 bytes. Campos não documentados são rejeitados. O nome tem 3–80 caracteres; a descrição, até 600; a versão, 1–32 letras/números/ponto/hífen/sublinhado. Nome e descrição são textos, nunca HTML executável.

## Velas e indicadores

Somente velas OHLC fechadas são disponibilizadas. A partir do BINA 3.7, `timeframe_seconds` pode ser 60, 120, 180, 300, 600, 900, 1800, 3600, 7200, 14400, 28800 ou 86400, conforme a fonte; arquivos antigos em 60 mantêm seu comportamento. `min_candles` aceita inteiros de 20 a 480. O histórico efetivo é o maior valor entre `min_candles` e `3 × maior período + 12`. A API usa o histórico nativo do timeframe selecionado; histórico insuficiente ou com lacunas bloqueia a análise.

Até 12 indicadores podem ser declarados. Os nomes começam por letra minúscula e contêm até 32 letras minúsculas/números/sublinhados. `open`, `high`, `low` e `close` são reservados às séries de preço.

Cada indicador declara exatamente `type`, `period` e `source`. Tipos: `ema`, `sma`, `rsi`. Período: inteiro de 2 a 150. Fonte: `open`, `high`, `low` ou `close`. Não há encadeamento de indicadores.

- EMA: fator `2 / (período + 1)`, inicializada no primeiro valor da janela usada.
- SMA: média aritmética móvel.
- RSI: média simples de ganhos/perdas dos últimos N movimentos; não é RSI de Wilder. Sem movimento retorna 50; somente ganhos, 100; somente perdas, 0.

A janela por decisão é fixa no histórico efetivo. Ela é igual no motor e no backtest para scripts importados. Os campos EMA rápida/lenta da linha do par em **Operações** afetam somente a estratégia integrada, não os períodos do JSON.

## Condições

Operandos são `{"series":"nome","offset":0}` ou `{"value":50}`. Séries podem ser preços ou indicadores declarados. `offset: 0` é a última vela fechada; 1 é a anterior, até 10. Não existem índices de velas futuras. Constantes são números finitos entre -1 bilhão e 1 bilhão; booleanos não são números neste formato.

| Operador | Condição |
|---|---|
| `gt` / `gte` | Esquerda maior / maior ou igual à direita |
| `lt` / `lte` | Esquerda menor / menor ou igual à direita |
| `eq` | Igualdade numérica exata |
| `crosses_above` | Esquerda era menor/igual à direita na vela anterior e agora é maior |
| `crosses_below` | Esquerda era maior/igual à direita na vela anterior e agora é menor |

Use `{"all":[condição, condição]}` para AND e `{"any":[condição, condição]}` para OR. Cada grupo aceita 1–12 condições, até 6 níveis e 80 nós no total das duas regras. Grupos vazios são rejeitados.

`entry.call` gera alta e `entry.put`, baixa. Se ambas forem verdadeiras, ou ambas falsas, **não há entrada**. Não há prioridade arbitrária entre sinais conflitantes.

## Cadastro, seleção e atualização

1. Valide o JSON em **Validar arquivo**. A validação verifica formato e regras, não rentabilidade.
2. Cadastre a versão. O sistema gera um identificador e SHA-256 do conteúdo normalizado e grava o JSON no SQLite, sem usar o nome do arquivo como caminho na VPS.
3. Abra **Operações** e associe a versão a um dos até 100 ativos por conta. Cada par tem seu próprio valor, vencimento e estratégia. Os planos de demo e real são separados; não há estratégia padrão por modo. Salvar o plano não inicia entradas.
4. Em **Avaliação histórica**, envie um CSV escolhendo o par cadastrado e a conta/modo desejado. O relatório registra nome, versão, ID e hash do script usado. O teste é uma aproximação OHLC e não comprova lucro.
5. Valide em demo antes de operar. Importar um script não autoriza início em real; a confirmação de início real permanece obrigatória.

Versões são imutáveis. Para mudar regras, edite o JSON e incremente `version`; um mesmo nome/versão não pode representar conteúdos diferentes. Ao atualizar, a configuração antiga é migrada uma única vez para uma linha de par explícita; configurações e histórico são preservados. O JSON base é um exemplo semelhante à integrada; seu período e janela são fixos no arquivo e não implicam equivalência exata com a integrada configurável.

É necessário motor parado, nenhuma compra pendente/aberta/incerta e nenhuma avaliação em andamento para cadastrar, selecionar ou remover versões. Uma versão associada a qualquer par em demo ou real não pode ser removida. Troque a associação ou remova o par antes; ordens e relatórios antigos mantêm os metadados mesmo depois da remoção de uma versão sem uso. O catálogo aceita até 100 scripts além da integrada.

## Limites que o script não altera

Valor, vencimento, ativo, perda diária, meta, sequência de perdas, número de entradas, cooldown, horários, calendário, saldo, pagamento mínimo e confirmação real continuam sob controle do servidor. O script só devolve CALL, PUT ou nenhum sinal. Não pode enviar compras, alterar credenciais, habilitar martingale ou contornar o diário que bloqueia reenvios de ordens incertas.

As operações gravam a identificação da estratégia antes de enviar a compra. Importações e mudanças de seleção são registradas no diário. Os arquivos e exemplos são experimentais; resultados de teste sintético não são comprovação de rentabilidade.

## Contexto para IAs

Ao gerar um script, leia este documento e `estrategia_base.json`. Gere somente JSON válido, mantendo `schema_version:1`, todas as chaves obrigatórias e apenas operadores/indicadores descritos. Não invente código Python, URLs de dados externos ou novos tipos de indicadores dentro do JSON. Se a estratégia precisar de algo fora da gramática, será necessária uma alteração validada em `app/strategies.py`, não apenas um upload.

Contextos de outros timeframes e requisitos de volume pertencem ao protocolo Python 2, documentado em docs/OHLCV.md; a gramática JSON não foi ampliada com filtros implícitos.


## Perfis de consenso (3.8)

O Motor de consenso exporta JSON próprio com engine=alexis-consensus, engine_revision=1.0.0 e origin_commit fixo. A Biblioteca reconhece esse discriminador e valida pelo schema específico em app/consensus.py, sem executar código. Não confunda com o schema_version=1 de indicadores acima: essa gramática continua igual. Crie/edite os perfis pelo site; regras, dados, versão e limitações estão em docs/CONSENSO.md.
