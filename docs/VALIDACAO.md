# Validação BINA 3.5.1

Data: 04/12/2026.

A suíte Python contém 190 testes: 189 passaram localmente e todos os 190 passaram no CI Linux, incluindo a integração por socket Unix bloqueada neste executor local. Sintaxe JavaScript/bash e integridade dos arquivos verificadas. O workflow constrói os containers e testa o socket isolado.

Novos testes cobrem migração do plano antigo apenas para a conta correspondente, planos separados em duas contas do mesmo tipo, mesma moeda em demo e real com configurações diferentes, confirmação de dinheiro real, análise paralela, exposição isolada e bloqueio global por compra incerta. Tokens não retornam em APIs. Nova autorização de outra conta não substitui credenciais de um motor ativo.

O teste com 100 análises usa adaptador simulado: cada ativo consulta histórico uma vez por minuto, e a capacidade de cinco contratos/valor em aberto continua sendo respeitada. Isso não mede capacidade de uma VPS real, latência do provedor ou desempenho de 100 scripts Python/IA. O limitador preventivo não envia chamadas acima do orçamento local; sinais atrasados continuam descartados. Não existe promessa de análise/execução ilimitada.

Recusa de proposta é persistida com etapa e código sanitizado, sem criar ordem, perda financeira ou falha de conexão. Resposta perdida de buy permanece incerta, sem reenvio. Testes existentes continuam cobrindo registro antes da compra, liquidação parado, ciclos persistentes, metas/perdas, conta/modo/moeda, scripts isolados, OAuth/PKCE, usuários e Telegram.

Gemini simulado verifica endpoint/cabeçalho próprios, chave segregada de OpenAI, JSON estruturado, NONE e ausência de segredos em GET/payload de mercado. Prompt alterado durante consulta descarta sua resposta sem comprar. Salvar prompt é permitido durante análise e não chama o provedor. A cota gratuita depende do projeto Google; não foi feita chamada real, paga ou gratuita, nem comprovação financeira.

`tests/check_ui.cjs` usa Playwright com navegador real e APIs interceptadas, sem internet da corretora. Cobre as combinações de página/perfil em desktop e celular, cadastro em janela, conta por moeda, rascunho limpo, erro com preservação dos campos, início/parada, menus, OAuth, Telegram e edição do prompt. O CI passou em 23 combinações de página/perfil, verificando as larguras desktop e celular, e nos builds/execução dos dois containers. Capturas do dashboard e das operações geradas pelo navegador do CI, com dados simulados, também foram inspecionadas. O download local do Chromium foi bloqueado pelo executor; a verificação visual ocorreu pelas capturas do CI.

Nenhuma ordem ou mensagem real foi enviada. Não houve acesso à VPS, login OAuth real do usuário ou confirmação de ativação de sua conta real. Conta/produto, região, limites, latência e execução autenticada devem ser conferidos em demo na instalação final. A versão inicia parada e preserva .env, data/app.key, banco, usuários, scripts, histórico e ciclos. A porta 18080 e o bloco curto do Apache permanecem.

## Revisão 3.5.1

A suíte foi ampliada para 200 testes, incluindo diagnóstico da IA com OpenAI e Gemini simulados, rascunho sem persistência, IA desabilitada, separação de chaves, cota salva, contagem de falhas, cooldown persistente, lock, respostas inválidas, sanitização de HTTP/código/campo e permissões/CSRF. O teste de falha de IA confirma que apenas os pares de IA pausam, a estratégia comum pode entrar pelas guardas normais, e não ocorre retry pago. Um diagnóstico bem-sucedido não reinicia os pares.

O navegador com APIs interceptadas verifica cartões/busca/filtros da biblioteca, importação em janela, validação durante análise em outra conta, proteção contra importação enquanto ocupada, limpeza do arquivo após salvar e teste manual de IA com sucesso/falha sem salvar o rascunho. As 23 combinações de página/perfil continuam sendo exercitadas em desktop/celular. A tela Multicontas foi preservada. Os nomes novos dos limites mantêm as mesmas regras e valores financeiros.

O erro antigo informado pelo usuário não continha HTTP/código/campo, portanto não permite confirmar a causa exata retrospectivamente. A revisão amplia o diagnóstico e usa o formato padrão documentado do Gemini, mas não declara validação da chave/modelo particular do usuário. Não houve chamada real ao provedor nem operações autenticadas.

## Revisão 3.6 — transportes, catálogo e navegador manual

A revisão acrescenta testes de transporte e modularidade: leitor único/correlação e mensagens OHLC intercaladas, cache vencido/inválido, ressubscrição, fechamento com erro, timeout de compra incerta, heartbeat fora da quota, RTT/relógio, categoria OTP/reautorização, retomada somente de ativos autorizados, rate limit sem perda de autorização e bloqueio de proposta com conexão degradada. Uma falha de catálogo público não invalida o socket autenticado.

Novos testes isolam IDs financeiros idênticos em provedores diferentes, biblioteca comum e configuração própria, cota/falha independente de um adaptador de teste não publicado, registro real bloqueado sem evidências, catálogo sem adaptadores fictícios, perfis de navegador por provedor, admin/CSRF e desconexão recusada com análise/contrato pendente. Casos de segurança bloqueiam rede local/metadados, credenciais na URL e portas internas, rejeitam DNS misto e conferem conexão ao IP público validado.

A suíte local passou antes do envio ao CI (um caso de socket Unix permanece limitado pelo executor). O pipeline inclui o navegador nativo em todas as páginas/perfis, builds Docker, protocolo/socket do runner, socket do navegador e Chromium real com página interceptada. O teste Chromium verifica JPEG, entrada humana, deduplicação, cookie/localStorage persistente em perfil isolado, bloqueio de imagem antiga e WebSocket nativo passando pelo proxy isolado até uma fixture local. Nenhum desses dados é cotação/resultado de corretora real. Confira o resultado do commit na aba Actions.

Não houve login na CasaTrade ou nas outras corretoras, autorização externa nova, chamada real de IA, ordem demo/real, envio Telegram ou acesso à VPS. Portanto, não se declara validação financeira autenticada ponta a ponta nem resolução comprovada da queda específica da VPS. Deriv recebeu correções concretas de transporte/protocolo cobertas por regressões; autenticação/produtos/rede da instalação devem ser validados em demo. Somente Deriv executa automaticamente. As demais estão pesquisadas e com acesso manual, limitadas conforme docs/CORRETORAS.md.

robot.sqlite3, app.key, .env, contas, estratégias, ciclos e ordens Deriv são preservados sem reconstrução de tabelas. O navegador usa volumes adicionais, sem nova porta pública; o bloco curto Apache e 18080 permanecem. Falha de navegador não é dependência de startup do motor.

## Revisão 3.7 — OHLCV e multi-timeframe

Novas regressões cobrem protocolo legado sem reinterpretação de constantes próprias, timeframe nativo M15, H1 fechado/as-of, histórico insuficiente/duplicado/desalinhado/com lacunas, janela atrasada, volume ausente/real/tick/zero/negativo/inválido, escopo de volume só no H1, agregação CSV causal e preservação dos preços, metadados incompatíveis, payload acima de 480 velas no worker isolado e bloqueio por requisito não atendido. A intenção continua persistida antes da compra simulada e não há repetição por minuto dentro do M15.

A validação de interface inclui candles OHLC, duas médias, marcador de sinal e rótulo M15. Não se declara lucro, aumento comprovado de acertos, execução autenticada na Deriv/CasaTrade ou disponibilidade de volume onde a fonte não o fornece. O exemplo SMA20/SMA99 M15 está explicitamente rotulado sem H1 e não é a estratégia completa com confirmação de preço/volume ainda indefinida. Confira o resultado definitivo do commit na aba Actions.


## Revisão 3.7.1 — Groq e prévia de análise

Regressões com API Groq interceptada verificam o protocolo Chat Completions, chave em cabeçalho sem vazamento, modelo com slash, JSON Schema estrito, os 100 candles exatos, CALL/PUT/NONE, recusa/tool/saída incompleta/campos extras, erros sanitizados e ausência de retries. Chaves e hashes permanecem específicos por provedor; consulta de trading usa as guardas existentes e intenção persistida antes de compra simulada, sem duplicação.

Testes HTTP da prévia validam seleção explícita, admin/CSRF, candle aberto descartado, volume não presumido, histórico insuficiente/com lacunas/antigo, relógio, saúde da conexão e ausência de chamada à IA quando dados são inválidos. A prévia retorna motivo/evidências sem salvar, iniciar ou comprar e compartilha cooldown/cota. O navegador testa selecionar Groq, modelo/chave/link, diagnóstico e prévia com APIs interceptadas em desktop/celular.

Não houve acesso à VPS, chave Groq fornecida, consulta autenticada ao provedor, ordem ou Telegram real. Portanto, não se declara confirmação autenticada da análise na instalação do usuário nem rentabilidade. O painel permite completar essa conferência com a própria chave e dados da corretora, sem entradas. Confira a execução do commit em Actions.


## Revisão 3.8 — núcleo de consenso

Novos testes verificam o catálogo ativo de 20 regras e default OHLC sem volume fabricado, fórmulas em série aritmética de referência, direções, reversão/rompimento, quórum e conflitos, abstenções/% e dados insuficientes/inválidos. Configurações desconhecidas/incompatíveis são rejeitadas; export/import, revisão, SHA e reabertura preservam versões.

A execução simulada confirma que intenção/votos estão persistidos antes de buy, falha do snapshot faz rollback, confirmação perdida preserva uncertain sem retry, M15 recebe candles nativos, vencimento continua configurado pelo usuário e falha local não para outros pares. Scores isolam conta/versão e não contam empate como perda. Testes HTTP cobrem admin/CSRF, guardas de edição, ausência de início ao salvar, consulta de votos no escopo da conta, janela M1 de 2.000 e backtest M15 causal.

O navegador testa a página nova, regras/períodos/versionamento/aviso de volume, histórico sem amostra, ausência de chamadas de início e votos no Histórico; APIs e contas são interceptadas. Capturas são dados controlados de interface, não resultados financeiros. O CI mantém regressões anteriores, sintaxe, builds e serviços isolados. Consulte o resultado do commit em Actions.

Não foi executado o programa externo com credenciais, instalado seu conjunto de dependências, carregado modelo serializado, feito login/ordem demo/real, chamada de IA ou Telegram real. Não se declara reprodução de seus backtests, equivalência bit a bit com pandas_ta/TA-Lib, lucro ou melhoria comprovada de acertos. A auditoria registra limites e diferenças. A migração é aditiva e planos/credenciais/ciclos permanecem.


## Revisão 3.9.5 — disponibilidade no momento da entrada

Regressões novas cobrem fechamento durante análise, fechamento entre proposta e compra, catálogo com flag ausente/ativo removido, falha da consulta final, parada manual e expiração da janela durante essa consulta, um par fechado sem interromper outro aberto, compra única quando aberto, cache compartilhado sob concorrência e flags no seletor. Não há intenção, compra ou perda financeira quando a disponibilidade bloqueia. A fixture do protocolo Deriv informa explicitamente mercado aberto; ausência de flag tem teste próprio e bloqueia execução.

A interface verifica Polarium pesquisável e sem adaptador/botão de vincular conta, data de revisão própria e ativos fechados identificados no seletor, preservando as 27 combinações de página/perfil. O executor local tem um wrapper Chromium sem o binário; a verificação visual e de sockets ocorre no CI Linux, junto aos builds existentes. Confira o resultado do commit em Actions.

Polarium foi pesquisada em termos oficiais e no SDK público Quadcode. Foi acrescentado somente o acesso manual e a limitação técnica explícita; não há adaptador de execução publicado para ela. Não foram confirmados endpoints/brand ID/aplicativo aprovados nem realizada validação autenticada de dados, compra demo ou resultado. Nenhuma chamada de IA, mensagem Telegram ou ordem demo/real foi enviada. A troca para execução Polarium permanece indisponível até implementar e validar a cadeia completa; os dados e vínculos Deriv são preservados.


## Revisão 3.10.0 — desempenho por estratégia

Testes financeiros verificam lucro/ROI/acerto sem empates/fator de lucro/queda/sequências e valores reais de martingale, separação por SHA e ativo, período de liquidação na Bahia, ordens futuras, contas/modos/moedas distintas, legado sem moeda, histórico oculto, registros inválidos e pendências sem perda inventada. O GET usa snapshot somente leitura em thread separada; teste proíbe escrita nessa conexão. O POST de pausa valida contexto e hash atual, preserva contrato aberto/ciclo e outro par ativo e cancela a retomada selecionada. Autenticação, CSRF e parâmetros inválidos também são exercitados.

A interface inclui a nova página para admin e operador, agora 29 combinações de página/perfil em desktop/celular. Fixtures financeiras sintéticas geradas pelo agregador alimentam ranking, detalhes por moeda, seleção/limiar de prejuízo, pausa individual/em lote, amostra mínima e troca de conta, sem chamadas externas. Não houve negociação, avaliação de lucro autenticada, alteração de estratégia/consenso ou uso de credenciais reais. O ranking é retrospectivo; ordens/configurações existentes e a instalação Apache/18080 são preservadas. Confira os resultados do commit em Actions.


## Revisão 3.10.1 — visibilidade compartilhada

Migração aditiva, persistência, hashes/fontes intocados, compartilhamento entre provedores/contas, edição de consenso e remoção/reimportação são cobertos. Oculto impede associação nova mas permite editar vínculo existente; teste de execução confirma que ocultar não para um ativo autorizado nem modifica a intenção/compra simulada. API exige admin/CSRF/booleano estrito e aceita visibilidade durante análises em outras contas.

A navegação reúne Biblioteca/Editor sob um menu, preservando URLs. Testes de UI em 29 combinações de página/perfil verificam filtros e Ocultar/Mostrar em estratégias/consensos, ausência no cadastro de análise e preservação na edição. A revisão relê o executor original a3c79c4 para documentar quatro votos e a seleção de confiança/stake que não foi importada. LSTM/XGBoost continuam fora do BINA; não foram carregados modelos, alteradas fórmulas, enviados trades/Telegram ou feitas chamadas de IA reais. Consulte os resultados do commit em Actions.

## Revisão 3.11.0 — vencimento e evidências de perdas

Testes cobrem vencimento autoritativo/estimado/ausente, intenções incertas sem cronômetro inventado, desvio de relógio, campos atuais/legados dos preços Deriv, snapshot durável antes da compra e rollback atômico. Revisões cobrem votos conflitantes, candle anterior, indicadores contrários, dados ausentes/inconsistentes, ausência de causa comprovada, perfil antigo recuperado por SHA exato, isolamento por conta, cache preservado após limpeza visual e até 500 amostras com origem/horário. Falhas de diagnóstico simuladas não desfazem liquidação nem param outra análise ou reenviam compras.

O coletor original continua sendo comparado com seis janelas OHLC(V), agora incluindo integridade dos indicadores opcionais. A interface testa contador chegando a Aguardando resultado sem liquidar/iniciar, estimativa marcada, pendência incerta, relatório, gráficos e limitações antigas em 29 combinações de página/perfil, desktop e celular. Sintaxe JS/bash e builds/sockets isolados são verificados no workflow. Dados de teste são sintéticos e não comprovam lucro ou execução autenticada. Nenhuma chamada real de IA/Telegram ou ordem demo/real foi feita; o relatório local não requer esses serviços. Consulte o resultado do commit em Actions.

## Revisão 3.12.0 — limpeza independente
Regressões cobrem histórico separado de contadores, persistência/idempotência da apresentação, isolamento conta/modo/moeda/par, ledger e métricas financeiras preservados e liquidação de contrato antigo aberto contada após zerar painel. APIs validam admin/CSRF/contexto/booleano estrito, ciclo por alvo pausado, bloqueio por pendências/retomada, confirmação real e proteção contra repetição do ciclo. UI verifica escopo individual/toda conta, ações separadas, contador zerado sem liberar limites, confirmação real e ausência de início de entradas. Workflow mantém 29 combinações página/perfil, desktop/celular, builds e sockets. Nenhuma limpeza na instalação do usuário, compra, IA ou Telegram real foi executada.
