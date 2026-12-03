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

3. Guarde a senha inicial gerada. O instalador prepara somente o acesso ao painel; os dados da Deriv são cadastrados depois em **Contas e segurança** no dashboard.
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

Depois publique o domínio usando [Apache sem Nginx](#apache-sem-nginx) ou [Nginx com Proxy Project](#nginx-com-proxy-project), ambos apontando para `http://127.0.0.1:18080`. Ative HTTPS e abra `https://SEU-SUBDOMINIO/login`. O usuário inicial é `admin`, com a senha exibida pelo `configure.py`. App ID, token e IDs Deriv são cadastrados em **Contas e segurança** depois do login.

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

Este é o caminho para quem usa Apache e quer continuar com ele. O Docker/Python permanece rodando na porta local **18080**; somente o site do BINA recebe a configuração de encaminhamento. Não troque o servidor web dos outros sites.

**1. Confira se o BINA responde na VPS.**

```bash
curl http://127.0.0.1:18080/health
```

Continue quando a resposta contiver `"ok":true`. Se não responder, resolva a inicialização do container/processo antes de configurar o domínio.

**2. Crie o site normal no Apache.**

No aaPanel, abra **Sites → Adicionar site** (em algumas versões, **Website → PHP Project → Add site**). Informe o domínio/subdomínio do BINA, já apontado ao IP da VPS, e selecione o tipo **estático/Static**. Não é necessário PHP nem criar banco MySQL.

Use uma raiz pública separada, por exemplo `/www/wwwroot/bina-site`. Não use `/www/wwwroot/bina` como raiz pública: essa pasta contém código, `.env` e dados privados.

**3. Ative o certificado SSL.**

Nas configurações desse site, emita/instale o certificado e ative HTTPS. Faça isso antes de inserir o encaminhamento. Preserve os caminhos dos certificados e as configurações SSL geradas pelo aaPanel.

**4. Confira os módulos do Apache.**

Na instalação padrão do Apache do aaPanel:

```bash
/www/server/apache/bin/apachectl -M | grep -E 'proxy_module|proxy_http_module'
```

Os módulos `proxy_module` e `proxy_http_module` precisam aparecer. Se não aparecerem, habilite os módulos correspondentes no Apache instalado pelo aaPanel antes de continuar. Use a configuração desse Apache; não instale uma segunda cópia pelo gerenciador de pacotes do sistema. O caminho do executável pode variar em instalações personalizadas.

**5. Insira o trecho no site HTTPS do BINA.**

Abra **Sites → seu domínio do BINA → Configuração**. Preserve uma cópia da configuração atual para poder restaurá-la. Localize o bloco `<VirtualHost ...:443>` do domínio e coloque as linhas abaixo **dentro desse bloco**, antes de `</VirtualHost>` e **fora de qualquer `<Directory>`**. Não coloque em `.htaccess` e não substitua a configuração inteira.

```apache
ProxyRequests Off
ProxyPreserveHost On

ProxyPass "/.well-known/" "!"
ProxyPass "/" "http://127.0.0.1:18080/"
ProxyPassReverse "/" "http://127.0.0.1:18080/"
```

O trecho também está pronto para consulta em [deploy/apache-proxy.conf.example](../deploy/apache-proxy.conf.example). A exclusão de `/.well-known/` deve ficar antes do encaminhamento geral para manter os arquivos de validação/renovação do certificado atendidos pelo próprio site. Preserve os aliases/arquivos de validação SSL que o aaPanel já criou.

A porta **443** pertence ao site HTTPS no Apache; **18080** pertence ao BINA na interface local. Não altere o Apache para escutar em 18080 e não mude as portas dos outros sites.

**6. Valide antes de recarregar.**

Use no terminal do aaPanel:

```bash
/www/server/apache/bin/apachectl -t &&
/www/server/apache/bin/apachectl graceful
```

O primeiro comando deve retornar `Syntax OK`. O `&&` só permite a recarga se a validação passar. Se aparecer `Invalid command 'ProxyPass'` ou `ProxyPreserveHost`, volte à verificação dos módulos. Se houver erro de contexto, confira se o trecho está diretamente no VirtualHost correto. Não prossiga com a recarga enquanto houver erro; restaure a cópia do site se necessário.

**7. Acesse o painel pelo domínio.**

Abra `https://SEU-DOMINIO/login` (substitua pelo domínio criado), entre com o usuário inicial `admin` e a senha exibida pelo instalador. Se já alterou a senha no dashboard, use a senha atual. Também pode conferir a aplicação pelo domínio:

```bash
curl https://SEU-DOMINIO/health
```

O domínio deve responder com `"ok":true`, com certificado válido. Mantenha `COOKIE_SECURE=true`. Depois cadastre App ID, conta e PAT em **Contas e segurança** e configure os alertas na página **Telegram**.

Esse procedimento usa proxy reverso nativo do Apache, **sem instalar Nginx e sem usar o menu Proxy Project**. Acesso sem qualquer proxy exigiria outra configuração de publicação e TLS diretamente no BINA; não é o modo descrito aqui.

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
