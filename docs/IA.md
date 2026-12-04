# IA no BINA

A opção foi adicionada, mas permanece desativada até o administrador configurar. Em Inteligência artificial, cadastre uma chave da API OpenAI, modelo disponível na sua conta, orientação e máximo de consultas diárias. Salvar não consulta o provedor. Em Operações, escolha Análise por IA na moeda desejada; comece em demo. Uma chave não é solicitada pelo chat nem pelo .env.

O modelo recebe as últimas 100 velas fechadas de um minuto, símbolo e vencimento. Ele propõe CALL, PUT ou NONE com motivo curto. O app valida essa resposta e conserva as mesmas regras de ciclo, exposição, saldo, pagamento mínimo, horário, calendário, proposta e compra. A IA não pode mudar entrada, meta, perda, modo ou credenciais. Não são anexados identificação da conta, saldo, tokens da Deriv ou senhas. A orientação cadastrada pelo administrador é enviada ao provedor: não escreva segredos nesse campo.

A integração usa Responses API com JSON Schema estrito, sem ferramentas/execução de código e store=false. Resposta incompleta, campo extra, recusa, quota ou timeout pausam entradas; não há retry pago automático. A consulta só começa até 3 segundos após fechar a vela; depois disso aguarda outra sem gastar chamada. Vários pares de IA são avaliados sequencialmente e podem aguardar a próxima janela. A validade final do sinal continua 12 segundos: uma resposta lenta pode ser descartada. Não promete acertar o mercado ou ser superior a uma regra determinística.

O modelo inicial configurável é gpt-6.2-sol; o acesso e a compatibilidade dependem da sua conta e podem mudar. Não são fixados preços no código. Uso da API pode gerar cobrança; cada tentativa conta para a cota diária global da instalação, inclusive falhas. O número de chamadas não limita exatamente o gasto em dinheiro. Confira orçamento e uso no provedor. A quota é por dia na Bahia e não reinicia ao trocar demo/real ou reiniciar o app.

Modelo e orientação são registrados em ai_versions por hash imutável; ordens preservam esse hash. Chave de API usa a mesma criptografia e chave de backup da instalação. A IA não é um arquivo Python no runner e não recebe acesso ao banco/socket da corretora. Não há backtest CSV offline dessa opção; nenhum replay envia consultas pagas automaticamente.

Referências oficiais consultadas:

- [Responses e início da API](https://developers.openai.com/api/docs/quickstart)
- [Respostas estruturadas](https://developers.openai.com/api/docs/guides/structured-outputs)
- [Modelos atuais e parâmetros](https://developers.openai.com/api/docs/guides/latest-model)

Testes usam provedor simulado. Não foi enviada chamada paga nem comprovada rentabilidade. Valide comportamento, custo, latência e disponibilidade em demo antes de considerar uso real.
