# Conectar BINA à Deriv: PAT ou OAuth 2.0

Tudo é configurado em **Multicontas** pelo administrador e salvo no SQLite. Não coloque essas informações no `.env`. Atualizar preserva contas, usuários, histórico e `data/app.key`. As contas PAT existentes continuam funcionando sem migração manual.

## Token PAT: se é a opção que aparece para você

1. Entre em [developers.deriv.com](https://developers.deriv.com/). Na área de aplicativos registrados, cadastre um aplicativo do tipo **PAT** e copie o **App ID novo**. App ID da API antiga não serve nesta integração. O BINA não precisa de modelo do App Builder.
2. Na área de tokens, crie um **Personal Access Token**, com permissão **trade**. Não conceda pagamento/saque. A Deriv mostra o token na criação; guarde-o com segurança.
3. No BINA, abra **Multicontas → Conectar conta → Conexão avançada com Token PAT**, informe App ID e PAT e clique em **Buscar minhas contas**.
4. Clique em **Vincular conta demo** na conta desejada. Se quiser configurar real, vincule explicitamente a conta real apresentada pela Deriv. A busca não compra, cria contas, deposita nem transfere dinheiro.
5. Abra **Operações**, escolha demonstração e use **Iniciar análise e entradas** na moeda desejada. Confira saldo e moeda. Iniciar entradas continua sendo uma ação separada.

O PAT sozinho não basta: chamadas REST de aplicativos PAT exigem o cabeçalho `Deriv-App-ID`. O assistente encontra o ID da conta automaticamente. Cadastro manual continua disponível na seção de recuperação.

## OAuth 2.0: botão Conectar com a Deriv

1. No portal de desenvolvedores da Deriv, cadastre um aplicativo do tipo **OAuth 2.0**, com permissão **trade**. A área de emissão de Token PAT não é o cadastro de aplicativo OAuth. Se a Deriv não disponibilizar esse tipo para seu cadastro, use o fluxo PAT e consulte o suporte da Deriv; o BINA não consegue habilitar uma opção na conta do provedor.
2. Em **Multicontas → Conectar conta → Configuração do aplicativo OAuth**, o BINA mostra a URL de retorno do domínio atual, por exemplo `https://bina.seudominio.com/deriv/callback`. Copie essa URL exatamente no cadastro do aplicativo Deriv, incluindo o caminho, sem barra extra. HTTPS é obrigatório em produção.
3. Salve no BINA o **Client ID** desse aplicativo e a mesma **URL de retorno**. Este fluxo segue Authorization Code com PKCE da documentação OAuth da Deriv; não solicita client secret nem senha da sua conta.
4. Clique em **Conectar com a Deriv — OAuth 2.0**. Entre e aprove a permissão diretamente na Deriv. Volte no mesmo navegador, mantendo a sessão do BINA aberta.
5. Ao retornar, escolha a conta encontrada e clique em **Vincular conta demo** ou **Vincular conta real**. Só então a autorização é salva para uso pelo robô. Abra Operações, selecione o tipo e conecte para consultar saldo.

O BINA não conecta nem inicia compras ao receber o retorno OAuth. Autorizações incompletas ficam temporariamente no servidor por até dez minutos, vinculadas à sessão que iniciou o fluxo; reiniciar o app descarta somente esses fluxos incompletos. Tokens persistidos ficam criptografados com a mesma chave protegida dos PATs. Tokens/códigos/verificadores não são retornados no HTML/GET ou no diário. A troca do código acontece no backend, com validação de state, cookie de navegador e sessão admin ainda válida. O cookie principal mantém SameSite Strict.

## Validade e renovação

O prazo OAuth é calculado a partir de `expires_in` retornado pela Deriv e aparece nas contas salvas. A Deriv não fornece refresh token a aplicativos de terceiros. Ao expirar, o BINA bloqueia novas propostas/compras e pausa entradas; um administrador deve autorizar novamente e vincular a mesma conta. Não há redirecionamento/renovação automática nem reinício automático de compras. Se a conexão WebSocket ainda permitir, contratos existentes continuam sendo consultados. Se ela cair, será necessário renovar e reconectar para acompanhar a liquidação.

Com contratos pendentes, o assistente permite **somente renovar** credenciais da mesma conta, modo, aplicativo e método, com o motor parado e sem avaliação em andamento. As contas devem ser verificadas novamente pela Deriv e as pendências dessa conta precisam permanecer associadas à mesma conta. Isso não apaga ordens nem libera compras incertas. Trocar de conta/aplicativo/método permanece bloqueado até resolver as pendências.

## Apache / aaPanel

Mantenha o domínio com HTTPS e o proxy já documentado no [README](../README.md#proxy-no-apache), apontando para `127.0.0.1:18080`. A rota `/deriv/callback` passa pelo mesmo proxy; não precisa instalar Nginx ou abrir outra porta.

O código de autorização chega na query do callback. O BINA remove a query do escopo de logs ASGI e redireciona imediatamente para uma URL sem código. No Apache/aaPanel, configure o formato do access log deste site para usar `%U` (caminho sem query) no lugar de `%r`/`%q`, evitando registrar códigos no proxy. Não habilite logs HTTP de depuração com cabeçalhos/corpos de autorização.

## Falhas comuns

| Mensagem/sintoma | Conferir |
|---|---|
| 401/403 ao buscar contas PAT | App ID de aplicativo PAT novo, token válido e permissão trade |
| Retorno OAuth recusado | Client ID OAuth, trade habilitado e URL de retorno exatamente cadastrada |
| URL de retorno deve usar o domínio deste BINA | Abra pelo domínio definitivo e salve a URL mostrada pelo painel |
| Autorização não concluída | Cookies habilitados, mesmo navegador, sessão admin válida e retorno em até dez minutos |
| Nenhuma conta encontrada | Conta de opções/produto disponível no seu cadastro Deriv; nenhuma conta é criada automaticamente |
| Tipo de conta diferente | O BINA bloqueia a conexão: selecione o tipo correto; não altere a URL WebSocket manualmente |
| OAuth expirado | Autorize novamente; não existe refresh token neste fluxo |

## Referências oficiais

- [Autenticação PAT/OAuth](https://developers.deriv.com/docs/intro/authentication/)
- [OAuth 2.0, PKCE e validade](https://developers.deriv.com/docs/intro/oauth/)
- [Consultar contas de opções](https://developers.deriv.com/docs/options/get-accounts/)
- [Pré-requisitos e fluxos](https://developers.deriv.com/docs/workflows/)

Testes automatizados usam respostas simuladas. A conexão autenticada na sua conta ainda precisa ser validada em demo depois de configurar o aplicativo no portal da Deriv.


Na versão 3.5, podem ser vinculadas várias contas. O tipo/conta é escolhido ao cadastrar cada operação; não há seletor global. A conta vinculada não é iniciada automaticamente. O botão Verificar testa conexão/saldo sem comprar. Descoberta OAuth/PAT é somente leitura e não exige parar outra conta; a renovação de uma conta em uso exige pará-la. Veja [MULTICONTAS.md](MULTICONTAS.md).
