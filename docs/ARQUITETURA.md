# BINA — arquitetura e contexto para IA

## Escopo

Painel de uma instalação em VPS, com administradores e operadores e um motor ativo por banco. Todos os usuários compartilham o robô, contas Deriv, configurações e histórico da instalação; não há isolamento por cliente/tenant. Negocia contratos Deriv CALL/PUT pela regra integrada EMA/RSI ou por script JSON declarativo, com credenciais demo e real separadas. Não é carteira de terceiros, serviço de saques ou estratégia com rentabilidade demonstrada.

## Componentes

| Arquivo | Responsabilidade |
|---|---|
| `app/main.py` | Ciclo de vida, autenticação das rotas, contas, seleção de modo, API e arquivos da UI |
| `app/auth.py` | Usuários SQLite, scrypt, sessões por hash, expiração, revogação e rate limit |
| `app/strategies.py` | Validação, interpretação de regras, biblioteca imutável e seleção por modo |
| `app/strategy_examples/` | JSON base e contrato do formato para IAs/desenvolvedores |
| `app/core.py` | Configuração validada, indicadores, diário durável, métricas e backtest aproximado |
| `app/broker.py` | REST de OTP, validação do modo/endereço e RPC WebSocket da API nova Deriv |
| `app/engine.py` | Estratégia em velas fechadas, controles, compra, liquidação, heartbeat e reconexão |
| `app/integrations.py` | Criptografia Fernet de tokens e fila persistente Telegram |
| `app/pages.py` e `app/templates/` | Rotas de página, layout comum e fragmentos independentes de cada área |
| `app/static/` | Login, JavaScript compartilhado e CSS responsivo |
| `tools.py` | Backup, recuperação de senha e conferência manual de ordens |
| `deploy/` | Preparação Python para aaPanel e exemplo de proxy |

## Ciclo de uma operação

1. O operador entra, escolhe demo/real, conecta e inicia. Iniciar real exige `confirm_real=true` no backend.
2. O motor confere contratos conhecidos ainda abertos; se houver pendência incerta, não compra.
3. Valida limites do dia, janela de horários, intervalo mínimo, calendário (se ativo), relógio e histórico.
4. Considera apenas velas encerradas. A estratégia selecionada por modo pode gerar CALL/PUT; regras conflitantes não geram entrada.
5. Obtém saldo e proposta; confere pagamento mínimo e preço máximo autorizado. Descarta sinal atrasado.
6. Insere ordem `pending`, com restrição de unicidade conta/símbolo/vela, e faz commit durável.
7. Envia a compra uma única vez. Resposta válida gera `open` com ID; rejeição explícita gera `rejected`; resposta perdida/inválida gera `uncertain` e pausa o motor.
8. Consulta `proposal_open_contract` até `is_sold`. Grava lucro/prejuízo líquido como `settled`; zero é contado como empate/devolução.
9. Coloca alerta na fila. O envio Telegram não integra a transação da compra.

Uma interrupção no meio do envio deixa `pending`; esse estado também bloqueia novas entradas. Não há alegação de exactly-once pela rede: a garantia local é não reenviar uma intenção registrada sem conferência. A ferramenta `reconcile` requer identificação manual do contrato no extrato e confirma os principais campos. `no-purchase` é declaração explícita do operador, não prova automatizada.

## Persistência

SQLite com WAL e `synchronous=FULL`. Todas as consultas de estado do servidor usam o mesmo event loop; não compartilhe essa conexão com threads. Apenas o cálculo de backtest, que recebe objetos sem conexão, vai para `asyncio.to_thread`.

| Tabela | Conteúdo |
|---|---|
| `users` | Usuário, hash scrypt, criação, perfil `admin`/`operator` e estado ativo |
| `sessions` | SHA-256 do token aleatório, usuário e validade |
| `login_attempts` | Falhas recentes por IP, janela de 15 minutos |
| `config` | Parâmetros independentes: ID 1 demo, ID 2 real |
| `integrations` | Contas, modo selecionado e preferências; tokens criptografados |
| `orders` | Intenção e ciclo da compra, conta, tipo, moeda, resultado e ID/nome/versão/SHA-256 da estratégia |
| `strategies` | JSON normalizado, hash e data de versões imutáveis |
| `logs` | Últimos eventos administrativos/operacionais |
| `reports` | Avaliações históricas aproximadas |
| `notifications` | Outbox Telegram, tentativas e resultado de entrega |

A migração adiciona `mode` e `currency` à tabela antiga. Ordens antigas são marcadas demo; moeda em branco só é preenchida após consultar a conta correspondente. O histórico anterior é preservado. O banco da versão 1 não tinha usuários: o primeiro administrador é criado a partir do `.env`.

`data/app.key` é criado uma vez com permissão 600 e deve acompanhar os backups do banco. Fernet protege o token armazenado; quem obtiver banco e chave pode decifrá-lo. Permissões do servidor continuam essenciais. Não gere uma nova chave para uma base existente, não a envie ao GitHub e não remova `data/` ao atualizar.

## Páginas e navegação

Cada área tem URL própria, renderizada no servidor com `app/templates/layout.html` e apenas o fragmento solicitado em `app/templates/pages/`. `/` contém resumo e controles; `/market`, mercado/calendário; `/strategy`, parâmetros; `/strategies`, biblioteca de scripts (admin); `/analytics`, horários; `/backtest`, avaliação; `/history`, ordens/exportação; `/activity`, diário; `/settings`, contas; `/telegram`, alertas; `/users`, administração de acessos; `/profile`, senha pessoal. Não há seções ocultas de outras páginas no documento, nem navegação de menu por âncoras. Login é obrigatório em todas. Contas, Telegram e usuários exigem administrador; operadores são redirecionados para `/profile`. O JavaScript registra controles apenas quando os elementos estão presentes e só consulta a análise por período nas páginas que a utilizam.

## Autenticação

Senha com scrypt `N=131072`, `r=8`, `p=1`, salt individual de 16 bytes. Sessões usam 32 bytes aleatórios e são armazenadas por SHA-256, com expiração absoluta em 12 horas. Cookies HttpOnly, SameSite Strict e Secure por padrão. Troca/recuperação de senha revoga todas as sessões.

Cinco falhas por IP em 15 minutos bloqueiam novas tentativas nesse IP. O proxy local deve encaminhar IP real corretamente; não aceite cabeçalhos falsificáveis de clientes externos. O sistema não inclui MFA nem recuperação por email; a recuperação é local por terminal da VPS. Não há cadastro público de usuários.

A página `/profile` permite trocar a própria senha. A página `/users` permite aos administradores criar usuários, redefinir senhas de outros acessos, alterar perfis e desativar/reativar contas. Novos usuários usam `operator` por padrão. O operador acompanha dados e pode controlar o motor com as contas/limites existentes, inclusive iniciar real com a confirmação explícita já exigida; ele não altera usuários, credenciais, Telegram ou parâmetros de risco/estratégia.

As dependências `authenticated` e `administrator` aplicam as permissões no backend. A sessão sempre consulta o perfil/estado ativo atual no banco. A UI oculta o que não é permitido, mas não é a camada de autorização. Atualizações de perfil/estado e redefinições de senha revogam sessões. Não é permitido desativar/destituir o próprio administrador nem remover o último administrador ativo. Redefinir a própria senha pelo endpoint administrativo é bloqueado: use a rota pessoal com a senha atual.

A migração adiciona `role='admin'` e `active=1` a usuários existentes, preservando IDs, hashes de senha, sessões válidas e histórico. O administrador inicial continua sendo criado só quando a tabela está vazia. Nomes novos têm 3–80 letras ASCII/números/ponto/hífen/sublinhado, sem duplicatas inclusive por diferença apenas de maiúsculas/minúsculas. Respostas públicas não incluem hash ou senha. As senhas permanecem entre 16 e 256 caracteres.

Operações mutáveis exigem `X-Robot-Request: 1`, sessão válida e políticas SameSite. Não há CORS permissivo. CSP restringe scripts/estilos a arquivos da própria origem; mensagens e dados são inseridos no DOM via `textContent`, não HTML arbitrário.

## Modo e moeda

O modo selecionado é persistido, mas não o estado de execução. Após reiniciar, o motor fica parado e desconectado. Trocar de conta exige ausência de operação pendente em todo o banco. O backend substitui a conexão, limpa cotações/sinais/saldo em memória e carrega parâmetros do modo escolhido.

Credenciais e saldos vêm do servidor, nunca de JavaScript confiável por presunção. A URL de OTP só é aceita em `wss://api.derivws.com/trading/v1/options/ws/{modo}`. As estatísticas são filtradas pela conta e pelo modo; análises monetárias também filtram a moeda. O aplicativo não converte moedas. Operações manuais fora do BINA não são importadas para o diário.

O cadastro e a alteração de App ID, ID de conta e PAT da Deriv são feitos em **Contas Deriv**, pelas rotas autenticadas `/api/accounts/{modo}`. O banco é a fonte exclusiva dessas credenciais, inclusive para `tools.py`. `configure.py` gera apenas a configuração de acesso inicial e execução; não solicita dados da corretora. Variáveis antigas da Deriv no ambiente são ignoradas e não sobrescrevem o banco. Para instalações antigas sem conta no banco, o operador cadastra os valores no dashboard; nenhum arquivo antigo é removido automaticamente.

Se uma base antiga contém ordens pendentes mas nenhuma conta configurada no banco, o dashboard permite restaurar somente o cadastro da mesma conta e modo vinculados a todas essas ordens. Isso não troca a conta nem inicia o motor: apenas permite conectar para conferir os contratos. Depois de restaurado o cadastro, o bloqueio normal de alterações enquanto houver pendências continua valendo.

## Heartbeat e reconexão

Com conexão ativa, saldo/conexão é conferido a cada 30 segundos, inclusive com motor parado. Uma falha pausa entradas, enfileira alertas e agenda reconexão com espera crescente, até 300 segundos. Após recuperar a conexão, consulta ordens conhecidas e permanece parado. A intenção de operar precisa ser dada novamente pelo usuário.

Parar entradas não fecha contratos. Não há cancelamento de um pedido `buy` que já tenha sido enviado. A resposta do botão de parada espera a seção crítica terminar; o diário continua necessário para casos em que a resposta de compra se perde.

## Telegram

Bot token criptografado no banco. GET retorna apenas presença do token, preferências, estado e histórico de entrega. Mensagens contêm modo, conta, ativo, contrato e resultado, sem tokens/senhas.

`emit` grava na outbox sem chamar rede. Um worker independente envia pelo `sendMessage` oficial, em texto simples, com timeout e até cinco tentativas. Destino alterado, token alterado ou desativação cancela itens antigos em fila. Há deduplicação local de eventos repetidos por 60 segundos. A rede não garante entrega única: resposta perdida pode duplicar aviso.

Sem internet ou energia a própria VPS não consegue emitir um alerta imediato. Fila e tentativas não substituem monitor externo da máquina. A UI mostra falhas e tentativas esgotadas.

## Biblioteca de estratégias

O contrato está em `app/strategy_examples/FORMATO_ESTRATEGIA.md` e o arquivo base em `app/strategy_examples/estrategia_base.json`. `Strategy` valida uma gramática JSON limitada, sem `eval`, `exec`, imports ou acesso ao sistema. Regras comparam OHLC e até 12 indicadores EMA/SMA/RSI simples; offsets só olham para trás. Janela máxima de 480 velas, até 80 nós e profundidade 6, arquivo até 48.000 bytes, catálogo até 100 scripts. CALL e PUT simultâneos resultam em nenhum sinal.

`StrategyStore` usa a conexão SQLite do journal no mesmo event loop. O upload ignora nomes como caminho e persiste somente o conteúdo normalizado. Identificador é derivado de SHA-256; carregamento confere integridade. Mesmo nome/versão não aceita conteúdo diferente. Não há edição de uma versão: importe outra. As chaves `strategy_demo` e `strategy_real` em `integrations` guardam IDs independentes; ausência usa `builtin:ema-rsi`, mas um ID salvo inválido não recebe fallback silencioso. A migração preserva ordens e atribui à estratégia integrada os registros legados.

Cadastro, seleção e remoção são administrativos, sob `engine.gate`, com motor parado, nenhuma pendência em todo o banco e nenhuma avaliação. A integrada e versões selecionadas em qualquer modo não podem ser removidas. Remoção preserva os snapshots gravados em ordens e relatórios. Operadores consultam a estratégia atual pelo status, mas não gerenciam scripts.

O motor aplica os mesmos controles de dados, risco, calendário, preço e compra antes/depois do sinal. `Journal.reserve` grava os metadados da versão antes de enviar buy. O backtest recebe um objeto validado e parâmetros capturados antes de ir para thread, sem conexão SQLite. A janela do script por decisão é idêntica à do motor e recebe somente o passado. `engine.evaluating` bloqueia início e mudanças de estratégia até o cálculo terminar; é limpo mesmo em erro. O relatório registra a versão/hash/modo/conta capturados. A seleção não muda automaticamente após um teste.

APIs: `GET/POST /api/strategies`, `POST /api/strategies/validate`, `GET /api/strategies/template`, `GET /api/strategies/guide`, `PUT /api/strategies/selection/{demo|real}`, `GET /api/strategies/{id}/source`, `DELETE /api/strategies/{id}`. Todas exigem admin; operações mutáveis também exigem o cabeçalho de proteção. Campos de API não aceitam caminhos de arquivo no servidor.

## Estatísticas e avaliação

A API de análise usa liquidações dentro do período escolhido. Agrupamento por hora usa a hora de entrada na Bahia; curva diária usa o dia da liquidação. ROI = resultado/entradas. Ranking exige pelo menos 20 liquidações por faixa e lucro positivo, escolhendo maior ROI. É uma descrição do histórico, sem ajustar parâmetros nem recomendar lucro futuro.

O backtest é separado do diário conectado. Usa OHLC e pagamento fixo, simula entrada na abertura seguinte e não aplica calendário, limites diários ou latência. Últimos 30% do CSV são o trecho de avaliação, mantendo regras fixas. Não inserir resultados desse modelo nas tabelas de ordens ou nas métricas de conta real.

## APIs principais

| Grupo | Rotas |
|---|---|
| Sessão | `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `PUT /api/auth/password` |
| Usuários (admin) | `GET /api/users`, `POST /api/users`, `PUT /api/users/{id}`, `PUT /api/users/{id}/password` |
| Contas | `GET /api/accounts`, `PUT /api/accounts/{demo|real}`, `POST /api/mode`, `POST /api/connect` |
| Motor | `GET /api/status`, `PUT /api/settings`, `POST /api/start`, `POST /api/stop` |
| Estatísticas | `GET /api/analytics?days=30`, `GET /api/orders?limit=100&offset=0`, `GET /api/export` |
| Telegram | `GET /api/telegram`, `PUT /api/telegram`, `POST /api/telegram/test` |
| Mercado/testes | `GET /api/symbols`, `POST /api/backtest`, `GET /api/report` |
| Serviço | `GET /health` sem dados privados |

## Limites atuais

Uma instalação/um motor com acessos compartilhados; não implementar múltiplos workers nem isolamento por cliente sem redesenhar coordenação. SQLite é o banco do sistema, não MySQL do aaPanel. Não há provedor de notícias contratado ou dados históricos reais embutidos. Nenhuma credencial real foi fornecida e não houve ordem autenticada na entrega. Inspeção visual e build no ambiente de destino precisam ser confirmados conforme `VALIDACAO.md`.
