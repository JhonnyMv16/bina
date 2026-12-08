# Biblioteca, visibilidade e recursos da origem — BINA 3.10.1

## Uma área para estratégias e consensos

O menu **Estratégias e consensos** abre a biblioteca. As abas **Biblioteca** e **Editor de consensos** reúnem o gerenciamento em uma área, mantendo `/strategies`, `/consensus`, as APIs e os favoritos anteriores. Não foram empilhadas duas páginas em uma tela longa.

A biblioteca já inclui scripts JSON/Python, a integrada, a IA e os perfis de consenso. Cartões de consenso têm **Editar consenso**, que abre diretamente o editor daquele perfil com seu ID/hash atual. O editor continua distinguindo código original e adaptação configurável, com as proteções anteriores de edição e contratos.

## Ocultar e mostrar

Clique **Ocultar** no cartão de uma estratégia ou de um consenso. O item deixa de aparecer na escolha de estratégias ao criar uma operação. O filtro **Ocultos nas operações** permite encontrá-lo e clicar **Mostrar** para disponibilizá-lo novamente. Funciona também com a integrada e a IA.

Essa preferência não desativa regras, pausa entradas, altera configurações ou exclui histórico. Um par anteriormente vinculado continua autorizado sob os mesmos limites. Ao editá-lo, sua estratégia oculta permanece selecionada e identificada como **oculta, já vinculada**; é possível manter essa associação e mudar os outros campos. Para associar a estratégia oculta a outro par/conta, primeiro use Mostrar.

A regra é verificada no backend: um formulário antigo não pode criar uma associação nova com um item que foi ocultado depois de abrir o formulário. Mudanças na associação e salvamento são atômicos no event loop/gate existente. Ocultar pode ser feito enquanto outros pares estão ativos, pois não muda o cálculo nem o hash da estratégia.

A tabela aditiva `strategy_visibility` fica no banco compartilhado da biblioteca, separada de fontes/hashes/ciclos/ordens. A preferência é da instalação, gerenciada somente por administradores, e persiste em reinícios. Instalações antigas começam com todos os itens visíveis. Editar um consenso preserva sua visibilidade; excluir uma versão sem vínculos remove a preferência, sem apagar seu histórico financeiro. Ocultar não libera o limite de arquivos da biblioteca.

## O que o BINA tem do projeto enviado

Origem auditada: [alexisselorm/binary_options_bot, commit a3c79c4](https://github.com/alexisselorm/binary_options_bot/tree/a3c79c4ef3e3a5381c1b9479f608ff21cab8d8a7).

| Recurso citado | Estado no BINA |
|---|---|
| MACD, Bollinger, ADX e outras regras técnicas | Existem dentro do catálogo do consenso. Não significam automaticamente 20 scripts independentes na biblioteca. A adaptação começa com 18 regras OHLC; regras que precisam de volume respeitam as limitações da fonte. O modo original mantém o catálogo/coletor original. |
| Modelos LSTM e XGBoost | Não integrados nem treinados/executados pelo BINA. Os arquivos e caminhos de pesquisa da origem não equivalem a modelos de negociação validados. Groq/Gemini/OpenAI são opções diferentes, sem equivalência a LSTM/XGBoost. |
| Votação entre estratégias | Sim. O executor do commit examinado chama `collect_rule_signals(..., min_agree=4)`, embora a descrição mencione três votos. O modo original do BINA mantém quatro e CALL primeiro em conflito. A adaptação permite configurar votos e conflito. |
| Escolher a maior confiança | O executor da origem escolhe, entre as regras concordantes, a de maior confiança para obter a referência e o valor da entrada por `generate_signals`. Esse executor/staking não foi importado. O BINA usa o valor configurado por moeda, martingale opcional e limites; a pontuação histórica não altera a aposta ou a direção. |
| Backtesting e relatórios | O BINA tem replay causal por CSV, métricas/relatório e resultados de entradas, além de gráficos de desempenho das liquidações registradas. Não é uma cópia integral do pacote de backtests/gráficos/modelos da origem. |
| Deriv em tempo real | Sim, pelo adaptador WebSocket oficial existente, com configuração pelo site, contas independentes e controles de compra/persistência/reconexão. Não foi importado o retry de compra da origem. |

Nenhuma regra matemática, quórum, parâmetro financeiro ou comportamento de compra foi alterado por esta atualização de organização. A comparação não comprova lucro nem reprodução dos resultados financeiros do autor.

## Validação

Testes usam dados/contas simulados e cobrem migração/reinício, biblioteca compartilhada, fontes/hashes preservados, edição de consenso oculto, excluir/reimportar, nova associação bloqueada e edição da associação existente permitida. O motor é exercitado com uma estratégia já vinculada que foi ocultada: análise e intenção/compra simulada continuam pelas guardas existentes.

O endpoint `PUT /api/strategies/{id}/visibility` exige admin, CSRF e booleano estrito. Os testes verificam esconder durante análise em outra conta sem parar ou mudar o plano. O navegador exercita Ocultar/Mostrar/filtros nos dois painéis, item oculto ausente de operação nova e mantido na edição de operação já vinculada. Nenhuma chamada de IA, ordem ou mensagem real é enviada.
