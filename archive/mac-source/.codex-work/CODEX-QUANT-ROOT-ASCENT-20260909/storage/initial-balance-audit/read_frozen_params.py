"""Read-only Hub probe: identity, frozen inputs and package metadata only."""
import hashlib
import json
import socket
import urllib.request
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
PROGRAM = ROOT / '11_packages/research_programs/carry-cashflow-development-20260909-v6/program.json'
EXPECTED = '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79'


def bounded(path):
    if path.stat().st_size > 1_048_576:
        raise RuntimeError('read_bound_exceeded')
    data = path.read_bytes()
    return json.loads(data), hashlib.sha256(data).hexdigest()


def main():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    identity = {'hostname': socket.gethostname()}
    for key in ('region-id', 'instance-id', 'eipv4'):
        with opener.open('http://100.100.100.200/latest/meta-data/' + key, timeout=5) as response:
            identity[key] = response.read(256).decode().strip()
    assert identity == {
        'hostname': 'cloud-hub-01', 'region-id': 'cn-hongkong',
        'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85',
    }, 'identity_mismatch'
    program, digest = bounded(PROGRAM)
    assert digest == EXPECTED, 'frozen_program_hash_changed'
    trials = program['trials']
    assert isinstance(trials, list) and len(trials) <= 64
    rows = []
    keys = ('initial_balance', 'dry_run_wallet', 'stake_amount', 'max_open_trades',
            'leverage', 'freqtrade_version', 'worker_version', 'require_worker_version',
            'required_worker_version', 'timeframe', 'timerange', 'config_profile',
            'backtest_cache_policy', 'research_only', 'require_trade_cashflows')
    for trial in trials:
        path = (ROOT / trial['task_payload_path']).resolve()
        assert PROGRAM.parent.resolve() in path.parents, 'payload_outside_exact_v6'
        payload, payload_sha = bounded(path)
        assert payload_sha == trial['task_payload_sha256'], 'payload_hash_mismatch'
        params = payload.get('params', payload.get('parameters'))
        if not isinstance(params, dict):
            raise RuntimeError('unexpected_payload_schema:' + ','.join(sorted(payload)))
        rows.append({
            'trial_id': trial.get('trial_id'), 'task_id': payload.get('task_id'),
            'path': str(path), 'sha256': payload_sha,
            'params': {key: params[key] for key in keys if key in params},
            'initial_balance_present': 'initial_balance' in params,
            'dry_run_wallet_present': 'dry_run_wallet' in params,
        })
    print(json.dumps({'identity': identity, 'program_path': str(PROGRAM),
                      'program_sha256': digest, 'trials': rows,
                      'historical_actual_balance': 'UNKNOWN',
                      'scope': 'frozen inputs only; no runtime config, environment or outcomes read'}, indent=2))


if __name__ == '__main__':
    main()
