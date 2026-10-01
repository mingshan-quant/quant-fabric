#!/usr/bin/env python3
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path('/opt/quant-fabric')
POINTER = ROOT / '00_root_seed/current_root_package.json'
V7_ROOT = ROOT / '00_root_seed/distributed_quant_self_operating_root_v7.txt'
FACTORY = ROOT / '14_ledgers/bnb_factory_state.json'
TASKS = ROOT / '14_ledgers/tasks.jsonl'
NODES = ROOT / '14_ledgers/latest_node_state.json'
JOBS = ROOT / '09_configs/hermes/cron/jobs.json'
EXPECTED_POINTER_SHA = '29de88a89685b9ac29494c3b689fd1725e1838231985b2efe94e5f530ff14f5f'
EXPECTED_ROOT_SHA = 'ba79da6af28c4cbe98a5dd6a593118db55731fabeefaf6e6a2e5a0109d9de13f'
ROLLBACK = ROOT / '08_backups/v7_root_transformation_20260713T111232Z/rollback_v7_to_v6.sh'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_json(path, value):
    tmp = path.with_name(path.name + '.v7-new')
    with tmp.open('w', encoding='utf-8') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write('\n')
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    directory = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def active_tasks():
    latest = {}
    for line in TASKS.open(errors='ignore'):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get('task_id'):
            latest[row['task_id']] = row
    return [row for row in latest.values() if str(row.get('status', '')).lower() in {'pending', 'claimed', 'running'}]


def require_services():
    names = [
        'cloud-hub-api.service',
        'quant-fabric-self-operating-daemon.service',
        'hermes-gateway-cloud-hub.service',
        'hermes-dashboard-cloud-hub.service',
        'crond.service',
    ]
    states = {}
    for name in names:
        proc = subprocess.run(['systemctl', 'is-active', name], capture_output=True, text=True)
        states[name] = proc.stdout.strip()
    if any(state != 'active' for state in states.values()):
        raise SystemExit(f'core service precondition failed: {states}')
    return states


def require_workers():
    data = json.loads(NODES.read_text())
    source = data.get('workers', data)
    rows = {key: value for key, value in source.items() if key in {'local-01', 'local-02'} and isinstance(value, dict)}
    if set(rows) != {'local-01', 'local-02'}:
        raise SystemExit(f'worker state incomplete: {sorted(rows)}')
    for node, row in rows.items():
        stamp = str(row.get('last_seen') or row.get('timestamp') or '')
        try:
            seen = datetime.fromisoformat(stamp.replace('Z', '+00:00')).astimezone(timezone.utc)
            age = (datetime.now(timezone.utc) - seen).total_seconds()
        except ValueError:
            age = 10**9
        if age > 300 or row.get('current_task'):
            raise SystemExit(f'worker precondition failed: {node}')
    hashes = {str(row.get('package_hash') or '') for row in rows.values()}
    versions = {str(row.get('version') or row.get('worker_version') or '') for row in rows.values()}
    if len(hashes) != 1 or not next(iter(hashes), ''):
        raise SystemExit('worker package hashes are not aligned')
    if len(versions) != 1:
        raise SystemExit('worker versions are not aligned')
    return {'versions': sorted(versions), 'package_hashes': sorted(hashes)}


def main():
    pointer_sha = sha(POINTER)
    root_sha = sha(V7_ROOT)
    if pointer_sha != EXPECTED_POINTER_SHA:
        raise SystemExit(f'V6 pointer drift: {pointer_sha}')
    if root_sha != EXPECTED_ROOT_SHA:
        raise SystemExit(f'V7 root drift: {root_sha}')
    previous = json.loads(POINTER.read_text())
    if previous.get('version') != 'V6.0':
        raise SystemExit(f'unexpected active root: {previous.get("version")}')
    if active_tasks():
        raise SystemExit('active task precondition failed')
    services = require_services()
    workers = require_workers()
    factory = json.loads(FACTORY.read_text())
    hard = {
        'verified_positive': factory.get('verified_positive'),
        'forward_candidate': factory.get('forward_candidate'),
        'live_small_readiness': factory.get('live_small_readiness'),
    }
    if hard != {'verified_positive': 0, 'forward_candidate': 0, 'live_small_readiness': 'NOT_READY'}:
        raise SystemExit(f'hard-gate drift: {hard}')
    jobs = {row.get('id'): row for row in json.loads(JOBS.read_text()).get('jobs', [])}
    for job_id in ('349b8150a0c1', '8b9e9eaeca3d'):
        if jobs.get(job_id, {}).get('enabled') is not False:
            raise SystemExit(f'duplicate control owner still enabled: {job_id}')
    now = datetime.now(timezone.utc).isoformat()
    new_pointer = {
        'boundary': 'root package is operating constitution, not trading, funds, API, forward dry-run, live_small, or live authorization',
        'current_root_package_title': '分布式量化协作组｜自组织运营根包 V7.0｜正式落盘运行版',
        'current_root_package_version': 'V7.0',
        'version': 'V7.0',
        'status': 'active_root_package',
        'path': str(V7_ROOT),
        'sha256': root_sha,
        'updated_at': now,
        'landed_at': now,
        'market_type': 'Binance USDT-M Futures perpetual',
        'asset_universe': ['BNB/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT'],
        'asset_role_policy': 'dynamic leased roles; BNB continuity is not permanent privilege',
        'daily_report_time_bjt': '06:00',
        'source_manifest': '/opt/quant-fabric/04_reports/v7_root_transformation_manifest_20260713.json',
        'migration_report': '/opt/quant-fabric/04_reports/v7_root_transformation_report_20260713.md',
        'rollback_path': str(ROLLBACK),
        'desktop_copy': '/Users/dengmingshan/Desktop/分布式量化协作组_自组织运营根包_V7.0_正式落盘运行版_20260713.txt',
        'previous_version': previous.get('version'),
        'previous_root_path': previous.get('path'),
        'previous_root_sha256': previous.get('sha256'),
        'previous_pointer_sha256': pointer_sha,
        'activation_preconditions': {
            'active_tasks': 0,
            'hard_gates': hard,
            'services': services,
            'workers': workers,
            'duplicate_control_owners_paused': True,
        },
        'live_small_default': 'NOT_READY_UNTIL_EVIDENCE_AUTHORIZATION_AND_MINGSHAN_GATES_PASS',
    }
    atomic_json(POINTER, new_pointer)
    print(json.dumps(new_pointer, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
