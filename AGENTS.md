# Instruções para IAs e agentes que trabalham no BINA

Leia `README.md`, `docs/ARQUITETURA.md` e `docs/VALIDACAO.md` antes de alterar execução, autenticação ou persistência. Este repositório contém um robô de negociação Deriv com suporte a conta real; testes devem usar adaptadores simulados e nunca enviar compras ou mensagens reais automaticamente.

## Invariantes

- O motor inicia parado. Reconexão não reativa compras.
- Não trocar credenciais/modo com motor ativo ou ordem não resolvida.
- O caminho WebSocket oficial deve corresponder exatamente ao modo escolhido. Nunca deduzir o modo somente pelo prefixo do ID da conta.
- Registrar e sincronizar a intenção no SQLite ANTES de enviar `buy`. Uma resposta perdida deve bloquear reenvio e sobreviver a reinícios.
- Manter exclusão de instância e um único worker; não escalar horizontalmente este motor.
- Limites de risco, valores máximos, amostras/fechamento de velas e confirmação de início real são conferidos no backend.
- Separar ordens, estatísticas, parâmetros e moeda entre contas. Não somar demo e real.
- Gerenciamento de usuários, credenciais e parâmetros exige perfil `admin` no backend. `operator` controla o motor e altera apenas a própria senha. Preserve o último administrador ativo e revogue sessões ao alterar senha, perfil ou estado do acesso.
- Tokens nunca retornam em GET/HTML/logs. Senhas usam hash com salt; sessões são revogáveis e armazenadas por hash.
- App ID, ID de conta e PAT da Deriv são cadastrados/alterados exclusivamente pelo dashboard e lidos do banco. O instalador e as ferramentas não devem solicitar ou usar essas credenciais no `.env`.
- Preservar `data/`, `app.key`, `.env` e banco em migrações/atualizações. Nunca versionar segredos ou backups.
- Telegram é independente do motor. Falha de mensagem não deve reenviar uma compra.
- Não chamar uma estratégia de lucrativa/comprovada sem dados verificáveis. Dados sintéticos dos testes não são evidência financeira.
- Estratégias importadas são JSON declarativo BINA v1, nunca Python/JS executado. Leia `app/strategy_examples/FORMATO_ESTRATEGIA.md` antes de alterar a gramática. Apenas admin gerencia `/strategies`; mudanças exigem motor parado e nenhuma pendência/avaliação. Preserve a seleção por modo, a versão imutável, o hash e metadados nas ordens antes de comprar. Scripts não podem alterar limites ou acessar credenciais.
- Ranking de horários é retrospectivo, com mínimo de amostra; não deve alterar o robô sozinho.

## Validação

```bash
python -m unittest discover -s tests -v
node --check app/static/app.js
node --check app/static/login.js
bash -n deploy/start.sh deploy/prepare-aapanel.sh
```

Teste migração do banco anterior, isolamento entre contas, autenticação, rejeições e respostas perdidas ao alterar essas áreas. Não publique mudanças sem descrever o que foi verificado e quais integrações continuam sem validação autenticada.

## Páginas

Cada área tem URL e documento próprios, com layout comum em `app/templates/layout.html` e conteúdo em `app/templates/pages/`, renderizados por `app/pages.py`. Não reunir novamente áreas em uma página longa nem usar âncoras do dashboard como itens de menu. O JavaScript compartilhado deve funcionar com elementos ausentes nas outras páginas. Contas, Telegram e usuários exigem administrador; a senha pessoal fica em `/profile`.

## Organização

Backend FastAPI em `app/`; templates de páginas em `app/templates/`, JavaScript/CSS sem framework em `app/static/`; scripts de aaPanel em `deploy/`; testes em `tests/`; documentação em `docs/`. O projeto usa SQLite, não requer MySQL. Para instalação, o ponto de entrada ASGI é `app.main:app`. Não use servidor WSGI.
