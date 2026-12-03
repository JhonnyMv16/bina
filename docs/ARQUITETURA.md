# BINA 3 — contexto para desenvolvedores e IAs

## Escopo e páginas

Uma instalação, um motor de negociação, uma conta Deriv selecionada, até cinco pares distintos. Cada par possui estratégia explícita, entrada fixa, vencimento, habilitação e, na integrada, períodos EMA. Não há estratégia padrão por modo. Demo e real têm planos e limites separados; credenciais continuam no dashboard/banco. Todos os usuários compartilham a instalação, sem isolamento por cliente.

| Página | Conteúdo |
|---|---|
| `/` | Somente desempenho: saldo, métricas, evolução e resultado por par |
| `/operations` | Conectar/iniciar/parar, editar até cinco pares, acompanhar análise e contratos |
| `/limits` | Explicações e limites financeiros/operacionais compartilhados pela conta |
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
| `app/operations.py` | Até cinco associações explícitas e migração do plano anterior |
| `app/engine.py` | Agendamento por par, controles, compra, liquidação, heartbeat/reconexão |
| `app/strategies.py` | Gramática JSON, biblioteca imutável, hash e metadados |
| `app/python_strategy.py` | Metadados Python por AST e cliente do serviço isolado; nunca executa código importado |
| `strategy_runner/` | Serviço sem credenciais/rede; subprocesso novo e limitado por cálculo Python |
| `app/broker.py` | OTP REST, validação exata do modo e WebSocket oficial |
| `app/main.py` | Ciclo de vida, autenticação/autorizações, API e páginas |
| `app/auth.py`, `app/integrations.py` | Usuários/sessões, criptografia e fila Telegram |
| `app/strategy_examples/` | Arquivos base e contratos JSON/Python para IAs |

## Motor e garantias de execução

Um worker ASGI e um `engine.gate` serializam mutações e compras. Não escale esse motor horizontalmente. O serviço Python só calcula direções e não negocia. Reinício/reconexão nunca reativam entradas.

Em cada ciclo: consulta saldo quando necessário, confere todos os contratos conhecidos, verifica limites globais e relógio, e percorre os pares habilitados em ordem rotativa. Cada par tem estado próprio: velas, último minuto avaliado, sinal, horário e motivo. Transportes/compras usam uma única conexão e são enviados em sequência; contratos em pares diferentes podem permanecer abertos simultaneamente. Não há envio atômico de cinco compras no mesmo instante. Histórico do mesmo minuto já avaliado não é requisitado novamente; contratos são conferidos no máximo uma vez a cada 10 s por ID, deixando margem para propostas/compras com até cinco posições. Os [limites oficiais da API](https://developers.deriv.com/docs/limits/) podem mudar; uma falha continua pausando entradas, sem reenvio de compra.

Somente velas completas, ordenadas e contínuas entram no sinal. Histórico suficiente é exigido pela estratégia. Relógio da VPS com mais de 10 s de divergência pausa o motor. Sinais com mais de 12 s após o fechamento são descartados, inclusive após cálculo/proposta; script lento não autoriza entrada atrasada.

Cada sinal passa pelos mesmos controles: no máximo um contrato por par, máximo global de 1–5 posições, soma das entradas em aberto, orçamento diário de perdas, meta, quantidade diária, perdas consecutivas, intervalo por par, horários, calendário (se ativo), saldo, pagamento e preço máximo. Orçamento reserva `perdas brutas liquidadas hoje + stake ainda em aberto + próxima entrada`, incluindo contratos de dias anteriores. Ganhos não liberam novamente o orçamento de perdas. Perdas consecutivas seguem `settled DESC, id DESC`, não a ordem de criação.

Uma ordem `pending` é gravada/commitada antes de `buy`, com unicidade conta/símbolo/vela e snapshot ID/nome/versão/hash. Resposta válida vira `open`; recusa explícita vira `rejected`; confirmação perdida/inválida vira `uncertain`. Qualquer `pending`/`uncertain` ou operação de outra conta/modo/moeda bloqueia todos os pares. Não há reenvio automático; restaure a configuração e confira o extrato. O sistema não alega exactly-once pela rede.

Parar marca `running=False` imediatamente, antes de esperar a seção crítica; uma proposta em andamento é revalidada antes da compra. Contratos já comprados continuam até a liquidação, mesmo parado. Reiniciar entradas com contratos conhecidos exige conta/modo correspondentes; não pode haver compra incerta. Capacidade e orçamento continuam valendo. Falha de execução de um script pausa novas entradas em todos os pares; liquidações continuam sendo acompanhadas.

## Persistência e migração

SQLite WAL, `synchronous=FULL`, conexão única usada no event loop. Cálculo de backtest vai para thread com dados/definições capturados, sem conexão SQLite.

`integrations.operations_demo` e `operations_real` guardam arrays de até cinco linhas. Ausência é migrada uma única vez da configuração/seleção antiga, se existia configuração, seleção ou histórico; nova instalação começa com plano vazio. Depois disso, lista vazia é uma escolha explícita, sem fallback. As chaves históricas `strategy_demo/real` existem somente para migração; não controlam o motor. O antigo endpoint de seleção por modo responde 410.

Configurações salvas antes da versão 3 recebem `max_open_trades=1` e `max_open_stake=stake_anterior`. Não elevar exposição automaticamente. Novas configurações têm até cinco posições/5 unidades de exposição, sempre limitadas também pelo orçamento. Ativo/entrada/vencimento antigos ainda existem no modelo legado para compatibilidade/migração; execução e backtest usam os valores explícitos da linha de operação. Não use esses campos como uma seleção global.

Tabelas: `users`, `sessions`, `login_attempts`, `config`, `integrations`, `orders`, `strategies`, `logs`, `reports`, `notifications`. Migrações preservam usuários, hashes, chaves, scripts, IDs e pendências. `strategies.kind` é adicionado com padrão `json` às bibliotecas existentes. Ordens antigas mantêm o snapshot da estratégia integrada. Scripts novos são imutáveis, identificados pelo conteúdo e com SHA-256 verificado no carregamento. Mesmo nome/versão não aceita conteúdo diferente.

Uma versão associada a qualquer par de demo/real, mesmo desativado, não pode ser removida. Remover versão sem uso preserva snapshots em ordens/relatórios. Catálogo: até 100 arquivos de até 48.000 bytes.

## JSON e Python

Leia `app/strategy_examples/FORMATO_ESTRATEGIA.md` e `FORMATO_PYTHON.md` antes de alterar contratos. JSON interpreta gramática limitada (OHLC, EMA/SMA/RSI simples, comparações/cruzamentos e AND/OR), sem eval/exec. Offsets só olham para trás; sinais de alta e baixa simultâneos geram nenhum sinal.

Python é validado por AST apenas para sintaxe/metadados/interface. O app não importa nem executa esses arquivos. Envia código, janela de até 480 velas fechadas e parâmetros públicos por socket Unix ao `strategy-runner`. O container separado recebe somente esses dados: sem rede, `.env`, banco, chave, credenciais ou Docker socket. É não root, read-only, sem capabilities/no-new-privileges, com CPU/memória/pids/tmpfs limitados. Cada chamada roda em processo novo, com até 1 s de CPU, 2 s de tempo real, 128 MiB e saída limitada. Limites são aplicados antes de ler/executar o código. O cliente espera até 4 s. Timeout/retorno inválido/falha são bloqueios, nunca um sinal de compra.

O runner suporta biblioteca padrão e função `analyze(candles, parameters) -> CALL | PUT | None`. Não promete compatibilidade automática com outros formatos/linguagens, dependências ou dados externos. Não adicione exec no app como fallback se o container estiver ausente. Código enviado por um administrador ainda pode falhar/consumir recursos; a contenção separa o algoritmo das credenciais, não certifica código de terceiros.

## API e permissões

Login obrigatório em todas as páginas privadas/APIs. Admin cadastra/remove scripts, edita pares/limites/contas/Telegram/usuários. Operador acompanha e inicia/para com a configuração salva e altera a própria senha. Permissões são conferidas no backend. Contas, Telegram, biblioteca e usuários são páginas administrativas; operações/limites mostram conteúdo de leitura a operadores.

Novas APIs: `GET/PUT /api/operations`, `GET/PUT /api/limits`; catálogo e uploads em `/api/strategies`; modelos/guias com `?format=json|python`; source e DELETE por ID. PUT de operações/limites exige `mode` e conta esperados na query e rejeita se a conta mudou, prevenindo gravação de um rascunho em outro ambiente.

Demais rotas preservadas: auth, status, accounts, mode, connect, start/stop, symbols, analytics/orders/export, telegram, backtest/report. `/api/settings` é legado e não muda associações explícitas. Mutações exigem `X-Robot-Request: 1`; sem CORS permissivo; CSP e dados inseridos via `textContent`.

Senha scrypt com salt; sessões aleatórias de 32 bytes por SHA-256, cookie HttpOnly/SameSite Strict/Secure por padrão, validade 12 h. Alteração de senha/perfil/estado revoga sessões. Rate limit de login por IP; último administrador e autodesativação protegidos. PATs e Telegram usam Fernet com `data/app.key`, nunca retornam em GET/logs. Preserve banco E chave nos backups.

## Estatísticas, avaliação, alertas e limites

Não somar demo/real/contas/moedas diferentes. Dashboard usa liquidações no período; análise por par soma registros desse par; ranking por hora da Bahia é retrospectivo, mínimo 20 liquidações e ROI positivo. Não escolhe estratégia sozinho nem prevê ganho.

Backtest exige escolher um par cadastrado, captura sua versão/configuração/modo/conta e usa somente o passado, entrada aproximada na abertura seguinte e últimos 30% do arquivo. JSON: até 100 mil velas. Python: até 2 mil e orçamento de 30 s (mais término da chamada em curso). Avaliação bloqueia início/edição; cancelamento espera o trabalho protegido terminar antes de liberar o estado. Não aplica calendário, limites diários, latência ou pagamento variável. Registra versão/hash/par no relatório. Não é comprovação de lucro.

Heartbeat/reconexão e outbox Telegram continuam independentes: falha de alerta não reenvia compra; reconexão deixa o motor parado; contratos conhecidos continuam sendo conferidos. Fila tem deduplicação local e até cinco tentativas, sem garantia de entrega única pela rede. Sem internet/energia, não existe alerta imediato pela própria VPS.

A instalação principal Docker publica só `127.0.0.1:18080`; runner usa apenas volume de socket compartilhado. Supervisor aceita JSON, mas Python importado exige provisionar o runner isolado. Não houve validação autenticada em conta real ou instalação na VPS do usuário. Confira `docs/VALIDACAO.md`.
