# Validação BINA 3.2.1

Data: 03/12/2026.

## Escopo

Suíte de 139 testes Python. Neste ambiente, 138 passaram e a integração por socket Unix é omitida exclusivamente porque o ambiente bloqueia criação de sockets; o workflow Linux do GitHub executa essa integração e os testes dos containers. Consulte Actions para o resultado final da publicação.

Verificadas sintaxe Python, JavaScript (app, login e operações), scripts bash, estrutura HTML (IDs únicos e referências existentes), navegação/perfis e links de documentação. O smoke test de UI usa DOM/API simulados para 22 combinações de página/perfil: separação do dashboard, permissões, limite de cinco linhas, estratégia explícita sem default em linhas novas e serialização do plano com conta/modo esperados. Também verifica busca/seleção PAT, configuração/redirecionamento OAuth, limpeza do retorno e submissão da capacidade da conta. Isso não é inspeção visual em navegador.

## Execução e persistência

Testes cobrem cinco contratos distintos em cinco pares, estratégias diferentes por par, não repetição da mesma vela, desativação, capacidade global, exposição e reserva de perdas, pausa durante proposta, confirmação real, rejeição explícita, compra incerta bloqueando todos os pares, liquidação enquanto parado e isolamento por conta/modo/moeda. Perdas consecutivas seguem a ordem de liquidação. Migração preserva plano/limites antigos e não recria uma associação após o usuário esvaziar o plano. Usuários, senhas, sessões, credenciais, parâmetros e histórico continuam cobertos pelos testes anteriores.

Regras JSON são verificadas quanto a limites, chaves duplicadas, campos/indicadores desconhecidos, NaN, offsets futuros, cruzamentos, grupos e sinais conflitantes. Backtests recebem somente o passado e registram a versão/par usados. Catálogo verifica integridade, duplicação e imutabilidade; versões em uso não são removidas.

## Limites individuais e parada automática

Testados isolamento de metas e perdas por par, base em resultado líquido, reserva da próxima entrada, contratos abertos sem encerramento prematuro, parada por meta/perda/quantidade/perdas seguidas, persistência em banco, troca de conta/modo/dia, edição/reinclusão sem reset e novo ciclo preservando ordens. Motor simulado confirma que um par encerra e outro continua, e que todos encerrados impedem reinício global sem rearmar. APIs conferem pausa por operador, reset financeiro administrativo, pendências, confirmação real e contexto esperado. Migração de limites antigos para linhas individuais é idempotente. Capacidade da conta tem somente quantidade e total em aberto.

## Python separado

Metadados são analisados sem executar o código no app. Testes do subprocesso usam scripts conhecidos para biblioteca padrão, retorno inválido, CPU infinita e excesso de saída. A integração Unix no CI exercita o cliente real, serviço, upload Python, download do modelo e fonte, associação por par e backtest, confirmando que variável de teste do processo web não chega ao worker.

O workflow constrói imagens web/runner, valida Compose e executa smoke do container sem rede/read-only/não root/sem credenciais, conferindo CPU e ausência do volume de dados. Também sobe os serviços com `.env.example` vazio, sem corretora/Telegram, e verifica o socket entre containers; não solicita conexão/compra. Nenhuma operação ou mensagem real é usada nos testes.

## Limitações da validação

Não há Docker nem permissão de sockets neste executor local; checks de container/socket dependem do CI. A inspeção visual em navegador e a instalação no aaPanel do usuário não foram realizadas. As integrações Deriv/Telegram nos testes são simuladas, sem tokens reais, ordem autenticada, mensagem real ou histórico financeiro comprovado. Dados sintéticos de avaliação não demonstram rentabilidade.

A estratégia escolhida precisa ser validada em demo na instalação final, incluindo disponibilidade de ativo/contrato, horários, limites, latência, liquidação, falhas de rede, restauração e alertas. Nenhuma compatibilidade automática com arquivos de outras linguagens é alegada; Python segue contrato, biblioteca padrão e limites documentados.

## Preservação da instalação

Porta web 18080 e bloco Apache permanecem iguais. App ID/PAT/conta são configurados exclusivamente no painel/banco; arquivos `.env`, dados e chave não são sobrescritos pelo update. O runner não abre porta e não recebe esses dados. Uma atualização reinicia o motor parado. Contas demo/real e planos continuam separados; não existe mais seleção global de estratégia por modo.

## PAT e OAuth 2.0

Provedor simulado testa cabeçalhos PAT/OAuth, normalização por lista permitida, modo ausente/ambíguo, conta duplicada, erros sem exposição de resposta, PKCE, state/cookie de uso único, expiração do fluxo, recusa de autorização e revogação da sessão. Testes de API verificam administração/CSRF, isolamento entre sessões, seleção explícita, persistência cifrada e expiração OAuth, sem troca/início automático de conta. Renovação com pendências só aceita mesma conta/modo/aplicativo/método; preserva pendências e não inicia motor. OTP OAuth continua validando caminho demo/real exato. Token expirado bloqueia novas ordens/início e preserva consultas de contratos existentes enquanto conectados. Configuração manual anterior e atualização de dados continuam cobertas.

A correção do formulário de capacidade remove conversões de campos que agora pertencem às operações individuais; o smoke test submete o formulário e confere seus dois campos numéricos e contexto conta/modo. Nenhum teste autentica na Deriv de verdade, recebe consentimento real ou envia ordens. O aplicativo OAuth ainda precisa ser cadastrado/permitido pela Deriv e testado em demo no domínio final.

## Correção de símbolos e estado da conexão (3.2.1)

Regressão reproduz EURUSD recusado como InvalidSymbol e confirma validação do código oficial frxEURUSD antes de ligar o motor, sem desconectar a conta. Testes passam respostas JSON de catálogo/saldo/relógio/velas pelo adaptador Deriv real com transporte simulado, até a análise sem sinal e sem compra. Recusa de mercado pausa entradas preservando o socket; timeout de transporte registra etapa/tipo seguro, desconecta e agenda reconexão sem retomar compras. Respostas incompletas de velas são bloqueadas sem expor payload. Conectar repetidamente é idempotente.

O smoke de UI confere ocultação/desativação do botão Conectar quando já conectado, retorno do controle quando desconectado e correção explícita EURUSD → frxEURUSD no rascunho ao carregar o catálogo, exigindo salvar antes de iniciar.

Houve consulta pública de leitura à API oficial, sem conta/token: EURUSD retornou InvalidSymbol; active_symbols retornou frxEURUSD como EUR/USD; ticks_history de frxEURUSD retornou velas OHLC. Isso valida dados públicos e a causa relatada, sem comprovar execução autenticada na conta do usuário. Testes automatizados permanecem simulados e sem ordens/mensagens reais.
