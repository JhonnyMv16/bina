# Instruções para IAs e agentes que trabalham no BINA

Leia `README.md`, `docs/ARQUITETURA.md` e `docs/VALIDACAO.md` antes de alterar execução, autenticação ou persistência. Este repositório contém um robô de negociação Deriv com suporte a conta real; testes devem usar adaptadores simulados e nunca enviar compras ou mensagens reais automaticamente.

## Invariantes

- O motor inicia parado. Conforme autorização do usuário, reconexão temporária pode retomar somente pares anteriormente autorizados quando a política auto_resume estiver ativa. Reinício da aplicação nunca retoma compras.
- Não trocar credenciais de uma conta com seu motor ativo; pendências permitem apenas renovação verificada da mesma conta/aplicativo/método. Vincular outra conta não troca a conta de operações existentes.
- O caminho WebSocket oficial deve corresponder exatamente ao modo escolhido. Nunca deduzir o modo somente pelo prefixo do ID da conta.
- Registrar e sincronizar a intenção no SQLite ANTES de enviar `buy`. Uma resposta perdida deve bloquear reenvio e sobreviver a reinícios.
- Manter exclusão de instância e um único worker ASGI; não escalar horizontalmente este motor.
- Limites de risco, valores máximos, amostras/fechamento de velas e confirmação de início real são conferidos no backend.
- Separar ordens, estatísticas, parâmetros e moeda entre contas. Não somar demo e real.
- Gerenciamento de usuários, credenciais e parâmetros exige perfil `admin` no backend. `operator` controla o motor e altera apenas a própria senha. Preserve o último administrador ativo e revogue sessões ao alterar senha, perfil ou estado do acesso.
- Tokens nunca retornam em GET/HTML/logs. Senhas usam hash com salt; sessões são revogáveis e armazenadas por hash.
- App ID, ID de conta e PAT da Deriv são cadastrados/alterados exclusivamente pelo dashboard e lidos do banco. O instalador e as ferramentas não devem solicitar ou usar essas credenciais no `.env`.
- OAuth usa Authorization Code + PKCE S256, state de uso único e cookie de fluxo HttpOnly/Lax vinculado à sessão admin original; a sessão principal permanece Strict. Troca de código só no backend. Leia `docs/CONEXAO_DERIV.md` e `app/deriv_auth.py` antes de alterar esse fluxo. Nunca deduza modo pelo prefixo da conta. Descoberta usa somente GET; OAuth solicita somente trade, sem refresh token. Expiração bloqueia propostas/compras e exige nova autorização manual. Seleção final é explícita e não inicia/conecta o motor. Exceção controlada para pendências: renovar somente a mesma conta/modo/aplicativo/método verificados pela Deriv, com motor parado, preservando todas as ordens. Não permitir essa exceção para trocar de conta ou limpar pendências.
- Preservar `data/`, `app.key`, `.env` e banco em migrações/atualizações. Nunca versionar segredos ou backups.
- Telegram é independente do motor. Falha de mensagem não deve reenviar uma compra.
- Não chamar uma estratégia de lucrativa/comprovada sem dados verificáveis. Dados sintéticos dos testes não são evidência financeira.
- Estratégias JSON são declarativas; estratégias Python usam exclusivamente o container sem credenciais `strategy-runner`, nunca `exec` no app. Leia também `app/strategy_examples/FORMATO_PYTHON.md`. Leia `app/strategy_examples/FORMATO_ESTRATEGIA.md` antes de alterar a gramática. Apenas admin gerencia `/strategies`; mudanças exigem motor parado e nenhuma pendência/avaliação. Preserve a associação explícita por par e conta (até 100 ativos por conta), a versão imutável, o hash e metadados nas ordens antes de comprar. Scripts não podem alterar limites ou acessar credenciais.
- Ranking de horários é retrospectivo, com mínimo de amostra; não deve alterar o robô sozinho.

## Validação

```bash
python -m unittest discover -s tests -v
node --check app/static/app.js
node --check app/static/login.js
node --check app/static/operations.js
bash -n deploy/start.sh deploy/prepare-aapanel.sh
```

Teste migração do banco anterior, isolamento entre contas, autenticação, rejeições e respostas perdidas ao alterar essas áreas. Não publique mudanças sem descrever o que foi verificado e quais integrações continuam sem validação autenticada.

- Uma compra incerta em qualquer par bloqueia todas as novas entradas. Meta/perda e contadores são por ciclo persistente de cada par; o motor usa `OperationCycles` e `capacity_reason`, sem meta diária global. `Novo ciclo` é administrativo, preserva histórico e exige confirmação real. Edição/reinício/meia-noite não liberam par encerrado. Orçamento individual reserva contratos abertos; máximo de um contrato por par e até cinco no total. Cooldown é por par. Perdas consecutivas seguem a ordem de liquidação. Não confundir instâncias de cálculo Python com workers de negociação: apenas o app pode comprar, com um único worker ASGI.

## Páginas

Cada área tem URL e documento próprios, com layout comum em `app/templates/layout.html` e conteúdo em `app/templates/pages/`, renderizados por `app/pages.py`. Não reunir novamente áreas em uma página longa nem usar âncoras do dashboard como itens de menu. O JavaScript compartilhado deve funcionar com elementos ausentes nas outras páginas. Planos e limites exigem administrador no backend; operadores só acompanham e controlam entradas. Contas, Telegram e usuários exigem administrador; a senha pessoal fica em `/profile`.

## Organização

Backend FastAPI em `app/`; templates de páginas em `app/templates/`, JavaScript/CSS sem framework em `app/static/`; scripts de aaPanel em `deploy/`; testes em `tests/`; documentação em `docs/`. O projeto usa SQLite, não requer MySQL. Para instalação, o ponto de entrada ASGI é `app.main:app`. Não use servidor WSGI.

## Operações individuais (3.3)

A UI não usa start/stop globais. Estado de execução por par (`active_symbols`) é somente de memória, separado de ciclos e enabled. Parar/iniciar não redefine orçamento. Adicionar nunca liga uma moeda automaticamente. POST/PUT/DELETE de asset são administrativos e permitem outros pares ativos/contratos confirmados de outros pares; exigem alvo parado e sem contrato, sem avaliação/compra incerta e contexto conta/modo correto. Estratégias/limites globais e troca de credenciais mantêm suas guardas anteriores. Início por par revalida conta, confirmação real, limites e catálogo; conexão prévia não compra. Gerações de parada cancelam inícios em andamento. Reinício nunca retoma entradas. A única retomada em reconexão é a política controlada da seção 3.4 abaixo.

Calendário em `app/economic_calendar.py`: fonte pública semanal Forex Factory por padrão na aplicação, cache de 1 h persistente e HTTP limitado; CALENDAR_URL personalizado tem precedência. GET /api/calendar e filtros de pares podem atualizar sob lock. Testes devem simular o provedor; não baixar feed real por padrão ao iniciar o lifespan nos testes. Fonte ausente/errada/vencida bloqueia entradas quando filtro está ativado; não fabricar eventos nem chamar dados programados de resultado publicado.

## Confiabilidade e IA (3.4)

O usuário autorizou retomar análises E entradas após recuperação e adicionar IA configurável. auto_resume é ativado por padrão nesta instalação e pode ser desligado no painel; o snapshot só existe em memória. Capturar somente pares antes ativos; conferir conta/modo/moeda, mesmo conjunto de parâmetros, ciclos financeiros e pendências. Parada manual, mudança de configuração/contexto, compra incerta e reinício cancelam a retomada. Gerações de parada invalidam um início em andamento. Contratos confirmados são consultados antes da retomada e nunca recomprados. Não elevar limites automaticamente para corrigir validação.

IA usa AIAdvisor no app, sem executar código retornado e sem credenciais da Deriv no payload. Ela só sugere CALL/PUT/NONE, sob as mesmas guardas de proposta/compra. Salvar configuração não envia chamada. API key criptografada no banco, rotas admin, cota diária persistente de tentativas, timeout curto e nenhuma repetição automática. Modelo/orientação têm snapshot imutável em ai_versions, hash nas ordens. Não chamar IA em backtest offline. Falhas de IA pausam entradas sem retentativa paga automática. Nunca enviar ordens ou mensagens reais nos testes; usar adaptadores simulados.

## Multicontas e UI (3.5 — prevalece sobre descrições anteriores)

`app/fleet.py` gerencia motores independentes por conta Deriv, dentro do mesmo worker ASGI. O motor legado fica suspenso quando o centro multicontas é carregado. Nunca executar o legado e um filho para a mesma conta. Conta é imutável no cadastro do ativo; UI não chama troca global demo/real. `account_key` identifica a conta, e mutações ainda conferem modo/ID esperado. Conta real exige confirmação em cada início. Não abrir compras em testes.

Migração é idempotente: `trading_accounts` guarda autorizações criptografadas; cada Journal usa namespace estável (provider/modo/ID), plano/capacidade/reconexão próprios. Copie o plano legado somente para a conta correspondente, apenas na ausência do namespace. Não copie planos para uma nova conta sem associação. Ciclos/ordens preservam IDs. Compras conhecidas de contas vinculadas não bloqueiam outras contas; qualquer compra incerta ou contrato sem conta vinculada bloqueia novas compras globalmente. Não somar moedas/demo/real em métricas. Não duplicar loops/credenciais durante renovações.

100 ativos é limite de cadastro testado com adaptador simulado; não prometer throughput real ilimitado. Máximo de cinco contratos e exposição continuam por conta. Histórico no máximo uma vez por ativo/minuto. Limites preventivos atuais: 200 chamadas de dados e 70 de negociação por minuto, compartilhadas por todos os motores da instalação, abaixo da referência Deriv consultada, sujeitos a mudança. Atrasos nunca ampliam a janela da entrada.

Gemini é uma opção de API com cota gratuita; OpenAI continua opcional e com faturamento próprio. Sem fallback pago automático. Não reaproveitar chave de um provedor no outro. Prompt/modelo/provedor têm hash; mudar orientação ou desabilitar durante consulta invalida sua resposta antes da proposta. Salvar IA não exige parar o motor inteiro e não chama a API.

`entry_rejections` registra recusas explícitas sanitizadas de proposta/compra; não é perda nem contrato executado. Erro de rede em buy continua uncertain. Não persistir/refletir mensagem bruta de provedor. UI compacta: cadastro em dialog, iniciar/pausar por linha, ações adicionais no menu, ajustes avançados recolhidos. Teste navegador em `tests/check_ui.cjs` com API interceptada, sem rede externa, e preserve verificações financeiras Python.

## Diagnóstico e isolamento de falhas de IA (3.5.1)

`/api/ai/test` é um diagnóstico manual admin com rascunho, sem salvar/habilitar/comprar. Nunca vincular esse botão a Engine.start, operações reais ou avaliação paga automática. Mesmo com enabled=false, pode testar uma chave válida; cada tentativa entra na cota diária salva, com lock e intervalo de 30 segundos. O resultado não comprova rentabilidade. Falha do teste não altera last_reason/last_error das análises em andamento.

Falha de provedor em signal pausa somente pares de IA, preservando as outras estratégias e os ciclos financeiros. O bloqueio compartilhado evita repetir chamadas da configuração recusada. Teste bem-sucedido só libera a configuração correspondente e não inicia pares. Não refletir mensagens brutas do provedor; códigos e campos só de lista permitida. Ao testar, use mocks; não envie chamadas pagas, ordens ou Telegram reais.

## Corretoras e transporte (3.6 — prevalece sobre escopo global anterior)

Leia `docs/CORRETORAS.md` e `docs/AUDITORIA_3_6.md`. Apenas Deriv tem adaptador de execução instalado. Catálogo/ícone/navegador não significam integração de trading. Não implemente scraping/ordens para um provedor com restrição ou sem método autorizado verificável. Novo adaptador é código confiável em app/brokers, nunca upload. Exige contrato completo, referência de permissão e, para real novo, validação autenticada demo registrada; preservação do real legado é exclusiva da Deriv.

Deriv conserva robot.sqlite3. Outros provedores usam Journal financeiro separado em data/trading/<provider>.sqlite3 e shared=root para biblioteca/configurações. Nunca permitir colisão de contratos/contas/ciclos entre provedores ou compartilhar candles/OTC entre fontes. Bloqueio por compra incerta continua global nas contas do mesmo provedor, isolado dos outros bancos. Não alterar namespaces Deriv existentes. Logs e notificações precisam identificar provedor/conta.

BrokerTransportError antecede BrokerError no tratamento. Se buy pode ter sido enviado, persistir uncertain; nunca marcar como rejected por ser um erro tipado. Rate limit sem envio/recusa explícita pode ser rejected; não reenviar o buy. Leitor único recebe streams, cache vazio após reconectar exige ressubscrição antes de analisar. Autorização inválida é manual, queda temporária pode retomar apenas snapshot autorizado. Não remover heartbeat, RTT, freshness ou guardas de relógio/candles/compra.

browser-agent é controle humano separado, sem credenciais do app, porta pública, login automático, scraping ou cliques de estratégia. Rotas e frames são admin/CSRF/no-store; não logar entrada, frames, URLs com query ou cookies. Não remover proxy de saída com IP público fixado nem os bloqueios de rede, downloads e service workers. Perfis privados não são bibliotecas de arquivos; não exportar seus cookies. Sem serviço, mostrar indisponível e manter os motores funcionando. Testes usam páginas interceptadas e fixtures; nunca logar em corretora ou enviar compras/mensagens reais.

## Dados e timeframes (3.7 — prevalece sobre limite legado M1)

Leia docs/OHLCV.md. Python novo exige DATA_PROTOCOL=2 para interpretar TIMEFRAME_SECONDS, CONTEXT_TIMEFRAMES, VOLUME_REQUIRED, VOLUME_TIMEFRAMES e PLOTS. Sem adesão, preserve M1/480 e constantes próprias do script antigo. Não reescreva versões existentes. JSON pode usar o enum de timeframes nativos; sua gramática não ganha condições extras.

Somente candles fechados, alinhados, ordenados, únicos, recentes e com janela contínua. Native context end fica fixado no fechamento da decisão principal, não na hora posterior ao await. Nunca passar H1 em formação. Volume ausente é None; exige tipo real/tick explícito. Deriv Options declara volume indisponível; não inferir por OHLC, tamanho de candle ou outra corretora/OTC. Falta de requisito bloqueia entrada com motivo legível.

Até 2.000 barras principais, três contextos, 4.000 barras somadas; payload do runner até 2 MB; manter isolamento anterior. O timeframe controla cadência e identificação da vela, não a duração do contrato. Não ampliar janela de 12 s, limites financeiros, confirmação real ou desbloquear compra incerta. CSV continua M1: agregar somente grupos completos/as-of, somando volume só quando todas as partes têm o mesmo tipo. Gráfico/markers são sinais, não confirmação de ordem.


## IA Groq e prévia (3.7.1)

Leia docs/IA.md ao alterar a IA. Groq usa endpoint fixo Chat Completions e JSON Schema estrito; preserve chaves separadas, sem fallback/retry pago. Modelos com slash pertencem somente ao Groq. Preview /api/ai/preview é admin/CSRF e exige account_key/par cadastrado, conta conectada, relógio/saúde e 100 M1 fechados validados da própria corretora; não conecta, inicia, propõe ou compra. Use o gate só na coleta. Chamada manual compartilha cota salva/cooldown/lock com diagnóstico; nunca alimentar sua resposta no motor. Não confundir prova de protocolo/dados transmitidos com análise correta ou lucro. Sem chave e resposta autenticada, relate esse limite claramente.


## Motor de consenso (3.8)

Leia docs/CONSENSO.md e docs/AUDITORIA_BINARY_OPTIONS_BOT.md antes de mudar este núcleo. app/consensus.py adapta sob MIT o catálogo de 20 regras de alexisselorm/binary_options_bot; preserve THIRD_PARTY_NOTICES.md. Perfil é JSON validado, kind=consensus, revisão matemática e origin_commit fixos, SHA/ID canônicos e imutáveis. Não alterar fórmulas de revisão antiga silenciosamente. Configuração fica em /consensus no site e não executa JSON como código. Python de upload continua isolado.

18 regras OHLC iniciais; duas VWAP exigem volume e sessão UTC completa, sem fabricar zero. Quórum/conflito/%/períodos são explícitos; empate nunca favorece CALL. Análise não altera stake/limites ou planos. Falha local do consenso pausa só o ativo. Preservar janela fechada, NTP, atraso, capacidade e retomada existente.

consensus_votes e a intenção de orders são commitados na mesma transação antes de comprar. Histórico/detalhes são read-only e filtrados por conta. Compra incerta nunca é reenviada. Pontuação deriva de liquidações por conta/versão e não afeta sinais/stake; empate não é perda. Backtest precisa histórico completo inclusive M1 acima de 500, causalidade, limite 2.000 janelas/30s e não pode ler scores do futuro. Não importar executor/credenciais/modelos/env/Telegram/retry da origem, nem apresentar seus resultados como lucro do usuário.

## 3.9 — controles e compatibilidade (prevalece sobre 3.8)

Leia docs/CONTROLES_3_9.md. Martingale é opcional por ativo, default off, calculado do ciclo persistente, com todos os limites aplicados ao próximo valor. Nunca aumentar capacidade automaticamente. Comandos em lote usam snapshots/generações e confirmação real; não zeram ciclos nem vendem contratos. Novas versões de consenso imutáveis podem ser criadas com outros ativos ligados; mudanças/deleções de versões em uso continuam protegidas.

Revisão 1.0.0 permanece intacta. upstream-a3c79c4 roda arquivo/coletor original no reference-engine sem rede/credenciais/banco, por UDS validado; não importar no app. Preserva CALL-first/quatro votos/20 regras e peculiaridades de dropna/volume zero interno, que devem ser explicitadas como limitações, jamais como volume real ou lucro comprovado. Ausência do serviço pausa apenas o ativo e nunca usa adaptação como fallback. Não importar executor/retry/modelos da origem. Histórico/detalhes filtram conta e nunca inventam campos antigos.

CRT M1: leia docs/CRT.md. Dois scripts Python versionados são registrados uma única vez no startup por packaged_strategies, nunca executados no app, associados ou iniciados automaticamente. Preserve exclusão pelo usuário e conflitos de nome/versão. Versão SMA20 é adaptação explícita, sem promessa de melhoria. Martingale geral no próximo sinal NÃO é a reentrada C4 descrita no Reddit; não alegar equivalência.

## 3.9.2
Remover uma versão sem referências é permitido com outras análises ativas; backend confere usos antes da exclusão. Versões usadas continuam bloqueadas. history_hidden limpa somente a apresentação de ordens settled/rejected por conta/par; nunca excluir orders, consensus_votes, ciclos, metas ou pendências para limpar tela. Estatísticas/exportação preservam o livro financeiro. Telegram analysis_started tem preferência independente de connection.

## 3.9.3 — prevalece sobre edição anterior de consenso
Leia docs/CORRECOES_3_9_3.md. O usuário pediu edição efetiva, não duplicação. PUT conserva ID/vínculos, arquiva fonte/SHA anterior atomicamente e exige expected_sha256, pares usuários pausados, sem retomada/início/avaliação/contratos pendentes. Estatísticas separam SHA atual; ordens/votos antigos intocados. JSON/Python comuns permanecem imutáveis. Limpeza visual atualiza cartões mas nunca altera ciclos/ledger. Erro de OHLC é por par com até três coletas, 3s de intervalo e janela <9s; jamais estender entrada de 12s, inventar/realinhar preços ou reenviar compras. Deriv só ordena e deduplica registros exatamente iguais; conflitos/desalinhamentos continuam bloqueados.

## 3.9.4 — janela parcial Deriv e mercado fechado
Leia docs/CORRECOES_3_9_4.md. O primeiro fragmento de candles pode começar fora da divisão do timeframe. Só esse limite, confirmado pela próxima vela alinhada, pode ser descartado; jamais arredondar/reaproveitar seus preços. Uma consulta adicional de quatro velas pode recuperar o predecessor completo com epoch exato. Conflitos, deslocamento interno, lacunas, história insuficiente e dados antigos continuam bloqueados. Consultar exchange_is_open/is_trading_suspended no socket da conta, cache 60s por conta; mercado fechado aguarda sem candles/propostas/compras. Retomada exige dados válidos e autorização anterior; parada manual/reinício/limites continuam prevalecendo. Não prometer lucro nem negociação autenticada só com testes públicos.

## 3.9.5 — disponibilidade e Polarium
Leia docs/POLARIUM.md. Polarium é apenas catálogo e navegador manual; não registrar adaptador, saldo ou execução fictícios. SDK Quadcode genérico não confirma endpoints/brand ID/aplicativo Polarium. Exige método verificável e validação autenticada demo antes de habilitar real. Cada adaptador confiável deve implementar market_status e entry_market_status com dados da própria corretora. Deriv confere catálogo antes de coletar, antes da proposta (até 5s) e força atualização antes de buy. Fechado/suspenso/desconhecido bloqueiam sem intenção/compra; falha não usa cache vencido. Revalidar autorização, janela 12s, IA, saúde e risco depois do await final. Sem transferência silenciosa entre contas/contratos.

## 3.10.0 — desempenho de estratégias
Leia docs/DESEMPENHO.md. /performance usa o livro financeiro incluindo história oculta, separado por conta/modo/moeda e ID+versão+SHA. Somente settled é realizado; open/pending/uncertain não são perdas. Não inventar novos hashes/parâmetros legados. Ranking por lucro com amostra mínima, sem mudar sinais ou parar automaticamente. GET agrega em conexão SQLite própria somente leitura/snapshot e thread fora do loop de negociação. POST de pausa revalida contexto e identidade atual, usa stop_pair para cancelar retomadas/inícios e preserva contratos/ciclos/ledger; operadores podem pausar conforme permissão existente. Não retomar ou comprar pelo ranking.

## 3.10.1 — biblioteca e visibilidade
Leia docs/BIBLIOTECA_E_RECURSOS.md. strategy_visibility é preferência aditiva no DB compartilhado, sem alteração de fontes/hashes/execução. Default visível; builtin/IA/consensos também podem ocultar. Admin/CSRF/booleano estrito. Oculto bloqueia somente associação nova por OperationStore.save; vínculo já existente pode manter ID ao editar e continuar operando. Editar consenso preserva preferência, remoção sem referências limpa preferência. Biblioteca e editor têm abas/menu único e URLs preservadas. Não importar ML ou staking por confiança nem alterar os dois motores de consenso para esta tarefa.

## 3.11.0 — tempo e revisão de perdas

Leia docs/REVISAO_PERDAS.md. Contador é apresentação: usa vencimento da corretora, fallback estimado explícito somente em contrato confirmado, e zero significa aguardar resultado. Não liquidar/recomprar pelo cronômetro. Novas tabelas trade_evidence/trade_observations/loss_reviews são auxiliares e aditivas; snapshot/votos/intenção devem ser atômicos antes de buy. Falha na revisão/amostra não desfaz liquidação, não interrompe contas/pares e não repete compra. Fonte/coletor original e fórmulas adaptadas permanecem intactos; captura opcional de indicadores exige paridade original. Preservar origem/horário, ausência de volume e limites de tamanho/amostras. Perfis antigos só por SHA exato; nunca reconstruir fatos com configuração/preços atuais. Relatório local não usa IA paga, não executa uploads, não atribui causalidade comprovada a uma perda e não altera estratégias/stakes/limites automaticamente. GET de detalhes pode preencher cache auxiliar do relatório, mas nunca altera ordens/votos/ciclos. Contrato atual Deriv usa entry_spot/exit_spot; fallback legado permitido, sem inferência a partir de current_spot.

## 3.12.0 — limpeza independente
Leia docs/LIMPEZA.md. history_hidden só limpa listas. counter_hidden/counter_resets só afetam apresentação explícita do Dashboard/cartão: métricas financeiras, ciclos, martingale, exportação e desempenho permanecem completos. Marcar somente ordens já liquidadas, nunca um watermark que esconderia liquidações futuras de contratos abertos. Ciclo novo é ação separada por par, admin/CSRF/contexto, sob gate, alvo pausado/sem retomada e pendências, expected_cycle_id atual e confirmação real. Não iniciar nem pausar outros pares, não limpar histórico/contadores implicitamente. Atualização não executa limpeza.
