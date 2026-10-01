"""Prepare, but never enqueue, a bounded recovery request from canonical custody."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
ORIGINAL = 'root-ascent-20260909-carry-001-r1-compat1'
sys.path.insert(0, str(D/'worker-v105'))
from qf_original_export_recovery import ORIGINAL as CUSTODY, fingerprint, validate_request


def main():
    connection = sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True)
    rows = connection.execute('SELECT ledger_path,payload_json FROM outbox WHERE '
        'json_extract(payload_json,?)=? ORDER BY commit_seq,ordinal LIMIT 100', ('$.task_id', ORIGINAL)).fetchall()
    tasks = [json.loads(v) for p, v in rows if p.endswith('/tasks.jsonl')]
    results = [json.loads(v) for p, v in rows if p.endswith('/results.jsonl')]
    connection.close()
    task, result = tasks[-1], results[-1]
    assert task['status'] == result['status'] == 'failed'
    assert result['summary'] == 'Object of type Decimal is not JSON serializable'
    assert result['result_id'] == CUSTODY['result_id']
    assert result['_v8_commit_sha256'] == CUSTODY['result_sha256']
    assert result['_v8_commit_seq'] == CUSTODY['result_commit_sequence']
    assert task['claim_id'] == CUSTODY['claim_id']
    attestation = result['producer_attestation']
    assert attestation['attestation_status'] == 'VERIFIED'
    assert attestation['runtime_identity_match'] is True and not attestation.get('conflicts')
    assert attestation['lineage']['claim_id'] == task['claim_id']
    params = task['params']
    artifact = params['research_input_artifact']
    runtime = attestation['runtime_identity']
    custody = dict(CUSTODY, runtime_instance_id=runtime['runtime_instance_id'])
    request = dict(schema_version='original_export_recovery_request_v1', operation='inventory',
        original_custody=custody, original_params=params, original_params_sha256=fingerprint(params),
        original_identity={key: params[key] for key in ('strategy_artifact_sha256',
            'strategy_contract_sha256', 'execution_contract_sha256')}, strategy=params['strategy_class'])
    request['original_identity'].update(input_bundle_sha256=artifact['bundle_sha256'],
        input_manifest_sha256=artifact['manifest_sha256'])
    validate_request(request, 'local-01')
    manifest = json.loads((R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
    assert manifest['worker_version'].lstrip('Vv') == '1.1.23.105'
    identity = dict(version='1.1.23.105', package_hash=manifest['package_hash'], source_hash=manifest['source_hash'],
        manifest_identity_hash=hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
            separators=(',', ':')).encode()).hexdigest())
    task = dict(task_id='root-ascent-20260909-original-export-inventory-001',
        task_type='freqtrade_original_export_recovery', target_node='local-01', priority=99,
        require_worker_version='V1.1.23.105',
        recovery_worker_identity=identity,
        required_capabilities=['freqtrade_original_export_recovery_v1123_105'],
        params=request, live_forbidden=True, deploy_forbidden=True,
        expected_evidence=['freqtrade_original_export_recovery'])
    target = D/'research/original_recovery_inventory_task.json'
    raw = (json.dumps({'tasks': [task]}, indent=2, sort_keys=True)+'\n').encode()
    if target.exists():
        assert target.read_bytes() == raw, 'frozen_recovery_request_collision'
    else:
        with target.open('xb') as stream:
            stream.write(raw)
    print(json.dumps({'task': str(target), 'sha256': hashlib.sha256(raw).hexdigest(),
                      'original_task_id': ORIGINAL, 'original_claim_id': CUSTODY['claim_id'],
                      'status': 'PREPARED_NOT_ENQUEUED'}))


if __name__ == '__main__':
    main()
