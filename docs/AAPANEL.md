# Instalar e operar BINA pelo aaPanel

## Preparação

Use um subdomínio próprio, apontado ao IP da VPS. Não coloque este projeto na raiz pública do site Rangum. O código contém arquivos privados de configuração e dados; sirva o painel somente pelo serviço Python e proxy reverso.

O repositório `JhonnyMv16/bina` é privado. Configure uma chave SSH da VPS no GitHub, preferencialmente uma Deploy Key de leitura nesse repositório. Não cole tokens de acesso na URL do Git nem publique chaves em arquivos versionados. Alternativamente, faça download do código pela interface autenticada do GitHub e envie a pasta pelo gerenciador de arquivos do aaPanel.

A interface do aaPanel varia por versão. O projeto suporta processo Python ASGI com comando personalizado/Supervisor e também Docker Compose. Não use Flask/WSGI/uWSGI como servidor deste FastAPI.

## Opção A — Python + Supervisor

1. No aaPanel, instale ou selecione **Python 3.12+** e o gerenciador Supervisor. Confira o caminho do interpretador instalado. Não substitua o Python do sistema.
2. Clone em uma pasta como `/www/wwwroot/bina` e execute no terminal:

```bash
cd /www/wwwroot/bina
bash deploy/prepare-aapanel.sh python3.12
```

Se o aaPanel usa outro caminho de Python, substitua `python3.12` por esse caminho. O script cria `.venv`, instala dependências e executa `configure.py` caso `.env` não exista. Ele não sobrescreve configurações existentes.

3. Guarde a senha inicial gerada. O instalador prepara somente o acesso ao painel; os dados da Deriv são cadastrados depois em **Contas Deriv** no dashboard.
4. Cadastre um processo Supervisor:

| Campo | Valor de exemplo |
|---|---|
| Nome | `bina` |
| Diretório | `/www/wwwroot/bina` |
| Comando | `/bin/bash /www/wwwroot/bina/deploy/start.sh` |
| Processos | `1` |
| Reinício automático | Ativado |
| Usuário | Usuário sem privilégios com leitura do código e escrita em `data/` |

Se usar o usuário `www`, dê a ele somente as permissões necessárias no projeto. Não use `chmod 777`. `.env` deve ter permissão 600 e pertencer ao usuário do processo, ou uma configuração equivalente de acesso restrito. `data/` deve ser gravável pelo processo e não servida pelo servidor web. A chave `data/app.key` é criada com permissão 600.

5. Inicie o processo e confira o log. O serviço escuta em `127.0.0.1:18080`. A variável `PORT` pode alterar a porta na instalação Python, se necessário.
6. Publique o subdomínio pelo servidor web já utilizado na VPS: siga [Apache sem Nginx](#apache-sem-nginx) ou [Nginx com Proxy Project](#nginx-com-proxy-project), ambos apontando para `http://127.0.0.1:18080`. Ative certificado HTTPS e redirecionamento de HTTP para HTTPS.
7. Use a configuração correspondente ao seu servidor: exemplos em `deploy/apache-proxy.conf.example` e `deploy/nginx-proxy.conf.example`. O aplicativo confia no proxy local via configuração padrão do Uvicorn. Não confie em cabeçalhos de clientes externos diretamente. Limite uploads a 9 MB no site.
8. Acesse `https://SEU-SUBDOMINIO/login`, faça login e configure suas contas/Telegram.

`COOKIE_SECURE=true` é o padrão. Em acesso HTTP público, o cookie não será enviado e o login parecerá não persistir: resolva o HTTPS. Para testar localmente por túnel SSH, use temporariamente `COOKIE_SECURE=false` em uma instância isolada, restaurando `true` antes da exposição pública.

## Opção B — Docker no aaPanel

Instale o recurso Docker/Compose no aaPanel. Na pasta do projeto:

```bash
python3 configure.py
docker compose up -d --build
docker compose ps
```

### Depois do `docker compose up -d --build`

Confira se o container está ativo e se a aplicação responde:

```bash
docker compose ps
curl http://127.0.0.1:18080/health
```

A resposta deve conter `"ok":true`. Se ainda estiver iniciando, consulte os logs abaixo e aguarde a inicialização antes de repetir a consulta. Se aparecer um erro de bind/porta ocupada, verifique o processo que já usa 18080 na VPS antes de iniciar.

Depois publique o domínio usando [Apache sem Nginx](#apache-sem-nginx) ou [Nginx com Proxy Project](#nginx-com-proxy-project), ambos apontando para `http://127.0.0.1:18080`. Ative HTTPS e abra `https://SEU-SUBDOMINIO/login`. O usuário inicial é `admin`, com a senha exibida pelo `configure.py`. App ID, token e IDs Deriv são cadastrados em **Contas Deriv** depois do login.

Se o site já estava configurado para a porta anterior, altere o destino do proxy para **18080**. Não é necessário criar outro container ou outro banco.

O aaPanel também permite importar `compose.yaml`; use a pasta completa como contexto de build e mantenha o `.env` nela. Os dados ficam no volume nomeado `robot_data`. Use um único serviço/worker.

O Apache ou Nginx recebe o HTTPS do domínio e encaminha ao BINA em `127.0.0.1:18080`. A porta publicada está limitada ao loopback da VPS. Não publique outra cópia do mesmo robô nem configure múltiplas réplicas. Não desative o bloqueio de instância.

Para consultar logs:

```bash
docker compose logs --tail=100 robot
```

## Publicar o domínio

Escolha o servidor que sua VPS já utiliza. O BINA não exige Nginx. O menu **Proxy Project** do aaPanel é uma opção de Nginx; com Apache, configure o próprio site conforme abaixo. São duas formas de fazer proxy reverso, não formas de publicar a porta 18080 diretamente na internet.

### Apache sem Nginx

No site do BINA no aaPanel, cole dentro do `<VirtualHost ...:443>`, fora de `<Directory>`:

```apache
ProxyRequests Off
ProxyPreserveHost On

ProxyPass "/.well-known/" "!"
ProxyPass "/" "http://127.0.0.1:18080/"
ProxyPassReverse "/" "http://127.0.0.1:18080/"
```

### Nginx com Proxy Project

Para quem já usa Nginx, abra **Website → Proxy Project**, crie o domínio e use o destino `http://127.0.0.1:18080`. Ative o certificado SSL/HTTPS e o redirecionamento de HTTP para HTTPS. O exemplo [deploy/nginx-proxy.conf.example](../deploy/nginx-proxy.conf.example) mostra os cabeçalhos e o limite de upload.

Se a VPS usa Apache, siga a seção anterior. Apache e Nginx não devem disputar o mesmo endereço/porta; não é necessário mudar a infraestrutura existente para publicar o BINA.

## Credenciais e conta real

Em `developers.deriv.com`, registre App ID da API nova e PAT com escopo `trade`. Cadastre separadamente IDs de Options demo e real no painel. Não são obrigatórios Client Secret, senha da Deriv ou permissão de saque.

App ID, ID de conta e token são configuráveis pelo dashboard e ficam no banco. Não preencha essas informações no `.env`. As ferramentas de terminal também leem as contas cadastradas no painel. Configurações já salvas são preservadas; se uma versão antiga tinha as informações somente no `.env`, cadastre-as no dashboard antes de conectar. O arquivo antigo não é apagado nem sobrescrito.

Se precisar listar IDs com as credenciais já cadastradas:

```bash
docker compose exec robot python tools.py --mode demo accounts
```

Na instalação Python, carregue somente o ambiente de execução da instalação (por exemplo, `DATA_DIR` se foi personalizado). As credenciais Deriv continuam sendo lidas do banco:

```bash
cd /www/wwwroot/bina
set -a
source .env
set +a
.venv/bin/python tools.py --mode demo accounts
```

Trocar para real mantém o motor parado. O início em real pede confirmação separada e usa somente a conexão autenticada correspondente ao modo escolhido. Não cadastre conta real até concluir suas verificações em demo.

## Telegram

1. Crie um bot pelo `@BotFather` e obtenha seu token.
2. Envie `/start` ao seu próprio bot. Para grupos/canais, conceda a permissão necessária ao bot.
3. Obtenha o Chat ID numérico por uma ferramenta de sua confiança ou pelo método oficial `getUpdates` em ambiente privado após enviar uma mensagem ao bot. Para canal público, pode usar `@nome_do_canal`. Não exponha a URL com token em prints, código ou logs.
4. Abra **Alertas Telegram**, informe token e chat, escolha categorias e salve.
5. Use **Enviar teste** e confirme o recebimento. Cada mensagem identifica demo/real e a conta.

Os alertas de entrada são enviados após confirmação da compra. A fila possui até cinco tentativas com intervalo crescente. Uma falha total de internet também impede o envio ao Telegram; uma queda da VPS não pode ser notificada por ela própria. Use monitoramento externo de disponibilidade se quiser detectar a máquina inteira fora do ar. Uma resposta perdida do Telegram pode causar duplicação de mensagem. Eventos que esgotaram tentativas permanecem como falha no histórico.

## Operações, limites e estratégias

Abra **Operações**, adicione até cinco pares e associe uma estratégia a cada um. Salve as linhas e defina meta de lucro/perda máxima em cada linha. **Capacidade da conta** define somente quantos contratos e quanto valor podem ficar abertos juntos. Dashboard mostra desempenho; conectar/iniciar/parar fica em Operações.

A Biblioteca recebe `.json` e `.py`. Baixe um dos modelos e siga o [guia JSON](../app/strategy_examples/FORMATO_ESTRATEGIA.md) ou [guia Python](../app/strategy_examples/FORMATO_PYTHON.md). Depois associe a versão ao par. Não há estratégia padrão por modo. A escolha de conta demo/real e os planos continuam separados.

No Docker, `docker compose up -d --build` também cria o serviço `strategy-runner`, sem rede/credenciais/volume de dados, para Python. Não abre outra porta nem altera o Apache. Para consultar: `docker compose ps` e `docker compose logs --tail=50 strategy-runner`. Na alternativa Supervisor, JSON funciona normalmente; `.py` requer provisionar o container isolado e acesso ao socket Unix. Não execute arquivos enviados dentro do processo web.

Atualizações preservam scripts, contas, ordens e planos. A configuração antiga vira uma linha explícita uma única vez; o limite anterior de exposição é preservado. As paradas por meta/perda ficam gravadas por par até usar **Novo ciclo**; mudar valores ou reiniciar não as libera. O histórico anterior não é apagado. Robô reinicia parado. Pare entradas e aguarde liquidação antes de aplicar atualizações.

## Usuários pelo dashboard

Abra **Minha senha** para trocar a própria senha. Com perfil de administrador, abra **Usuários → Criar novo usuário**, escolha Operador ou Administrador e defina a senha inicial. Na lista, há opções de redefinir senha, alterar perfil e desativar/reativar acessos. Senhas precisam ter pelo menos 16 caracteres. Todos acessam o mesmo robô e histórico; não há cadastro público.

## Recuperar senha

A senha alterada no painel passa a ser a do banco; mudar `ADMIN_PASSWORD` no `.env` não substitui um usuário existente.

Pare o serviço. No Docker:

```bash
docker compose stop robot
docker compose run --rm -it robot python tools.py reset-password admin
docker compose up -d
```

Na opção Python, pare pelo Supervisor, carregue `.env` como indicado acima e execute `.venv/bin/python tools.py reset-password admin`. Digite a nova senha no prompt oculto. Não passe a senha como argumento do comando. A recuperação invalida todas as sessões.

## Backups

Faça backup de banco **e chave**. O banco armazena usuários, sessões, parâmetros, ordens, preferências e tokens criptografados. A chave `app.key` permite decifrar tokens: um backup contendo os dois deve ser tratado como segredo.

```bash
docker compose exec robot python tools.py backup /app/data/backup-privado.zip
docker compose cp robot:/app/data/backup-privado.zip ./backup-privado.zip
```

Na instalação Python, use `.venv/bin/python tools.py backup /CAMINHO-PRIVADO/backup.zip` com o ambiente carregado. O destino não pode existir. A ferramenta usa a API de backup do SQLite para obter uma cópia consistente, inclusive com o serviço ativo.

Guarde o `.env` separadamente. Para restaurar, pare o serviço, preserve o estado atual e restaure `robot.sqlite3` e `app.key` juntos na pasta `data/` ou no volume Docker; não misture arquivos WAL/SHM de outro estado. Ajuste proprietário/permissões e reinicie. Não publique esses arquivos. Não use `docker compose down -v`, pois remove o volume.

## Atualizar pelo GitHub

Pare novas entradas pelo painel, espere todas as ordens liquidarem e faça backup. No terminal do aaPanel, entre na pasta original do projeto; ajuste o caminho abaixo se você instalou em outro local.

Para instalação Docker:

```bash
cd /www/wwwroot/bina
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
curl http://127.0.0.1:18080/health
```

O `git pull` baixa as mudanças do GitHub. O `docker compose up -d --build` reconstrói e recria o serviço com o código novo. Rodar apenas `docker compose restart` não reconstrói a imagem.

Na instalação Python, execute `git pull --ff-only origin main`, reinstale os requisitos com `.venv/bin/pip install -r requirements.txt` e reinicie o processo pelo Supervisor.

O sistema reinicia parado e exige conectar/iniciar novamente. Continue usando a mesma pasta e o mesmo projeto Compose para manter o volume. Preserve `data/`, `.env` e o volume; não use `docker compose down -v`. Se a porta do serviço mudou, atualize também o proxy do aaPanel.

## Compra sem confirmação

Não apague o banco e não reenvie a compra. Confira o extrato da conta correspondente. Pare o serviço e vincule o contrato correto:

```bash
docker compose stop robot
docker compose run --rm robot python tools.py --mode demo reconcile ORDEM CONTRATO --confirm-statement-reviewed
docker compose up -d
```

Para ordem de conta real, use `--mode real`. A ferramenta verifica conta, ativo, direção, valor e horário. Se você confirmar no extrato que **nenhuma compra ocorreu**, existe uma liberação manual auditada:

```bash
docker compose run --rm robot python tools.py --mode demo no-purchase ORDEM --confirm-no-purchase-after-statement-review
```

Esse segundo comando não prova automaticamente ausência de compra; é uma declaração do operador após conferência. A ferramenta não compra nem reenvia ordens. Na opção Python, execute os mesmos argumentos com `.venv/bin/python`, após parar o Supervisor e carregar `.env`.

## Referências oficiais

- [aaPanel Python Project](https://www.aapanel.com/docs/Function/python.html)
- [aaPanel Docker](https://www.aapanel.com/docs/Function/Docker.html)
- [aaPanel Proxy Project](https://www.aapanel.com/docs/Function/proxy.html)
- [Apache — guia de proxy reverso](https://httpd.apache.org/docs/2.4/howto/reverse_proxy.html)
- [Apache — controle e validação com apachectl](https://httpd.apache.org/docs/2.4/programs/apachectl.html)
- [Deriv API](https://developers.deriv.com/docs/)
- [Telegram Bot API](https://core.telegram.org/bots/api)

## Navegador integrado (3.6)

A atualização Docker adiciona o serviço browser-agent e volumes privados de perfis/socket. Não expõe nova porta e usa o mesmo bloco curto de proxy Apache existente. Primeiro build baixa Chromium; abra Corretoras para ver disponibilidade. Não é necessário instalar Nginx. Confira [recursos, limitações e comandos](CORRETORAS.md#atualização-no-aapanel--apache). Dados e chave existentes permanecem; nunca use down -v para atualizar.
