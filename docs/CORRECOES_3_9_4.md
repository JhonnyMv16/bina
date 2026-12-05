# 3.9.4 — vela parcial e disponibilidade do mercado

## Causa reproduzida em consulta pública de 05/12/2026

Foram usados somente WebSockets públicos oficiais, sem token, conta vinculada ou compra. Com `ticks_history`, M1, count=2002 e end numérico na janela atual, a Deriv retornou uma primeira vela parcial com epoch terminado em 59, seguida de velas alinhadas. O BINA 3.9.3 rejeitava toda a resposta, inclusive esse fragmento fora da janela completa necessária. A retentativa repetia o mesmo formato de consulta; por isso não resolvia a causa.

Na mesma consulta, active_symbols informou exchange_is_open=0 nos cinco ativos: frxUSDMXN, frxEURJPY, frxEURUSD, frxAUDUSD e frxUSDCAD. Uma proposta pública de EUR/JPY (5 USD, 15 min, CALL, sem compra) retornou ContractBuyValidationError cujo motivo era mercado fechado e abertura em 07/12/2026 00:00 UTC (06/12 às 21h no horário do painel). A mensagem antiga escondia esse motivo sob uma orientação genérica de valor/vencimento. Disponibilidade e horários podem mudar; a aplicação consulta a corretora, sem fixar essa data no código.

## Correção dos candles

Apenas no adaptador Deriv: ordenar, validar e remover duplicatas idênticas, descartar exclusivamente o fragmento mais antigo quando seguido pela próxima divisão exata do timeframe. O timestamp e os preços do fragmento nunca são arredondados ou usados como vela completa. Desalinhamento no meio da série, duplicatas contraditórias e OHLC inválido continuam bloqueados. Uma única vela desalinhada, sem contexto que comprove o limite, também é recusada.

Após descartar o fragmento, uma consulta adicional limitada a quatro velas busca a vela COMPLETA imediatamente anterior, exigindo seu epoch exato. Isso evita perder o requisito de 2.000 velas quando a resposta original já foi limitada a 2.000. Se a vela não estiver disponível, não é inventada. A validação compartilhada continua exigindo histórico suficiente, alinhado, contínuo, fechado e recente. O fim da consulta principal continua cutoff−1; pedir apenas o início da última vela traria preços ainda incompletos, conforme comparação pública realizada. Não mudar esse limite nem arredondar o epoch retornado para mascarar o erro.

O mesmo descarte seguro é aplicado ao snapshot M1 anterior ao merge do stream. Streams continuam usando open_time e preservam as guardas existentes.

## Mercado fechado

Cada conta consulta active_symbols pelo seu socket, com cache de 60 segundos compartilhado entre os pares daquela conta. Mercado fechado ou suspenso não gera coleta de candles, análise de estratégia ou tentativa de proposta/compra. O par permanece autorizado em memória e aparece como Mercado fechado/Mercado suspenso; não entra no total de pares efetivamente analisando. A disponibilidade é reavaliada automaticamente. Ao abrir, o BINA coleta e valida novamente antes de analisar. Parada manual, autorização expirada, reinício, limites e compra incerta continuam prevalecendo.

ContractBuyValidationError só é traduzido como mercado fechado quando contém o motivo reconhecido da Deriv. Datas de abertura são extraídas por formato restrito, validadas e convertidas para o fuso do painel. Não refletir texto bruto, tokens ou URLs. Outras recusas não são reclassificadas como fechamento. Recusas anteriores permanecem no histórico e não são novas compras nem perdas.

Aguardar abertura não garante uma entrada: ainda é necessário histórico suficiente e um sinal válido, além das demais guardas. A quantidade de velas recebidas passa a aparecer nos erros de histórico insuficiente, e a causa específica é preservada quando termina a janela de retentativa. Não reduzir automaticamente a estratégia original de 2.000 velas nem preencher lacunas de mercado.

## Validação

Os nove novos testes simulam a primeira vela parcial com epoch 1796324159, recuperação da vela completa correta (com preços diferentes do fragmento), teto de 2.000 registros, rejeição de conflito/desalinhamento interno e de lacunas, cache de disponibilidade, tradução sanitizada da recusa, espera sem coletar/comprar, retomada após abertura e parada manual. A interface verifica o rótulo Mercado fechado e o contador de análise.

Em uma segunda leitura pública com o adaptador corrigido, todos os candles retornados na janela atual estavam alinhados. Uma janela histórica de mercado aberto foi validada com 2.000 candles e passou pelo consenso adaptado, produzindo 18 votos. É uma verificação técnica retrospectiva; não mede acerto financeiro. Não foram enviadas compras, consultas de IA ou Telegram, nem acessadas as credenciais da conta do usuário. Execução autenticada na conta permanece sem validação externa nesta alteração.

Referências oficiais: [ticks_history](https://developers.deriv.com/docs/data/ticks-history/), [active_symbols](https://developers.deriv.com/comparison/active-symbols/).
