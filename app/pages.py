"""Authenticated pages: shared layout, one content fragment per URL."""
from functools import lru_cache
from html import escape
from pathlib import Path

TEMPLATES=Path(__file__).parent/'templates'
# path, fragment, title, description, admin only, menu group
PAGES=(
    ('/','dashboard','Dashboard','Acompanhe seu capital e os resultados de cada conta.',False,'Operação'),
    ('/operations','operations','Operações','Estratégias e contas independentes para cada moeda.',False,'Operação'),
    ('/market','market','Mercado e calendário','Preços observados, sinais e contexto externo.',False,'Operação'),
    ('/limits','limits','Limites da conta','Controle quantas entradas e quanto dinheiro podem aguardar resultado juntos.',False,'Operação'),
    ('/consensus','consensus','Motor de consenso','Combine estratégias técnicas e confira os votos de cada análise.',True,'Operação'),
    ('/strategies','strategies','Estratégias e consensos','Organize scripts, perfis de consenso e a seleção de novas operações.',True,'Operação'),
    ('/history','history','Histórico detalhado','Entradas e resultados registrados na conta selecionada.',False,'Análise'),
    ('/analytics','analytics','Análise por horário','Distribuição dos resultados por hora de entrada.',False,'Análise'),
    ('/performance','performance','Desempenho de estratégias','Compare estratégias, consensos e resultados por moeda.',False,'Análise'),
    ('/backtest','backtest','Avaliação histórica','Teste as regras com seu arquivo de velas.',False,'Análise'),
    ('/activity','activity','Diário do sistema','Eventos recentes, falhas e mudanças administrativas.',False,'Análise'),
    ('/brokers','brokers','Corretoras','Conexões, compatibilidade e acesso manual às plataformas.',True,'Administração'),
    ('/settings','settings','Multicontas','Conecte contas demo e reais, com saldos e limites separados.',True,'Administração'),
    ('/ai','ai','Inteligência artificial','Configure a análise experimental das velas por IA.',True,'Administração'),
    ('/telegram','telegram','Alertas Telegram','Preferências e histórico de entrega dos alertas.',True,'Administração'),
    ('/users','users','Usuários','Cadastro, perfis e gerenciamento dos acessos.',True,'Administração'),
    ('/profile','profile','Minha senha','Altere sua senha de acesso à plataforma.',False,'Minha conta'),
)
PAGE_BY_PATH={row[0]:row for row in PAGES}
PAGE_BY_PATH['/entry']=('/entry','entry','Detalhes da entrada','Datas, valores, estratégia e resultado registrados nesta conta.',False,'Análise')


@lru_cache(maxsize=32)
def template(name):
    return (TEMPLATES/name).read_text(encoding='utf-8')


def render_page(path,role):
    _,name,title,description,admin_only,_=PAGE_BY_PATH[path]
    if admin_only and role!='admin':raise PermissionError('Página administrativa.')
    navigation=[];last_group=None
    for url,_,label,_,restricted,group in PAGES:
        if restricted and role!='admin':continue
        if url=='/consensus':continue  # Same workspace, reachable by its tab and existing URL.
        if group!=last_group:
            navigation.append(f'<span class="nav-group">{escape(group)}</span>')
            last_group=group
        active=' class="active" aria-current="page"' if url==('/history' if path=='/entry' else '/strategies' if path=='/consensus' else path) else ''
        navigation.append(f'<a href="{url}" data-nav="{url}"{active}>{escape(label)}</a>')
    slots={'TITLE':escape(title),'SUBTITLE':escape(description),
           'NAVIGATION':'\n'.join(navigation),'CONTENT':template(f'pages/{name}.html')}
    html=template('layout.html')
    for key,value in slots.items():html=html.replace('{{'+key+'}}',value)
    return html
