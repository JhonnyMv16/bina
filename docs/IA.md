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

## Testar IA e tratar falhas (3.5.1)

`POST /api/ai/test` é administrativo, exige o cabeçalho de proteção e recebe os mesmos campos do formulário. O teste usa 100 velas artificiais identificadas como diagnóstico, sem conta ou dados reais. Usa chave do rascunho ou a chave salva daquele provedor; não salva credenciais/configuração, não habilita estratégias, não passa pelo broker e não cria ordens. Pode testar com a IA desabilitada.

Sinal e teste compartilham `request_direction`, com esquema validado. O teste reserva uma tentativa em `ai_calls` antes da rede, respeita a cota diária SALVA (um rascunho não pode ampliá-la), tem lock e intervalo persistente de 30 segundos. Falhas também contam, sem retries automáticos. Estado da análise não é substituído pelo resultado do teste. Sucesso é funcionamento técnico, não lucro ou acertos.

Erros HTTP informam provedor, status e somente códigos/parâmetros conhecidos de uma lista permitida; nunca refletem mensagem bruta. Gemini usa os campos padrão responseMimeType/responseJsonSchema do generateContent. Opções de raciocínio específicas só são enviadas ao modelo inicial conhecido.

Uma recusa/falha de IA pausa apenas os ativos com IA; regras comuns continuam sob suas guardas. Um bloqueio em memória compartilhado impede novas chamadas da mesma configuração após falha. Ele é associado a provedor/modelo/prompt/credencial, sem expor esse identificador. Salvar configuração limpa o bloqueio; teste bem-sucedido só o libera se correspondesse à configuração em uso. Nenhuma dessas ações retoma análises automaticamente. Parar/iniciar não altera ciclos financeiros.
