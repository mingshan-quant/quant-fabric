"""Bounded actual readback only; never reconcile, submit, sign or dispatch."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'receiver-freeze-r2'
EVENT = '3b686522452ddc04817d9c0f3a2281c69c4e131c32ebe6fb8731d4ebbc9dc02e'
CONTROL = ROOT / '09_configs/research_settlement_receiver_state' / EVENT / 'repairs/receiver-source-r34'


def reference(path):
    if path.resolve() != path or path.stat().st_size > 2097152:
        raise ValueError('bounded_actual_read')
    data = path.read_bytes()
    return dict(path=str(path.relative_to(ROOT)), bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def read(path):
    reference(path)
    return json.loads(path.read_bytes())


def legacy_main():
    if not HERE.is_relative_to(ROOT / '04_reports'):
        raise ValueError('actual_Hub_reports_only')
    rows = {}
    for name in ('config.json', 'provenance.json', 'launch-intent.json', 'completion.json',
                 'registration-intent.json', 'native-attempts/governance/launch-intent.json',
                 'native-attempts/acceptor/launch-intent.json', 'wrapper-submission.json',
                 'decision.json'):
        path = CONTROL / name
        if path.exists():
            value = read(path)
            rows[name] = dict(reference=reference(path), value=value)
    config_path = ROOT / '09_configs/research_settlement_receiver.json'
    config = read(config_path)
    programs = read(ROOT / '09_configs/research_programs_v1.json')
    nodes = read(ROOT / '14_ledgers/latest_node_state.json')
    worker = nodes.get('workers', {}).get('local-01', {})
    filesystem = os.statvfs(ROOT)
    service_names = ('quant-fabric-self-operating-daemon.service',
                     'qf-settlement-' + EVENT[:24] + '.service')
    services = {}
    for name in service_names:
        result = subprocess.run(['systemctl', 'show', name, '-p', 'ActiveState',
                                 '-p', 'SubState', '-p', 'ExecMainStatus'],
                                capture_output=True, text=True, timeout=10)
        services[name] = dict(exit_code=result.returncode, output=result.stdout.strip())
    state = dict(schema_version='receiver_r2_actual_observation_v1',
        at=datetime.now(timezone.utc).isoformat(), business_timezone='Asia/Shanghai',
        installed_config=reference(config_path), installed_relay=reference(ROOT / '10_scripts/research_settlement_relay.py'),
        deployed_receipt=reference(OUT / 'deployment.json'), event_id=EVENT, controls=rows,
        research_pointer=programs.get('development_supply'), services=services,
        worker={key: worker.get(key) for key in ('last_seen', 'worker_version', 'current_task',
            'current_claim_id', 'latest_observation_authoritative', 'runtime_generation', 'worker_pid')},
        capacity=dict(total_bytes=filesystem.f_blocks * filesystem.f_frsize,
            used_bytes=(filesystem.f_blocks-filesystem.f_bfree) * filesystem.f_frsize,
            available_bytes=filesystem.f_bavail * filesystem.f_frsize, free_inodes=filesystem.f_ffree),
        model_called_by_this_observer=False, manual_reconcile=False, economic_promotion=False,
        heartbeat_not_claim_or_execution=True)
    directory = OUT / 'actual-observations'
    directory.mkdir(exist_ok=True)
    path = directory / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    with path.open('x') as stream:
        stream.write(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(dict(observation=reference(path), services=services,
                          control_files=list(rows), pointer=state['research_pointer'],
                          capacity=state['capacity']), ensure_ascii=False))


def main(epoch_config=None, epoch_config_sha256=None):
    global OUT, EVENT, CONTROL
    if epoch_config is None:
        print(json.dumps(dict(status='INERT_FROZEN_EPOCH_REQUIRED', paid_calls=0)))
        return
    if not HERE.is_relative_to(ROOT / '04_reports'):
        raise ValueError('actual_Hub_reports_only')
    if reference(epoch_config)['sha256'] != epoch_config_sha256:
        raise ValueError('explicit_epoch_config_pin')
    config = read(epoch_config)
    if 'receiving_epoch' not in config or 'receiving_continuation' in config:
        raise ValueError('epoch_observe_mode')
    event = read(ROOT / config['receiving_epoch']['event']['path'])
    OUT, EVENT = epoch_config.parent, event['event_id']
    CONTROL = ROOT / '09_configs/research_settlement_receiver_state' / EVENT
    if reference(ROOT / '09_configs/research_settlement_receiver.json')['sha256'] != epoch_config_sha256:
        raise ValueError('epoch_actual_installed_config')
    legacy_main()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--epoch-config', type=Path)
    parser.add_argument('--epoch-config-sha256')
    args = parser.parse_args()
    main(args.epoch_config, args.epoch_config_sha256)
