"""Freeze the one audited original archive request; never rerun its economics."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys

R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
sys.path.insert(0, str(R/'10_scripts'))
from original_export_custody import (task_rows, read_received, validate_recovery_task,
    require, TYPE, TASK_PREFIX, CAPABILITY)


def main():
    inventory_id = TASK_PREFIX+'inventory-002'
    history = task_rows(R, inventory_id)
    task = [row for path, row in history if path.endswith('/tasks.jsonl')][-1]
    indexes = [row for path, row in history if path.endswith('/evidence_index.jsonl')
               and row.get('evidence_type') == TYPE]
    require(task['status'] == 'completed' and len(indexes) == 1, 'inventory_not_unique_complete')
    document, _ = read_received(R, indexes[0], history, TYPE)
    require(document.get('status_ok') is True and document.get('operation') == 'inventory'
        and document.get('engine_started') is False and document.get('economic_rerun') is False,
        'not_original_inventory')
    exports = document.get('original_exports') or []
    require(len(exports) == 1 and len(exports[0].get('local_audit_pins') or {}) == 8,
        'one_fully_audited_original_required')
    selected = exports[0]
    require(selected['sha256'] == '26e29d2c6d8fb13defe018c6167b348904002df27aa3a5d5fc87d95365a411e4'
        and selected['bytes'] == 48147, 'reviewed_archive_pin')
    params = copy.deepcopy(task['params'])
    params.update(operation='recover', export_basename=selected['basename'],
                  export_sha256=selected['sha256'], local_audit_pins=selected['local_audit_pins'])
    successor = dict(task_id=TASK_PREFIX+'recover-001', task_type=TYPE, target_node='local-01',
        priority=99, require_worker_version='V1.1.23.106', required_capabilities=[CAPABILITY],
        recovery_worker_identity=task['recovery_worker_identity'], params=params,
        recovery_inventory_task_id=inventory_id,
        recovery_inventory_evidence_id=indexes[0]['evidence_id'],
        live_forbidden=True, deploy_forbidden=True, expected_evidence=[TYPE, 'freqtrade_original_export_archive'])
    require(not task_rows(R, successor['task_id']), 'already_registered')
    validate_recovery_task(successor, R)
    raw = (json.dumps({'tasks':[successor]}, sort_keys=True, indent=2, allow_nan=False)+'\n').encode()
    path = D/'research/original_archive_recovery_001_task.json'
    if path.exists():
        require(path.read_bytes() == raw, 'frozen_payload_conflict')
    else:
        with path.open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    print(json.dumps({'status':'PREPARED_NOT_ENQUEUED', 'path':str(path),
        'sha256':hashlib.sha256(raw).hexdigest(), 'new_economic_execution':False}))


if __name__ == '__main__':
    main()
