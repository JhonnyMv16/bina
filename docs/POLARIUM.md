# Polarium: investigação e estado real da integração

Revisão: **05/12/2026**. O BINA ainda **não executa automaticamente na Polarium**. Ela aparece em Corretoras com a limitação explícita e acesso manual pelo navegador isolado. Não há saldo, candles, payout ou resultados simulados apresentados como dados dessa corretora.

## Evidência encontrada

- [Termos da própria Polarium](https://app.polariumbroker.com/legal/terms/), seção 4 de execução eletrônica, item 6: mencionam uso de robôs externos por conta e risco do cliente. Isso não fornece os parâmetros técnicos nem comprova que um aplicativo específico foi autorizado. A seção de processamento de ordens permite somente uma aba da plataforma.
- [SDK público Quadcode JavaScript/TypeScript](https://github.com/quadcode/client-sdk-js): documenta OAuth com PKCE, SSID, saldos, candles, instrumentos disponíveis, compra de opções e posições. Os exemplos usam servidores genéricos e uma identificação de marca de exemplo; **não são uma configuração Polarium verificada**.
- O README do SDK orienta solicitar Client ID/Client Secret pelo [formulário indicado pelo mantenedor](https://forms.gle/J8NQxxMQWKXggWet6). Um SSID é uma credencial de sessão; não há coleta de cookies pelo navegador do BINA nem importação de sessão de outra corretora.

Não foi confirmada documentação da Polarium que identifique servidor API/WebSocket autorizado, brand ID, cadastro de aplicativo e compatibilidade deste SDK com a conta do usuário. Bibliotecas comunitárias encontradas na pesquisa não comprovam autorização, compatibilidade atual ou funcionamento ponta a ponta.

## O que falta para habilitar execução

1. A Polarium/Quadcode deve confirmar por documentação ou resposta verificável os endpoints, identificação da marca, autenticação e permissão para o aplicativo BINA. OAuth também depende do Client ID e redirect URI aprovados. Não usar hosts genéricos ou copiar a identificação de outra corretora.
2. Implementar e testar o adaptador completo de `app/brokers/base.py`: contexto da conta demo, catálogo/horários, candles da própria corretora, saldo, instrumento/expiração/payout, compra, identificação e resultado. Incluir indisponibilidade, sessão expirada, reconexão e resposta de compra perdida sem reenvio.
3. Validar autenticadamente o ciclo **candles → sinal → intenção durável → compra demo → ID → liquidação**, sem dinheiro real. Os testes automatizados do repositório não enviam compras.
4. Somente depois registrar a execução real com referência de validação demo e ativação expressa do usuário. Configurações e credenciais devem ficar no dashboard/cofre existente, nunca em `.env` ou no código.

Não há solicitação de senha/token no chat. A pesquisa não prova impossibilidade de integração; identifica as informações ainda necessárias. Nenhum robô pode ser declarado “100% funcional” nesta corretora sem a validação autenticada.

## Escolha de corretora e preservação de dados

O BINA já associa cada operação a uma conta e seleciona o adaptador pelo provedor. Um novo provedor deve usar seu próprio banco financeiro e seus próprios candles; dados OTC da Deriv não alimentam ordens Polarium.

O cadastro manual no catálogo não cria uma conta de execução. Até existir um adaptador funcional, a Polarium não aparece como conta negociável em Operações. Não há um botão de conexão que finja autenticação.

A conta de uma operação existente permanece imutável para preservar os contratos, ciclos e histórico. A escolha de outra conta ocorre ao cadastrar uma nova operação, após pausar a antiga e conferir suas pendências. Trocar a conta visível no painel nunca transfere contratos nem inicia entradas.

## Pares fechados

Deriv informa `exchange_is_open` e `is_trading_suspended` pelo socket da conta. O BINA consulta esses dados antes de coletar candles, usa disponibilidade recente antes da proposta e força nova consulta antes de registrar/enviar uma compra. Mercado fechado, suspenso ou sem disponibilidade confirmada aguarda sem enviar entrada. Falha da consulta também bloqueia a compra; nunca usa catálogo vencido como fallback.

Enquanto aguarda, renova o catálogo a cada 60 segundos por conta e compartilha o resultado entre os pares. A abertura só libera análises previamente autorizadas, com candles recentes, limites intactos e dentro da janela de 12 segundos. Parada manual e reinício continuam impedindo retomada. A corretora ainda é responsável por aceitar ou recusar uma ordem caso o mercado mude entre a última verificação e o recebimento.

Os nomes de ativos fechados recebem “fechado” no seletor. É permitido cadastrá-los para aguardar abertura; isso não autoriza operar enquanto estiverem fechados. Todo novo adaptador deve implementar a mesma disponibilidade usando os horários e dados de sua própria corretora.
