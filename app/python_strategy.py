"""Python plugins run only in the isolated strategy service; never exec in the web app."""
import ast
import hashlib
import os
import re
import httpx

class PythonStrategy:
    kind='python'
    def __init__(self,text):
        self.text=text.replace('\r\n','\n')
        try:tree=ast.parse(self.text)
        except (SyntaxError,ValueError,RecursionError):raise ValueError('Script Python inválido.') from None
        constants={}
        for node in tree.body:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id in {'NAME','VERSION','DESCRIPTION','MIN_CANDLES'}:
                try:constants[node.targets[0].id]=ast.literal_eval(node.value)
                except (ValueError,TypeError):raise ValueError('Metadados Python devem ser constantes literais.') from None
        for key,lo,hi in [('NAME',3,80),('VERSION',1,32),('DESCRIPTION',0,600)]:
            value=constants.get(key)
            if not isinstance(value,str) or len(value.strip())<lo or len(value)>hi or any(ord(c)<32 for c in value):raise ValueError(f'Metadado Python {key} inválido.')
        if not re.fullmatch(r'[A-Za-z0-9._-]+',constants['VERSION']):raise ValueError('Versão Python inválida.')
        required=constants.get('MIN_CANDLES')
        if type(required) is not int or not 20<=required<=480:raise ValueError('MIN_CANDLES deve ser inteiro entre 20 e 480.')
        functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='analyze']
        if len(functions)!=1 or len(functions[0].args.args)!=2 or functions[0].args.posonlyargs or functions[0].args.vararg or functions[0].args.kwarg or functions[0].args.kwonlyargs:raise ValueError('Defina analyze(candles, parameters) com dois argumentos.')
        self.required=required;self.source=dict(name=constants['NAME'],version=constants['VERSION'],description=constants['DESCRIPTION'])
        self.sha=hashlib.sha256(self.text.encode()).hexdigest()
    @classmethod
    def parse(cls,raw):
        if len(raw)>48000:raise ValueError('Script excede 48 KB.')
        try:return cls(raw.decode('utf-8-sig'))
        except (UnicodeError,TypeError,RecursionError):raise ValueError('Envie um script Python UTF-8 no formato base.') from None
    def request(self,path,body=None):
        socket=os.getenv('STRATEGY_RUNNER_SOCKET','/run/bina-strategies/runner.sock')
        try:
            with httpx.Client(transport=httpx.HTTPTransport(uds=socket),timeout=4) as client:
                response=client.get('http://strategy'+path) if body is None else client.post('http://strategy'+path,json=body)
                result=response.json()
                if response.status_code!=200 or result.get('error'):raise ValueError('Falha ou limite de execução do script Python.')
                return result
        except (httpx.HTTPError,OSError,ValueError):raise ValueError('Estratégia Python indisponível ou inválida. Confira o serviço isolado strategy-runner e o script.') from None
    def check_ready(self):
        if self.request('/health').get('service')!='bina-strategy-runner':raise ValueError('Serviço de estratégias inválido.')
    def signal(self,candles,settings=None):
        if len(candles)<self.required:return None
        body=dict(code=self.text,candles=[c.model_dump() for c in candles[-self.required:]],parameters=settings.model_dump() if settings else {})
        result=self.request('/signal',body).get('direction')
        if result not in ('CALL','PUT',None):raise ValueError('O script Python deve retornar CALL, PUT ou None.')
        return result
