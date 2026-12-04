# Validação BINA 3.5.0

Data: 04/12/2026.

A suíte Python contém 190 testes: 189 passaram localmente e todos os 190 passaram no CI Linux, incluindo a integração por socket Unix bloqueada neste executor local. Sintaxe JavaScript/bash e integridade dos arquivos verificadas. O workflow constrói os containers e testa o socket isolado.

Novos testes cobrem migração do plano antigo apenas para a conta correspondente, planos separados em duas contas do mesmo tipo, mesma moeda em demo e real com configurações diferentes, confirmação de dinheiro real, análise paralela, exposição isolada e bloqueio global por compra incerta. Tokens não retornam em APIs. Nova autorização de outra conta não substitui credenciais de um motor ativo.

O teste com 100 análises usa adaptador simulado: cada ativo consulta histórico uma vez por minuto, e a capacidade de cinco contratos/valor em aberto continua sendo respeitada. Isso não mede capacidade de uma VPS real, latência do provedor ou desempenho de 100 scripts Python/IA. O limitador preventivo não envia chamadas acima do orçamento local; sinais atrasados continuam descartados. Não existe promessa de análise/execução ilimitada.

Recusa de proposta é persistida com etapa e código sanitizado, sem criar ordem, perda financeira ou falha de conexão. Resposta perdida de buy permanece incerta, sem reenvio. Testes existentes continuam cobrindo registro antes da compra, liquidação parado, ciclos persistentes, metas/perdas, conta/modo/moeda, scripts isolados, OAuth/PKCE, usuários e Telegram.

Gemini simulado verifica endpoint/cabeçalho próprios, chave segregada de OpenAI, JSON estruturado, NONE e ausência de segredos em GET/payload de mercado. Prompt alterado durante consulta descarta sua resposta sem comprar. Salvar prompt é permitido durante análise e não chama o provedor. A cota gratuita depende do projeto Google; não foi feita chamada real, paga ou gratuita, nem comprovação financeira.

`tests/check_ui.cjs` usa Playwright com navegador real e APIs interceptadas, sem internet da corretora. Cobre as combinações de página/perfil em desktop e celular, cadastro em janela, conta por moeda, rascunho limpo, erro com preservação dos campos, início/parada, menus, OAuth, Telegram e edição do prompt. O CI passou em 23 combinações de página/perfil, verificando as larguras desktop e celular, e nos builds/execução dos dois containers. Capturas do dashboard e das operações geradas pelo navegador do CI, com dados simulados, também foram inspecionadas. O download local do Chromium foi bloqueado pelo executor; a verificação visual ocorreu pelas capturas do CI.

Nenhuma ordem ou mensagem real foi enviada. Não houve acesso à VPS, login OAuth real do usuário ou confirmação de ativação de sua conta real. Conta/produto, região, limites, latência e execução autenticada devem ser conferidos em demo na instalação final. A versão inicia parada e preserva .env, data/app.key, banco, usuários, scripts, histórico e ciclos. A porta 18080 e o bloco curto do Apache permanecem.
