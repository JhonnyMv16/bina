# IA no BINA 3.5

A estratégia é opcional e inicia desativada. Escolha o provedor na página Inteligência artificial, cadastre sua chave, ajuste a orientação e o limite diário, salve e selecione Análise por IA na operação. Credenciais ficam no banco criptografado; nunca no chat ou .env.

## Gratuita ou paga?

| Provedor | Uso no BINA | Cobrança |
|---|---|---|
| Gemini | `gemini-3.5-flash-lite` inicial, configurável | Existe nível gratuito em projetos elegíveis, com cotas. Para evitar cobrança, use projeto sem faturamento. Chave em https://aistudio.google.com/apikey |
| OpenAI | Responses API, modelo configurável | Faturamento/créditos de API separados do ChatGPT. O BINA não inclui saldo de API |

As condições e cotas do Google podem mudar. Dados do nível gratuito podem ser usados pelo provedor para melhorar produtos. Não escreva informações pessoais/segredos no prompt. Uma chave ligada a um projeto com faturamento pode gerar cobranças: escolher Gemini no BINA não altera o faturamento desse projeto. O sistema não troca para serviço pago automaticamente. Quota/timeout/recusa interrompem entradas e não disparam retry automático.

## O que a IA faz

Recebe símbolo, vencimento e 100 velas OHLC fechadas de um minuto. Retorna somente CALL, PUT ou NONE e motivo curto em JSON validado. Não recebe identificação da conta, saldo, tokens da Deriv, senhas ou limites financeiros. Não executa código nem chama ferramentas. As mesmas guardas de saldo, ciclo, exposição, calendário, pagamento, proposta e compra se aplicam.

Pode editar e salvar a orientação com análises em andamento. Provedor/modelo/prompt têm snapshot imutável em ai_versions e hash nas ordens. Se a orientação mudar ou a IA for desabilitada durante uma consulta, a resposta anterior é descartada antes da proposta. A próxima consulta usa a versão salva. Salvar não chama a API, não inicia/paralisa outros pares e não muda os limites financeiros.

Chaves ficam separadas por provedor: uma chave OpenAI nunca é enviada ao Google. Trocar provedor exige a chave correspondente. Os endpoints HTTPS são fixos no código, sem redirecionamento.

Cada tentativa conta antes da rede na cota diária global da instalação (Bahia), inclusive falhas. Não é teto exato de gasto em dinheiro. A cota não reinicia ao trocar conta/provedor ou reiniciar app. Sem execução em backtest offline.

Consulta só começa até três segundos após o fechamento. Entrada precisa permanecer dentro de 12 segundos ao final; respostas atrasadas são descartadas. Muitas operações de IA ou scripts lentos podem perder essa janela. Não há garantia de rentabilidade, precisão ou capacidade ilimitada. Os testes usam APIs e contas simuladas, sem chamadas pagas ou ordens reais.

Referências oficiais consultadas em 04/12/2026:

- https://aistudio.google.com/docs/models/gemini-3.5-flash-lite
- https://ai.google.dev/gemini-api/docs/pricing
- https://ai.google.dev/gemini-api/docs/structured-output
- https://ai.google.dev/api/generate-content
- https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform
- https://developers.openai.com/api/docs/guides/structured-outputs
