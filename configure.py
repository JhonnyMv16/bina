"""Bootstrap panel access. Configure broker credentials inside the dashboard."""
import os
import secrets
from pathlib import Path

path = Path(__file__).parent / '.env'
if path.exists():
    raise SystemExit('O arquivo .env já existe. Edite-o na VPS; não será sobrescrito.')
print('Preparando o acesso inicial ao painel BINA.')
password = secrets.token_urlsafe(24)
values = dict(ADMIN_USER='admin', ADMIN_PASSWORD=password, CALENDAR_URL='', COOKIE_SECURE='true')
if any(any(ch in value for ch in ["'",'\n','\r','\x00']) for value in values.values()):
    raise SystemExit('Há caracteres inesperados nos dados. Confira-os antes de salvar.')
fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
with os.fdopen(fd,'w') as f:
    f.write(''.join(f"{k}='{v}'\n" for k,v in values.items()))
print('Configuração salva. Usuário inicial do painel: admin')
print('Senha do painel (guarde em local seguro):',password)
print('Depois de iniciar o serviço, entre no dashboard e abra Contas e segurança.')
print('Cadastre por lá o App ID da Deriv, o ID da conta e o token PAT, separadamente para demo e real.')
