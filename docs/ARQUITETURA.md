# BINA 3.5 — contexto para desenvolvedores e IAs

## Escopo e páginas

Uma instalação, um worker ASGI e motores independentes por conta Deriv, com até 100 ativos cadastrados por conta. A conta de execução é escolhida por operação. Cada par possui estratégia explícita, entrada fixa, vencimento, habilitação e, na integrada, períodos EMA. Não há estratégia padrão por modo. Demo e real têm planos e limites separados; credenciais continuam no dashboard/banco. Todos os usuários compartilham a instalação, sem isolamento por cliente.

| Página | Conteúdo |
|---|---|
| `/` | Somente desempenho: saldo, métricas, evolução e resultado por par |
| `/operations` | Conectar/iniciar/parar, editar até 100 ativos por conta, acompanhar análise e contratos |
| `/limits` | Somente capacidade: quantidade e valor de contratos simultâneos |
| `/strategies` | Biblioteca de versões JSON/Python; não seleciona uma estratégia global |
| `/market` | Escolha do par para ver o gráfico de velas e calendário |
| `/backtest` | Escolha de par, CSV e relatório das regras desse par |
| `/history`, `/analytics`, `/activity` | Ordens, análise por hora e diário |
| `/settings`, `/telegram`, `/users`, `/profile` | Credenciais, alertas, usuários e senha pessoal |

O layout comum e somente o fragmento da página são renderizados no servidor por `app/pages.py`. `/strategy` redireciona a `/limits` para manter favoritos antigos. Menu não usa âncoras de uma página longa. JavaScript compartilhado em `app.js` e controles por par em `operations.js`, ambos carregados antes de `DOMContentLoaded`. Atualização de estado não sobrescreve um plano ainda não salvo.

## Componentes

| Arquivo | Responsabilidade |
|---|---|
| `app/core.py` | Modelos, indicadores integrados, SQLite, métricas, exposição e backtest |
| `app/operations.py` | Associações explícitas por conta e migração do plano anterior |
| `app/cycles.py` | Resultados por ciclo de cada par, parada persistente e novo ciclo manual |
| `app/engine.py` | Agendamento por par, controles, compra, liquidação, heartbeat/reconexão |
| `app/strategies.py` | Gramática JSON, biblioteca imutável, hash e metadados |
| `app/python_strategy.py` | Metadados Python por AST e cliente do serviço isolado; nunca executa código importado |
| `strategy_runner/` | Serviço sem credenciais/rede; subprocesso novo e limitado por cálculo Python |
| `app/broker.py` | OTP REST, validação exata do modo e WebSocket oficial |
| `app/deriv_auth.py` | Descoberta de contas PAT/OAuth, PKCE, state/cookie e seleção explícita |
| `app/main.py` | Ciclo de vida, autenticação/autorizações, API e páginas |
| `app/auth.py`, `app/integrations.py` | Usuários/sessões, criptografia e fila Telegram |
| `app/strategy_examples/` | Arquivos base e contratos JSON/Python para IAs |

## Motor e garantias de execução

Um worker ASGI e um `engine.gate` por conta serializam mutações e compras daquela conta. Intenções persistidas antes da rede bloqueiam outras compras enquanto não confirmadas. Não escale esse motor horizontalmente. O serviço Python só calcula direções e não negocia. Reinício nunca reativa entradas; recuperação transitória segue a política de retomada controlada da versão 3.4.

Em cada ciclo: consulta saldo quando necessário, confere todos os contratos conhecidos, verifica a capacidade, os ciclos individuais e o relógio, e percorre os pares habilitados em ordem rotativa. Cada par tem estado próprio: velas, último minuto avaliado, sinal, horário e motivo. Transportes/compras usam uma conexão por conta e são enviados em sequência; contratos em pares diferentes podem permanecer abertos simultaneamente. Não há envio atômico de cinco compras no mesmo instante. Histórico do mesmo minuto já avaliado não é requisitado novamente; contratos são conferidos no máximo uma vez a cada 10 s por ID, deixando margem para propostas/compras com até cinco posições. Os [limites oficiais da API](https://developers.deriv.com/docs/limits/) podem mudar; uma falha continua pausando entradas, sem reenvio de compra.

Somente velas completas, ordenadas e contínuas entram no sinal. Histórico suficiente é exigido pela estratégia. Relógio da VPS com mais de 10 s de divergência pausa o motor. Sinais com mais de 12 s após o fechamento são descartados, inclusive após cálculo/proposta; script lento não autoriza entrada atrasada.

Cada par possui `profit_target`, `max_loss`, `max_trades`, `max_consecutive_losses`, `min_payout`, `cooldown_seconds`, `allowed_hours` e `news_filter`. Meta/perda são pelo resultado líquido realizado do ciclo, sem reset diário. Controles globais ativos são apenas capacidade (1–5 contratos, valor total em aberto), credenciais/modo, relógio, saldo e bloqueio de compra incerta. `Journal.risk_reason`/`limit_reason` antigos permanecem para compatibilidade interna; o motor não os usa para aplicar metas globais. Usa `Journal.capacity_reason` e `OperationCycles.entry_reason`.

Tabela `operation_cycles`: ID, conta/modo/par/moeda, criação e parada/código/motivo. A ordem grava `cycle_id` antes da compra. Resultados e contadores consultam somente esse ID/conta/modo/par; perdas consecutivas seguem liquidação. Meta atingida, perda máxima, quantidade de entradas, perdas seguidas ou margem insuficiente encerram o ciclo. O evento é logado/notificado uma vez. O motivo é latched: editar limites, desabilitar/reincluir par, trocar modo, reiniciar o motor ou virar o dia não zera o bloqueio. Cada operação em status retorna resumo/progresso/motivo do ciclo. Se todos os pares habilitados estiverem encerrados, o motor para; liquidações continuam sendo acompanhadas.

O orçamento individual exige `pnl_realizado − stake_aberto_do_par − próxima_entrada >= −max_loss`. Se ainda existe contrato aberto, a margem reservada apenas impede outra entrada; não encerra o ciclo prematuramente por uma reserva que pode ser devolvida em liquidação positiva. Sem aberto, margem menor que a entrada fixa encerra com código `budget`. Não confundir perda máxima líquida com soma bruta de perdas exibida no dashboard de desempenho.

`POST /api/operations/{symbol}/pause` para novas entradas daquele par, sem vender contratos. Operador pode pausar. A pausa individual grava o latch sincronamente no event loop sem aguardar o gate de uma proposta em andamento; a guarda final antes de reservar/comprar observa essa parada. Não altera configuração nem cria novo ciclo nessa fase. `POST /api/operations/{symbol}/restart` é administrativo: confere conta/modo esperados, ausência de pendência do par, compra incerta em toda instalação, avaliação e confirmação real. Cria novo ciclo sem apagar ordens antigas. Pode rearmar um par enquanto outros contratos confirmados continuam; se o motor estiver ativo, esse par pode voltar a entrar. Motor parado não é iniciado pelo endpoint. Uma compra incerta continua sendo um bloqueio global, independentemente dos ciclos.

Uma ordem `pending` é gravada/commitada antes de `buy`, com unicidade conta/símbolo/vela e snapshot ID/nome/versão/hash. Resposta válida vira `open`; recusa explícita vira `rejected`; confirmação perdida/inválida vira `uncertain`. Qualquer `pending`/`uncertain` ou contrato sem conta vinculada bloqueia todos os pares; contratos confirmados de outras contas vinculadas são acompanhados pelos respectivos motores. Não há reenvio automático; restaure a configuração e confira o extrato. O sistema não alega exactly-once pela rede.

Parar marca `running=False` imediatamente, antes de esperar a seção crítica; uma proposta em andamento é revalidada antes da compra. Contratos já comprados continuam até a liquidação, mesmo parado. Reiniciar entradas com contratos conhecidos exige conta/modo correspondentes; não pode haver compra incerta. Capacidade e orçamento continuam valendo. Falha de execução de um script pausa novas entradas em todos os pares; liquidações continuam sendo acompanhadas.

## Persistência e migração

SQLite WAL, `synchronous=FULL`, conexões por motor, usadas no mesmo event loop. Cálculo de backtest vai para thread com dados/definições capturados, sem conexão SQLite.

`integrations.operations_demo` e `operations_real` preservam planos legados. Na UI atual, `<account_key>:operations_demo/real` guarda até 100 linhas da conta correspondente. Ausência é migrada uma única vez da configuração/seleção antiga, se existia configuração, seleção ou histórico; nova instalação começa com plano vazio. Depois disso, lista vazia é uma escolha explícita, sem fallback. Linhas antigas sem limites individuais recebem cópia dos valores antes globais; valores individuais presentes não são sobrescritos. `cycle_id=0` marca histórico legado: só ordens ainda pendentes são adotadas pelo novo ciclo; liquidações históricas continuam no desempenho, fora dos contadores novos. As chaves históricas `strategy_demo/real` existem somente para migração; não controlam o motor. O antigo endpoint de seleção por modo responde 410.

Configurações salvas antes da versão 3 recebem `max_open_trades=1` e `max_open_stake=stake_anterior`. Não elevar exposição automaticamente. Novas configurações têm até cinco posições/5 unidades de exposição, sempre sujeitas aos limites individuais de cada ciclo. Ativo/entrada/vencimento antigos ainda existem no modelo legado para compatibilidade/migração; execução e backtest usam os valores explícitos da linha de operação. Não use esses campos como uma seleção global.

Tabelas: `users`, `sessions`, `login_attempts`, `config`, `integrations`, `orders`, `strategies`, `operation_cycles`, `logs`, `reports`, `notifications`. Migrações preservam usuários, hashes, chaves, scripts, IDs e pendências. `strategies.kind` é adicionado com padrão `json` às bibliotecas existentes. Ordens antigas mantêm o snapshot da estratégia integrada. Scripts novos são imutáveis, identificados pelo conteúdo e com SHA-256 verificado no carregamento. Mesmo nome/versão não aceita conteúdo diferente.

Uma versão associada a qualquer par de demo/real, mesmo desativado, não pode ser removida. Remover versão sem uso preserva snapshots em ordens/relatórios. Catálogo: até 100 arquivos de até 48.000 bytes.

## JSON e Python

Leia `app/strategy_examples/FORMATO_ESTRATEGIA.md` e `FORMATO_PYTHON.md` antes de alterar contratos. JSON interpreta gramática limitada (OHLC, EMA/SMA/RSI simples, comparações/cruzamentos e AND/OR), sem eval/exec. Offsets só olham para trás; sinais de alta e baixa simultâneos geram nenhum sinal.

Python é validado por AST apenas para sintaxe/metadados/interface. O app não importa nem executa esses arquivos. Envia código, janela de até 480 velas fechadas e parâmetros públicos por socket Unix ao `strategy-runner`. O container separado recebe somente esses dados: sem rede, `.env`, banco, chave, credenciais ou Docker socket. É não root, read-only, sem capabilities/no-new-privileges, com CPU/memória/pids/tmpfs limitados. Cada chamada roda em processo novo, com até 1 s de CPU, 2 s de tempo real, 128 MiB e saída limitada. Limites são aplicados antes de ler/executar o código. O cliente espera até 4 s. Timeout/retorno inválido/falha são bloqueios, nunca um sinal de compra.

O runner suporta biblioteca padrão e função `analyze(candles, parameters) -> CALL | PUT | None`. Não promete compatibilidade automática com outros formatos/linguagens, dependências ou dados externos. Não adicione exec no app como fallback se o container estiver ausente. Código enviado por um administrador ainda pode falhar/consumir recursos; a contenção separa o algoritmo das credenciais, não certifica código de terceiros.

## API e permissões

Login obrigatório em todas as páginas privadas/APIs. Admin cadastra/remove scripts, edita pares/limites/contas/Telegram/usuários. Operador acompanha e inicia/para com a configuração salva e altera a própria senha. Permissões são conferidas no backend. Contas, Telegram, biblioteca e usuários são páginas administrativas; operações/limites mostram conteúdo de leitura a operadores.

Novas APIs: `GET/PUT /api/operations`, `GET/PUT /api/limits`; catálogo e uploads em `/api/strategies`; modelos/guias com `?format=json|python`; source e DELETE por ID. PUT de operações/capacidade e controles de ciclo exigem `mode` e conta esperados na query e rejeita se a conta mudou, prevenindo gravação de um rascunho em outro ambiente.

Demais rotas preservadas: auth, status, accounts, mode, connect, start/stop, symbols, analytics/orders/export, telegram, backtest/report. `/api/settings` é legado e não muda associações ou limites individuais explícitos. Campos antigos `daily_loss_limit`/`daily_profit_limit` são usados só na migração e como nomes do objeto de parâmetros do algoritmo, preenchidos a partir do limite individual; não implementam meta diária global. Mutações exigem `X-Robot-Request: 1`; sem CORS permissivo; CSP e dados inseridos via `textContent`.

Senha scrypt com salt; sessões aleatórias de 32 bytes por SHA-256, cookie HttpOnly/SameSite Strict/Secure por padrão, validade 12 h. Alteração de senha/perfil/estado revoga sessões. Rate limit de login por IP; último administrador e autodesativação protegidos. PATs e Telegram usam Fernet com `data/app.key`, nunca retornam em GET/logs. Preserve banco E chave nos backups.

## Estatísticas, avaliação, alertas e limites

Não somar demo/real/contas/moedas diferentes. Dashboard usa liquidações no período; análise por par soma registros desse par; ranking por hora da Bahia é retrospectivo, mínimo 20 liquidações e ROI positivo. Não escolhe estratégia sozinho nem prevê ganho.

Backtest exige escolher um par cadastrado, captura sua versão/configuração/modo/conta e usa somente o passado, entrada aproximada na abertura seguinte e últimos 30% do arquivo. JSON: até 100 mil velas. Python: até 2 mil e orçamento de 30 s (mais término da chamada em curso). Avaliação bloqueia início/edição; cancelamento espera o trabalho protegido terminar antes de liberar o estado. Não aplica calendário, limites do ciclo, latência ou pagamento variável. Registra versão/hash/par no relatório. Não é comprovação de lucro.

Heartbeat/reconexão e outbox Telegram continuam independentes: falha de alerta não reenvia compra; reconexão aplica a política de retomada autorizada por conta; contratos conhecidos continuam sendo conferidos. Fila tem deduplicação local e até cinco tentativas, sem garantia de entrega única pela rede. Sem internet/energia, não existe alerta imediato pela própria VPS.

A instalação principal Docker publica só `127.0.0.1:18080`; runner usa apenas volume de socket compartilhado. Supervisor aceita JSON, mas Python importado exige provisionar o runner isolado. Não houve validação autenticada em conta real ou instalação na VPS do usuário. Confira `docs/VALIDACAO.md`.

## Conexão PAT / OAuth 2.0 (3.2)

Leia [CONEXAO_DERIV.md](CONEXAO_DERIV.md). `POST /api/deriv/pat` consulta contas por GET REST, com PAT e Deriv-App-ID. `PUT /api/deriv/oauth` guarda Client ID/redirect URI no banco. `POST /api/deriv/oauth/start` gera state e PKCE S256; solicita somente trade. `GET /deriv/callback` valida state de uso único, cookie curto HttpOnly/Lax e sessão admin original ainda ativa, troca o código no servidor e mantém token cifrado em memória por até dez minutos. Uma página de retorno sem credenciais limpa a query do histórico e navega no mesmo domínio antes de exigir a sessão principal Strict novamente. O escopo ASGI perde a query antes do access log; logs do proxy precisam excluir queries conforme guia.

`GET /api/deriv/link` retorna somente configuração pública, contas normalizadas e ticket vinculado à sessão. `POST /api/deriv/select` exige esse ticket e seleção explícita da conta/modo retornados pela Deriv; salva autorização criptografada, sem trocar o modo escolhido, conectar ou iniciar compras. Fluxos são limitados, expiram e não sobrevivem ao reinício; credenciais já salvas sobrevivem. Erros externos não são refletidos nem logados com códigos/tokens. Conta demo/real não é inferida pelo prefixo, e OTP continua validando o caminho exato.

Registros antigos sem auth_type continuam PAT. OAuth grava auth_type=oauth e expires_at derivado de expires_in; não envia Deriv-App-ID no REST e não tenta refresh token. Broker/engine bloqueiam propostas/compras/início após expirar; consultas de contratos continuam no socket existente enquanto o provedor permitir. Renovar exige ação manual e não retoma entradas. Com pendências, só a mesma conta/modo/aplicativo/método verificados podem receber credencial renovada, com motor parado; preserva intenções e bloqueio de compras incertas. Mudar conta/aplicativo/método exige liquidar/conferir tudo. Cadastro PAT manual conserva a exceção anterior de restauração de conta legada. PAT vazio nunca reaproveita um token OAuth como se fosse PAT.

## Símbolos e diagnóstico (3.2.1)

Antes de ligar o motor, Deriv.validate_symbols compara os pares habilitados com active_symbols. Identificadores não são inferidos nem alterados no backend; códigos alternativos recebem uma sugestão somente se ela estiver no catálogo e for única. O botão Carregar pares corrige aliases reconhecidos no rascunho, marca alterações pendentes e exige salvar. InvalidSymbol não derruba uma conexão válida. BrokerRequestError contém apenas operação, símbolo validado e código sanitizado, nunca a mensagem/payload bruto do provedor. Erros de API/dados pausam entradas e preservam o socket para acompanhar contratos; falhas de transporte registram etapa/tipo seguro e seguem reconexão sem retomar compras.

O botão Conectar fica oculto enquanto conectado e indisponível durante reconexão/avaliação. POST /api/connect em uma conta já autenticada é idempotente: não fecha/reabre o socket nem duplica logs.

## Operações individuais, edição incremental e calendário (3.3)

A UI `/operations` tem um rascunho de asset, limpo após salvar, com moeda selecionada do catálogo da Deriv, estratégia explícita e limites; a lista renderiza registros salvos e controles individuais. `POST /api/operations/asset`, `PUT/DELETE /api/operations/asset/{symbol}` alteram somente um registro e preservam os demais, inclusive runtime/análise. Não redefinem ciclos. Alvo ativo ou com contrato bloqueia edição/remoção; uma pendência incerta bloqueia todas as alterações. Outros pares podem seguir analisando e contratos confirmados de outros pares podem continuar. Máximo de cinco registros. Operador controla start/stop; admin gerencia o plano. APIs antigas de plano/start/stop permanecem por compatibilidade, com suas guardas globais.

`POST /api/operations/{symbol}/start` confirma real, confere contexto e conecta somente se necessário, sem comprar nessa fase. Engine.start valida o alvo e o adiciona ao conjunto de execução. `stop` remove imediatamente só esse alvo, antes de esperar uma proposta; não muda enabled nem o ciclo. Guardas antes da proposta e antes da compra conferem is_active(symbol). Gerações global/por par cancelam inícios se uma parada ocorrer durante conexão/validação. Reinício começa parado; reconexão só restaura um snapshot autorizado em memória pela política 3.4. O status inclui active por linha e available_modes somente com booleanos públicos, sem credenciais.

Troca de conta pela UI permite confirmar parada de análises se não há contratos; a API ainda exige motor parado e ausência de pendências. A falta de conta real vinculada recebe mensagem específica; não presumir que a conta Deriv está ativada/inativa apenas por essa ausência. O início real exige confirmação por moeda.

`app/economic_calendar.py` preserva imports Calendar/Feed/Event em engine para compatibilidade. Produção usa exportação semanal pública como padrão, sem credencial, ou CALENDAR_URL explícito. O cache em integrations.economic_calendar_cache inclui feed validado, consulta/erro e URL. Refresh sob lock limita exportação a 1 h (inclusive falhas) e fonte personalizada a 60 s. GET /api/calendar atualiza na página, e pares com filtro atualizam no motor; não existe download obrigatório no lifespan. Eventos públicos são alto/médio, data com fuso, moeda validada; são aplicados a pares frx com moeda correspondente, não a sintéticos. Falha/staleness bloqueia o filtro, sem alterar a fonte em silêncio. A tabela exibe programação/previsão/anterior, não resultado divulgado.

## Retomada e IA (3.4)

Engine.resume_plan contém snapshot de assets, conta/modo/moeda e gerações de parada, apenas em memória. Exceções de transporte capturam o snapshot antes de suspender; recusas lógicas, IA, limites, parada e compra incerta não criam intenção de retomada. restore_after_connection consulta contratos sob gate, compara o snapshot e chama start com contexto/configuração/geração esperados. Nenhuma compra ocorre no processo de retomada; compras futuras passam pelo ciclo normal. Uma política admin em integrations.reconnection permite desativar e cancelar snapshots. O default ativado corresponde à nova autorização explícita do usuário.

AIAdvisor (app/ai_strategy.py) usa Responses API fixa, sem tools e com JSON Schema estrito CALL/PUT/NONE+motivo. Campos extras e respostas incompletas/refusadas bloqueiam a consulta. Input contém somente símbolo, duração e 100 OHLC fechados, além da orientação; não inclui saldo, conta, limites financeiros ou credenciais de corretora. Chave criptografada; configuração em /api/ai admin, com invalidação de respostas de uma orientação anterior. ai_calls contabiliza tentativas antes da rede; ai_versions preserva modelo/orientação por hash imutável. Metadata das ordens inclui esse hash. Builtin AI não é removível/downloadável e não roda em backtest offline. O runner Python continua sem rede/credenciais.

Erros de configuração usam app/validation.py com campos permitidos, nunca input/raw ctx. CapacityConflict informa entrada/capacidade e localização; AssetOperation usa códigos próprios para perda máxima, EMAs e horários. Frontend mantém aviso no formulário, destaca o campo e conserva o rascunho após falha. Telegram usa mensagens sanitizadas por categoria, verificação getMe/getChat sem envio, teste com formulário salvo e retry_after.

## Arquitetura multicontas (3.5)

`Fleet` em `app/fleet.py` mantém registro `integrations.trading_accounts` e um Engine/Journal/conexão/task por conta. Somente Deriv está implementada. Namespace estável usa SHA-256 de modo+account_id com prefixo deriv; nunca é credencial. Ao carregar a UI nova, o motor legado é suspenso sob gate/geração de parada, evitando duas execuções para a mesma conta. Início/reinício da aplicação permanece parado.

Cada namespace possui `account_config`, `operations_demo/real` e `reconnection`. A migração copia configuração/plano legado somente para sua conta correspondente e somente se o namespace não existe. Nova conta do mesmo tipo recebe plano vazio. Registro de ciclos e ordens continua nas tabelas existentes, com filtro por conta/modo/moeda. `Journal.isolated` restringe pendências conhecidas àquela conta, mantendo bloqueio global para compra incerta ou conta sem vínculo. Tokens, usuários, scripts, ordens e chave de criptografia são preservados.

`GET /api/fleet` apresenta contas e operações sem segredos/velas; `account_key` nas APIs de operações/status/limites/análise/backtest/exportação escolhe o motor sem trocar o contexto de outro. Modos/IDs esperados continuam validados em mutações. `/api/fleet/{key}/check` verifica conexão/saldo sem iniciar operações. Biblioteca é compartilhada, versões imutáveis e associações de todas as contas protegem remoção. Resultados/relatórios não são somados nem reutilizados entre contas.

`entry_rejections` persiste recusas explícitas por conta/modo/ativo/vela/etapa, com código/mensagem sanitizados. Proposta recusada não cria ordem nem derruba uma conexão válida. Compra recusada conserva ordem rejected; resposta perdida continua uncertain e não é reenviada. O painel separa recusas de perdas realizadas.

UI: um cadastro em dialog, conta por operação, uma ação de iniciar/pausar por linha, demais controles no menu. Filtro de conta nas páginas de resultado é apenas visual. `workspace.css` define o visual responsivo sobre componentes compartilhados. Campos avançados ficam em details. Não reintroduzir modo global nem um formulário de dezenas de moedas na página.

IA suporta adaptadores fixos OpenAI Responses e Gemini generateContent/JSON Schema, sem ferramentas/código. Chaves segregadas por provedor. Provedor/modelo/prompt são versionados; configuração alterada/desabilitada durante consulta descarta a resposta antes de propor compra. API não chama modelo ao salvar. Cota global diária continua persistida; Gemini gratuito depende do projeto/quota do provedor, nunca há fallback pago automático.

O limitador de chamadas WebSocket é compartilhado por todos os motores da instalação e preservado ao renovar credenciais. A Deriv pode agregar contas do mesmo usuário/aplicativo nos mesmos buckets; não conceder uma cota independente de 220/80 a cada conta. O orçamento local conservador é 200/70 por minuto e inclui consultas públicas feitas pelos adaptadores.

## Biblioteca e teste manual da IA (3.5.1)

A biblioteca renderiza cartões pesquisáveis/filtráveis. Upload em dialog, metadados e guias recolhidos. Apenas mutações são bloqueadas por análises/pendências de qualquer conta; consulta, download e validação de arquivo continuam disponíveis. O backend preserva as guardas da biblioteca.

AIAdvisor compartilha o protocolo de rede em request_direction. O diagnóstico admin POST /api/ai/test aceita rascunho sem persistir, usa dados artificiais, contabiliza tentativas, cota salva, lock e intervalo de 30 segundos. Não acessa Engine/Broker nem autoriza entradas. Um sucesso de diagnóstico só libera o bloqueio de falha da IA quando a configuração corresponde àquela salva; não reativa ativos.

Erro da IA chama stop_pair no ativo, sem parar estratégias comuns. Há bloqueio compartilhado por assinatura da configuração para evitar chamadas repetidas/consumo de cota após recusa. Renovações de prompt/credencial invalidam esse bloqueio; erros de uma configuração antiga não bloqueiam a nova. Códigos HTTP/parametrização são sanitizados por lista permitida. Erros dos outros serviços continuam com suas guardas anteriores.

Campos públicos de capacidade foram renomeados para entradas aguardando resultado, sem alterar max_open_trades/max_open_stake nem os controles financeiros.

## Expansão de corretoras e transporte 3.6

[Auditoria prévia](AUDITORIA_3_6.md) e [guia técnico completo](CORRETORAS.md). app/brokers fornece protocolo, catálogo de evidências e fábrica de código confiável. Só Deriv está registrado para executar; navegador não é adaptador financeiro. Fleet mantém motores independentes e preserva os IDs Deriv. Para novos provedores, Journal(..., shared=root, provider=...) separa banco financeiro, compartilhando configurações namespaced e biblioteca. Estratégias/IA continuam comuns sem acesso a credenciais de corretora. Consultas de catálogo na UI usam account_key e invalidam respostas de uma conta anteriormente escolhida.

Deriv passa a usar leitor dedicado/correlação de futures, streams OHLC e cache validado. Ping de aplicação, RTT, relógio ajustado por percurso, quotas/backoff e erros tipados orientam Engine.run. connection_events persiste categorias sanitizadas por conta. A compra já persistida com resposta de transporte perdida continua uncertain. Apenas quedas transitórias permitem a retomada autorizada. A origem de dados é sempre a do adaptador daquela conta.

browser-agent é container independente com Chromium iniciado sob demanda, perfis privados e UDS; o web faz gateway admin/CSRF para imagens e ações humanas. Não recebe banco, .env ou cofre do app. EgressProxy fixa IP público por conexão e bloqueia rede privada/loopback/metadados. Não intercepta TLS. Limites de contexto/páginas/idle/recursos não são garantia de capacidade da VPS. A indisponibilidade do serviço não impede startup ou negociação Deriv.

## Contrato OHLCV 3.7

`app/market_data.py` define DataSpec e validações de séries fechadas/as-of. Python v2 é adesão explícita por DATA_PROTOCOL=2; scripts legados continuam M1/480, com suas constantes próprias sem nova interpretação. JSON v1 estende somente o enum de timeframes. Deriv.history consulta granularity nativa e end fixado ao fechamento, com capacidade de volume declarada ausente. Não há feed externo substituto para OTC ou volume fabricado.

Engine deriva agendamento/idade/deduplicação do timeframe principal; contextos maiores nunca passam do cutoff da decisão. Ausência/dado inválido bloqueia a avaliação; capacidade incompatível bloqueia o início. O runner recebe dados públicos validados, até 2.000 principais e 4.000 totais declarados, em payload limitado a 2 MB; isolamento CPU/memória/rede continua. Health informa a capacidade para evitar rodar scripts grandes em runner antigo.

Gráfico renderiza OHLC e médias SMA/EMA estáticas dos metadados, com setas de sinais observados (não ordens). Cálculos do script continuam fora do web. Backtest usa CSV M1 e agrega causalmente para o timeframe da estratégia, mantendo resolução de expiração em minutos e limite de chamadas/tempo. Contrato completo em docs/OHLCV.md.


## Groq e prévia somente de análise (3.7.1)

AIAdvisor mantém protocolos distintos para OpenAI Responses, Gemini generateContent e Groq Chat Completions. Chaves, versões, quota e bloqueio permanecem separados por provedor/assinatura e compartilhados na instalação. Groq usa JSON Schema estrito, escolha única terminada em stop e validação local; nenhuma resposta livre/ferramenta autoriza ordens. Modelo com slash só é aceito no Groq.

/api/ai/preview é admin/CSRF, resolve account_key e operação explícitos, coleta e valida 100 M1 fechados no gate da conta e libera o gate antes da IA. Nunca conecta/inicia/propõe/compra. AIAdvisor.test recebe snapshot interno opcional, compartilha lock/quota/cooldown com o diagnóstico e devolve decisão e evidências somente na prévia. Rascunho não muda configuração/estado do motor. Detalhes em docs/IA.md.


## Integração de análise 3.8

app/consensus.py fornece schema numérico validado, 20 regras técnicas, cálculos OHLC determinísticos e consenso. ConsensusStrategy usa DataSpec e é carregada por StrategyStore via kind=consensus ou discriminador JSON alexis-consensus. Versões continuam na mesma tabela/id/hash e são escolhidas explicitamente nos planos existentes. Cálculo confiável roda em thread sem banco/rede/credenciais; não é execução de Python importado.

O Engine coleta candles sob o mesmo cutoff, avalia o perfil e mantém votos em analysis.consensus. Journal.reserve insere o snapshot em consensus_votes na mesma transação da intenção antes de buy. Falhas de cálculo isolam só o par. Liquidação/compra incerta/multicontas/IA continuam com as guardas anteriores. Estatísticas derivam de ordens liquidadas com join pelo order_id e scope de conta/modo/moeda/versão, sem modificar trading.

/consensus é página administrativa com editor de perfis, regras/indicadores progressivos e histórico por conta. Biblioteca importa/exporta JSON e Operações/Histórico mostram votos. O executor do projeto externo não foi incorporado; diferenças auditadas e limites em docs/CONSENSO.md e docs/AUDITORIA_BINARY_OPTIONS_BOT.md.
