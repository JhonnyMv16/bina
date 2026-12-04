# Controles e compatibilidade — 3.9

## Histórico

/history filtra por conta, período (dias completos em America/Bahia), ativo e estado, com páginas de 50. Clique no número para /entry: intenção, vela analisada, confirmação recebida, horários/preços reportados pela corretora, contrato, estratégia/hash/ciclo e snapshot do valor/martingale antes do buy. Ausência em registros antigos é “Não registrado”. Horário local de recebimento não é horário de execução. Campos do broker são opcionais, sem estimativas. Detalhes respeitam o namespace da conta. Recusas de proposta continuam em Operações e não são contratos/perdas.

## Martingale

Por moeda, opt-in (padrão false), multiplicador >1 até 5, níveis de 1 a 5. O próximo valor é base × multiplicador^min(perdas consecutivas liquidadas, níveis), arredondado a centavos. O padrão de 2×/2 níveis reproduz o expoente limitado do executor da origem: 1/2/4/4, não uma ordem imediata de recuperação. Ganho ou empate zera a sequência; recusas não são perdas. Histórico persistente do ciclo reconstrói o nível após reinício. Trocar parâmetros não zera perdas/metas.

O valor calculado passa por saldo, máximo de 100 por entrada, exposição da conta, perda máxima do ciclo e todos os demais limites antes de proposta/buy. Sem margem, para ou bloqueia o par com motivo; não reduz o valor secretamente nem eleva a capacidade. Ainda há um contrato por moeda, até cinco por conta. Novo ciclo continua explícito e administrativo. Simulação CSV informa quando aplica martingale/limites e permanece aproximação, sem chamadas à corretora.

Martingale amplia a exposição; pagamento inferior a 100% pode impedir recuperar perdas mesmo após um ganho. Não é evidência de rentabilidade.

## Comandos em lote

Selecione todas ou marque moedas; iniciar/parar atua em suas contas independentes. Confirmação real é explícita. A resposta informa sucesso/falha por moeda; ciclos encerrados nunca são reabertos em lote. Uma configuração inválida pode bloquear o grupo de início daquela conta, mantendo as outras contas independentes. Parada invalida inícios em andamento e snapshots de retomada. Não encerra/vende/recompra contratos. Usuário operator pode controlar; apenas admin altera planos.

## Consenso original

A revisão anterior 1.0.0 é uma adaptação matemática. Ela permanece imutável. O novo modo upstream-a3c79c4 usa arquivo técnico original integral e a função collect_rule_signals copiada literalmente do commit a3c79c4ef3e3a5381c1b9479f608ff21cab8d8a7 de alexisselorm/binary_options_bot (MIT). O executor usa min_agree=4: 20 regras, quatro votos e CALL verificado antes de PUT mesmo em conflito. Esses campos e os indicadores são fixos nesse modo; timeframe, nome e versão continuam no site. Para personalizar regras/períodos, escolha Adaptação.

O serviço reference-engine é sem rede, credenciais, banco ou código de compra, com filesystem read-only e CPU/memória limitadas. O app recebe somente resultado estruturado pelo Unix socket, confere revisão/hash/votos/candle e mantém suas guardas de execução. Não há fallback silencioso quando o serviço falha: apenas o par afetado é pausado. Criar uma versão imutável não exige parar outros pares; trocar o perfil de uma moeda exige pausá-la e aguardar seu contrato.

Dependências fixadas: Python 3.11, NumPy 1.23.5, pandas 2.3.0, snapshot histórico pandas_ta do repositório crypticorn-ai/pandas-ta-classic em b465491f226d9e07fffd4e59cd0affc9284521ca. A instalação --no-deps evita que o setup desse snapshot substitua o NumPy fixado (seu metadata pede 1.26.4). O caminho usado é testado em container. Sem TA-Lib opcional, funções que dele dependam podem se abster, como permite o safe_strategy original. A confiança retornada pelas regras é constante no shim porque o coletor descarta esse valor; o score retrospectivo do BINA não altera direção/stake.

Limitações originais preservadas explicitamente: add_indicators insere volume=0 internamente na ausência de volume e aplica dropna após Ichimoku, podendo avaliar uma vela anterior à última recebida. O serviço retorna dummy_volume e evaluated_epoch; o motivo mostra esses fatos. Isso não transforma zero em volume real e não usa outra corretora. A adaptação 1.0.0 continua recusando VWAP sem volume declarado.

Não importa modelos/ML/RL, credenciais, Telegram, percentuais de stake ou retry de buy da origem. O envio continua pelo BINA, com intenção persistida e compra incerta nunca reenviada. Portanto a fidelidade é ao coletor e funções técnicos nesse ambiente fixado, não ao programa inteiro nem ao ambiente privado desconhecido do autor. Não comprova a rentabilidade alegada.

## Validação

Testes offline cobrem sequência/reset/persistência/margem do martingale, snapshot atômico, resposta perdida, parada durante início de subconjunto, isolamento/filtros/detalhes de histórico e criação de perfis durante execução. Playwright cobre formulários, seleção/início/parada em lote e páginas desktop/mobile. O container compara seis janelas OHLC(V) com o coletor original e o app verifica o socket. Nenhum teste envia operações, consultas de IA ou Telegram reais. Validar fills/payout/resultados autenticados exige sessão demo do usuário.
