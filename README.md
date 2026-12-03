# BINA — centro de operações Deriv

Sistema para VPS com dashboard responsivo, contas demo/real, autenticação no banco e alertas Telegram. Projeto privado preparado para instalação no aaPanel.

**A estratégia incluída é experimental e não tem rentabilidade comprovada.** A implementação da integração não significa que houve validação de lucro ou execução na sua conta. O sistema inicia parado, inclusive depois de reiniciar o servidor.

## Recursos

Cada área possui página e URL próprias: Dashboard, Mercado e calendário, Parâmetros e risco, Biblioteca de estratégias, Histórico, Análise por horário, Avaliação histórica, Diário, Contas Deriv, Telegram, Usuários e Minha senha. O menu abre cada página diretamente.

- Login próprio, usuários no SQLite, senhas com scrypt e salt individual, sessões de 12 horas em cookie HttpOnly/SameSite e bloqueio por tentativas de acesso.
- Páginas **Usuários** e **Minha senha**: criar acessos, definir perfil, desativar/reativar contas, redefinir senhas e trocar a própria senha.
- Dashboard com saldo disponível, total apostado, ganhos, perdas, empates/devoluções, retorno recebido, resultado líquido, ROI e queda máxima.
- Períodos de 7, 30, 90 e 365 dias, curva de resultado, mapa por hora e ranking descritivo de horários.
- Separação por conta, tipo demo/real e moeda; parâmetros de estratégia independentes para demo e real.
- Cadastro de credenciais Deriv no painel, tokens criptografados, alternância de conta e confirmação explícita antes de iniciar em real.
- Biblioteca de scripts JSON: validação, cadastro de versões, download e seleção independente para demo/real.
- Valor fixo, uma operação por vez, pagamento mínimo, intervalos entre entradas e horários permitidos.
- Limites de perdas brutas, número de entradas, sequência de perdas e meta diária.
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

Antes de atualizar um robô em uso, pare as entradas no dashboard e aguarde a liquidação. `.env` e o volume de dados são preservados. O passo a passo está em [docs/AAPANEL.md](docs/AAPANEL.md).

O assistente gera uma senha aleatória inicial. `ADMIN_USER` e `ADMIN_PASSWORD` em `.env` servem **somente para criar o primeiro usuário**, quando o banco está vazio. Depois altere a senha em **Minha senha**, ou use a recuperação local. Não existe senha fixa distribuída no código.

O instalador não pede dados da Deriv. App ID, ID da conta e token PAT são cadastrados e alterados em **Dashboard → Contas Deriv**, separadamente para demo e real. O robô e as ferramentas utilizam as credenciais do banco; essas informações não devem ser configuradas no `.env`.

`COOKIE_SECURE=true` é o padrão: o login deve ser acessado por HTTPS. Para desenvolvimento local isolado, pode usar `COOKIE_SECURE=false`; não use essa opção em um site público.

## Primeira configuração

1. Entre no painel com o usuário inicial gerado pelo `configure.py`.
2. Em **Contas Deriv**, salve App ID novo, ID da conta demo e Personal Access Token da API nova da Deriv, com escopo `trade`. Sem permissão para saques.
3. Clique em **Conectar Deriv**. Confirme saldo, moeda, ativo e parâmetros antes de iniciar.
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

## Adicionar e selecionar estratégias

Abra **Biblioteca de estratégias** como administrador. Baixe o modelo, edite as regras e envie um arquivo `.json`. Use **Validar arquivo**, depois **Cadastrar estratégia** e selecione a versão para **Demonstração** ou **Conta real**. O robô deve estar parado, sem operação pendente/aberta/incerta nem avaliação em andamento. Nada inicia automaticamente.

**Arquivo base:** [`app/strategy_examples/estrategia_base.json`](app/strategy_examples/estrategia_base.json). **Contrato de leitura para desenvolvedores e IAs:** [`FORMATO_ESTRATEGIA.md`](app/strategy_examples/FORMATO_ESTRATEGIA.md). **Leitor/interpretador:** [`app/strategies.py`](app/strategies.py).

Os scripts usam o formato declarativo BINA v1: EMA, SMA, RSI simples, OHLC, comparações, cruzamentos e grupos AND/OR. Python, JavaScript, Pine Script e arquivos de outras plataformas não são executados diretamente. O script só gera CALL/PUT/nenhuma entrada; os limites de risco continuam no servidor.

Arquivos validados ficam no SQLite, com ID e SHA-256, não em pastas arbitrárias da VPS. Cada versão é imutável e a escolha é salva por modo. A estratégia integrada continua selecionada em instalações antigas; cadastrar um script não a substitui. Ordens, CSV e relatórios registram a identificação da estratégia. Remover uma versão sem uso não altera registros anteriores.

A avaliação histórica usa a estratégia selecionada na conta/modo atual. A validação do JSON não comprova rentabilidade. Mantenha o robô parado durante a avaliação; histórico extenso e muitos indicadores podem exigir tempo de processamento.

## Estratégia e avaliação

Regra inicial: EMA 9/21 com cruzamento confirmado em vela fechada de um minuto e RSI simples de 14 períodos. Alta com RSI entre 50 e 70; baixa entre 30 e 50. Vencimento inicial de 5 minutos e valor fixo de 1 unidade da moeda da conta. Sem martingale.

Só considera velas completas e histórico recente contínuo. Descarta entradas mais de 12 segundos atrasadas após o fechamento. Um relógio da VPS mais de 10 segundos divergente da Deriv suspende o motor. Mantenha sincronização de horário ativa.

A avaliação CSV exige `epoch,open,high,low,close`, entre 200 e 100.000 velas contínuas de um minuto em ordem. A decisão usa somente dados anteriores à entrada; a execução é aproximada pela abertura seguinte. Avalia as regras fixas nos últimos 30% do arquivo, sem otimização automática.

**Limitações do backtest:** OHLC não reproduz ticks, execução, recusas, atrasos ou pagamentos variáveis. O pagamento é fixo informado pelo usuário, empate devolve entrada, e os limites diários/filtro de notícias não são aplicados nesse modelo. Não é uma reprodução exata do robô conectado. Reutilizar o mesmo trecho para ajustar regras invalida a ideia de amostra independente. O intervalo de Wilson exibido é apenas descritivo e não comprova lucro futuro.

## Calendário externo

O sistema não vem com um provedor de notícias contratado. A variável `CALENDAR_URL` aceita uma fonte HTTPS normalizada:

```json
{"updated_at":1796304000,"events":[{"title":"Evento de exemplo","at":1796307600,"symbols":["frxEURUSD"]}]}
```

Substitua os horários de exemplo por epochs atuais, em segundos UTC. `updated_at` deve ter no máximo seis horas de atraso; eventos com `symbols: []` afetam todos os ativos. O adaptador do seu provedor deve selecionar eventos relevantes e mapear os símbolos. Não presuma que índices sintéticos seguem notícias econômicas.

Ao ativar o filtro, a fonte é consultada durante a análise, no máximo uma vez por minuto. Fonte inválida ou indisponível bloqueia novas entradas. Cada evento bloqueia 15 minutos antes e depois. Não há interpretação automática de manchetes nem previsão direcional por IA.

## Documentação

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
bash -n deploy/start.sh deploy/prepare-aapanel.sh
```

Há testes de autenticação, separação demo/real, estatísticas, fila Telegram e regras de execução. Não utilizam tokens reais nem enviam operações ou mensagens reais. O workflow do GitHub inclui build Docker e testes; confirme o resultado da execução na aba Actions.
