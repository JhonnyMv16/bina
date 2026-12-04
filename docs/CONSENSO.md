# Motor de consenso — adaptação 1.0.0

O BINA 3.9 também oferece o modo Original. Leia [controles e compatibilidade](CONTROLES_3_9.md); as descrições matemáticas abaixo são da adaptação 1.0.0.

Integração adaptada de [alexisselorm/binary_options_bot](https://github.com/alexisselorm/binary_options_bot), commit `a3c79c4ef3e3a5381c1b9479f608ff21cab8d8a7`, sob licença MIT. Leia a [auditoria](AUDITORIA_BINARY_OPTIONS_BOT.md) e o [aviso de licença](../THIRD_PARTY_NOTICES.md).

## Usar pelo site

1. Abra **Motor de consenso → Novo perfil**.
2. Defina nome/versão, timeframe, quantidade de candles e mínimo de votos. O padrão adapta o caminho OHLC da origem: 2.000 candles, 18 regras sem volume, quatro votos e conflito em espera.
3. Marque as regras participantes. Ajustes de indicadores e zonas ficam recolhidos; não é preciso editar código ou `.env`.
4. Salve. O perfil entra na Biblioteca como uma versão imutável. Nenhum ativo ou entrada é iniciado.
5. Em **Operações**, cadastre/edite o ativo e escolha esse perfil. Configure conta, entrada fixa, vencimento, metas e limites ali. Salve e inicie explicitamente, primeiro em demo. Conta real mantém confirmação por ativo.
6. Abra os detalhes da moeda para conferir cada voto. Em **Histórico**, **Conferir votos** mostra o snapshot que foi persistido antes de comprar.
7. Em **Motor de consenso → Histórico das regras participantes**, escolha perfil e conta para conferir pontuações derivadas de liquidações reais registradas nessa instalação.

**Criar nova versão** carrega uma configuração existente e sugere incrementar o patch da versão. A versão anterior, suas associações e ordens não são reescritas. Criar uma nova versão imutável não exige parar outras análises. Trocar o perfil de um ativo exige pausá-lo e aguardar seu contrato. Consulta/configuração do rascunho não inicia nada. Para remover uma versão sem uso, use a Biblioteca.

O perfil é escolhido por ativo. Não existe uma seleção global que troque estratégias ou valores dos planos já salvos. Consenso técnico não usa API de IA e não gera consultas Groq/Gemini/OpenAI. Essas opções continuam disponíveis separadamente como Análise por IA.

## Decisão

Cada regra selecionada retorna CALL, PUT ou abstenção. Um voto não cria um contrato. O motor produz no máximo uma direção por fechamento/ativo, que ainda depende das guardas normais de saldo, ciclos, exposição, proposta, pagamento, parada, calendário e atraso.

O mínimo de votos precisa caber no número de regras selecionadas. Se ambos os lados atingirem o mínimo, **Aguardar** bloqueia a entrada; **Usar maioria** permite o lado com mais votos, mas empate sempre aguarda. Isso corrige a preferência automática por CALL da iteração da origem. A porcentagem opcional é `votos da direção / total de regras selecionadas × 100`, incluindo abstenções no denominador. 0% desliga esse filtro adicional.

Concordância de indicadores correlacionados não é uma probabilidade de acerto. Uma maioria pode perder. Um período sem entradas por falta de consenso não deve ser tratado como falha de conexão.

## Timeframes e dados

Timeframes suportados pelo contrato OHLCV do BINA, conforme o adaptador. Até 2.000 velas fechadas, alinhadas, ordenadas, recentes e contínuas. O mínimo de 250 aumenta quando os períodos configurados o exigem. Séries insuficientes, desatualizadas ou com lacunas bloqueiam a decisão; nunca são preenchidas artificialmente. Históricos longos podem ficar indisponíveis perto de interrupções de sessão. Se a janela não estiver disponível, reduza o histórico respeitando os períodos e avalie novamente em demo.

Expiração continua em minutos por operação, independente do timeframe. Uma versão M15 recebe candles M15, não 2.000 minutos fingindo ser candles M15. Sinais só são avaliados após fechamento; atraso superior à janela de 12 segundos continua descartado. Não há promessa de execução no milissegundo da abertura ou de 100 análises dentro da janela da API/VPS.

Duas regras exigem volume declarado: `harmonic_rsi_divergence` e `multi_confirm`. O adaptador Deriv Options atualmente instalado não fornece volume e recusa iniciar um perfil que as selecione. Não substitua por zeros, variação de preço, IA ou volume de outra corretora. Em CSV/fonte compatível, VWAP exige os candles desde 00:00 UTC daquele dia, volume positivo na soma e tipo uniforme. Se o início da sessão estiver ausente, essas regras se abstêm com motivo. As zonas harmônicas são preços absolutos, e devem ser ajustadas ao ativo; os valores da origem não são universais.

## Indicadores e diferenças explícitas

A adaptação usa biblioteca padrão, sem pandas_ta/TensorFlow/Torch no processo do servidor. Não importa código Python recebido por upload: arquivos Python continuam no runner isolado, enquanto o consenso é código confiável com parâmetros numéricos validados.

| Família | Implementação desta revisão |
|---|---|
| SMA/EMA | SMA por janela; EMA sem deslocamento, inicializada pela média da primeira janela válida |
| EMA de abertura | Inicializada no primeiro open, como o EWM de abertura da origem |
| RSI/ATR/ADX | Suavização Wilder com semente por média; RSI sem variação é 50 e força sem movimento é 0 |
| MACD | EMA rápida menos lenta, sinal EMA e histograma; regra macd_cross compara linhas atuais, como a função da origem |
| Bollinger | Desvio populacional (ddof=0); regras de reversão e rompimento têm polaridades opostas |
| Estocástico | %K de preço por máximas/mínimas, suavizado por SMA; não é StochRSI, apesar do nome da origem |
| Ichimoku | Somente Tenkan/Kijun presentes/passados; não utiliza spans projetados |
| Heikin Ashi | Recorrência open/close sobre toda janela validada, não candles fornecidos como “reais” pela corretora |
| PSAR | Suporta regimes de alta e baixa, corrigindo a consulta apenas da coluna de alta na origem |
| Reversões | Fórmulas explícitas de engolfo, martelo e estrela cadente, com razões de sombras ajustáveis; não afirma equivalência com TA-Lib/cdl_pattern |
| Keltner/squeeze | EMA de preço/range; condição corrente de bandas, RSI e variação do histograma, sem inventar uma memória de squeeze que a função original não tem |
| VWAP | Preço típico ponderado pelo volume, somente no dia UTC já observado; não usa o futuro ou volume presumido |

A biblioteca da origem tem inicializações, dependências opcionais, recortes/dropna e arredondamentos próprios. Por isso, não há equivalência bit a bit nem promessa de reproduzir suas estatísticas. As diferenças são deliberadas e testadas; não são filtros escondidos.

## Histórico das regras

`consensus_votes` guarda o snapshot imutável associado à ordem: direção, regras, abstenções, participantes, quórum, timeframe, vela, revisão e hash. O insert dos votos e da intenção pertence à mesma transação SQLite, commitada antes de `buy`. Se falhar, não compra. Se a confirmação de compra se perder, a ordem segue incerta com snapshot e não é reenviada.

Somente regras concordantes na direção de uma entrada efetivamente registrada participam da pontuação. A consulta considera até os últimos 1.000 contratos liquidados da conta/versão, em ordem de liquidação. Começa em 0,5 e adapta a fórmula da origem:

`novo = clamp(anterior + (resultado − anterior) × (1 − decaimento) × (1 + 0,1 × (participantes − 1)), 0, 1)`

Resultado é 1 para lucro e 0 para perda. Empates/devoluções são contados à parte e não mudam a pontuação. Rejeições, sinais sem compra, contratos pendentes e resultados de outra conta/versão não entram. A tela separa ganhos, perdas e empates; sem amostra, não apresenta uma taxa de acerto. A pontuação não ajusta direção, regras, stake ou limites automaticamente e não é uma probabilidade calibrada.

## API e persistência

- `GET /api/consensus`: catálogo, defaults, parâmetros e versões (admin).
- `POST /api/consensus`: cria versão validada e imutável (admin/CSRF e guardas).
- `GET /api/consensus/{id}`: configuração de uma versão (admin).
- `GET /api/consensus/{id}/statistics?account_key=...`: resultados por conta/versão (admin).
- `GET /api/orders/{id}/consensus?account_key=...`: votos de uma ordem no escopo da conta (autenticado).
- Exportação JSON pela Biblioteca e importação pela rota existente, com discriminador `engine: alexis-consensus`. JSON BINA v1 e Python continuam sem alterações de gramática/comportamento.

As configurações completas ficam na tabela `strategies`, kind=consensus, com engine_revision=1.0.0 e origin_commit fixos. IDs e SHA-256 são derivados do JSON canônico validado. O código dessa revisão não deve ser modificado silenciosamente para reinterpretar uma versão antiga: futura mudança matemática exige revisão explícita e estratégia de compatibilidade.

Não são armazenados scripts do programa externo, seu `env`, credenciais, arquivos de modelos ou histórico de desempenho como se fosse do usuário. A migração apenas cria a tabela de votos; preserva bancos, app.key, .env, usuários, contas, scripts, ciclos e ordens. Reiniciar mantém os motores parados.

## Avaliação histórica e limites

O CSV base continua M1. A avaliação usa a resolução do perfil e grupos completos, somente até cada fechamento. Expiração usa minutos e entrada aproximada na abertura M1 seguinte. Perfis com 2.000 velas M1 recebem a janela completa, não o recorte legado de 500. O limite é até 2.000 janelas além do aquecimento e 30 segundos para Python/consenso; arquivos permitidos podem exceder o tempo conforme as regras. O replay não incorpora a pontuação de trades reais como conhecimento do futuro.

Não replica custos, ticks, recusas, latência e pagamentos variáveis da corretora. Testes com contas simuladas e gráficos da interface não comprovam rentabilidade ou execução autenticada.

## Atualizar

Pause entradas e aguarde pendências. Na pasta do BINA:

```bash
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
```

Não há nova variável de ambiente, porta, dependência numérica ou credencial de corretora. Apache e 18080 permanecem. Não remova volumes. Crie um perfil e selecione-o explicitamente nos ativos; a atualização não altera planos existentes nem começa a negociar.
