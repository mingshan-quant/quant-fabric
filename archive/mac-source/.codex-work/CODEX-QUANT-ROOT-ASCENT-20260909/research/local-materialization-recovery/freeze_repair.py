"""Freeze one same-intent repaired execution. No registry or task mutation."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
REPORT = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
OLD = 'carry-cashflow-development-20260909-v8'
NEW = 'carry-cashflow-development-20260909-v9'
TASK = 'root-ascent-20260909-v8-direction-control-001'
OLD_SHA = '50b2f5f18c33aa4102b7a87f35b5e48902a8f57b3fea2f6f1cd12fa5fa78caf6'
FAILURE = '2026-09-09T17-15-56_local-01_4955db116148_freqtrade_min_backtest_local-01_20260909T171553Z.json'
FAIL_SHA = 'ea57f419b9adfdf17a36754bf2a3559a4cf508d9014097b0c3dad1cd0974aafa'
CAP = 'research_artifact_compact_workspace_v1'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def derive(program, task, identity, stamp):
    assert program['program_id'] == OLD and task['task_id'] == TASK
    assert len(program['trials']) == 1 and program['budget']['max_executions'] == 1
    assert not program.get('transport_retry_policy') and not program.get('engineering_predecessors')
    successor = copy.deepcopy(task)
    successor['task_id'] += '-io-repair1'
    successor['require_worker_version'] = 'V' + identity['version']
    assert CAP not in successor['required_capabilities']
    successor['required_capabilities'].append(CAP)
    successor['params']['require_cashflow_worker_identity'] = identity
    result = copy.deepcopy(program)
    result.update(program_id=NEW, created_at=stamp)
    result['continuation_lineage'].update(parent_program_path='11_packages/research_programs/'+OLD+'/program.json',
        parent_program_sha256=OLD_SHA, old_attempts_charged=5, future_slots_unallocated=0)
    result['engineering_predecessors'] = [{
        'task_id':TASK, 'trial_id':'direction_control', 'evidence_sha256':FAIL_SHA,
        'reason':'pre_execution_local_materialization_repair',
        'repair':{'schema':'explicit_local_materialization_repair_v1',
                  'required_capability':CAP, 'target_worker_identity':identity}}]
    return result, successor


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker-stage', type=Path, required=True)
    parser.add_argument('--worker-receipt-sha256', required=True)
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(ROOT/'10_scripts'), str(REPORT/'research')]
    from deploy_api_pin_guard import host_identity
    from build_frozen_program import freeze
    import research_program_controller as controller
    from research_program_recovery import (economic_execution_identity,
        pre_execution_local_materialization_failure, validate_materialization_repair)
    host = host_identity()
    source = ROOT/'11_packages/research_programs'/OLD
    assert sha((source/'program.json').read_bytes()) == OLD_SHA
    old = json.loads((source/'program.json').read_bytes())
    trial = old['trials'][0]
    raw_task = (ROOT/trial['task_payload_path']).read_bytes()
    assert sha(raw_task) == trial['task_payload_sha256']
    task = json.loads(raw_task)
    ev_raw = (ROOT/'03_evidence/inbox'/FAILURE).read_bytes()
    assert sha(ev_raw) == FAIL_SHA and pre_execution_local_materialization_failure(json.loads(ev_raw))
    receipt = (args.worker_stage/'CAS_RECEIPT.json').read_bytes()
    assert sha(receipt) == args.worker_receipt_sha256
    pins = json.loads(receipt)
    manifest_raw = (args.worker_stage/'local-worker-client_windows_v1_v109_manifest.json').read_bytes()
    assert sha(manifest_raw) == pins['manifest_sha256']
    manifest = json.loads(manifest_raw)
    identity = {'version':'1.1.23.109', 'package_hash':pins['package_sha256'],
                'source_hash':pins['source_sha256'], 'manifest_identity_hash':pins['manifest_identity_sha256']}
    assert manifest['worker_version'] == 'V'+identity['version'] and CAP in manifest['capabilities']
    destination = ROOT/'11_packages/research_programs'/NEW
    stamp_path = destination/'design.json'
    stamp = json.loads(stamp_path.read_bytes())['created_at'] if stamp_path.exists() else datetime.now(timezone.utc).isoformat()
    program, successor = derive(old, task, identity, stamp)
    assert economic_execution_identity(task) == economic_execution_identity(successor)
    validate_materialization_repair(program['engineering_predecessors'][0], task, successor)
    freeze(stamp_path, {'created_at':stamp, 'parent_failure_sha256':FAIL_SHA, 'host':host,
                       'no_parent_economic_outcome':True, 'refund':0})
    task_path = destination/'direction_control_repair.task.json'
    freeze(task_path, successor)
    program['trials'][0].update(task_payload_path=str(task_path.relative_to(ROOT)),
                               task_payload_sha256=sha(task_path.read_bytes()))
    controller.validate_program(program, datetime.now(timezone.utc))
    # This runs native historical custody, not just the failure predicate.
    selection, references = controller.program_runtime(program, ROOT)
    assert selection['status'] == 'READY', selection['status']
    built = controller.build_task(program, selection, ROOT)
    assert economic_execution_identity(built) == economic_execution_identity(controller.build_task(old,
        {'trial':old['trials'][0], 'research_semantic_sha256':controller.digest(old['trials'][0]['research_identity'])}, ROOT))
    freeze(destination/'program.json', program)
    proof = {'status':'FROZEN_REPAIR_NOT_REGISTERED', 'parent_failure_sha256':FAIL_SHA,
        'program_sha256':sha((destination/'program.json').read_bytes()), 'program_path':str(destination/'program.json'),
        'native_historical_custody':selection['status'], 'economic_identity_unchanged':True,
        'worker_identity':identity, 'prior_attempts_charged':5, 'allocation':1, 'lineage_ceiling':6,
        'refund':0, 'task_created':False, 'registry_changed':False, 'formal_acceptance':False}
    out = REPORT/'research/local-materialization-recovery/freeze-receipt.json'
    freeze(out, proof)
    print(json.dumps(dict(proof, receipt_sha256=sha(out.read_bytes()))))


if __name__ == '__main__':
    main()
