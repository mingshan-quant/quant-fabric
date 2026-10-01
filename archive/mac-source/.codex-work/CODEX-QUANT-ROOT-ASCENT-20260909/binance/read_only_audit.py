"""Run over SSH stdin with the existing Freqtrade Python, always with -B."""
import hashlib
import importlib.metadata
import importlib.util
import json
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path('/opt/quant-fabric')


def verify_identity():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = 'http://100.100.100.200/latest/'
    token = opener.open(urllib.request.Request(
        base + 'api/token', method='PUT',
        headers={'X-aliyun-ecs-metadata-token-ttl-seconds': '60'}), timeout=4).read().decode()
    identity = {'hostname': socket.gethostname()}
    for key in ('region-id', 'instance-id', 'eipv4'):
        identity[key] = opener.open(urllib.request.Request(
            base + 'meta-data/' + key,
            headers={'X-aliyun-ecs-metadata-token': token}), timeout=4).read().decode()
    assert identity == {'hostname': 'cloud-hub-01', 'region-id': 'cn-hongkong',
                        'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85'}
    return identity


def main():
    identity = verify_identity()
    report = {'schema': 'binance_preparedness_readonly_v1', 'identity': identity,
              'observed_epoch_ms': round(time.time() * 1000), 'production_writes': 0,
              'binance_network_requests': 0, 'credential_values_emitted': False}
    sources = [
        '10_scripts/binance_readonly_preflight_20260819.py',
        '10_scripts/binance_rate_limit_guard.py',
        '06_services/freqtrade/freqtrade/freqtrade/exchange/exchange.py',
        '09_configs/authorization_scope/authorization_scope_default_draft.json',
        '09_configs/dry_run_lifecycle/dry_run_lifecycle_mvp_spec.json',
    ]
    report['sources'] = [{'path': str(ROOT / p), 'resolved': str((ROOT / p).resolve()),
                          'sha256': hashlib.sha256((ROOT / p).read_bytes()).hexdigest()}
                         for p in sources]
    helper_path = ROOT / sources[0]
    spec = importlib.util.spec_from_file_location('existing_preflight', helper_path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    values = helper.load_env(helper.ENV_FILE)
    stat = helper.ENV_FILE.stat()
    report['credential_metadata'] = {
        'source': str(helper.ENV_FILE), 'mode': oct(stat.st_mode & 0o777), 'uid': stat.st_uid,
        'key_present': bool(values.get('BINANCE_API_KEY') or values.get('FREQTRADE__EXCHANGE__KEY')),
        'secret_present': bool(values.get('BINANCE_API_SECRET') or values.get('FREQTRADE__EXCHANGE__SECRET')),
        'testnet_or_demo_declaration_count': sum(
            any(part in key.upper() for part in ('TESTNET', 'DEMO')) for key in values),
        'scope': 'existing_production_freqtrade_source_only',
        'testnet_authorization_proven': False,
    }
    del values
    report['configs'] = []
    for name in ('config.json', 'config_live_canary_L_futures.json', 'config_live_small.json'):
        path = ROOT / '09_configs/freqtrade' / name
        config = json.loads(path.read_text())
        exchange = config.get('exchange', {})
        report['configs'].append({
            'path': str(path), 'dry_run': config.get('dry_run'),
            'trading_mode': config.get('trading_mode'), 'margin_mode': config.get('margin_mode'),
            'exchange_name': exchange.get('name'), 'sandbox': exchange.get('sandbox'),
            'custom_urls_declared': bool(exchange.get('ccxt_config', {}).get('urls')),
            'inline_key_present': bool(exchange.get('key')),
            'inline_secret_present': bool(exchange.get('secret')),
        })
    report['versions'] = {name: importlib.metadata.version(name) for name in ('freqtrade', 'ccxt')}
    import ccxt
    report['sdk_routes_offline_only'] = []
    for cls, api in ((ccxt.binance, 'private'), (ccxt.binanceusdm, 'fapiPrivate')):
        client = cls()
        production = client.urls['api'][api]
        client.set_sandbox_mode(True)
        report['sdk_routes_offline_only'].append({
            'exchange': client.id, 'production_url': production,
            'sandbox_url': client.urls['api'][api], 'network_requests': 0})
    report['clock'] = dict(line.split('=', 1) for line in subprocess.check_output([
        'timedatectl', 'show', '-p', 'NTPSynchronized', '-p', 'TimeUSec', '-p', 'Timezone'
    ]).decode().splitlines())
    path = ROOT / '14_ledgers/binance_futures_rate_limit_state.json'
    raw = path.read_bytes()
    state = json.loads(raw)
    report['guard'] = {'path': str(path), 'snapshot_sha256': hashlib.sha256(raw).hexdigest(),
                       'updated_at': state.get('updated_at'), 'hosts': {}}
    for host, data in state.get('hosts', {}).items():
        report['guard']['hosts'][host] = {key: data.get(key) for key in (
            'circuit', 'throttle_until_ms', 'last_response_at', 'last_used_weight',
            'dynamic_limits', 'last_rate_limit_observation')}
    path = ROOT / '04_reports/binance_signed_readonly_preflight_20260819.json'
    raw = path.read_bytes()
    old = json.loads(raw)
    permission = old.get('checks', {}).get('permission_summary', {})
    report['historical_auth_only'] = {
        'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest(),
        'validated_at': old.get('validated_at'), 'status': old.get('status'),
        'permission_summary': {key: permission.get(key) for key in (
            'reading_enabled', 'withdrawals_enabled', 'futures_enabled', 'ip_restricted', 'ip_list_count')},
        'ip_list_query_ok': old.get('checks', {}).get('api_restrictions_ip', {}).get('ok'),
        'current_signed_auth_proven': False, 'current_whitelist_proven': False,
    }
    control = json.loads((ROOT / '04_reports/daily_control_plane_latest.json').read_text())
    report['control'] = {'path': str(ROOT / '04_reports/daily_control_plane_latest.json'),
                         'timestamp': control.get('timestamp'), 'hard_gates': control.get('hard_gates')}
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
