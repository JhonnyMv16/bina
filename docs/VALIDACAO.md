# Validação BINA 3.4.0

Data: 03/12/2026.

## Verificações

Suíte de 180 testes Python: 179 passaram localmente e um teste de integração por socket Unix foi omitido porque este executor bloqueia sockets. O CI Linux do GitHub executa essa integração e verifica os containers. Consulte Actions para o resultado da publicação.

Sintaxe JavaScript, scripts bash, IDs/estrutura das páginas, links e navegação/perfis também verificados. O smoke de DOM/API simulados cobre 23 combinações de página/perfil: início/parada individual, cadastro enquanto outro par analisa, formulário limpo após salvar, edição de registros salvos, limite de cinco moedas, dropdown carregado da API, alerta de conta real não vinculada, calendário, OAuth/PAT e capacidade da conta. Não equivale a inspeção visual em navegador.

## Motor, limites e persistência

Mantidas verificações anteriores de intenção persistida antes de comprar, compra incerta sem reenvio, cinco contratos em cinco pares, um por par, exposição global, estratégia explícita/versionada, liquidação parado e isolamento conta/modo/moeda. Ciclos financeiros preservam meta, perda, contadores e bloqueios em reinício/edição/mudança de dia; novo ciclo mantém histórico e exige confirmação real. Usuários, senhas, sessões, criptografia e notificações permanecem cobertos.

Novos testes confirmam que início individual não ativa outros pares; adicionar a segunda análise mantém a primeira; parar um par durante sua proposta impede a compra sem parar o outro; parar/iniciar não redefine seu ciclo; contratos continuam liquidando enquanto a análise está parada. Confirmação real, conta esperada, compra incerta e limites financeiros são conferidos no backend. Parada durante conexão/validação invalida o início original, sem retomada posterior.

APIs incrementais permitem cadastro com outros pares ativos e contratos confirmados de outros pares. Edição/remoção do alvo ativo ou com contrato é recusada. Compra incerta, avaliação, perfil sem permissão, conta/modo divergentes, duplicação e sexto par são bloqueados. Cadastro nunca inicia análise implicitamente, inclusive em sessão legada de start-all. Cadastro/edição/remoção não apagam ordens nem ciclos.

## Dados, autenticação e calendário

Adaptador simulado confere catálogo oficial de símbolos, rejeição de EURUSD com sugestão frxEURUSD, análise com dados OHLC válidos, respostas inválidas, distinção entre recusa de mercado e transporte e diagnósticos sem payloads/segredos. Em versão anterior, consulta pública real sem token confirmou EURUSD inválido, frxEURUSD válido e retorno de velas; isso não comprova execução autenticada.

PAT/OAuth usam provedores simulados: cabeçalhos corretos, PKCE S256, state/cookie de uso único, sessão admin, expiração, negação, isolamento entre sessões, seleção explícita, persistência cifrada e renovação somente da mesma conta/aplicativo/método durante pendências. OTP continua validando caminho demo/real exato. Tokens expirados bloqueiam novas ordens. Conta real ausente recebe diagnóstico de vinculação; não há verificação autenticada de ativação na Deriv do usuário.

Calendário usa HTTP simulado: parse de ISO com fuso, descarte de baixo impacto, moeda correspondente, exclusão de sintéticos, semana vencida, formato inválido, cache persistente de uma hora, falha HTTP 429 sem repetição excessiva, erro visível e bloqueio de filtro. Fonte normalizada anterior continua coberta. Nenhum teste automatizado baixa o calendário real. O acesso direto à exportação pública neste executor recebeu HTTPError, então a disponibilidade da fonte na VPS do usuário ainda precisa ser conferida; o sistema mostra a falha e não inventa eventos.

## Scripts e infraestrutura

JSON verifica gramática/limites, offsets futuros, sinais conflitantes, integridade e imutabilidade de versões. Python roda em container separado, sem rede/credenciais/dados, com limites de CPU/memória/tempo/saída. Testes do CI verificam upload, associação, source e socket, com ausência de variável secreta no processo isolado. Backtests são aproximados e não comprovam lucro.

O workflow constrói web e runner, valida Compose e sobe os serviços para verificar o socket, sem conectar à corretora nem enviar mensagens. Nenhuma operação ou mensagem real foi enviada nos testes. Não há Docker neste executor local; os checks dos containers dependem do CI.

## Limitações e preservação

Não houve inspeção visual em navegador, instalação/acesso à VPS do usuário, consentimento OAuth real, ordem autenticada, mensagem Telegram real ou validação financeira. Disponibilidade de produto/ativo/contrato, latência, liquidação e alertas precisam ser conferidos em demo na instalação final. A fonte pública do calendário pode negar consultas, limitar o IP, mudar formato ou atrasar atualizações; não fornece garantia de disponibilidade nem resultado publicado em tempo real.

Atualizar preserva `.env`, dados, `app.key`, histórico, usuários, scripts, contas e planos. Porta 18080 e bloco Apache permanecem. O motor inicia parado. O conjunto de pares em execução é temporário e não é restaurado automaticamente; limites/ciclos permanecem persistentes. OAuth é o fluxo em destaque; PAT e cadastro manual continuam em seções avançadas recolhidas.

## Confiabilidade, salvamento e IA (3.4)

Testes novos cobrem retomada somente dos pares antes autorizados, política desligada, parada manual, configuração/conta/moeda alterada, reinício e compra incerta. O timeout da consulta de relógio é reproduzido no loop e a recuperação permite uma entrada posterior pelas guardas normais. Contrato confirmado aberto é consultado e não recomprado. Ciclos financeiros não são zerados.

Cadastro e edição aceitam a mesma meta válida. Entrada acima da perda individual retorna valores/campo; entrada acima da capacidade compartilhada mostra entrada, capacidade e caminho para corrigir, sem elevar o limite. Revisar a capacidade explicitamente permite cadastrar valores maiores coerentes. Mensagens de validação não refletem campos extras/segredos. Smoke UI verifica rascunho preservado e erro persistente com campo destacado.

Telegram simulado verifica token recusado, destino não encontrado, falta de permissão, falha de rede, preservação do segredo, trim de colagem, teste manual com alertas desligados, verificação sem sendMessage, retry_after de 429 e interrupção de falhas permanentes. O formulário é salvo antes do teste; nenhuma mensagem real foi enviada. Não foi possível diagnosticar o bot específico do usuário sem executar a verificação na VPS.

IA simula Responses/JSON Schema: CALL passa pelas guardas normais; NONE/saída inválida/campo extra não compram; quota, erro do provedor e janela já atrasada não geram ordem. Não há API key no payload de mercado/GET. Configuração sem chamadas, perfis, snapshots imutáveis, proibição de backtest offline pago e source builtin foram verificados. Não houve chamada paga real ao modelo ou validação de lucro.

Teste de transporte simulado exercita sinal→proposta→intenção persistida→buy→liquidação no adaptador Deriv. Resposta de buy perdida mantém uncertain e bloqueia retomada/reenvio. Consulta pública real de EUR/AUD confirmou CALL/PUT intraday com mínimo de 15 minutos; proposta de 5 minutos foi recusada por duration e proposta de 15 minutos retornou cotação. Nenhum buy autenticado foi enviado. Disponibilidade na conta real/demo do usuário continua dependendo de autorização, produto, região e condições da Deriv.
