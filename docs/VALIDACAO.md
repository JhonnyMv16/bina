# Validação da versão 2.3.0

Data: 03/12/2026.

## Verificado neste ambiente

- 70 testes Python (`unittest`) passaram.
- Sintaxe de `app/static/app.js` e `login.js` validada com `node --check`.
- Scripts de instalação/inicialização validados com `bash -n`.
- Código Python compilado sem erros de sintaxe.
- HTML inspecionado estruturalmente: IDs únicos e nenhuma referência estática do JavaScript a um ID inexistente.
- API testada localmente: login/logout, cookies, proteção das rotas, cadastro/alternância de conta, configuração Telegram, upload CSV, relatório e exportação.
- Banco antigo recebe colunas novas sem apagar histórico; dados privados não são incluídos no Git.

Os testes abrangem respostas de compra perdidas, persistência de pendência, duplicação de intenção, limite de perdas, horário da Bahia, filtros externos, pausa durante proposta, recusa explícita e exclusão de dados futuros na avaliação. Também verificam senha com salt, sessões por hash/revogação, rate limit, modo da URL oficial, separação monetária e fila Telegram.

## Ajuste de configuração pelo dashboard

App ID, token e ID da conta são cadastrados exclusivamente no painel e persistidos no banco. Foram adicionados testes de instalação sem perguntas de corretora, preservação do `.env` existente, ausência de fallback para credenciais de ambiente, edição/reinício das contas demo e real e restauração segura do cadastro de conta antiga com pendências. Nenhuma integração externa foi acionada por esses testes.

## Porta e atualização da instalação

A porta padrão é **18080** no processo Python, no servidor do container, no healthcheck Docker, no mapeamento local do Compose e nos exemplos de proxy do aaPanel. A configuração foi conferida para manter esses pontos consistentes. A documentação inclui consulta de saúde após iniciar e os comandos de atualização do GitHub seguidos de reconstrução da imagem. Nenhuma porta foi alterada diretamente em uma VPS do usuário.

## Usuários e senhas

A página `/users` permite criar usuários, definir perfil, desativar/reativar acessos e redefinir senhas como administrador. A página `/profile` permite alterar a própria senha com confirmação da atual. As permissões são verificadas no backend, incluindo bloqueio de operadores nas rotas administrativas. Mudanças de senha/perfil/estado revogam sessões.

Os testes verificam migração de usuários antigos sem alteração de IDs/hashes/sessões, manutenção de um administrador ativo, bloqueio de autodesativação/rebaixamento, rejeição de cadastro público e CSRF, senhas protegidas, nomes duplicados e ciclo de troca/redefinição de senha. Todos usam usuários fictícios em bancos temporários. Não foram criados acessos na VPS do usuário. O HTML foi inspecionado quanto a IDs únicos e referências do JavaScript; a conferência visual em navegador continua pendente.

## Páginas independentes

Áreas separadas em documentos próprios, com layout e menu comuns renderizados no servidor. Os testes verificam conteúdo exclusivo por URL, navegação ativa, IDs únicos, ausência de âncoras de seção e login/perfil para cada página. A inicialização JavaScript foi exercitada em DOM simulado para 20 combinações de rota/perfil, incluindo atualização de estado e seleção de período, sem serviços externos; não substitui inspeção visual em navegador.

## Scripts e seleção de estratégias

Validação de formato JSON e limites, rejeição de executáveis, chaves duplicadas, NaN, campos desconhecidos e offsets futuros; regras de cruzamento/AND/OR, SMA/EMA/RSI, conflito de sinais, backtest sem dados futuros; persistência e seleção independente demo/real, versões imutáveis e hash. Testada migração de ordens antigas sem apagar IDs ou pendências. APIs exercitadas para validar, importar, selecionar, baixar, remover e avaliar a estratégia escolhida, com bloqueios de perfil, CSRF, execução, avaliação e compras pendentes. Motor simulado confirma execução da estratégia customizada, metadados da ordem, limites, pausa, confirmação real e bloqueio de script adulterado. Nenhuma compra real foi enviada.

## O que esses testes não comprovam

As respostas Deriv e Telegram nos testes são simuladas. Não houve envio de operação autenticada, movimentação de conta real ou mensagem real. Dados do backtest dos testes são sintéticos e não demonstram rentabilidade.

Não há token do usuário, VPS configurada, domínio HTTPS ou provedor de calendário configurado. A conexão externa e as condições dos contratos precisam ser verificadas em demo na instalação final.

A inspeção visual em navegador não foi concluída: o navegador local estava indisponível e o download foi bloqueado. O CSS contém layouts responsivos e foram verificadas estrutura/sintaxe, mas isso não substitui uma conferência visual no celular.

Não há Docker neste ambiente. O workflow do GitHub foi preparado para executar testes e build Docker; o estado do workflow deve ser consultado em Actions, sem presumir aprovação. A instalação real no aaPanel não foi realizada.

## Antes da utilização com dinheiro real

Validar a conexão demo, ativo/vencimento/pagamento, envio e liquidação, pause, perda de rede, limites, restauração de backup e recebimento Telegram na VPS. A estratégia permanece experimental. Nenhum resultado lucrativo real foi fornecido ou comprovado.
