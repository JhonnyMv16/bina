# IA no BINA 3.7.1

A estratégia é opcional e inicia desativada. Escolha o provedor na página Inteligência artificial, cadastre sua chave, ajuste a orientação e o limite diário, salve e selecione Análise por IA na operação. Credenciais ficam no banco criptografado; nunca no chat ou .env.

## Gratuita ou paga?

| Provedor | Uso no BINA | Cobrança |
|---|---|---|
| Gemini | `gemini-3.5-flash-lite` inicial, configurável | Existe nível gratuito em projetos elegíveis, com cotas. Para evitar cobrança, use projeto sem faturamento. Chave em https://aistudio.google.com/apikey |
| Groq | `openai/gpt-oss-20b` inicial; Chat Completions com JSON Schema estrito | Plano gratuito com cotas por modelo/organização. Confira seu plano em https://console.groq.com; chave em https://console.groq.com/keys |
| OpenAI | Responses API, modelo configurável | Faturamento/créditos de API separados do ChatGPT. O BINA não inclui saldo de API |

As condições e cotas do Google podem mudar. Dados do nível gratuito podem ser usados pelo provedor para melhorar produtos. Não escreva informações pessoais/segredos no prompt. Uma chave ligada a um projeto com faturamento pode gerar cobranças: escolher Gemini no BINA não altera o faturamento desse projeto. O sistema não troca para serviço pago automaticamente. Quota/timeout/recusa interrompem entradas e não disparam retry automático.

## O que a IA faz

Recebe símbolo, vencimento e 100 velas OHLC fechadas de um minuto. Retorna somente CALL, PUT ou NONE e motivo curto em JSON validado. Não recebe identificação da conta, saldo, tokens da Deriv, senhas ou limites financeiros. Não executa código nem chama ferramentas. As mesmas guardas de saldo, ciclo, exposição, calendário, pagamento, proposta e compra se aplicam.

Pode editar e salvar a orientação com análises em andamento. Provedor/modelo/prompt têm snapshot imutável em ai_versions e hash nas ordens. Se a orientação mudar ou a IA for desabilitada durante uma consulta, a resposta anterior é descartada antes da proposta. A próxima consulta usa a versão salva. Salvar não chama a API, não inicia/paralisa outros pares e não muda os limites financeiros.

Chaves ficam separadas por provedor: chaves OpenAI, Google e Groq não são reaproveitadas entre serviços. Trocar provedor exige a chave correspondente. Os endpoints HTTPS são fixos no código, sem redirecionamento.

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


## Groq e prévia com candles da corretora (3.7.1)

Selecione Groq no painel; a troca preenche `openai/gpt-oss-20b` e limpa o campo de rascunho da chave. Chaves anteriores continuam criptografadas por provedor. O identificador contém `/`, agora aceito somente para Groq. Os modelos podem mudar ou exigir acesso específico; modelos sem suporte a JSON Schema estrito são recusados, sem fallback para texto livre ou outro modelo/provedor.

A implementação usa o endpoint fixo `https://api.groq.com/openai/v1/chat/completions`, Bearer no cabeçalho, mensagens system/user, resposta `json_schema` estrita e até 2.048 tokens de conclusão. Para os dois modelos GPT-OSS conhecidos, envia reasoning_effort=low. Não envia parâmetros da Responses API OpenAI ao Groq. Somente uma escolha, encerrada com `stop`, sem recusa/tools e JSON exato `{direction,reason}` é aceita. HTTP 429, timeout, resposta truncada ou inválida nunca autorizam entrada e não geram retentativa automática. A razão do modelo não comprova que sua interpretação de mercado esteja correta.

**Testar IA** continua sendo um diagnóstico com dados artificiais. Para conferir uma resposta a dados da corretora, abra **Conferir análise com candles da corretora**, escolha uma operação cadastrada de uma conta já conectada e clique **Analisar sem operar**. Não é necessário habilitar/salvar a estratégia nem iniciar análises para essa prévia.

`POST /api/ai/preview?account_key=...&symbol=...` é admin/CSRF, usa os mesmos campos de rascunho e exige seleção explícita. O backend resolve a conta, confere o par cadastrado, relógio e saúde da conexão e seleciona 100 candles M1 fechados, recentes, contínuos, únicos e alinhados da própria corretora. Não conecta contas nem abre sessão automaticamente; conecte antes em Multicontas. O candle em formação é descartado. Não usa volume presumido ou outro feed para OTC. Preview é sempre M1, independente do timeframe de um script associado ao par; isso aparece no formulário e no resultado.

A resposta inclui direção (inclusive NONE/aguardar), motivo, provedor/modelo, latência, origem, símbolo, quantidade, timeframe, fechamento e hash do snapshot enviado. O hash identifica os dados transmitidos; não atesta acerto, interpretação causal ou rentabilidade. O modelo recebe somente OHLC público e vencimento do par, nunca conta, saldo, credenciais ou limites. A coleta usa o gate da conta; a chamada de IA ocorre depois de liberá-lo.

Diagnóstico e prévia compartilham lock, cota salva e intervalo persistente de 30 segundos. Tentativas são registradas como `preview_attempted/completed/failed`; não salvam rascunho, habilitam IA, iniciam motor, chamam proposta/compra ou mudam ciclos. Uma resposta de prévia é apenas para conferência, não é enfileirada como sinal de trading. O resultado de rascunho anterior é identificado se os campos/ativo mudarem durante a consulta. Erros não substituem o estado das análises em andamento. Desabilitar IA não bloqueia teste manual, como antes.

### O que foi verificado

Testes interceptados cobrem endpoint/cabeçalhos/campos Groq, envio dos 100 candles exatos, CALL/PUT/NONE, respostas recusadas/incompletas/inválidas, cota/chaves/versionamento, ausência de retry e os controles normais do motor com compra simulada. A prévia é exercitada por HTTP com candles controlados, sem comprar/iniciar, incluindo dados antigos/incompletos, conexão degradada, relógio e permissões. A UI é exercitada em navegador desktop/celular com requisições interceptadas. Nenhuma dessas verificações é uma chamada autenticada real ao Groq ou comprovação de desempenho financeiro. Para validar sua chave e os candles da instalação, use os botões após atualizar; não envie a chave no chat.

Referências oficiais consultadas em 04/12/2026:

- https://console.groq.com/docs/structured-outputs
- https://console.groq.com/docs/openai
- https://console.groq.com/docs/models
- https://console.groq.com/docs/reasoning
- https://console.groq.com/docs/rate-limits


## Seleção em Operações (3.7.2)

Groq é provedor da estratégia única Análise por IA. Selecione Groq, cadastre a chave, marque Habilitar e clique Salvar alterações; Testar IA e a prévia não persistem o rascunho. Em Operações, a lista passa a mostrar Análise por IA · Groq · modelo. O catálogo é atualizado ao abrir Nova operação/Editar, incluindo alterações salvas em outra aba. Ao escolher IA, um aviso identifica o provedor e indica a configuração pendente. O provedor salvo é compartilhado pelas operações de IA; não há instâncias independentes por provedor nessa lista. Scripts Python/JSON continuam separados. Esta correção altera rótulos/metadados públicos e consulta do catálogo, sem alterar o ID builtin:ai, hash, ciclos, ordens ou habilitar entradas.
