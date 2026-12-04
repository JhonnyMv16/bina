"""Trusted execution adapters. Importing a strategy can never register a broker."""
from .base import BrokerRegistry, BrokerAdapter
from ..broker import Deriv

registry = BrokerRegistry()
registry.register('deriv', lambda c, token: Deriv(c.get('app_id', ''), token,
    c['account_id'], c['mode'], auth_type=c.get('auth_type', 'pat'), expires_at=c.get('expires_at')),
    method='official_api', permission_reference='https://developers.deriv.com/docs/workflows/',
    contract_tested=True, real_supported=True, preserve_existing_real=True)
