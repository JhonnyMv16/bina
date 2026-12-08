# Limpeza e contadores — 3.12.0

Administradores encontram **Limpeza e contadores** no Dashboard e no Histórico. Em Operações, o menu `•••` de cada moeda abre o mesmo controle com conta/par selecionados. O botão no alto da página permite escolher qualquer conta vinculada. A lista de pares inclui cadastros e ativos encontrados nas últimas ordens da conta.

No modo Ciclo, **Pausar este par** cancela somente a análise/retomada daquela moeda, sem vender contratos. Se o limite já foi atingido, use esse botão antes de reiniciar o ciclo; outros pares continuam funcionando.

Cada ação é aplicada separadamente, com conta/par e efeito descritos antes de confirmar:

| Opção | Escopo | Efeito |
| --- | --- | --- |
| Somente histórico | Um par ou todos os pares da conta | Limpa a lista exibida das ordens finalizadas/rejeitadas. Não zera contadores. |
| Somente contadores visuais | Um par ou todos os pares da conta e moeda | Zera os números visuais do Dashboard e cartões: resultado, total apostado, ganhos/perdas/empates e entradas. Mantém histórico, saldo, limites e sequência financeira do martingale. |
| Ciclo de metas e limites | Um par específico | Cria novo ciclo, zerando resultado/contagem e sequência do martingale usados pelas metas/limites daquele par. Exige alvo pausado, sem retomada pendente e sem contrato em aberto/incerto. Não inicia análise/entrada e não limpa histórico. Real exige confirmação explícita. |

Se um contrato estava aberto ao zerar os contadores visuais, seu resultado entra nos novos números quando liquidar. Uma ordem em aberto nunca desaparece como consequência da limpeza. O cartão mostra contadores do ciclo atual, descontando apenas os resultados marcados pela limpeza visual. Os detalhes continuam mostrando os limites financeiros efetivos do ciclo.

O Dashboard sinaliza contadores redefinidos. Desempenho de estratégias, análise histórica por horário, exportação CSV e cálculos financeiros continuam usando o livro completo; não são reescritos para esconder perdas. Limpar a lista continua sendo uma limpeza da apresentação, preservando votos, snapshots, revisões de perdas e ordens para conferência.

A migração adiciona `counter_hidden` (IDs das liquidações excluídas somente da apresentação) e `counter_resets` (escopo/horário), sem alterar ordens. Marcar IDs já liquidados evita que uma compra antiga em aberto seja ignorada ao liquidar. Não se usa um corte por data/ID que ocultaria futuras liquidações. A preferência sobrevive ao reinício; outros provedores/contas/modos/moedas mantêm seus próprios números.

`POST /api/cleanup` exige admin, proteção CSRF e contexto explícito: account_key/modo/conta/moeda. O corpo escolhe history/counters/cycle. Novo ciclo revalida sob o gate, recusa avaliação/compra incerta, exige alvo pausado e expected_cycle_id atual, impedindo repetição acidental da mesma solicitação. Ordens e demais pares continuam preservados. Rotas legadas de limpeza/reinício permanecem disponíveis com suas guardas anteriores.

Nenhuma limpeza ocorre durante a atualização. Todas dependem de ação do administrador no site.
