"""Reviewed public evidence, not a list of working execution adapters."""
REVIEWED = '2026-12-04'


def item(identifier, name, site, state, reason, sources):
    return dict(id=identifier, name=name, site=site, state=state, reason=reason,
                reviewed_at=REVIEWED, sources=sources, logo='/static/brokers/'+identifier+'.svg')


CATALOG = (
    item('casatrade','CasaTrade','https://casatrade.com/pt/','permission_required',
         'Sem documentação pública de integração verificada e sem autorização recebida. Navegador apenas manual; saldo e execução ainda não integrados.',
         ['https://casatrade.com/pt/','https://fsms.trade.casatrade.com/storage/public/cr/df/ho9l82562t0amdkg/CasaTrade%20General%20Terms%20and%20Conditions.pdf']),
    item('deriv','Deriv','https://deriv.com/','available',
         'Adaptador oficial existente, com OAuth/PAT, contas independentes e controles de execução. Validação autenticada depende da sua conta demo.',
         ['https://developers.deriv.com/docs/best-practices/','https://developers.deriv.com/docs/limits/']),
    {**item('polarium','Polarium','https://app.polariumbroker.com/','documentation_required',
         'Termos mencionam robôs externos. O SDK público Quadcode exige configuração específica: endpoints, identificação da marca e aplicativo autorizado ainda não confirmados para a Polarium. Acesso manual disponível; execução automática não habilitada nem validada em demo.',
         ['https://app.polariumbroker.com/legal/terms/','https://github.com/quadcode/client-sdk-js']),
     'reviewed_at':'2026-12-05'},
    item('iqoption','IQ Option','https://iqoption.com/','documentation_required',
         'Nenhuma API pública oficial de execução verificada nesta revisão. Bibliotecas comunitárias não comprovam autorização da corretora.',
         ['https://iqoption.com/terms','https://blog.iqoption.com/en/how-to-use-ai-in-trading/']),
    item('quotex','Quotex','https://qxbroker.com/','restricted',
         'Regulamento 2.5.2 restringe software que opere sem participação direta. Automação externa indisponível.',
         ['https://quotex.com/documents/pt/Rules_of_Trading_operations_QTX.pdf']),
    item('pocketoption','Pocket Option','https://pocketoption.com/','documentation_required',
         'Ferramentas próprias de robôs não equivalem a uma API pública para o BINA. Documentação e permissão específicas ainda necessárias.',
         ['https://pocketoption.com/blog/en/knowledge-base/learning/forex-trading-apis-for-2025-best-broker-trade-options/','https://pocketoption.com/blog/en/knowledge-base/trading/pocket-option-trading-bot/']),
    item('exnova','Exnova','https://exnova.com/pt/','documentation_required',
         'Termos oficiais localizados; interface externa de execução e autorização ainda não verificadas.',
         ['https://exnova.com/pt/terms/terms-conditions/']),
    item('bullex','Bullex','https://www.bullex.com.br/','documentation_required',
         'Site oficial localizado; não foi obtido contrato técnico de integração autorizado. Acesso manual disponível.',
         ['https://www.bullex.com.br/register']),
    item('expertoption','ExpertOption','https://expertoption.com/','restricted',
         'Os termos incluem bots entre os usos proibidos. Não há execução automática liberada no BINA.',
         ['https://pt.expertoption.com/company/policy/terms/']),
    item('binolla','Binolla','https://binolla.com/','restricted',
         'Regulamento 1.5–1.6 exige participação pessoal e proíbe algoritmos/robôs sem participação. Automação indisponível.',
         ['https://binolla.com/static/common/documents/en/Trading_operations_regulations.pdf']),
    item('olymptrade','Olymp Trade','https://olymptrade.com/','documentation_required',
         'Central oficial permite robôs sob condições de uso honesto. Isso não fornece os endpoints nem o contrato de uma integração externa; execução ainda não implementada.',
         ['https://plus.olymptrade.com/pt/help/category/trading/can-i-use-robots-when-trading-on-the-platform','https://olymptrade.com/pages/about/legal/']),
)
BY_ID = {c['id']:c for c in CATALOG}
