# Auditoria anterior às alterações — 04/12/2026

Base: 3.5.1, commit 72f45c5821120c728c3546bd15b92db6f2bbf666. Foram analisados README, AGENTS, arquitetura, validação, rotas, persistência, autenticação, motor, Fleet, adaptador, IA, estratégias, templates, Compose e testes existentes antes de editar a execução.

O app tem um worker ASGI, motores por conta e SQLite compartilhado. Fleet e relógio do motor dependiam diretamente de Deriv. Ordens/ciclos não têm provider; IDs de contratos e conta não são globalmente únicos entre corretoras. Não se pode simplesmente reutilizar essas tabelas para outro provedor. Credenciais, planos e ciclos legados devem permanecer inalterados. Biblioteca/IA/usuários são globais.

Falhas identificadas no código: open transformava falha de transporte em BrokerError genérico; o loop tratava esse erro como recusa definitiva. Close podia lançar e encerrar o loop durante a recuperação. Limite local e autorização também usavam a mesma categoria. O relógio comparava hora do servidor com hora local ao final da resposta, sem medir o percurso. O protocolo serial descartava mensagens não correlacionadas, portanto não podia receber streams com segurança. Heartbeat existente era somente consulta de saldo.

Mudanças planejadas: protocolo/fábrica confiável de adaptadores; persistência financeira separada por provedor para futuras integrações; exceções tipadas, heartbeat de aplicação e latência, leitor único de WebSocket e assinaturas de candles oficiais, recuperação sem repetição de compra, diagnóstico sanitizado por conta. Navegador manual em serviço separado, sem banco/chaves do BINA, com sessões persistentes isoladas. Acesso manual não será apresentado como integração de negociação.

Autenticação OAuth/PKCE, criptografia, parada imediata, intenção antes da rede, limites individuais, snapshots de estratégias e isolamento da IA são invariantes preservados. Não haverá migração destrutiva das tabelas Deriv nem ordens reais nos testes.
