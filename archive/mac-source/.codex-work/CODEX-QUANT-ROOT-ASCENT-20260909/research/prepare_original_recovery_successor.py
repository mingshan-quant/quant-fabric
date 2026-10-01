"""Exact failed-inventory successor after the authenticated diagnostic upgrade."""
import hashlib
import json
from pathlib import Path
import sys

R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
sys.path.insert(0, str(R/'10_scripts'))
from original_export_custody import task_rows, validate_recovery_task, read_received, TYPE, CAPABILITY, TASK_PREFIX


def main():
    previous_id = TASK_PREFIX+'inventory-001'
    history = task_rows(R, previous_id)
    previous = [v for p, v in history if p.endswith('/tasks.jsonl')][-1]
    assert previous['status'] == 'failed'
    index = [v for p, v in history if p.endswith('/evidence_index.jsonl') and v.get('evidence_type') == TYPE]
    assert len(index) == 1
    failure, _ = read_received(R, index[0], history, TYPE)
    assert failure['failure_reason'] == 'original_export_recovery_failed'
    assert failure['engine_started'] is False and failure['economic_rerun'] is False
    manifest = json.loads((R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
    assert manifest['worker_version'].lstrip('Vv') == '1.1.23.106'
    identity = dict(version='1.1.23.106', package_hash=manifest['package_hash'], source_hash=manifest['source_hash'],
        manifest_identity_hash=hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
            separators=(',', ':')).encode()).hexdigest())
    assert identity['package_hash'] == '5dc5ecea158a64e26b06eff52a1016e3d5e2e68f951cda776a09e12a7e7a73c9'
    task = dict(task_id=TASK_PREFIX+'inventory-002', task_type=TYPE, target_node='local-01', priority=99,
        require_worker_version='V1.1.23.106', required_capabilities=[CAPABILITY],
        recovery_worker_identity=identity, params=previous['params'], live_forbidden=True, deploy_forbidden=True,
        expected_evidence=[TYPE], supersedes_maintenance_attempt=previous_id,
        correction_reason='finite_failure_diagnostics_same_original_export_no_economic_rerun')
    assert not task_rows(R, task['task_id']), 'successor_already_registered'
    validate_recovery_task(task, R)
    raw = (json.dumps({'tasks':[task]}, sort_keys=True, indent=2)+'\n').encode()
    target = D/'research/original_recovery_inventory_002_task.json'
    if target.exists():
        assert target.read_bytes() == raw, 'prepared_successor_collision'
    else:
        with target.open('xb') as stream:
            stream.write(raw)
    print(json.dumps(dict(status='PREPARED_NOT_DISPATCHED', path=str(target), sha256=hashlib.sha256(raw).hexdigest())))


if __name__ == '__main__':
    main()
