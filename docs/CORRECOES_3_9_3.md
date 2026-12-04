# Correções 3.9.3

## Limpeza do par

O botão antigo ocultava as ordens no Histórico detalhado, mas o cartão continuava mostrando os contadores financeiros do ciclo. Agora a resposta informa quantas entradas finalizadas foram limpas e o resumo visível do par; o cartão é atualizado imediatamente. Sem registros finalizados, a mensagem explica que contratos pendentes continuam visíveis. Os limites do ciclo ficam identificados nos detalhes e nunca são zerados pela limpeza. O mesmo estado é reconstruído do banco ao recarregar/reiniciar. Estatísticas, exportação, resultado do ciclo e martingale continuam usando os registros financeiros completos, incluindo os ocultos.

## Editar consenso

Editar usa PUT /api/consensus/{id} com expected_sha256 e atualiza o mesmo perfil e ID. Não incrementa automaticamente a versão nem cria outro cartão; associações dos ativos são preservadas. Criar perfil permanece uma ação separada. A fonte anterior e seu SHA são arquivados em strategy_revisions antes da atualização, na mesma transação. Ordens e votos antigos não são reescritos. As estatísticas do perfil atual filtram também seu SHA, sem misturar revisões com o mesmo nome/versão.

A edição exige todos os pares que usam o perfil parados, sem retomada autorizada pendente, avaliação/início em andamento ou contratos desse perfil aguardando resultado/conferência. Outros perfis podem continuar operando. Um editor aberto antes de outra alteração recebe erro de concorrência e deve ser reaberto. Nenhuma operação é iniciada pela edição. Duplicatas criadas anteriormente continuam disponíveis para exclusão manual quando sem vínculos.

Os IDs antigos de consenso originalmente derivados do hash passam a funcionar como identificadores estáveis desses perfis. O hash atual continua validado contra a fonte. Reimportar uma fonte antiga não reutiliza um ID já ocupado por um perfil editado. Scripts JSON/Python comuns mantêm suas versões imutáveis. Essa exceção para edição de consenso prevalece sobre a documentação antiga de imutabilidade do cadastro; as revisões históricas continuam preservadas.

## OHLC e recuperação

A validação continua bloqueando candles desalinhados, faltantes ou contraditórios. No adaptador Deriv, respostas nativas são ordenadas pelo timestamp e repetições com OHLC exatamente iguais são reduzidas a um registro; valores conflitantes ou deslocamento de horário geram erro explícito. Nenhum preço, timestamp ou volume é inventado/corrigido.

Erro de dados na coleta fica isolado no par, sem desligar todas as análises nem fechar a conexão saudável. São até três tentativas, separadas por três segundos, antes dos nove segundos iniciais do fechamento. Fora dessa janela, a próxima coleta aguarda a próxima vela. A proteção final de entrada atrasada (12 segundos), autorização, exposição, metas e registro antes da compra permanece. Receber dados válidos libera a análise anteriormente autorizada, sem duplicar entradas; parada manual cancela essa continuidade. Erros de transporte e autorização conservam os tratamentos específicos anteriores.

O motivo no par indica a próxima coleta automática. Erros são registrados no máximo uma vez por par/fechamento, com confirmação de recuperação. As fixtures cobrem ordenação/deduplicação segura, conflito/desalinhamento, espera e recuperação, parada manual, atualização do cartão e edição sem duplicatas. São testes técnicos com adaptadores simulados, sem compras ou Telegram reais.
