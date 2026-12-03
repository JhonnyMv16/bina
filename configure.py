"""Run on your VPS, never paste tokens into a conversation."""
import getpass
import os
import secrets
from pathlib import Path

path = Path(__file__).parent / '.env'
if path.exists():
    raise SystemExit('O arquivo .env já existe. Edite-o na VPS; não será sobrescrito.')
print('Configuração local. As credenciais ficarão somente no arquivo .env desta máquina.')
app_id = input('Novo Deriv App ID (Enter para configurar depois): ').strip()
token = getpass.getpass('Deriv PAT, escopo trade (oculto; Enter para depois): ').strip() if app_id else ''
account = input('ID da conta demo (Enter para depois): ').strip() if app_id else ''
password = secrets.token_urlsafe(24)
values = dict(ADMIN_USER='admin', ADMIN_PASSWORD=password, DERIV_APP_ID=app_id,
              DERIV_TOKEN=token, DERIV_ACCOUNT_ID=account, CALENDAR_URL='', COOKIE_SECURE='true')
if any(any(ch in value for ch in ["'",'\n','\r','\x00']) for value in values.values()):
    raise SystemExit('Há caracteres inesperados nos dados. Confira-os antes de salvar.')
fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
with os.fdopen(fd,'w') as f:
    f.write(''.join(f"{k}='{v}'\n" for k,v in values.items()))
print('Configuração salva. Usuário inicial do painel: admin')
print('Senha do painel (guarde em local seguro):',password)
print('Próximo comando: docker compose up -d --build')
