# Tempo restante e revisão das perdas — 3.11.0

Em **Operações → Entradas aguardando resultado**, cada contrato mostra o tempo restante, atualizado a cada segundo. A lista abre quando surge uma nova pendência. O mesmo contador aparece nos detalhes de uma entrada aberta.

O horário de vencimento informado pela corretora tem prioridade. Sem ele, um contrato confirmado pode mostrar `≈` com estimativa a partir da confirmação e da duração salva. Intenções pendentes/compras incertas não recebem um vencimento inventado. Ao zerar, o texto muda para **Aguardando resultado**: somente a confirmação da corretora liquida a ordem. O contador não compra, vende, renova ou presume lucro/perda.

O relógio parte da hora do servidor, com desvio válido da corretora quando disponível. O navegador desconta o tempo decorrido por relógio monotônico, sem depender da hora local do celular. Se a tela deixar de receber atualizações, a dica informa isso; a contagem continua sendo uma indicação de vencimento, não prova de conexão saudável.

## Onde ler a análise

Após uma liquidação negativa, abra **Histórico → Ver revisão da perda**. Nos detalhes, **Análise pós-perda** reúne um resumo, condições observadas e recomendações curtas. Gráfico, indicadores, limitações e perfil ficam recolhidos para manter a tela organizada.

O relatório considera, quando registrados:

- Preços reais de entrada e saída e direção contratada.
- Regras que concordaram, votaram contra ou se abstiveram, inclusive conflito dos dois lados com quórum.
- Horário da vela efetivamente avaliada comparado ao último candle fornecido.
- Valores dos indicadores usados no consenso e parâmetros do perfil daquela entrada: MACD/sinal, ADX e bandas, por exemplo.
- Candles fechados anteriores à entrada e amostras de preço recebidas durante o acompanhamento do contrato.

Isso descreve condições, **não prova qual indicador causou a perda**. Uma regra pode ter sido satisfeita e a previsão falhar. O sistema não inventa notícia, manipulação, volume ausente ou defeito do perfil a partir de uma perda isolada. Recomenda comparar versões/moedas, revisar votos ou testar mudanças em demo/backtest. Não altera parâmetros, quórum, martingale, limites ou execução automaticamente.

## Dados preservados

Antes de comprar, intenção, votos e evidência são commitados juntos. A evidência conserva ID/versão/hash, parâmetros do ativo, perfil declarativo da época, timeframe e até 240 candles anteriores. O cálculo continua usando a janela completa exigida pela estratégia; o gráfico pode ser reduzido a 80 barras se o snapshot exceder 150 KB. O teto de persistência é 160 KB. Nenhum contexto posterior ou volume é fabricado.

O consenso adaptado acrescenta os últimos valores e valores anteriores dos indicadores ao resultado de diagnóstico, sem mudar fórmulas/votos. No modo original, o wrapper observa o DataFrame preparado entregue às funções originais. Arquivo de regras e coletor fixados no commit `a3c79c4ef3e3a5381c1b9479f608ff21cab8d8a7` permanecem intactos; o teste de paridade compara as seis janelas OHLC(V) com o coletor sem captura. O placeholder zero de volume da origem é explicitado como limitação, nunca como volume real.

As amostras de acompanhamento reutilizam `current_spot` das consultas de contrato já existentes: nenhuma nova assinatura/consulta de mercado é criada. Até 500 amostras são conservadas, com hora de recebimento e hora da cotação quando fornecida. Não são todos os ticks nem candles completos do período. Scripts Python podem fornecer plots, mas não há inferência genérica de indicadores internos de código arbitrário; o relatório informa quando esses valores estão ausentes. Não se executa código Python dentro do app para revisar uma perda.

Ordens antigas podem ter apenas votos/preços, sem gráfico/indicadores da decisão. Um perfil declarativo anterior só é recuperado se o hash da fonte corresponder exatamente ao hash da ordem, inclusive no arquivo de revisões de consenso. O sistema não usa parâmetros atuais como se fossem os antigos, nem reconstitui o gráfico com preços atuais. A revisão indica **dados limitados** nesses casos.

`trade_evidence`, `trade_observations` e `loss_reviews` são tabelas adicionais no mesmo Journal financeiro, isoladas pelas contas/ordens existentes. Limpar histórico continua sendo visual: preserva livro financeiro, ciclos, votos e relatórios. A revisão é gerada automaticamente na liquidação e recuperada nos detalhes; o Histórico mostra o resumo quando já disponível. Falhas de diagnóstico são isoladas da liquidação e das demais análises. Nenhuma chave, token ou código Python enviado é copiado para o relatório.

## Custo e atualização

A análise é local, baseada nos registros: não chama Groq, OpenAI ou outro modelo, e não consome a cota de IA. Não faz novas entradas nem transmite mensagens para gerar o relatório. Votos e estratégias do repositório de referência foram preservados; isso não comprova rentabilidade.

Atualize no diretório existente do BINA:

```bash
git pull --ff-only origin main
docker compose up -d --build
```

Não apague volumes/banco. O reinício mantém entradas paradas; inicie pelo site. A migração é aditiva. A leitura dos preços de liquidação aceita `entry_spot`/`exit_spot` da API atual da Deriv e mantém fallback dos campos legados `entry_tick`/`exit_tick`; `current_spot` não substitui preços de execução.
