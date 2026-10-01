"""Bounded custody/readback snapshot; no signing, registration or dispatch."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
BASE = ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-11'

def read(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('readback:physical_size_scope')
    data = path.read_bytes()
    return json.loads(data), dict(path=str(path.relative_to(ROOT)), bytes=len(data),
                                 sha256=hashlib.sha256(data).hexdigest())

def main():
    refs = {}
    values = {}
    for name, path in {
        'policy': BASE / 'policy.json', 'publication': BASE / 'publication.json',
        'programs': ROOT / '09_configs/research_programs_v1.json',
        'supply': ROOT / '14_ledgers/research_development_supply_state.json',
        'node': ROOT / '14_ledgers/latest_node_state.json',
        'acceptor': HERE / 'native/DISPOSITION.json',
        'register_return': HERE / 'registrar-lock-replay-return.json'
    }.items():
        if path.exists():
            values[name], refs[name] = read(path)
    requests = []
    directory = BASE / 'requests'
    if directory.exists():
        files = sorted(directory.glob('*/request.json'))
        if len(files) > 16:
            raise ValueError('readback:request_count')
        for path in files:
            value, ref = read(path)
            task = value.get('task', {})
            requests.append(dict(reference=ref, fields={k: value.get(k) for k in (
                'task_id', 'request_id', 'program_id', 'sequence', 'status', 'created_at',
                'material_fingerprint', 'research_identity')},
                task={k: task.get(k) for k in ('task_id', 'task_type', 'worker_id', 'priority')}))
    vfs = os.statvfs(ROOT)
    services = {}
    for unit in ('quant-fabric-self-operating-daemon.service',
                 'qf-residual-register-lock-replay-r3.service'):
        result = subprocess.run(['systemctl', 'show', unit, '-p', 'ActiveState',
            '-p', 'ExecMainStatus', '-p', 'Result'], capture_output=True, text=True, timeout=10)
        services[unit] = dict(exit_code=result.returncode, output=result.stdout)
    node = values.get('node', {}).get('workers', {}).get('local-01', {})
    value = dict(at_utc=datetime.now(timezone.utc).isoformat(),
        at_bjt=datetime.now(timezone.utc).astimezone(__import__('zoneinfo').ZoneInfo('Asia/Shanghai')).isoformat(),
        references=refs, policy=values.get('policy'), publication=values.get('publication'),
        current_pointer=values.get('programs', {}).get('development_supply'),
        supply=values.get('supply'), requests=requests, services=services,
        worker={k: node.get(k) for k in ('last_seen', 'worker_version', 'current_task',
            'current_claim_id', 'runtime_generation', 'latest_observation_authoritative')},
        capacity=dict(total_bytes=vfs.f_blocks*vfs.f_frsize,
            used_bytes=(vfs.f_blocks-vfs.f_bfree)*vfs.f_frsize,
            available_bytes=vfs.f_bavail*vfs.f_frsize, free_inodes=vfs.f_ffree),
        acceptance={k: values.get('acceptor', {}).get(k) for k in (
            'disposition', 'reviewed_at_utc', 'signature_path', 'signature_sha256',
            'registry_event_id', 'scope_of_acceptance')},
        raw_heartbeat_not_execution=True, observer_did_not_dispatch=True,
        model_calls_by_observer=0, economic_promotion=False)
    out = HERE / 'runtime-observations'
    out.mkdir(exist_ok=True)
    path = out / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps(dict(reference=read(path)[1], supply=value['supply'], requests=requests,
                         worker=value['worker'], capacity=value['capacity']), ensure_ascii=False))

if __name__ == '__main__':
    main()
