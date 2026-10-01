"""Collect bounded original evidence without acceptance or production mutation."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
OUT = BASE / 'checkpoint-20260930-r8'


def data(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('bounded_physical_file:' + str(path))
    return path.read_bytes()


def ref(path):
    value = data(path)
    return {'path': str(path.relative_to(ROOT)), 'sha256': hashlib.sha256(value).hexdigest(), 'bytes': len(value)}


def read(path):
    return json.loads(data(path))


def save(name, value):
    payload = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()
    path = OUT / name
    if path.exists():
        raise ValueError('observation_exists_do_not_overwrite:' + name)
    with path.open('xb') as stream:
        stream.write(payload)
    return ref(path)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    module_path = ROOT / '10_scripts/active_root_contract.py'
    if ref(module_path)['sha256'] != 'd6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68':
        raise ValueError('original_root_reader_changed')
    spec = importlib.util.spec_from_file_location('original_root_reader', module_path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(data(module_path), str(module_path), 'exec'), module.__dict__)
    root = module.load_active_root(ROOT)
    root_fact = {k: root[k] for k in ('path', 'sha256', 'pointer_path', 'pointer_sha256', 'version', 'revision', 'status')}
    policy_path = ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-09/policy.json'
    policy = read(policy_path)
    digest = hashlib.sha256(json.dumps(policy, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    request_path = policy_path.parent / 'requests/001/request.json'
    request = read(request_path)
    registry = read(ROOT / '09_configs/research_programs_v1.json')
    config_path = ROOT / '09_configs/research_settlement_receiver.json'
    config = read(config_path)
    state_root = ROOT / '09_configs/research_settlement_receiver_state'
    intents = []
    for path in sorted(state_root.rglob('launch-intent.json')):
        intent = read(path)
        if str(intent.get('unit', '')).startswith('qf-native-'):
            intents.append({'reference': ref(path), 'unit': intent['unit'],
                'authorization_ref': intent.get('authorization_ref'), 'at': intent.get('at'),
                'historical_status': intent.get('status')})
    reviews = []
    for version in ('r5', 'r6'):
        folder = BASE / ('independent-consumer-review-' + version)
        receipts = list(folder.glob('capture/*/*/receipt.json'))
        if len(receipts) != 1:
            raise ValueError('review_capture_identity:' + version)
        path = receipts[0]
        receipt = read(path)
        result_path = path.with_name('result.jsonl')
        result = [json.loads(line) for line in data(result_path).splitlines() if line.strip()]
        terminal = [row for row in result if row.get('type') == 'result']
        if len(terminal) != 1:
            raise ValueError('native_terminal_identity:' + version)
        terminal = terminal[0]
        files = [path, result_path, path.with_name('manifest.json'), path.with_name('summary.json')]
        probes = folder / 'P1_probe.json'
        if probes.exists():
            files.append(probes)
        row = {'version': version, 'session_id': receipt['session_id'],
            'execution': receipt['execution'], 'result_available': receipt['result_available'],
            'actual_usage': terminal.get('tokens'), 'duration_ms': terminal.get('duration_ms'),
            'final_statement': terminal.get('text'), 'references': [ref(p) for p in files],
            'p0_p1_p2_presence': {name: (folder / name).exists() for name in ('P0.json', 'P1.json', 'P2.json')},
            'decision_present': (folder / 'decision.json').exists(),
            'acceptance_claim': False, 'dollar_cost': 'NOT_BILLING_VERIFIED'}
        reviews.append(row)
        save('native-' + version + '-terminal.json', row)
    services = {}
    for service in ('hermes-gateway-cloud-hub.service', 'quant-fabric-self-operating-daemon.service',
                    'cloud-hub-api.service', 'cloud-hub-api-tls.service'):
        proc = subprocess.run(['systemctl', 'show', service, '-p', 'ActiveState', '-p', 'MainPID',
            '-p', 'TimeoutStopUSec'], capture_output=True, text=True, timeout=5, check=True)
        services[service] = dict(line.split('=', 1) for line in proc.stdout.splitlines() if '=' in line)
    df = subprocess.run(['df', '-B1', '--output=source,size,used,avail,pcent,target', str(ROOT)],
        capture_output=True, text=True, timeout=5, check=True).stdout
    worker_path = ROOT / '04_reports/worker_utilization_latest.json'
    worker = read(worker_path)
    state_path = ROOT / '14_ledgers/research_development_supply_state.json'
    facts = {'schema_version': 'builder_checkpoint_raw_observation_v1',
        'at_utc': datetime.now(timezone.utc).isoformat(), 'active_root': root_fact,
        'policy': ref(policy_path), 'canonical_policy_digest': digest,
        'request_policy_digest': request['task']['params'].get('supply_policy_sha256'),
        'original_request': ref(request_path), 'original_decision': ref(request_path.with_name('decision.json')),
        'active_migration_present': 'consumer_migration' in registry['development_supply'],
        'supply_state_reference': ref(state_path), 'supply_status': read(state_path).get('status'),
        'resource': {'config_reference': ref(config_path), 'authorization': config['authorization'],
            'expires_at': config['expires_at'], 'native_attempt_count': len(intents),
            'native_attempts': intents, 'remaining_native_calls': config['authorization']['native_max_calls'] - len(intents)},
        'candidate_manifest': ref(BASE / 'finite-migration-r8/review-r8/manifest.json'),
        'bounded_technical_review': ref(BASE / 'independent-review-r8.json'),
        'candidate_deployed': 'consumer_migration' in registry['development_supply'],
        'independent_acceptance_complete': False,
        'services': services, 'df_same_filesystem_bytes': df,
        'worker_observation': worker, 'worker_reference': ref(worker_path),
        'reviews': [{k: row[k] for k in ('version', 'session_id', 'execution', 'actual_usage', 'duration_ms',
            'p0_p1_p2_presence', 'decision_present', 'dollar_cost')} for row in reviews],
        'new_economic_evidence': 0, 'new_economic_execution': False,
        'no_prod_or_authority_mutation': True, 'not_independent_acceptance': True}
    index = save('facts.json', facts)
    print(json.dumps({'facts': index, 'native_attempts': len(intents), 'root_sha256': root['sha256'],
        'policy_digest_matches_request': digest == facts['request_policy_digest'],
        'migration_present': facts['active_migration_present'], 'services': services, 'df': df}))


if __name__ == '__main__':
    main()
