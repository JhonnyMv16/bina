# Desempenho de estratégias — BINA 3.10.0

Abra **Análise → Desempenho de estratégias**, em `/performance`. É uma página própria, responsiva, disponível para administradores e operadores. Não muda sinais ou configurações automaticamente.

## Comparação

Escolha conta, período de liquidação (7, 30, 90 ou 365 dias) e mínimo de entradas para participar do ranking (padrão 20). Se o histórico tiver mais de uma moeda financeira, selecione a moeda: USD, EUR e registros sem moeda nunca são somados. Contas demo/reais, corretoras e contas diferentes também ficam separadas.

O resumo mostra resultado líquido, ganhos/perdas/empates, ROI, total apostado, queda máxima e contratos ainda aguardando resultado. Os cartões de maior lucro/prejuízo exigem amostra mínima e resultado respectivamente positivo/negativo. Sem resultados elegíveis, mostram ausência de amostra em vez de eleger um vencedor com uma única entrada.

A lista pode ser pesquisada por nome, tipo ou código da moeda e filtrada por lucro, prejuízo, amostra pequena ou análises ativas. Ordene por maior lucro, maior prejuízo, ROI ou quantidade de entradas. Versões abaixo do mínimo continuam visíveis, identificadas como amostra pequena. A lista mostra 25 resultados de cada vez, com botão para expandir.

**Ver detalhes** apresenta os resultados daquela versão por ativo, curva de liquidações, ganhos, perdas, empates, valores apostados/retornados, média por entrada, fator de lucro, queda máxima, maior sequência de perdas e primeira/última liquidação. Hash e critérios ficam recolhidos. Consensos com snapshots registrados distinguem original e adaptação; não se deduz o motor somente pelo nome do perfil.

## Como os valores são calculados

- Lucro líquido: soma de `profit` das ordens `settled`, pela data de liquidação, do início do período na Bahia até a consulta. Resultados futuros são excluídos.
- ROI: lucro líquido / soma dos valores efetivamente apostados × 100. Inclui valores aumentados pelo martingale; lucro absoluto não mede somente a qualidade de um sinal.
- Acerto: ganhos / (ganhos + perdas) × 100; empates/devoluções ficam separados.
- Total retornado: total apostado + lucro líquido.
- Fator de lucro: soma dos lucros positivos / valor absoluto das perdas. Sem perdas, não se inventa um número infinito; mostra indisponível.
- Queda máxima: maior queda do resultado acumulado após um pico, dentro do período e partindo de zero. Não representa a queda histórica de toda a conta antes do período.
- Sequência de perdas: maior sequência de liquidações negativas, ordenadas por liquidação e ID. Ganhos e empates a interrompem.
- Contratos `open`, `pending` e `uncertain` são apresentados separadamente, inclusive se começaram antes do período; não são lucro ou perda realizados. Recusas não são perdas financeiras.

O livro financeiro completo é usado, inclusive ordens ocultas por **Limpar histórico**. Estratégias excluídas continuam representadas pelos nomes, versões e hashes gravados nas entradas. Revisões de consenso com o mesmo ID mas outro SHA não são somadas. A estratégia integrada antiga usa o hash legado `builtin`; seu histórico não permite reconstruir retroativamente cada ajuste de parâmetros. Não são inventadas subdivisões ausentes nos registros antigos.

## Pausar estratégias ou moedas

- Selecione linhas com operações ativas e use **Pausar selecionadas**.
- Informe um prejuízo líquido e clique **Pausar em prejuízo**. A seleção inclui apenas versões da conta/moeda exibidas com análises ativas, resultado menor ou igual ao valor negativo informado e a amostra mínima escolhida.
- Nos detalhes, use **Pausar operações desta versão** ou **Pausar par** para agir em uma moeda específica.

Todas as pausas exigem confirmação no navegador. São ações manuais: o ranking não instala uma regra automática de parada. O backend confere a conta, modo e moeda, e resolve novamente a associação por **ID + versão + SHA**. Se o perfil ou a associação mudou desde a consulta, a versão antiga não pausa o perfil novo. Relatórios de uma moeda histórica não controlam operações da moeda atual.

A pausa impede novas entradas e cancela retomadas/inícios pendentes dos pares correspondentes pelas mesmas gerações de parada já usadas em Operações. Não vende contratos abertos, não apaga histórico, não redefine ciclos, não aumenta limites e não retoma operações. A liquidação continua pelo motor existente. Outros pares/contas permanecem independentes.

## Arquitetura e validação

`app/performance.py` agrega o livro existente, sem migração ou novas tabelas financeiras. O GET captura vínculos públicos e calcula em uma conexão SQLite própria, **somente leitura**, em thread separada e snapshot WAL. Assim não percorre um histórico extenso no event loop de negociação. O frontend atualiza no máximo uma vez a cada 15 segundos automaticamente; atualização manual e mudanças de filtro forçam nova leitura. Respostas antigas de outra conta/período são descartadas e ações antigas são desabilitadas.

`GET /api/performance` exige conta explícita. `strategy_id`, `version` e `sha256` juntos retornam detalhes somente da versão pedida. `POST /api/performance/stop` é autenticado, protegido por CSRF e disponível aos perfis que já controlam o motor. Não recebe credenciais nem envia ordens.

Testes cobrem cálculos, moedas/contas/modos, hashes, amostra, histórico oculto, ordens pendentes/recusadas, limites de período, valores inválidos, revisão original do consenso e snapshot somente leitura fora da thread de negociação. As pausas verificam hash obsoleto, contexto incorreto, CSRF, contrato aberto, ciclo preservado, outro par ativo e cancelamento de retomada. O navegador exercita ranking, detalhes, pausa individual/em lote, filtros e conta real vazia com APIs interceptadas. Nenhuma ordem, chamada de IA ou mensagem real é enviada.

Os resultados são observados, não prova de lucro futuro. A página não faz backtests, não preenche dados ausentes e não altera o consenso original nem a adaptação.
