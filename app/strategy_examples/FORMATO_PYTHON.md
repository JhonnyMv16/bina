# Estratégias Python BINA v1

Arquivo base: **`app/strategy_examples/estrategia_base.py`**. Na Biblioteca de estratégias, baixe **Modelo Python**, adapte o algoritmo e envie o `.py`. Depois, em **Operações**, associe a versão a um dos até 100 ativos por conta. Não existe estratégia padrão por modo.

Python permite implementar outros indicadores e algoritmos: Bollinger, MACD, padrões de velas, regras estatísticas e outras funções calculáveis a partir do histórico fornecido. O formato JSON continua disponível para regras declarativas simples. Arquivos Pine Script, MQL, Lua, XML da Deriv, projetos de outras plataformas e estratégias pagas com interfaces diferentes precisam ser adaptados; não são executados automaticamente pelo upload.

## Contrato do arquivo

```python
NAME = 'Minha estratégia'
VERSION = '1.0.0'
DESCRIPTION = 'Descrição das regras e limitações.'
MIN_CANDLES = 100


def analyze(candles, parameters):
    # candles: lista de dicionários epoch/open/high/low/close,
    # em ordem, somente velas fechadas de um minuto.
    # parameters: valores de execução e limites; sem tokens ou senhas.
    if candles[-1]['close'] > candles[-1]['open']:
        return 'CALL'
    if candles[-1]['close'] < candles[-1]['open']:
        return 'PUT'
    return None
```

Metadados devem ser constantes literais no topo. Nome: 3–80 caracteres; versão: 1–32 letras/números/ponto/hífen/sublinhado; descrição: até 600 caracteres. `MIN_CANDLES`: inteiro de 20 a 480. Defina uma única função `analyze(candles, parameters)` com dois argumentos posicionais. Arquivo UTF-8 até 48.000 bytes.

A função retorna exatamente `CALL`, `PUT` ou `None`. Ela recebe somente as últimas `MIN_CANDLES` velas fechadas do par em análise. Cada chamada roda em um processo novo; não existe estado persistente do script entre chamadas. Calcule seus indicadores a partir dessa janela. O mesmo contrato e janela são usados em análise e avaliação histórica. Nenhum preço futuro é passado à função.

A biblioteca padrão Python 3.12 está disponível (`math`, `statistics`, etc.). Pacotes de terceiros, acesso à internet, order book externo, modelos remotos ou arquivos particulares não vêm com o serviço. Estratégias que precisam de dados além da janela ou de dependências adicionais exigem uma integração específica e validação adicional; “qualquer algoritmo” não significa execução automática de qualquer arquivo comercial ou linguagem.

Não use `input()`, impressão, arquivos ou chamadas de compra. O único resultado aceito pelo robô é a direção. O script não controla valor, vencimento, credenciais, saldo, limites ou envio à corretora. Valores de `parameters` são informativos; alterar esse dicionário dentro do script não altera a conta.

## Execução separada

O app apenas analisa a sintaxe/metadados e persiste a versão. Nunca executa Python importado dentro do processo web. O código é enviado por socket Unix ao serviço **strategy-runner**. O container recebe somente código, velas e parâmetros; não recebe `.env`, banco, chave da aplicação, PAT, token Telegram nem acesso ao socket Docker.

O Compose configura o serviço sem rede, como usuário sem root, filesystem somente leitura, sem capabilities, com `no-new-privileges`, limite de memória/CPU/processos e armazenamento temporário. Cada chamada tem processo novo, até 1 segundo de CPU, 2 segundos de tempo real, 128 MiB de memória e saída limitada. Falha, timeout, retorno inválido ou serviço ausente bloqueiam a estratégia e interrompem novas compras. A contenção separa as credenciais do algoritmo; não confunda um upload válido com aprovação da qualidade ou autenticidade de um script de terceiros.

Na instalação Docker padrão, basta atualizar e executar `docker compose up -d --build`. O Compose constrói os dois serviços e espera o runner ficar saudável. A porta pública continua 18080; o runner não publica porta e não exige alteração no Apache.

Na instalação Python/Supervisor, JSON funciona normalmente. Para Python importado, também é necessário executar o serviço isolado e compartilhar seu socket com o usuário do app (UID 10001 no Docker). Não execute os scripts diretamente no processo web nem remova isolamento para contornar uma falha. Para diagnóstico Docker: `docker compose ps` e `docker compose logs --tail=50 strategy-runner`. O teste de saúde consulta somente o serviço local, sem corretora.

## Cadastro, versões e avaliação

A validação de upload confere sintaxe e contrato; não executa o algoritmo nem comprova lucro. Versões são imutáveis, com ID e SHA-256. Para mudar o código, incremente a versão e envie novamente. Em Operações, escolha explicitamente a estratégia do par. A versão não pode ser removida enquanto algum par cadastrado a utiliza, inclusive desativado.

A avaliação Python aceita CSV de 200 a 2.000 velas contínuas, com janela de dados suficiente para o script, e até 30 segundos de avaliação (mais o encerramento da chamada em andamento). Cada decisão roda isolada e recebe somente o passado. Avaliações maiores ou algoritmos que excedem os limites precisam ser simplificados ou testados fora do robô. O cálculo é aproximado, não reproduz latência/pagamento variável/notícias/limites do ciclo e não comprova rentabilidade.

A capacidade global inclui a soma de entradas abertas nos pares da conta; metas e perda máxima são individuais por ciclo de cada par. Uma compra incerta em qualquer par bloqueia todas as novas entradas. Um script não pode contornar confirmação real, orçamento, saldo, pagamento mínimo ou registro durável da ordem. O robô reinicia parado.

## Extensão OHLCV — BINA 3.7

Scripts antigos mantêm este contrato M1, sem reinterpretação. Novos scripts podem declarar `DATA_PROTOCOL = 2`, timeframe nativo, até 2.000 velas principais, três contextos e tipo de volume exigido, até 4.000 velas somadas. Veja [docs/OHLCV.md](../../docs/OHLCV.md) para o contrato completo, validações, gráfico, limites e ausência de volume no feed Deriv. Somente velas fechadas são disponibilizadas; volume não pode ser criado a partir do OHLC. As restrições anteriores de 480/M1 aplicam-se ao protocolo legado.

## Para IAs

Leia este documento e `estrategia_base.py`. Gere um arquivo Python que siga exatamente o contrato. Use somente biblioteca padrão e cálculos dentro dos limites; legado aceita 480 M1, protocolo 2 segue os requisitos declarados e limites OHLCV. Não inclua chave, senha, rede, código de compra, instalação de pacotes ou alegações de lucro comprovado. Explique em `DESCRIPTION` o indicador/método utilizado. Para uma lógica fora dessas condições, proponha a integração necessária em vez de inventar compatibilidade.
