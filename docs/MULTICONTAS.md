# Multicontas

Use Conectar conta → OAuth 2.0, autorize no site da Deriv e vincule explicitamente a conta retornada. O aplicativo OAuth é configurado uma vez no cadastro recolhido. PAT continua como alternativa avançada.

Contas demo e reais podem ficar vinculadas ao mesmo tempo, inclusive mais de uma do mesmo tipo se retornadas pela autorização. Cada operação escolhe a conta no cadastro e conserva seu ciclo financeiro. Vincular não inicia compras. Início real exige confirmação específica por moeda.

O botão Verificar consulta conexão e saldo, sem comprar. Se a conta real não aparece na autorização, confira a conta de opções no site da Deriv: carteira, MT5 e opções são produtos distintos. Conta antiga também pode depender de migração. A ausência na API não prova, sozinha, que a conta está inativa. O BINA não cria/ativa uma conta financeira nem faz migração da Deriv automaticamente.

A API oficial retorna contas de opções associadas à credencial. O modo retornado e o caminho WebSocket exato precisam corresponder. Não transforme demo em real pelo ID ou por um seletor visual.

A pesquisa não confirmou outra operadora de opções binárias com API oficial compatível e situação adequada para oferecer aqui como alternativa no Brasil. APIs de corretoras de ações ou cripto à vista não negociam o mesmo contrato Rise/Fall e exigem outro motor/gestão de ordens. Por isso, a versão atual executa somente na Deriv; não oferece integrações não verificadas. Disponibilidade técnica não comprova confiabilidade ou autorização regulatória. A CVM publicou alerta sobre captação por Deriv/Binary.com no Brasil.

Fontes oficiais consultadas em 04/12/2026:

- Contas retornadas pela API: https://developers.deriv.com/docs/options/get-accounts/
- Contas antigas: https://developers.deriv.com/docs/options-legacy/legacy-accounts/
- Limites de requisição, sujeitos a mudanças: https://developers.deriv.com/docs/limits/
- CVM: https://www.gov.br/cvm/pt-br/assuntos/noticias/2023/cvm-alerta-para-atuacao-irregular-de-deriv-com-e-binary.com
- Contratos de ações/opções de outra API, sem compatibilidade automática com BINA: https://alpaca.markets/learn/live-trading-account-non-us

Para conferir uma compra incerta pelo terminal com o serviço parado, os comandos administrativos aceitam `--mode real --account-id ID_EXATO_DA_CONTA` antes de `reconcile` ou `no-purchase`. A conta deve estar vinculada no modo informado. As confirmações de revisão de extrato continuam obrigatórias; esses comandos não compram nem reenviam ordens. Veja o guia de operação no aaPanel.
