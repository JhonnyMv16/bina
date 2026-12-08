# BINA 3.12.0

**Limpeza e contadores** no Dashboard, Operações e Histórico: escolha conta, par (ou todos os pares) e uma ação independente. Limpar histórico não zera contadores; zerar contadores visuais não muda metas/perda máxima. Reiniciar o ciclo é individual, exige par pausado/sem pendências e confirmação em real; não inicia entradas. Saldo e livro financeiro preservados. [Regras e uso](docs/LIMPEZA.md).

# BINA 3.11.0

**Tempo restante e revisão das perdas**: Operações mostra o contador dos contratos abertos; ao zerar, aguarda a liquidação confirmada pela corretora. No Histórico → entrada → Análise pós-perda, consulte condições observadas, votos, perfil da época, gráfico registrado e recomendações. Relatório local, sem cobrança de IA e sem alterar estratégias automaticamente. [Uso e limites](docs/REVISAO_PERDAS.md).

# BINA 3.10.1

**Estratégias e consensos** agora compartilham um menu, com abas Biblioteca e Editor. Use **Ocultar/Mostrar** nos cartões para organizar o seletor de novas operações, inclusive integrada e IA. Filtros permitem recuperar os ocultos. Vínculos existentes continuam, e a edição mantém o item oculto já associado. [Uso e comparação com os recursos do repositório original](docs/BIBLIOTECA_E_RECURSOS.md).

# BINA 3.10.0

Nova página **Desempenho de estratégias**: ranking de lucro/prejuízo por estratégia e consenso, detalhes por moeda, ROI, acertos, perdas, empates, queda máxima e controles de pausa por versão, moeda ou seleção em prejuízo. Filtros por conta, período, moeda financeira e amostra mínima; versões antigas preservadas e separadas por hash. Pausas são manuais, mantendo contratos e limites. [Uso e critérios](docs/DESEMPENHO.md).

# BINA 3.9.5

Mercado fechado, suspenso ou sem disponibilidade confirmada aguarda sem entrada. Deriv é conferida antes da proposta e novamente antes da compra, inclusive se fechar durante a análise. Pares fechados são identificados no seletor. Polarium acrescentada à tela Corretoras com navegador **manual** e estado de investigação explícito: **execução automática ainda não habilitada**. [Evidências, configuração que falta e limites](docs/POLARIUM.md).

# BINA 3.9.4

Corrigido o tratamento da primeira vela parcial retornada pela Deriv, com recuperação de uma vela completa sem arredondar preços/timestamps. Mercado fechado/suspenso aparece explicitamente no par e aguarda nova disponibilidade. Recusas de proposta por fechamento são traduzidas sem expor o texto bruto. [Causa reproduzida, correção e limites](docs/CORRECOES_3_9_4.md).

# BINA 3.9.3

Limpar histórico do par atualiza imediatamente o resumo visível. Editar consenso salva o mesmo perfil sem criar outro cartão; seus pares devem estar pausados e sem contratos pendentes. Revisões antigas, ordens e limites preservados. OHLC inválido mantém o par aguardando novas coletas automáticas, com tentativas limitadas e sem liberar compras com dados inválidos. [Detalhes](docs/CORRECOES_3_9_3.md).

# BINA 3.9.2

Consenso: botões Editar (nova versão imutável) e Excluir (sem vínculos). Botões com contraste corrigido; remoção de versões sem uso disponível mesmo com outras análises ativas. Telegram: mensagens compactas sem prefixo BINA e opção independente Análise iniciada. Histórico → Limpar histórico limpa a lista da conta; Operações → menu da moeda → Limpar histórico do par limpa a lista daquele ativo. Pendências, livro financeiro, exportação, estatísticas e limites são preservados; limpeza visual não cria novo ciclo. Apenas admin pode limpar.

# BINA 3.9.1

Operações: barra compacta e **Excluir selecionadas** (admin). Exclusão exige alvo parado e sem contrato pendente, preserva histórico e ciclos e informa falhas por moeda. Mensagem de contratos indisponíveis distingue ausência de CALL/PUT de duração incompatível.

# BINA 3.9 — histórico, controles e consenso original

- **Histórico**: data/hora completas (Bahia), filtros, paginação e detalhes de cada entrada, incluindo contrato, preços/horários informados pela corretora, estratégia e martingale. Registros antigos preservados, sem preencher fatos desconhecidos.
- **Operações**: iniciar/parar todas ou selecionadas, sem zerar ciclos. Conta real continua exigindo confirmação. Parar não vende contratos abertos: acompanha sua liquidação.
- **Martingale opcional por moeda**: ativar ao criar/editar, multiplicador e níveis. Desligado por padrão; nunca aumenta limites automaticamente. Exemplo padrão 1 → 2 → 4 → 4 até ganho/empate ou limite. Não garante recuperação.
- **CRT M1**: estratégias de duas velas e variante com tendência SMA20 adicionadas à Biblioteca, sem ativar operações. [Regras e uso](docs/CRT.md).
- **Consenso**: novas versões podem ser criadas com outras análises em andamento. Modo **Original** executa as funções e coletor da origem em serviço isolado; adaptação 1.0.0 permanece intacta. Leia [as diferenças e dependências](docs/CONTROLES_3_9.md).

Atualizar no diretório do BINA no aaPanel:

```bash
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
curl http://127.0.0.1:18080/health
```

Não remova os volumes nem o banco. Reinício mantém as entradas paradas; inicie explicitamente pelo site. A atualização inclui o serviço `reference-engine` (até 512 MB/1 CPU), necessário apenas para perfis originais. Configuração de contas, estratégias e valores continua pelo site.

---

# BINA — centro multicontas

Sistema para VPS com dashboard responsivo, contas demo/real, autenticação no banco e alertas Telegram. Projeto privado preparado para instalação no aaPanel.

**A estratégia incluída é experimental e não tem rentabilidade comprovada.** A implementação da integração não significa que houve validação de lucro ou execução na sua conta. O sistema inicia parado, inclusive depois de reiniciar o servidor.

## Recursos

Cada área possui página e URL próprias: Dashboard, Mercado e calendário, Operações, Capacidade da conta, Biblioteca de estratégias, Histórico, Análise por horário, Avaliação histórica, Diário, Multicontas, Telegram, Usuários e Minha senha. O menu abre cada página diretamente.

- Login próprio, usuários no SQLite, senhas com scrypt e salt individual, sessões de 12 horas em cookie HttpOnly/SameSite e bloqueio por tentativas de acesso.
- Páginas **Usuários** e **Minha senha**: criar acessos, definir perfil, desativar/reativar contas, redefinir senhas e trocar a própria senha.
- Dashboard dedicado ao desempenho, com saldo disponível, total apostado, ganhos, perdas, empates/devoluções, retorno recebido, resultado líquido, ROI e queda máxima.
- Períodos de 7, 30, 90 e 365 dias, curva de resultado, mapa por hora e ranking descritivo de horários.
- Separação por conta, tipo demo/real e moeda; planos e capacidade independentes por conta. Várias contas Deriv podem analisar em paralelo.
- Conexão Deriv pelo painel com PAT ou OAuth 2.0/PKCE, busca de contas, tokens criptografados, aviso de expiração e confirmação explícita antes de iniciar em real.
- Biblioteca de scripts JSON: validação, cadastro de versões, download e associação por par em Operações.
- Até 100 ativos por conta, cadastro em janela, conta explícita por operação, início/parada individual e estratégia própria; até cinco contratos simultâneos, um por par, pagamento mínimo, intervalos entre entradas e horários permitidos.
- Meta de lucro, perda máxima líquida, número de entradas e perdas seguidas individuais por ciclo de cada par.
- Diário persistente de ordens e bloqueio de reenvio quando uma compra fica sem confirmação.
- Reconexão automática com retomada controlada dos pares anteriormente autorizados, configurável no painel. Monitoramento de saldo/conexão também com o motor parado.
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

O instalador não pede dados da Deriv. Aplicativo OAuth e contas são configurados em **Multicontas**. PAT é uma alternativa avançada; várias autorizações são armazenadas separadamente. O robô e as ferramentas utilizam as credenciais do banco; essas informações não devem ser configuradas no `.env`.

`COOKIE_SECURE=true` é o padrão: o login deve ser acessado por HTTPS. Para desenvolvimento local isolado, pode usar `COOKIE_SECURE=false`; não use essa opção em um site público.

## Primeira configuração

1. Entre no painel com o usuário inicial gerado pelo `configure.py`.
2. Em **Multicontas**, use **Conectar conta → OAuth 2.0**, autorize e vincule a conta demo. PAT é uma alternativa avançada. Veja [conexão com a Deriv](docs/CONEXAO_DERIV.md). A permissão necessária é `trade`, sem pagamentos/saques.
3. Abra **Operações**, cadastre os pares e suas estratégias e confira os limites individuais de cada par e a **Capacidade da conta**. Inicie individualmente a moeda desejada; a conexão é automática. Confira saldo, moeda e limites em demo.
4. Em **Alertas Telegram**, cadastre seu bot e destino, salve e envie um teste.
5. Acompanhe o histórico em demo. O botão de parada impede novas compras; contratos já comprados continuam até a liquidação.

A conta real é configurada separadamente. O endereço retornado pela Deriv deve corresponder exatamente ao modo selecionado. Renovar credenciais exige parar as análises da conta afetada. Mudar aplicativo/método exige conferir seus contratos. Conectar uma conta real não inicia compras; cada início real exige confirmação explícita.

As configurações já salvas no banco são preservadas ao atualizar. Em uma instalação antiga que tenha dados da Deriv apenas no `.env`, copie-os para **Multicontas** pelo painel. O atualizador não apaga nem reescreve seu `.env`; os campos antigos da Deriv deixam de ser utilizados.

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

## Operações e multicontas

Use **Nova operação** para abrir o cadastro. Escolha a conta (Deriv demo ou real), o ativo do catálogo, uma estratégia, entrada, vencimento, meta e perda máxima. Ajustes adicionais ficam recolhidos. Salvar fecha o cadastro e limpa o rascunho; nenhuma análise começa automaticamente.

A lista reúne todas as contas. Cada linha tem um único botão **Iniciar/Pausar** e o menu **•••** com Editar, Remover e Novo ciclo quando necessário. O motivo da análise abre detalhes ao clicar. Adicionar uma moeda não exige parar as outras. Para editar/remover, pause somente o alvo e aguarde seu contrato liquidar. Em conta real, cada início exige confirmação explícita.

**100 ativos cadastrados por conta** é um limite de configuração, não uma garantia de 100 sinais executáveis a cada minuto. A capacidade real depende da VPS, API, scripts e latência. Histórico é buscado uma vez por ativo/minuto; a ordem de análise gira entre ciclos, atrasos são descartados, e um limitador preventivo de chamadas pausa entradas antes de exceder o orçamento local. A IA pode consumir grande parte da janela de entrada. Os limites financeiros continuam de 1 a 5 contratos por conta, um por ativo, respeitando o total em aberto configurado.

**Multicontas** mostra contas vinculadas e o botão Verificar, que consulta conexão/saldo sem comprar. OAuth é a opção principal; aplicativo e PAT ficam recolhidos no cadastro. Vincular outra conta não altera a conta de uma operação existente nem inicia análises. Cada conta tem motor, plano, capacidade e ciclos próprios. Demo e real podem funcionar em paralelo; uma compra incerta bloqueia novas compras em toda instalação. Não há seletor global demo/real. O filtro de conta nas páginas de desempenho apenas escolhe os dados exibidos.

**Sinais recusados pela Deriv** aparece em Operações, com conta, ativo, horário, etapa (proposta ou compra), código e orientação sanitizados. Recusas não são perdas financeiras; falhas de rede com resposta de compra desconhecida continuam incertas, sem reenvio.

Parar/iniciar análise não zera resultado, número de entradas, perdas seguidas nem orçamento. Esses valores pertencem ao **ciclo persistente de cada par**, separado por conta/modo/moeda. Meta ou perda atingida encerra novas entradas somente daquele par. Edição, reinício, meia-noite, remoção/reinclusão e troca de conta não liberam um ciclo encerrado. Se necessário, um administrador confirma **Novo ciclo** na moeda: preserva o histórico, redefine seus contadores e exige iniciar aquela moeda novamente pela interface.

A próxima entrada exige `resultado líquido do ciclo − valor aberto do par − próxima entrada ≥ −perda máxima`. Se a margem restante for menor que a entrada fixa, o ciclo pode parar antes do valor exato, com motivo **Margem de perda insuficiente**. A meta pode ser ultrapassada pela última liquidação. **Capacidade da conta** controla somente quantidade e soma de entradas em aberto; não substitui metas/perdas individuais. Compras são sequenciais dentro do motor de cada conta, sem envio atômico simultâneo.

A conta é escolhida no cadastro de cada operação. Para usar outra conta, cadastre a operação nela; isso preserva o ciclo financeiro anterior. O BINA não ativa uma conta na Deriv: o provedor precisa retornar uma conta real de opções no OAuth e autorizar esse produto. Selecionar conta não inicia compras.

Na atualização, dados, planos, limites, histórico, usuários e chave são preservados. O motor reinicia parado. A lista de moedas em análise é temporária: reiniciar a aplicação não retoma nada. Falhas transitórias de conexão podem retomar os pares anteriormente autorizados, conforme a preferência de reconexão e os controles abaixo.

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

## Calendário econômico automático

**Mercado e calendário** consulta automaticamente a exportação semanal pública do [Forex Factory](https://www.forexfactory.com/calendar), sem chave. Mostra eventos programados de impacto alto/médio, moeda, horário na Bahia, previsão e valor anterior. Não é confirmação do resultado publicado nem interpretação de notícias. A lista é independente de iniciar o robô ou ativar o filtro de um par.

A consulta é feita no servidor ao abrir/acompanhar a página ou quando um par usa o filtro. Cache de uma hora compartilhado e persistido no banco limita requisições, inclusive após reiniciar; respostas e datas são validadas. Não há garantia de disponibilidade ou atualização contínua do provedor. Em erro, bloqueio do provedor, resposta inválida ou cache vencido, o painel avisa e **pares com filtro ativado ficam sem novas entradas**. O BINA não inventa eventos quando a fonte está indisponível.

Com o filtro ativado, um evento bloqueia 15 minutos antes e depois apenas os pares que contêm a moeda afetada. O calendário de moedas não é aplicado automaticamente a índices sintéticos. Horários de eventos podem mudar; confira a fonte. O filtro não prevê alta/baixa.

Instalações com `CALENDAR_URL` HTTPS continuam usando sua fonte JSON normalizada no lugar da automática:

```json
{"updated_at":1796304000,"events":[{"title":"Evento de exemplo","at":1796307600,"symbols":["frxEURUSD"]}]}
```

A fonte personalizada precisa fornecer epochs UTC atuais e atualização com até seis horas. `symbols: []` preserva o comportamento de evento global nessa fonte. Uma URL vazia usa o calendário automático; não é necessário configurar outro sistema para a exportação pública.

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
npm install --no-save --package-lock=false playwright@1.62.1
npx playwright install chromium
node tests/check_ui.cjs
node --check app/static/app.js
node --check app/static/login.js
node --check app/static/operations.js
bash -n deploy/start.sh deploy/prepare-aapanel.sh
```

Há testes de autenticação, separação demo/real, estatísticas, fila Telegram e regras de execução. Não utilizam tokens reais nem enviam operações ou mensagens reais. O workflow do GitHub inclui build Docker e testes; confirme o resultado da execução na aba Actions.

## Reconexão, validação e Telegram (3.4)

Em Operações → **Preferências de reconexão**, **Retomar análises e entradas autorizadas após falha temporária de conexão** vem ativado conforme solicitado, e pode ser desligado. Uma falha de relógio/rede suspende entradas e guarda somente os pares antes ativos. Ao reconectar, o BINA consulta contratos e confere conta, tipo, moeda, configuração, orçamento e limites antes de retomar. Não reinicia ciclo, não liga pares novos e não reenvia compra perdida. Parada manual, compra incerta, configuração alterada ou meta/perda atingida impedem retomada. Reiniciar a VPS/aplicação exige início manual.

O salvamento informa campo, valores conflitantes e onde corrigir, com aviso persistente no formulário. Entrada precisa caber tanto na perda máxima individual quanto na capacidade compartilhada em aberto. A meta de lucro é independente; aumentá-la não aumenta esses limites. Exemplo de validação: entrada 10,00 com capacidade 5,00 não é aceita até o usuário reduzir a entrada ou revisar Capacidade da conta; o sistema não muda riscos sozinho. Cadastro e edição usam as mesmas regras.

Antes de iniciar, o BINA consulta os vencimentos CALL/PUT retornados para cada ativo. Na consulta pública de EUR/AUD desta entrega, 5 minutos foram recusados e o mínimo retornado foi 15 minutos; a cotação de 15 minutos foi aceita. Isso não garante os mesmos produtos/condições em toda conta ou ocasião. Novos formulários sugerem 15 minutos; configurações existentes não são reescritas.

No Telegram, **Verificar configuração sem enviar** salva o formulário e consulta token/destino sem mensagem. **Salvar e enviar teste** usa os dados preenchidos, mesmo com alertas automáticos desligados. Para envio automático, marque Ativar alertas. Chat privado precisa de ID numérico e /start enviado ao bot; @usuário pessoal não equivale a Chat ID. Grupo/canal precisa do bot e de permissão de publicação. Erros distinguem token, destino, permissão, limite de frequência e rede, sem expor token/resposta bruta. HTTP 429 respeita retry_after; falhas definitivas não repetem cinco vezes inutilmente.

## Inteligência artificial opcional

A página **Inteligência artificial** configura provedor Gemini ou OpenAI, chave, modelo, orientação e máximo de chamadas por dia. IA fica desativada até configurar e habilitar. Depois escolha **Análise por IA** como estratégia da moeda em Operações e valide em demo. A IA recebe 100 velas OHLC fechadas e sugere alta, baixa ou aguardar; o BINA controla valores e compras. Não precisa de capturas de tela.

O uso da API pode gerar cobrança; o limite de chamadas inclui tentativas e não é um teto exato em dinheiro. Timeout, quota, recusa, resposta inválida/incompleta ou entrada atrasada impedem a compra. IA não comprova lucro. Não há backtest CSV offline de IA nesta entrega nem chamadas pagas ao abrir/salvar o painel. Veja [docs/IA.md](docs/IA.md).

## IA: opção gratuita e opção paga (3.5)

A página Inteligência artificial oferece Gemini e OpenAI. **Gemini 3.5 Flash-Lite tem cota gratuita em projetos elegíveis**: use uma chave de projeto sem faturamento no [Google AI Studio](https://aistudio.google.com/apikey) para evitar cobrança. A cota não é ilimitada, pode mudar, e os dados do nível gratuito podem ser usados pelo Google para melhorar produtos. OpenAI usa API com faturamento/créditos separados do ChatGPT. O BINA não inclui saldo de API nem muda para um provedor pago automaticamente. Chaves são separadas por provedor e ficam criptografadas.

Pode salvar o prompt durante análises. A próxima consulta usa a nova orientação; se ela mudar enquanto a consulta anterior está em andamento, a resposta antiga é descartada. Salvar não consulta a API nem inicia entradas. A IA permanece experimental, sem rentabilidade comprovada. Veja [docs/IA.md](docs/IA.md).

O adaptador executável continua sendo Deriv. Não foi adicionada outra operadora sem verificar API oficial, compatibilidade de contratos e atendimento ao Brasil. Existe [alerta da CVM sobre Deriv/Binary.com](https://www.gov.br/cvm/pt-br/assuntos/noticias/2023/cvm-alerta-para-atuacao-irregular-de-deriv-com-e-binary.com); disponibilidade técnica não equivale a autorização regulatória.

## Biblioteca e diagnóstico da IA (3.5.1)

A biblioteca usa cartões com busca e filtro por formato. **Importar estratégia** abre uma janela; modelos e guias ficam recolhidos. Versões em uso continuam protegidas contra exclusão, e a escolha por moeda continua em Operações.

Em Inteligência artificial, **Testar IA** verifica os campos preenchidos com velas artificiais, mesmo antes de habilitar a estratégia. Não salva o rascunho, não inicia entradas e não mede rentabilidade. A chamada entra na cota diária salva e pode ter cobrança no provedor. Testes têm intervalo de 30 segundos e proteção contra envio duplicado. O resultado mostra conexão, resposta validada ou erro com HTTP/código/campo permitido, sem exibir tokens nem o corpo bruto do provedor.

Uma falha do provedor pausa somente moedas que usam IA; outras estratégias continuam. Novas consultas dessa configuração ficam bloqueadas para evitar chamadas repetidas. Corrija os campos e teste; um teste bem-sucedido da configuração salva permite iniciar manualmente a moeda novamente. Testar outro rascunho não libera a configuração antiga. Salvar uma configuração corrigida também permite uma nova tentativa; não inicia entradas automaticamente.

Os controles antes chamados contratos simultâneos/abertos agora dizem **entradas aguardando resultado**. Exemplo: três entradas de US$ 2 ocupam três posições e US$ 6 do limite total até terminarem. A proteção é independente da quantidade de moedas analisadas e da meta/perda individual.

## Corretoras, navegador e estabilidade (3.6)

A nova página **Corretoras** reúne compatibilidade verificada, estado real das contas Deriv, latência, conexão/teste/desconexão e histórico de falhas. O navegador Chromium integrado é **manual**, com perfis persistentes e serviço isolado; não cria uma integração de execução onde ela não existe. Multicontas e dados atuais são preservados.

**Execução automática disponível: Deriv.** CasaTrade ainda precisa de documentação/permissão, conforme informado pelo usuário. Quotex, ExpertOption e Binolla têm restrições documentadas a robôs. As demais ainda não possuem adaptador autorizado/testado instalado. Não há coleta de preços OTC de outra corretora nem negociação por cliques automáticos. Consulte a [matriz e o guia completos](docs/CORRETORAS.md).

Deriv recebe leitor único de WebSocket, assinaturas de candles, heartbeat, RTT, categorias de falha, backoff com jitter e recuperação protegida. Rate limit espera; autorização expirada pede novo login; compra com resposta perdida nunca é reenviada. IA continua independente. A base modular está em `app/brokers/base.py`; novos adaptadores só podem ser instalados como código confiável com evidências e testes.

A atualização usa os mesmos comandos `git pull --ff-only origin main` e `docker compose up -d --build`. O Compose adiciona browser-agent sem porta pública; o primeiro build baixa Chromium. A porta 18080 e o proxy Apache permanecem iguais. Veja [instalação e recursos](docs/CORRETORAS.md#atualização-no-aapanel--apache). Não remova volumes ou a chave existente.

## OHLCV e timeframes por estratégia (3.7)

Python com `DATA_PROTOCOL = 2` recebe o timeframe nativo, até 2.000 velas fechadas, contextos maiores e volume tipado quando fornecido. Scripts antigos continuam M1. JSON também aceita timeframes nativos na gramática atual. Gráfico OHLC mostra médias declaradas e sinais confirmados; backtest M1 agrega só candles completos e usa contextos sem dados futuros. [Contrato e limitações](docs/OHLCV.md).

O feed Deriv integrado não fornece volume documentado; scripts que o exijam são bloqueados com explicação. Não há promessa de executar qualquer formato, dependência ou algoritmo sem adaptação. O exemplo SMA M15 disponível na Biblioteca é explicitamente sem H1 e não substitui a estratégia completa com confirmação de volume. Dados, credenciais e planos anteriores são preservados. Atualize web e strategy-runner juntos com Docker Compose; porta/Apache permanecem.


## Groq e conferência da análise (3.7.1)

A página Inteligência artificial inclui Groq, com chave criptografada separada e modelo inicial openai/gpt-oss-20b. Testar IA verifica conexão com dados artificiais; o painel recolhido Conferir análise com candles da corretora permite escolher uma operação de conta conectada e Analisar sem operar. Mostra direção, motivo e origem de 100 candles M1 fechados, sem salvar/habilitar/comprar. O plano gratuito tem cotas e depende do provedor; não há fallback pago. Veja [configuração, testes e limitações](docs/IA.md#groq-e-prévia-com-candles-da-corretora-371).


## Motor de consenso baseado em binary_options_bot (3.8)

Nova página **Motor de consenso**: crie pelo site perfis versionados combinando as 20 regras do catálogo ativo do [projeto de origem](https://github.com/alexisselorm/binary_options_bot). O padrão usa 18 regras OHLC, quatro votos e conflito em espera. Períodos, timeframe, histórico, regras e quórum são ajustáveis no painel; não exigem editar código/.env. Selecione o perfil por ativo em Operações. Os votos ficam visíveis nos detalhes e no Histórico; a pontuação retrospectiva é consultada por conta/versão.

A integração adapta o núcleo técnico, preservando o executor seguro e as funcionalidades existentes do BINA. Não importa compra com retry, USD/vencimento fixos, volume artificial, martingale ou ML/RL desativado da origem. Não muda planos nem inicia entradas automaticamente. Veja [uso e diferenças](docs/CONSENSO.md), [auditoria](docs/AUDITORIA_BINARY_OPTIONS_BOT.md) e [licença MIT](THIRD_PARTY_NOTICES.md). Disponibilidade de código/backtests não comprova lucro.
