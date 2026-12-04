# Auditoria e integração de binary_options_bot

Data: 04/12/2026. Origem: https://github.com/alexisselorm/binary_options_bot
Commit examinado: `a3c79c4ef3e3a5381c1b9479f608ff21cab8d8a7`.
Licença MIT preservada em [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Conclusão da análise

O projeto é um framework de pesquisa que também negocia na Deriv. O caminho ativo por regras usa um catálogo de 20 funções técnicas e uma votação; o executor chama `collect_rule_signals(..., min_agree=4)`. O README descreve três votos em alguns trechos, mas o código do executor usa quatro. O motor web do BINA recebeu uma adaptação desse núcleo, com perfil explícito por ativo, parâmetros pela interface, votos auditáveis e execução sob o diário e os limites existentes.

Não foi substituído o executor de compras do BINA pelo loop de terminal. Há diferenças relevantes que impedem tratar uma cópia direta como melhoria de estabilidade ou como comprovação de lucro.

| Área na origem | Evidência observada | Decisão na integração |
|---|---|---|
| Configuração | `utils/config.py` exige arquivo `env`, inclusive chaves/modelos não usados no caminho por regras | Configuração no site, banco e cofre existentes; nenhum novo segredo em `.env` |
| Conector | `broker/deriv.py` usa python-deriv-api, autorização por token e candles com `end=latest` | Preservar PAT/OAuth, transporte oficial, relógio, heartbeat, cotas e reconexão do BINA |
| Votação | Catálogo de 20 regras; a primeira direção com quórum vence, com CALL percorrido antes de PUT | Aguardar em conflito por padrão; maioria é opção explícita, empate sempre aguarda |
| Candles | Preparação ordena datas, mas o loop não exclui explicitamente o candle aberto | Exigir os fechados/as-of já validados pelo BINA; nenhum futuro no backtest |
| Volume | `add_indicators` cria coluna 0.0 quando a fonte não fornece volume | Proibido fabricar volume. Duas regras com VWAP exigem fonte real/tick declarada e início completo do dia UTC |
| Expiração/moeda | `expiry_sec=60` fixo no executor; proposta usa USD fixo | Expiração por ativo no site; moeda da conta autenticada |
| Compra | `execute_trade` tenta proposta+buy até três vezes após exceção | Não importar retry. Intenção e votos são persistidos antes do buy; confirmação perdida permanece incerta |
| Stake | `generate_signals` calcula cerca de 1% do saldo; há multiplicação martingale no executor | Entrada fixa e limites individuais existentes. Sem ativar martingale ou aumentar valores por perda |
| Resultados | CSV e confiança em JSON global | Ordens, ciclos e snapshots SQLite, separados por conta/provedor/versão |
| Pontuação | Atualização por resultado das regras participantes, com decaimento e fator de consenso | Fórmula retrospectiva disponível por conta/versão, sem alterar sinais/stake; empate não é perda |
| ML/RL | LSTM/XGBoost/PPO estão comentados/desativados no caminho principal | Não apresentar treino/inferência como funcional nem carregar modelos serializados |
| LLM alternativo | Código envia imagem ao OpenRouter com modelo/símbolo fixos e procura as palavras call/put na resposta livre | Manter Groq/Gemini/OpenAI já configuráveis, JSON validado e sem envio de credenciais de trading |
| MT4/MT5 | Ponte por arquivo e monitor em thread, desativável em configuração | Não conectar essa ponte automaticamente ao motor; ela não foi habilitada nesta revisão |
| Backtest | Indicadores pré-calculados, pagamento fixo, resultados apresentados no repositório e convenções de empate diferentes | Usar o replay causal e os relatórios existentes, sem copiar desempenho para a conta do usuário |

## Sobre “testado e aprovado”

A disponibilidade do código e de relatórios não demonstra rentabilidade na conta do usuário. O README contém resultados de backtest positivos e negativos; não houve reprodução autenticada desses resultados nesta auditoria. O arquivo `models/performance_metrics.txt` reporta accuracy 0.49 e AUC-ROC 0.5492 para um modelo/classificação. Esses números não são uma taxa de acerto comprovada de operações binárias nem uma validação de lucro.

Também não foram executados `main.py`, instalação das dependências, modelos, scripts de treino ou chamadas externas da origem. Foram lidos os módulos do conector, executor, catálogo técnico, votação, backtest, confiança, configuração, sinal externo, agente e requisitos. O código adaptado é confiável do servidor e interpreta somente configuração validada; não executa JSON como código.

## O que foi entregue no BINA

- Motor de consenso por perfil versionado, com as 20 famílias de regras do catálogo ativo.
- Perfil inicial com 18 regras OHLC, quatro votos e conflito em espera. As duas regras com VWAP ficam desmarcadas; volume não é presumido.
- Parâmetros de indicadores, períodos, quorum, porcentagem de concordância, conflito, histórico, timeframe e pontuação configuráveis na página Motor de consenso.
- Seleção explícita da versão por ativo em Operações, preservando scripts anteriores e IA.
- Votos e hash persistidos junto da intenção, antes da compra. Visualização em Operações e Histórico.
- Pontuação retrospectiva por regra na conta/versão escolhida, derivada de contratos liquidados e sem mudar entradas automaticamente.
- Exportação/importação JSON, avaliação CSV M1/native-timeframe e snapshots imutáveis.
- Nenhuma migração destrutiva, troca automática de planos, aumento de limite, início ou ordem real.

A lista de adaptações matemáticas e os passos de uso ficam em [CONSENSO.md](CONSENSO.md). Esta é uma adaptação auditada do núcleo de análise, não a execução integral do programa externo com um site por cima. Não se declara equivalência bit a bit, aprovação financeira ou lucro.
