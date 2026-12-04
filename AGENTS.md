# Instruções para IAs e agentes que trabalham no BINA

Leia `README.md`, `docs/ARQUITETURA.md` e `docs/VALIDACAO.md` antes de alterar execução, autenticação ou persistência. Este repositório contém um robô de negociação Deriv com suporte a conta real; testes devem usar adaptadores simulados e nunca enviar compras ou mensagens reais automaticamente.

## Invariantes

- O motor inicia parado. Conforme autorização do usuário, reconexão temporária pode retomar somente pares anteriormente autorizados quando a política auto_resume estiver ativa. Reinício da aplicação nunca retoma compras.
- Não trocar credenciais/modo com motor ativo ou ordem não resolvida.
- O caminho WebSocket oficial deve corresponder exatamente ao modo escolhido. Nunca deduzir o modo somente pelo prefixo do ID da conta.
- Registrar e sincronizar a intenção no SQLite ANTES de enviar `buy`. Uma resposta perdida deve bloquear reenvio e sobreviver a reinícios.
- Manter exclusão de instância e um único worker; não escalar horizontalmente este motor.
- Limites de risco, valores máximos, amostras/fechamento de velas e confirmação de início real são conferidos no backend.
- Separar ordens, estatísticas, parâmetros e moeda entre contas. Não somar demo e real.
- Gerenciamento de usuários, credenciais e parâmetros exige perfil `admin` no backend. `operator` controla o motor e altera apenas a própria senha. Preserve o último administrador ativo e revogue sessões ao alterar senha, perfil ou estado do acesso.
- Tokens nunca retornam em GET/HTML/logs. Senhas usam hash com salt; sessões são revogáveis e armazenadas por hash.
- App ID, ID de conta e PAT da Deriv são cadastrados/alterados exclusivamente pelo dashboard e lidos do banco. O instalador e as ferramentas não devem solicitar ou usar essas credenciais no `.env`.
- OAuth usa Authorization Code + PKCE S256, state de uso único e cookie de fluxo HttpOnly/Lax vinculado à sessão admin original; a sessão principal permanece Strict. Troca de código só no backend. Leia `docs/CONEXAO_DERIV.md` e `app/deriv_auth.py` antes de alterar esse fluxo. Nunca deduza modo pelo prefixo da conta. Descoberta usa somente GET; OAuth solicita somente trade, sem refresh token. Expiração bloqueia propostas/compras e exige nova autorização manual. Seleção final é explícita e não inicia/conecta o motor. Exceção controlada para pendências: renovar somente a mesma conta/modo/aplicativo/método verificados pela Deriv, com motor parado, preservando todas as ordens. Não permitir essa exceção para trocar de conta ou limpar pendências.
- Preservar `data/`, `app.key`, `.env` e banco em migrações/atualizações. Nunca versionar segredos ou backups.
- Telegram é independente do motor. Falha de mensagem não deve reenviar uma compra.
- Não chamar uma estratégia de lucrativa/comprovada sem dados verificáveis. Dados sintéticos dos testes não são evidência financeira.
- Estratégias JSON são declarativas; estratégias Python usam exclusivamente o container sem credenciais `strategy-runner`, nunca `exec` no app. Leia também `app/strategy_examples/FORMATO_PYTHON.md`. Leia `app/strategy_examples/FORMATO_ESTRATEGIA.md` antes de alterar a gramática. Apenas admin gerencia `/strategies`; mudanças exigem motor parado e nenhuma pendência/avaliação. Preserve a associação explícita por par (até cinco), a versão imutável, o hash e metadados nas ordens antes de comprar. Scripts não podem alterar limites ou acessar credenciais.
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

- Uma compra incerta em qualquer par bloqueia todas as novas entradas. Meta/perda e contadores são por ciclo persistente de cada par; o motor usa `OperationCycles` e `capacity_reason`, sem meta diária global. `Novo ciclo` é administrativo, preserva histórico e exige confirmação real. Edição/reinício/meia-noite não liberam par encerrado. Orçamento individual reserva contratos abertos; máximo de um contrato por par e até cinco no total. Cooldown é por par. Perdas consecutivas seguem a ordem de liquidação. Não confundir instâncias de cálculo Python com workers de negociação: apenas o app pode comprar, com um único worker.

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
