"""Read-only existing-provider availability; never expose credential values."""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlparse

ROOT = Path('/opt/quant-fabric')
ENV = ROOT / '09_configs/hermes/.env'


def inspect_balance():
    from dotenv import dotenv_values
    if ENV.resolve() != ENV or ENV.stat().st_mode & 0o777 != 0o600:
        raise ValueError('credential_provenance_or_permissions')
    env = dotenv_values(ENV)
    base = str(env.get('DEEPSEEK_BASE_URL', '')).rstrip('/')
    parsed = urlparse(base)
    if parsed.scheme != 'https' or parsed.hostname != 'api.deepseek.com' or parsed.username:
        raise ValueError('unexpected_existing_provider_endpoint')
    key = env.get('DEEPSEEK_API_KEY')
    if not key:
        raise ValueError('existing_provider_credential_missing')
    req = urllib.request.Request('https://api.deepseek.com/user/balance',
        headers={'Authorization': 'Bearer ' + key})
    with urllib.request.urlopen(req, timeout=10) as response:
        data = response.read(65537)
    if len(data) > 65536:
        raise ValueError('balance_response_bound')
    value = json.loads(data)
    balances = value.get('balance_infos', [])
    sufficient = any((row.get('currency') == 'CNY' and Decimal(row['total_balance']) >= 10)
        or (row.get('currency') == 'USD' and Decimal(row['total_balance']) >= 2)
        for row in balances)
    result = {'schema_version': 'existing_native_provider_availability_v1',
        'at_utc': datetime.now(timezone.utc).isoformat(),
        'provider': 'deepseek', 'model': 'deepseek-flash',
        'endpoint': 'https://api.deepseek.com/user/balance',
        'official_reference': 'https://api-docs.deepseek.com/api/get-user-balance/',
        'is_available': value.get('is_available') is True,
        'engineering_review_headroom_check': sufficient,
        'threshold': 'CNY>=10 or USD>=2; not unlimited account spending authorization',
        'response_sha256': hashlib.sha256(data).hexdigest(),
        'credential_provenance': str(ENV), 'credential_value_recorded': False,
        'new_paid_call': False, 'fee_estimate_or_invoice': False}
    if not result['is_available'] or not sufficient:
        raise ValueError('existing_project_provider_resource_unavailable')
    return result


if __name__ == '__main__':
    print(json.dumps(inspect_balance(), ensure_ascii=False, sort_keys=True))
