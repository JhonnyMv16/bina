# Corretoras e navegador — BINA 3.6

Revisão pública em **04/12/2026**. “Disponível” significa código de execução existente; acesso, produtos e aceitação da conta dependem do provedor. Não é certificação de confiabilidade ou autorização regulatória para atender o Brasil. Não foram usados logins/credenciais reais nesta revisão.

## Estado efetivo

| Corretora | Execução automática no BINA | Evidência e próxima condição |
|---|---|---|
| CasaTrade | Não liberada | [Site oficial](https://casatrade.com/pt/) e [termos](https://fsms.trade.casatrade.com/storage/public/cr/df/ho9l82562t0amdkg/CasaTrade%20General%20Terms%20and%20Conditions.pdf). Não foi encontrada documentação técnica pública autorizada. O usuário informou não possuir autorização/documentação. Não se conclui que todo robô é proibido; falta comprovar o método e a permissão para este caso. |
| Deriv | API oficial existente | [Fluxos oficiais](https://developers.deriv.com/docs/workflows/), [boas práticas](https://developers.deriv.com/docs/best-practices/), [limites](https://developers.deriv.com/docs/limits/). Preserva OAuth/PAT, demo e liberação real anterior com confirmação por ativo. Sem validação autenticada da conta particular nesta entrega. |
| Polarium | Não habilitada (revisão 05/12/2026) | [Termos](https://app.polariumbroker.com/legal/terms/) mencionam bots externos; [SDK público Quadcode](https://github.com/quadcode/client-sdk-js) documenta integração genérica. Configuração específica, aplicativo autorizado e validação demo Polarium não confirmados. Navegador manual disponível. [Investigação e requisitos concretos](POLARIUM.md). |
| IQ Option | Não implementada | [Termos](https://iqoption.com/terms). Não foi obtido contrato técnico público oficial de execução. Pacotes comunitários que reproduzem o cliente não comprovam permissão nem compatibilidade atual. |
| Quotex | Bloqueada | [Regulamento, 2.5.2](https://quotex.com/documents/pt/Rules_of_Trading_operations_QTX.pdf) restringe software que opere sem participação direta. Exige exceção formal e método autorizado para reavaliar. |
| Pocket Option | Não implementada | O [conteúdo oficial sobre APIs](https://pocketoption.com/blog/en/knowledge-base/learning/forex-trading-apis-for-2025-best-broker-trade-options/) informa ausência de API direta; o [conteúdo sobre bots](https://pocketoption.com/blog/en/knowledge-base/trading/pocket-option-trading-bot/) apresenta ferramentas próprias/parceiras. Esses anúncios não especificam uma API autorizada para o BINA. |
| Exnova | Não implementada | [Termos oficiais](https://exnova.com/pt/terms/terms-conditions/). Sem interface externa autorizada e verificável obtida nesta pesquisa. |
| Bullex | Não implementada | [Cadastro oficial](https://www.bullex.com.br/register). Método técnico e permissão externos continuam sem confirmação. |
| ExpertOption | Bloqueada | [Termos oficiais](https://pt.expertoption.com/company/policy/terms/) incluem bots entre práticas proibidas. Não automatizar login, extração ou entradas sem exceção formal aplicável. |
| Binolla | Bloqueada | [Regulamento, 1.5–1.6](https://binolla.com/static/common/documents/en/Trading_operations_regulations.pdf): participação pessoal e restrição a algoritmos/robôs que operem sem participação. |
| Olymp Trade | Não implementada | [Central oficial](https://plus.olymptrade.com/pt/help/category/trading/can-i-use-robots-when-trading-on-the-platform) permite robôs sob condições de honestidade/não causar danos. Isso não define endpoints, autenticação, dados ou confirmação de ordens. Próximo passo: contrato técnico autorizado e validação demo. |

A ausência de documentação encontrada não prova que uma API privada não exista. Não foram interceptados tokens, reproduzidos endpoints privados, burlados CAPTCHA ou disfarçado o navegador para vencer proteções. Não há integração fictícia habilitada. Todos os nomes no catálogo são informativos; os ícones locais são monogramas de identificação, não logotipos oficiais nem indicação de parceria.

## Uso da tela Corretoras

Abra **Corretoras** no menu. Deriv mostra contas reais cadastradas, último saldo com horário, estado, latência medida, conexão/teste/desconexão e histórico técnico sanitizado. Conectar/testar não inicia uma entrada. Para desconectar, pause análises e aguarde contratos/pendências; o BINA mantém sua conferência enquanto existir obrigação financeira.

As demais corretoras mostram a limitação concreta e fontes oficiais. Saldo, payout, conta demo/real, candles e conexão de negociação não são inventados para elas. O botão de navegador é uma função separada, disponível somente quando o serviço Chromium está respondendo. Multicontas mantém o cadastro OAuth/PAT e o seu design, com um link para essa nova área.

## Navegador integrado manual

O Compose adiciona **browser-agent**, sem porta pública. O app autenticado acessa o serviço por socket Unix; imagens e comandos passam pela mesma origem HTTPS do BINA. Não é iframe nem proxy que remove cabeçalhos de segurança da corretora. A origem real da página é exibida acima da imagem, sem parâmetros sensíveis. Login, senha, CAPTCHA e eventual MFA são feitos manualmente no próprio site exibido. Não há preenchimento automático ou estratégia clicando botões.

1. Em Corretoras, abra o navegador da plataforma.
2. Ative **Controle manual**, clique no campo do site e use **Enviar texto** / Enter. A roda do mouse rola a página.
3. Fechar a visualização mantém o contexto por até 30 minutos sem uso. **Encerrar navegador** fecha o processo, preservando o perfil local.
4. Abra novamente o mesmo perfil para reutilizar cookies válidos. A corretora pode exigir autenticação novamente; persistência de cookies não garante validade no servidor. Cookies de sessão são descartados pelo Chromium ao encerrar o processo; somente cookies persistentes permitidos pelo site e dados locais do perfil podem sobreviver. O BINA não força a restauração de um cookie que o navegador encerrou.
5. **Novo perfil** cria outra sessão independente. Os perfis salvos aparecem nos detalhes da corretora, com Abrir/Encerrar.

Há até **2 contextos Chromium ativos**, até 4 páginas por contexto e 20 perfis salvos. É acesso manual, sem associação financeira presumida ao registro OAuth. “Navegador aberto” não significa “conta autenticada” nem “robô conectado”. Sem adaptador autorizado, o BINA não interpreta estado de login, saldo, candles, payout, resultado ou expiração desse site. Erro/imagem antiga bloqueia os comandos até atualizar/reabrir. Ações humanas têm ID recente de deduplicação e nunca são repetidas automaticamente após resposta perdida; confira o site antes de tentar novamente.

Perfis/cookies ficam no volume privado `browser_profiles`, fora do banco e das credenciais do motor. Frames e texto de entrada não são gravados em logs/banco; não há exportação de cookies. O serviço não recebe `.env`, `app.key`, banco, token Deriv ou Docker socket. É não root, read-only, sem capabilities, com recursos limitados. Um proxy local de saída resolve e fixa IPs públicos por conexão, bloqueando destinos privados/loopback/metadados e portas diferentes de 80/443, inclusive em redirects/WebSocket. TLS termina na corretora, sem interceptação de senha. Downloads e service workers são bloqueados; nenhuma proteção do site é removida. Restrições do próprio provedor podem impedir o acesso e permanecem respeitadas.

## Atualização no aaPanel / Apache

Pause entradas e aguarde as pendências antes de atualizar. Na pasta existente:

```bash
cd /www/wwwroot/bina
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
curl http://127.0.0.1:18080/health
```

O primeiro build baixa Chromium e dependências e demora mais. Reserve memória adicional: o navegador tem limite de 1 GiB, além de 512 MiB do web e 256 MiB do runner; o aaPanel e outros sites também precisam de memória. Não há garantia de throughput em VPS pequena. Chromium é iniciado somente ao abrir um perfil; indisponibilidade do navegador não bloqueia a inicialização ou os motores Deriv. Para pausar esse recurso: `docker compose stop browser-agent`. Não use `down -v`: apagaria volumes persistentes.

A porta permanece local em 18080. Não é preciso instalar Nginx ou mudar o bloco curto Apache:

```apache
ProxyRequests Off
ProxyPreserveHost On

ProxyPass "/.well-known/" "!"
ProxyPass "/" "http://127.0.0.1:18080/"
ProxyPassReverse "/" "http://127.0.0.1:18080/"
```

No modo Supervisor, o navegador permanece indisponível até provisionar o serviço separado e seu socket. O app não roda Chromium nem scripts de estratégias como fallback dentro do processo de negociação.

## Recuperação Deriv

O adaptador usa um leitor WebSocket único, `req_id` para respostas e assinaturas oficiais de OHLC M1 (`ticks_history`, `subscribe:1`). O protocolo e [parâmetros da fonte](https://developers.deriv.com/docs/data/ticks-history/) são da própria Deriv. O cache é limitado, validado e atualizado por frames estruturados; fonte desatualizada força novo histórico, sem autorizar sinal antigo. Ao reconectar, cache e IDs antigos são descartados. A próxima análise do ativo ressolicita histórico+assinatura, antes de avaliar; não se reaproveita um stream de outra conta/provedor. Ativos removidos/desativados liberam assinaturas. Não se aplica uma cotação Deriv a OTC de outra corretora.

Ping de aplicação a cada 30 s, além do ping de transporte; RTT real e hora da resposta são públicos no diagnóstico. Consulta de relógio considera o ponto médio do percurso. Atraso superior a 3 s descarta a rodada; entradas também exigem resposta recente e RTT até 3 s. O relógio da VPS ainda precisa estar sincronizado, e a janela de entrada continua 12 s. Nenhuma janela/limite financeiro foi ampliada.

Transporte/OTP temporariamente indisponível seguem backoff exponencial com jitter e novo OTP por tentativa. Falha de close não encerra o supervisor. Rate limit espera sua janela mantendo somente as análises já autorizadas; nunca repete uma compra. Autorização inválida/expirada exige renovação manual, sem loop de login. Erros de IA continuam isolados aos seus ativos. Novos eventos registram categoria/etapa/tentativa, sem payload ou segredo.

Uma compra que possa ter sido enviada e perdeu a resposta permanece **uncertain**, persistida, bloqueando novas entradas desse provedor até conferência. Nenhuma retomada elimina esse bloqueio. Recuperação transitória preserva apenas o snapshot autorizado da mesma conta/modo/moeda/configuração; parada manual, meta/perda e reinício continuam impedindo retomadas indevidas.

## Adicionar um adaptador verdadeiro

Contrato base: **`app/brokers/base.py`**, `BrokerAdapter`. Registro confiável: **`app/brokers/__init__.py`**. Pesquisa/visibilidade: **`app/brokers/catalog.py`**. Não carregar adaptadores a partir de upload de estratégias, banco ou código retornado por IA.

Implemente o contrato completo em módulo próprio: catálogo, relógio, saldo, candles, contratos/vencimentos, proposta com payout, compra e consulta de resultado, health/diagnóstico e reconexão. Normalize apenas dados reais do mercado correto; nenhum fallback de cotação de outra corretora, sobretudo OTC. Registre referência de permissão verificável e teste de protocolo. Um novo adaptador nasce demo; habilitar real também exige registro de validação autenticada demo no código de registro e autorização aplicável, além da confirmação expressa do usuário a cada início. A exceção de preservação do real existe somente para a Deriv já implementada.

Fleet seleciona a fábrica pelo `provider`; o motor de estratégias usa o mesmo protocolo sem importar outro provedor. Deriv conserva os namespaces/banco atuais. Outro provedor recebe `data/trading/<provider>.sqlite3`: contratos, ordens, ciclos, exposição, recusas e relatórios independentes, inclusive se os IDs coincidirem. Biblioteca/usuários/IA/cofre e configurações continuam compartilhados; planos são namespaced por provedor/modo/conta. Uma compra incerta bloqueia as contas daquele provedor, sem paralisar provedores em outro banco. Os motores não compartilham sockets, backoff ou cotas de negociação entre provedores. Deduplicação de alertas inclui provedor/conta.

A autenticação específica de um novo provedor ainda precisa ser implementada: o fluxo OAuth Deriv não é reaproveitado como se autenticasse outra plataforma. Um cadastro no catálogo não instala adaptador nem habilita botões de negociação. Só publique execução após testar a cadeia autenticada **candles → sinal → intenção durável → compra demo → ID → resultado**, incluindo recusa, queda e sessão expirada. Até isso ocorrer, registre a limitação e mantenha indisponível.
