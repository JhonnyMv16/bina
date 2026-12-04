"""Safe, actionable configuration errors; never reflect submitted secrets or raw inputs."""
LABELS={'stake':'Valor por entrada','profit_target':'Meta de lucro deste par','max_loss':'Perda máxima líquida deste par',
'duration_minutes':'Vencimento (minutos)','fast':'EMA rápida','slow':'EMA lenta','max_trades':'Máximo de entradas no ciclo',
'max_consecutive_losses':'Máximo de perdas seguidas','min_payout':'Pagamento líquido mínimo (%)','cooldown_seconds':'Intervalo entre entradas (segundos)',
'allowed_hours':'Horas permitidas','max_open_trades':'Máximo de entradas aguardando resultado','max_open_stake':'Valor total máximo aguardando resultado',
'strategy_id':'Estratégia deste par','symbol':'Moeda','assets':'Moedas cadastradas','token':'Token do bot','chat_id':'Destino do Telegram','model':'Modelo de IA','prompt':'Orientação da análise','max_calls_day':'Máximo de chamadas de IA por dia','api_key':'Chave da API'}

def amount(value):return f'{value:.2f}'.replace('.',',')

def pair_label(symbol):
    code=symbol.removeprefix('frx')
    return code[:3]+'/'+code[3:] if symbol.startswith('frx') and len(code)==6 and code.isalpha() else symbol

class CapacityConflict(ValueError):
    def __init__(self,symbol,stake,capacity):
        super().__init__(f'{pair_label(symbol)}: Valor por entrada = {amount(stake)}, mas o Valor total máximo aguardando resultado da conta = {amount(capacity)} (na moeda da conta). '
            f'Reduza a entrada para até {amount(capacity)} em Operações, ou revise esse limite em Capacidade da conta. Nenhum limite foi aumentado automaticamente.')

def field_errors(errors,telegram=False):
    result=[]
    for error in errors[:8]:
        field=next((p for p in reversed(error.get('loc',())) if isinstance(p,str) and p in LABELS),'')
        label=LABELS.get(field,'Formulário');kind=error.get('type','');ctx=error.get('ctx',{})
        if kind=='asset_loss_budget':
            msg=f'Valor por entrada ({amount(ctx["stake"])}) maior que Perda máxima líquida deste par ({amount(ctx["max_loss"])}). Reduza a entrada ou revise a perda máxima deste par em Operações.';field='stake'
        elif kind=='asset_ema_order':msg='EMA rápida deve ser menor que EMA lenta. Corrija esses campos em Ajustes da estratégia EMA integrada.';field='fast'
        elif kind=='asset_hours':msg='Horas permitidas: use números inteiros de 0 a 23, separados por vírgulas e sem repetir horários.';field='allowed_hours'
        elif telegram and field=='token':msg='Token do bot: copie somente o token completo do BotFather, no formato número:segredo, sem URL.'
        elif telegram and field=='chat_id':msg='Destino do Telegram: use o ID numérico da conversa/grupo ou @nome de um canal público. @usuário pessoal não é Chat ID.'
        elif field=='strategy_id':msg='Estratégia deste par: escolha uma estratégia na lista antes de salvar.'
        elif field=='symbol':msg='Moeda: escolha um par na lista carregada da Deriv antes de salvar.'
        elif kind in ('greater_than_equal','greater_than','less_than_equal','less_than'):
            key={'greater_than_equal':'ge','greater_than':'gt','less_than_equal':'le','less_than':'lt'}[kind];value=ctx.get(key)
            bound=str(value).replace('.',',')
            if field=='min_payout' and isinstance(value,(int,float)):bound=str(round(value*100))+'%'
            relation={'ge':'no mínimo','gt':'um valor maior que','le':'no máximo','lt':'um valor menor que'}[key]
            msg=f'{label}: informe {relation} {bound}.'
        elif kind in ('int_parsing','int_type','int_from_float'):msg=f'{label}: informe um número inteiro, sem casas decimais.'
        elif kind in ('float_parsing','float_type','finite_number'):msg=f'{label}: informe um número válido e finito.'
        elif kind=='extra_forbidden':msg='Há um campo não reconhecido no formulário. Recarregue a página e tente novamente.';field=''
        elif kind=='missing':msg=f'{label}: preencha este campo antes de salvar.'
        elif field=='allowed_hours':msg='Horas permitidas: informe de 1 a 24 horários inteiros entre 0 e 23.'
        elif field=='assets':msg='São permitidos no máximo 100 pares diferentes por conta.'
        else:msg=f'{label}: confira o valor e os limites exibidos no campo.'
        result.append({'field':field,'message':msg})
    return result
