"""Offline status-only consumer of the existing bounded probe, never an adapter."""
import json
from pathlib import Path


def assess(proof, configs):
    result = proof.get('result', {})
    counts = result.get('counts', {})
    routes = {'/fapi/v1/time', '/fapi/v1/accountConfig'}
    if set(counts) != routes or any(type(v) is not int or v != 1 for v in counts.values()):
        raise ValueError('request budget or identity unproven')
    requests = result.get('requests', [])
    if len(requests) != 2 or {r.get('path') for r in requests} != routes:
        raise ValueError('request trace incomplete')
    if any(r.get('http_status') != 200 or r.get('method') != 'GET' or r.get('redirects_allowed') is not False for r in requests):
        raise ValueError('read-only successful route unproven')
    account = next(r for r in requests if r['path'].endswith('accountConfig'))
    clock = next(r for r in requests if r['path'].endswith('time'))
    if account.get('signed') is not True or account.get('authenticated_account_request_proven') is not True or clock.get('clock', {}).get('sample_valid') is not True:
        raise ValueError('authentication or clock unproven')
    meta = account.get('account_metadata', {})
    if any(type(meta.get(k)) is not bool for k in ('multiAssetsMargin', 'dualSidePosition')):
        raise ValueError('account mode missing')
    incompatible = [c['path'] for c in configs if c.get('settings', {}).get('margin_mode') == 'isolated' and meta['multiAssetsMargin']]
    return {'product':'USD-M production read-only', 'authenticated_read_proven':True,
            'one_way_mode':not meta['dualSidePosition'], 'multi_assets_margin':meta['multiAssetsMargin'],
            'isolated_config_incompatibility_paths':incompatible,
            'api_key_trade_permission_proven':False, 'api_key_withdrawal_permission_proven':False,
            'whitelist_membership_proven':False, 'account_owner_identity_proven':False,
            'risk_limits_enforcement_proven':False, 'ready_for_trading':False,
            'economic_evidence_delta':0, 'formal_acceptance':False}


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    value = assess(json.loads((root/'signed-readonly-result.json').read_text()), json.loads((root/'fresh-inspection.json').read_text())['configs'])
    with (root/'assessment.json').open('x') as f:
        json.dump(value, f, indent=2)
        f.write('\n')
    print(json.dumps(value))
