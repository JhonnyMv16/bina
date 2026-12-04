# CRT M1 no BINA

Origem das regras: [post de u/MelonLord2283](https://www.reddit.com/r/binaryoptions/comments/1sk0lox/i_want_to_share_one_of_the_strategies_ive_been/). Implementação própria, sem alegação de lucro validado.

## Duas versões na Biblioteca

- **CRT M1 — duas velas**: C1 tem duas sombras. C2 rompe a máxima de C1 altista e fecha baixista dentro do intervalo → PUT; configuração inversa → CALL. Decisão após C2 fechar, na abertura de C3, sujeita à janela e latência do BINA.
- **CRT M1 — tendência SMA20**: adaptação opcional; além do padrão, CALL exige fechamento acima da SMA20 ascendente; PUT exige fechamento abaixo da SMA20 descendente. O autor menciona SMA20, mas essa definição matemática de tendência é desta implementação. Não há evidência de que o filtro melhore resultados.

Rejeitamos dojis, falta de sombras, fechamento na borda/fora e varredura das duas extremidades. A última condição é uma interpretação conservadora da ambiguidade. O post também menciona evitar mercado lateral, sem definir um cálculo; não foi inventado um filtro oculto. Não há ZigZag: seus pontos retrospectivos não são usados para confirmar sinais anteriores.

## Usar pelo site

Após atualizar, os dois arquivos entram na Biblioteca uma única vez como versões Python 1.0.0. Nenhuma operação, conta, estratégia existente ou limite é alterado; nada inicia automaticamente. Uma versão removida pelo usuário não reaparece ao reiniciar. Conflito de nome/versão ou biblioteca cheia gera aviso no diário e preserva seus arquivos.

Em Operações, escolha a versão CRT, o ativo e a conta, e configure **vencimento de 1 minuto** para o caso M1. O timeframe da análise é M1; o vencimento continua sendo o campo explícito do cadastro. Salve e inicie em demo. É possível baixar os .py em Biblioteca → Modelos e documentação, editar e importar com outro nome/versão. Os arquivos-base são app/strategy_examples/crt_m1.py e crt_m1_sma20.py.

## Martingale e limites

O post propõe uma recuperação única na abertura C4, na mesma direção, condicionada ao resultado da entrada anterior. Estes scripts implementam os **sinais CRT**, sem essa reentrada forçada: recebem candles, retornam direção e não enviam ordens. Se habilitado no painel, o martingale geral do BINA aumenta o valor **na próxima oportunidade válida**; ele não reproduz automaticamente a sequência C3/C4 do post. Sem novo sinal, não há compra de recuperação. Não apresentar esses comportamentos como equivalentes.

Os limites de perda, meta, exposição, perdas seguidas e contratos incertos continuam ativos. Recuperação não garante compensar perdas com payout inferior a 100%. Use o Histórico para conferir valores e resultados. Em OTC, só os candles da corretora conectada são usados.

## Testes

Fixtures verificam CALL/PUT, ambiguidades e bordas, alinhamento/oposição da tendência, execução no runner isolado, cadastro idempotente e preservação de estratégias/plano existentes. A CI também verifica os scripts pelo socket do container. Esses testes demonstram regras e integração; não medem rentabilidade nem reproduzem fills de uma conta autenticada. Avaliação CSV usa pagamento fixo, sem custos/latência reais e precisa de dados representativos fora da amostra. Não houve operação real ou chamada de IA durante a implementação.
