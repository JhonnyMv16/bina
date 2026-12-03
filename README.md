# BINA — centro de operações Deriv

Sistema para VPS com dashboard responsivo, contas demo/real, autenticação no banco e alertas Telegram. Projeto privado preparado para instalação no aaPanel.

**A estratégia incluída é experimental e não tem rentabilidade comprovada.** A implementação da integração não significa que houve validação de lucro ou execução na sua conta. O sistema inicia parado, inclusive depois de reiniciar o servidor.

## Recursos

Cada área possui página e URL próprias: Dashboard, Mercado e calendário, Operações, Capacidade da conta, Biblioteca de estratégias, Histórico, Análise por horário, Avaliação histórica, Diário, Contas Deriv, Telegram, Usuários e Minha senha. O menu abre cada página diretamente.

- Login próprio, usuários no SQLite, senhas com scrypt e salt individual, sessões de 12 horas em cookie HttpOnly/SameSite e bloqueio por tentativas de acesso.
- Páginas **Usuários** e **Minha senha**: criar acessos, definir perfil, desativar/reativar contas, redefinir senhas e trocar a própria senha.
- Dashboard dedicado ao desempenho, com saldo disponível, total apostado, ganhos, perdas, empates/devoluções, retorno recebido, resultado líquido, ROI e queda máxima.
- Períodos de 7, 30, 90 e 365 dias, curva de resultado, mapa por hora e ranking descritivo de horários.
- Separação por conta, tipo demo/real e moeda; parâmetros de estratégia independentes para demo e real.
- Conexão Deriv pelo painel com PAT ou OAuth 2.0/PKCE, busca de contas, tokens criptografados, aviso de expiração e confirmação explícita antes de iniciar em real.
- Biblioteca de scripts JSON: validação, cadastro de versões, download e associação por par em Operações.
- Até cinco pares, com estratégia, valor fixo e vencimento próprios; até cinco contratos simultâneos, um por par, pagamento mínimo, intervalos entre entradas e horários permitidos.
- Meta de lucro, perda máxima líquida, número de entradas e perdas seguidas individuais por ciclo de cada par.
- Diário persistente de ordens e bloqueio de reenvio quando uma compra fica sem confirmação.
- Reconexão automática, sem retomar compras sozinha. Monitoramento de saldo/conexão também com o motor parado.
- Página Telegram: ativar categorias, cadastrar bot e chat, enviar teste e consultar estado das entregas.
- Fila de notificações persistente, até cinco tentativas, independente do motor de operações.
- Exportação CSV, avaliação histórica por arquivo e relatório JSON.
- Backup consistente do banco e da chave de criptografia pelo terminal.

## Proxy no Apache

No site do BINA no aaPanel, cole dentro do `<VirtualHost ...:443>`, fora de `<Directory>`:

```apache
ProxyRequests Off
ProxyPreserveHost On

ProxyPass "/.well-known/" "!"
ProxyPass "/" "http://127.0.0.1:18080/"
ProxyPassReverse "/" "http://127.0.0.1:18080/"
```

## Instalação no aaPanel

O passo a passo com **Python + Supervisor** e a alternativa **Docker Compose** estão em [docs/AAPANEL.md](docs/AAPANEL.md). O guia também mostra como publicar o domínio com [Apache sem instalar Nginx](docs/AAPANEL.md#apache-sem-nginx) ou com [Nginx no Proxy Project](docs/AAPANEL.md#nginx-com-proxy-project).

No terminal do aaPanel, após configurar acesso ao repositório privado:

```bash
cd /www/wwwroot
git clone git@github.com:JhonnyMv16/bina.git
cd bina
bash deploy/prepare-aapanel.sh python3.12
```

Depois configure um processo do Supervisor com o comando:

```bash
/bin/bash /www/wwwroot/bina/deploy/start.sh
```

Use o diretório de execução `/www/wwwroot/bina`, **um processo** e um usuário sem privilégios com permissão na pasta do projeto. Configure um site de proxy com HTTPS apontando para `http://127.0.0.1:18080`. O nome do binário Python no seu aaPanel pode diferir; informe o caminho correto ao script.

O instalador não instala Python, não muda outros sites e não altera o firewall. Requer Python 3.12+ com `venv`, `pip`, OpenSSL/scrypt e acesso aos pacotes Python. Se preferir Docker:

```bash
python3 configure.py
docker compose up -d --build
```

Depois de iniciar pelo Docker, confira o container e a resposta da aplicação:

```bash
docker compose ps
curl http://127.0.0.1:18080/health
```

A resposta deve conter `"ok":true`. Em seguida, configure o domínio com [Apache sem Nginx](docs/AAPANEL.md#apache-sem-nginx) ou [Nginx com Proxy Project](docs/AAPANEL.md#nginx-com-proxy-project), apontando para `http://127.0.0.1:18080`. Ative HTTPS e acesse `/login`. Se o proxy já existia usando a porta anterior, atualize o destino para 18080.

Para trazer futuras alterações do GitHub e aplicar na instalação Docker, execute na mesma pasta do projeto:

```bash
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
```

Antes de atualizar um robô em uso, pare as entradas em Operações e aguarde a liquidação. `.env` e o volume de dados são preservados. O passo a passo está em [docs/AAPANEL.md](docs/AAPANEL.md).

O assistente gera uma senha aleatória inicial. `ADMIN_USER` e `ADMIN_PASSWORD` em `.env` servem **somente para criar o primeiro usuário**, quando o banco está vazio. Depois altere a senha em **Minha senha**, ou use a recuperação local. Não existe senha fixa distribuída no código.

O instalador não pede dados da Deriv. App ID, ID da conta e token PAT são cadastrados e alterados em **Dashboard → Contas Deriv**, separadamente para demo e real. O robô e as ferramentas utilizam as credenciais do banco; essas informações não devem ser configuradas no `.env`.

`COOKIE_SECURE=true` é o padrão: o login deve ser acessado por HTTPS. Para desenvolvimento local isolado, pode usar `COOKIE_SECURE=false`; não use essa opção em um site público.

## Primeira configuração

1. Entre no painel com o usuário inicial gerado pelo `configure.py`.
2. Em **Contas Deriv**, escolha **Token PAT** ou **OAuth 2.0**, busque/autorize e vincule a conta demo. Veja [conexão com a Deriv](docs/CONEXAO_DERIV.md). A permissão necessária é `trade`, sem pagamentos/saques.
3. Abra **Operações**, cadastre os pares e suas estratégias e confira os limites individuais de cada par e a **Capacidade da conta**. Conecte a Deriv e confirme saldo, moeda e plano antes de iniciar.
4. Em **Alertas Telegram**, cadastre seu bot e destino, salve e envie um teste.
5. Acompanhe o histórico em demo. O botão de parada impede novas compras; contratos já comprados continuam até a liquidação.

A conta real é configurada separadamente. O endereço retornado pela Deriv deve corresponder exatamente ao modo selecionado. Trocar conta exige motor parado e ausência de ordens pendentes. Selecionar ou conectar uma conta real não inicia compras; iniciar o motor real exige confirmação explícita no painel.

As configurações já salvas no banco são preservadas ao atualizar. Em uma instalação antiga que tenha dados da Deriv apenas no `.env`, copie-os para **Contas Deriv** pelo painel. O atualizador não apaga nem reescreve seu `.env`; os campos antigos da Deriv deixam de ser utilizados.

A disponibilidade de produtos, ativos, moeda, valores e vencimentos depende da conta e região. A API pode recusar operações que não sejam permitidas. Consulte os [termos da Deriv](https://deriv.com/terms-and-conditions) e o [alerta da CVM sobre Deriv/Binary.com](https://www.gov.br/cvm/pt-br/assuntos/noticias/2023/cvm-alerta-para-atuacao-irregular-de-deriv-com-e-binary.com).

## Usuários e senhas

No menu, abra **Minha senha** para trocar sua senha informando a atual. Administradores gerenciam os acessos na página **Usuários**, onde podem criar contas, redefinir senhas de outros usuários e desativar/reativar acessos.

| Perfil | Acesso |
|---|---|
| Administrador | Gerencia usuários, contas Deriv, Telegram, estratégia e limites; também controla o robô |
| Operador | Acompanha o dashboard e inicia/para o robô com as contas e limites definidos pelo administrador; altera apenas a própria senha |

Todos compartilham o mesmo robô, contas e histórico desta instalação. Novos usuários começam como Operador por padrão; o administrador pode escolher outro perfil. Não há cadastro público.

Senhas exigem pelo menos 16 caracteres. Alterar senha, redefinir acesso ou mudar perfil invalida as sessões afetadas. O sistema protege seu próprio acesso e mantém pelo menos um administrador ativo. A atualização preserva usuários e senhas existentes, que mantêm o perfil de administrador.

## Como as estatísticas são calculadas

| Campo | Significado |
|---|---|
| Saldo disponível | Última consulta da conta na Deriv, com horário da consulta; não é calculado pelo painel |
| Total apostado | Soma das entradas liquidadas no período escolhido |
| Ganhos | Soma dos resultados líquidos positivos |
| Perdas | Valor absoluto da soma dos resultados negativos |
| Empates | Resultados líquidos zero, incluindo devoluções sem lucro |
| Total retornado | Entradas liquidadas + resultado líquido, portanto inclui o capital devolvido |
| ROI | Resultado líquido dividido pelo total apostado |
| Queda máxima | Maior recuo do resultado acumulado no período, iniciando em zero |
| Melhor horário observado | Maior ROI positivo entre horas com pelo menos 20 liquidações, agrupadas pela hora de entrada na Bahia |

O ranking por hora é retrospectivo e não prevê a próxima entrada. Se não houver amostra mínima positiva, nenhum horário é anunciado como melhor. Os limites do dia usam o fuso `America/Bahia`. Operações de fora deste robô não entram nessas estatísticas; use contas dedicadas. Saldos antigos continuam identificados pelo horário da última consulta quando a conexão cai.

## Operações: até cinco pares, estratégias próprias

Em **Operações**, adicione até cinco pares e escolha explicitamente uma estratégia para cada um. Defina valor da entrada, vencimento e se o par está ativo. Use **Carregar pares da Deriv** para obter os códigos oficiais (por exemplo, **frxEURUSD** para EUR/USD). Aliases reconhecidos são corrigidos no rascunho; salve antes de iniciar. O backend valida os pares antes de ligar o motor e uma recusa InvalidSymbol não é tratada como queda de conexão. O botão Conectar fica oculto quando a conta já está conectada. O dashboard contém somente desempenho; controles, análises por par e contratos em aberto ficam em Operações. A biblioteca não escolhe mais uma estratégia padrão por modo.

Em cada linha de **Operações**, configure **Meta de lucro deste par** e **Perda máxima líquida deste par**. Os valores usam o resultado líquido realizado (contratos liquidados) do ciclo daquele par. O resultado de EUR/USD não é somado ao de GBP/USD para decidir sua parada. Quantidade de entradas, perdas seguidas, pagamento mínimo, intervalo, horários e calendário também são individuais.

Ao atingir a meta ou a perda máxima, novas entradas param **só naquele par**, com motivo e progresso visíveis. O bloqueio é persistido no banco e não desaparece ao reiniciar, trocar de conta, editar a configuração ou virar o dia. Se todos os pares habilitados estiverem encerrados, o motor para. Contratos abertos continuam até a liquidação.

Um administrador usa **Novo ciclo** no par para zerar seus contadores operacionais, preservando todo o histórico anterior. Se o motor estiver ativo, esse par poderá voltar a entrar; se estiver parado, continua parado. Novo ciclo exige que o par não tenha contrato pendente, não haja compra incerta na instalação e não haja avaliação em andamento. Em real exige confirmação explícita. Operadores podem **Parar este par**, mas não reiniciar o orçamento financeiro.

A próxima entrada só é autorizada se `resultado líquido do ciclo − valor aberto do par − próxima entrada ≥ −perda máxima`. Se a margem restante for menor que a entrada fixa, o ciclo pode parar antes do valor exato, com motivo **Margem de perda insuficiente**. Metas podem ser ultrapassadas pelo lucro da última liquidação; não se trata de venda antecipada ou trava no lucro flutuante.

**Capacidade da conta** controla apenas quantidade de contratos simultâneos (1–5) e soma de entradas em aberto. Não existe meta/perda máxima global interrompendo outros pares. Compra incerta continua bloqueando todas as novas entradas. Compras são enviadas em sequência por um único motor; os contratos podem permanecer abertos juntos, sem envio atômico no mesmo instante.

Na atualização, limites antes compartilhados são copiados para os pares existentes uma única vez, sem sobrescrever limites individuais já salvos. Os ciclos novos contam as próximas operações; contratos antigos ainda abertos são vinculados ao ciclo para sua liquidação, mas o histórico já liquidado não é reaproveitado como resultado do novo ciclo. Planos e histórico de demo/real permanecem separados, e a capacidade anterior é preservada. O robô reinicia parado.

## Adicionar estratégias JSON ou Python

Em **Biblioteca de estratégias**, baixe o modelo, adapte as regras/algoritmo e envie o arquivo `.json` ou `.py`. Valide e cadastre a versão. Depois associe-a ao par em **Operações**. Cadastro, remoção e edição do plano exigem motor parado, nenhuma pendência e nenhuma avaliação em andamento. Versões têm ID e SHA-256 e são imutáveis.

| Formato | Arquivo base | Contrato para desenvolvedores e IAs |
|---|---|---|
| JSON BINA v1 | [estrategia_base.json](app/strategy_examples/estrategia_base.json) | [FORMATO_ESTRATEGIA.md](app/strategy_examples/FORMATO_ESTRATEGIA.md) |
| Python BINA v1 | [estrategia_base.py](app/strategy_examples/estrategia_base.py) | [FORMATO_PYTHON.md](app/strategy_examples/FORMATO_PYTHON.md) |

JSON combina EMA/SMA/RSI/OHLC e condições. Python permite outros indicadores e algoritmos com biblioteca padrão, até 480 velas fechadas e retorno CALL/PUT/None. Pine Script, MQL, Lua e arquivos comerciais de outras plataformas precisam ser adaptados ao contrato; não existe compatibilidade automática com qualquer arquivo.

Python roda no container **strategy-runner**, sem rede, credenciais, banco ou socket Docker, com limites de recursos. O Compose configura os dois serviços automaticamente; a porta web continua 18080. No deployment Python/Supervisor, é preciso provisionar o runner isolado para usar `.py`; o app nunca executa esses scripts diretamente. Veja o [guia Python](app/strategy_examples/FORMATO_PYTHON.md). Arquivos ficam no banco persistente, incluindo scripts anteriores e histórico.

A avaliação histórica exige escolher um par e usa as regras/entrada/vencimento dessa linha. JSON aceita até 100 mil velas; Python até 2 mil e orçamento de 30 segundos. Ordens, CSV e relatórios registram a versão usada. Validação de código e resultado de backtest não comprovam rentabilidade.

## Estratégia e avaliação

Estratégia integrada disponível para escolha explícita: EMA 9/21 com cruzamento confirmado em vela fechada de um minuto e RSI simples de 14 períodos. Alta com RSI entre 50 e 70; baixa entre 30 e 50. Vencimento inicial de 5 minutos e valor fixo de 1 unidade da moeda da conta. Sem martingale.

Só considera velas completas e histórico recente contínuo. Descarta entradas mais de 12 segundos atrasadas após o fechamento. Um relógio da VPS mais de 10 segundos divergente da Deriv suspende o motor. Mantenha sincronização de horário ativa.

A avaliação CSV exige `epoch,open,high,low,close`, entre 200 e 100.000 velas contínuas de um minuto em ordem. A decisão usa somente dados anteriores à entrada; a execução é aproximada pela abertura seguinte. Avalia as regras fixas nos últimos 30% do arquivo, sem otimização automática.

**Limitações do backtest:** OHLC não reproduz ticks, execução, recusas, atrasos ou pagamentos variáveis. O pagamento é fixo informado pelo usuário, empate devolve entrada, e os limites do ciclo/filtro de notícias não são aplicados nesse modelo. Não é uma reprodução exata do robô conectado. Reutilizar o mesmo trecho para ajustar regras invalida a ideia de amostra independente. O intervalo de Wilson exibido é apenas descritivo e não comprova lucro futuro.

## Calendário externo

O sistema não vem com um provedor de notícias contratado. A variável `CALENDAR_URL` aceita uma fonte HTTPS normalizada:

```json
{"updated_at":1796304000,"events":[{"title":"Evento de exemplo","at":1796307600,"symbols":["frxEURUSD"]}]}
```

Substitua os horários de exemplo por epochs atuais, em segundos UTC. `updated_at` deve ter no máximo seis horas de atraso; eventos com `symbols: []` afetam todos os ativos. O adaptador do seu provedor deve selecionar eventos relevantes e mapear os símbolos. Não presuma que índices sintéticos seguem notícias econômicas.

Ao ativar o filtro, a fonte é consultada durante a análise, no máximo uma vez por minuto. Fonte inválida ou indisponível bloqueia novas entradas. Cada evento bloqueia 15 minutos antes e depois. Não há interpretação automática de manchetes nem previsão direcional por IA.

## Documentação

- [Conexão Deriv com Token PAT ou OAuth 2.0](docs/CONEXAO_DERIV.md)
- [Instalação e operação no aaPanel](docs/AAPANEL.md)
- [Arquitetura para desenvolvedores e IAs](docs/ARQUITETURA.md)
- [Instruções para agentes de IA](AGENTS.md)
- [Validação e limitações da entrega](docs/VALIDACAO.md)

## Testes

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
node --check app/static/app.js
node --check app/static/login.js
node --check app/static/operations.js
bash -n deploy/start.sh deploy/prepare-aapanel.sh
```

Há testes de autenticação, separação demo/real, estatísticas, fila Telegram e regras de execução. Não utilizam tokens reais nem enviam operações ou mensagens reais. O workflow do GitHub inclui build Docker e testes; confirme o resultado da execução na aba Actions.
