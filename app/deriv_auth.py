"""Deriv PAT discovery and OAuth Authorization Code + PKCE, entirely server-side."""
import base64
import hashlib
import hmac
import math
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .broker import REST, BrokerError

CALLBACK = '/deriv/callback'
FLOW_COOKIE = 'bina_deriv_flow'
AUTHORIZE = 'https://auth.deriv.com/oauth2/auth'
TOKEN_URL = 'https://auth.deriv.com/oauth2/token'
ID_PATTERN = r'^[A-Za-z0-9_-]+$'


class PATInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    app_id: str = Field(min_length=1, max_length=100, pattern=ID_PATTERN)
    token: str = Field(min_length=1, max_length=4096, pattern=r'^\S+$')


class OAuthInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    client_id: str = Field(min_length=1, max_length=100, pattern=ID_PATTERN)
    redirect_uri: str = Field(min_length=10, max_length=2048)

    @field_validator('redirect_uri')
    @classmethod
    def valid_redirect(cls, value):
        p = urlsplit(value)
        local = p.scheme == 'http' and p.hostname == 'localhost'
        if (not (p.scheme == 'https' or local) or not p.hostname or p.username or p.password
                or p.query or p.fragment or p.path != CALLBACK or any(c.isspace() for c in value)):
            raise ValueError('Use a URL HTTPS do BINA seguida de /deriv/callback.')
        return value


class SelectionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ticket: str = Field(min_length=20, max_length=100)
    account_id: str = Field(min_length=2, max_length=80, pattern=ID_PATTERN)
    mode: str = Field(pattern=r'^(demo|real)$')


def headers(token, app_id='', auth_type='pat'):
    result = {'Authorization': 'Bearer '+token}
    if auth_type == 'pat':
        result['Deriv-App-ID'] = app_id
    return result


async def discover_accounts(token, app_id='', auth_type='pat'):
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            r = await client.get(REST+'/trading/v1/options/accounts', headers=headers(token, app_id, auth_type))
        if r.status_code in (401, 403):
            raise BrokerError('Deriv recusou a autorização. Confira o App ID novo e o PAT com permissão trade, ou autorize novamente pelo OAuth 2.0.')
        if r.status_code != 200:
            raise BrokerError('Não foi possível consultar as contas na Deriv. Tente novamente mais tarde.')
        if len(r.content) > 1_000_000:
            raise ValueError()
        rows = r.json()['data']
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError()
        accounts = []
        seen = set()
        for row in rows:
            aid, mode, currency = row['account_id'], row['account_type'], row.get('currency', '')
            if (not isinstance(aid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{2,80}', aid)
                    or mode not in ('demo', 'real') or aid in seen
                    or not isinstance(currency, str) or not re.fullmatch(r'[A-Z0-9]{0,12}', currency)):
                raise ValueError()
            seen.add(aid)
            accounts.append(dict(account_id=aid, mode=mode, currency=currency))
        return accounts
    except BrokerError:
        raise
    except Exception:
        raise BrokerError('Resposta de contas indisponível ou inválida. Confira a conexão e tente novamente; nenhum cadastro foi alterado.') from None


class DerivLink:
    """Short-lived, bounded state. Restarts discard incomplete authorizations only."""
    def __init__(self, journal, vault, auth):
        self.journal, self.vault, self.auth = journal, vault, auth
        self.flows, self.stages = {}, {}

    def prune(self):
        now = time.time()
        for bucket in (self.flows, self.stages):
            for key in list(bucket):
                if bucket[key]['deadline'] <= now:
                    del bucket[key]

    def clear_owner(self, owner):
        self.stages.pop(owner, None)
        for key in list(self.flows):
            if self.flows[key]['owner'] == owner:
                del self.flows[key]

    def public(self, owner):
        self.prune()
        stage = self.stages.get(owner, {})
        return dict(config=self.journal.integration('deriv_oauth', {}),
                    accounts=stage.get('accounts', []), ticket=stage.get('ticket', ''),
                    auth_type=stage.get('auth_type', ''), expires_at=stage.get('expires_at'),
                    message=stage.get('message', ''))

    def stage(self, owner, token, app_id, auth_type, accounts, expires_at=None):
        self.prune()
        if len(self.stages) >= 128 and owner not in self.stages:
            raise ValueError('Muitas autorizações em andamento. Aguarde alguns minutos.')
        self.stages[owner] = dict(deadline=min(time.time()+600, expires_at or math.inf),
            ticket=secrets.token_urlsafe(32), token_encrypted=self.vault.encrypt(token), app_id=app_id,
            auth_type=auth_type, accounts=accounts, expires_at=expires_at,
            message='Selecione a conta abaixo e salve. Nenhuma operação foi iniciada.' if accounts else
                    'A Deriv não retornou contas de opções. Confira sua conta/produto no site da Deriv.')
        return self.public(owner)

    def begin(self, owner):
        self.prune()
        config = self.journal.integration('deriv_oauth', {})
        if not config:
            raise ValueError('Salve o Client ID e a URL de retorno antes de autorizar.')
        if len(self.flows) >= 128:
            raise ValueError('Muitas autorizações em andamento. Aguarde alguns minutos.')
        self.clear_owner(owner)
        state, verifier, browser = (secrets.token_urlsafe(32) for _ in range(3))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        self.flows[state] = dict(owner=owner, verifier=verifier, browser=browser,
                                config=config, deadline=time.time()+600)
        url = AUTHORIZE+'?'+urlencode(dict(response_type='code', client_id=config['client_id'],
            redirect_uri=config['redirect_uri'], scope='trade', state=state,
            code_challenge=challenge, code_challenge_method='S256'))
        return url, browser

    async def complete(self, params, browser):
        self.prune()
        state = params.get('state', '')
        flow = self.flows.get(state)
        if not flow or not browser or not hmac.compare_digest(browser, flow['browser']):
            return False
        del self.flows[state]  # single-use, including denied/failed exchanges
        owner = flow['owner']
        active = self.journal.db.execute("SELECT 1 FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.active=1 AND u.role='admin'", (owner, time.time())).fetchone()
        if not active:
            return False
        try:
            code = params.get('code', '')
            if params.get('error') or not code or len(code) > 4096:
                raise ValueError()
            body = dict(grant_type='authorization_code', client_id=flow['config']['client_id'],
                        redirect_uri=flow['config']['redirect_uri'], code=code, code_verifier=flow['verifier'])
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                r = await client.post(TOKEN_URL, data=body)
            if r.status_code != 200 or len(r.content) > 100_000:
                raise ValueError()
            data = r.json()
            token, lifetime = data['access_token'], data['expires_in']
            if (not isinstance(token, str) or not 1 <= len(token) <= 4096 or re.search(r'\s', token)
                    or str(data.get('token_type', '')).lower() != 'bearer'
                    or type(lifetime) not in (int, float) or not math.isfinite(lifetime) or lifetime <= 0):
                raise ValueError()
            expiry = time.time()+lifetime
            accounts = await discover_accounts(token, auth_type='oauth')
            self.stage(owner, token, flow['config']['client_id'], 'oauth', accounts, expiry)
            return True
        except Exception:
            # Never reflect provider errors, authorization codes, tokens or exception URLs.
            self.stages[owner] = dict(deadline=time.time()+600,
                message='Autorização não concluída. Confira o aplicativo OAuth, a URL de retorno e a permissão trade; tente autorizar novamente.')
            return False

    def selection(self, owner, data):
        self.prune()
        stage = self.stages.get(owner, {})
        if not stage.get('ticket') or not hmac.compare_digest(stage['ticket'], data.ticket):
            raise ValueError('Consulta expirada ou substituída. Busque as contas ou autorize novamente.')
        account = next((a for a in stage['accounts'] if a['account_id'] == data.account_id and a['mode'] == data.mode), None)
        if not account:
            raise ValueError('Selecione uma conta e o tipo retornados pela Deriv.')
        return dict(app_id=stage['app_id'], account_id=account['account_id'], currency=account['currency'],
                    token_encrypted=stage['token_encrypted'], auth_type=stage['auth_type'], expires_at=stage['expires_at'])
