"""Authenticate source-only recovery of one retained development execution.

Uses the canonical task/evidence ledger and the existing maintenance task type.
No task admission, economic rerun, producer acceptance or history rewriting.
"""
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

TYPE = 'freqtrade_original_export_recovery'
CAPABILITY = 'freqtrade_normal_run_source_recovery_v2'
SCHEMA = 'normal_run_source_recovery_request_v2'
CAPSULE_TYPE = 'freqtrade_normal_run_recovered_sources'
FIELDS = ('task_id', 'task_type', 'target_node', 'params',
          'require_worker_version', 'required_capabilities')


def require(ok, reason):
    if not ok:
        raise ValueError('normal_recovery_custody:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(json.dumps(value, ensure_ascii=True, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode())


def history(root, task_id, lower=0):
    require(isinstance(task_id, str) and re.fullmatch('[A-Za-z0-9_.-]{1,160}', task_id), 'task_id')
    require(type(lower) is int and lower >= 0, 'history_lower_bound')
    root = Path(root)
    deadline = time.monotonic() + 10
    with closing(sqlite3.connect((root/'14_ledgers/v8_canonical_core.sqlite3').as_uri()
                                + '?mode=ro', uri=True, timeout=3)) as db:
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        rows = db.execute('SELECT ledger_path,payload_json,commit_seq FROM outbox NOT INDEXED '
                          'WHERE commit_seq>=? AND ledger_path IN (?,?,?) '
                          'AND json_extract(payload_json,?)=? '
                          'ORDER BY commit_seq,ordinal LIMIT 129',
                          (lower, *(str(root/'14_ledgers'/name) for name in
                                    ('tasks.jsonl', 'results.jsonl', 'evidence_index.jsonl')),
                           '$.task_id', task_id)).fetchall()
    require(len(rows) < 129, 'history_bound')
    output = []
    for path, raw, sequence in rows:
        value = json.loads(raw)
        require(value.get('_v8_commit_seq', sequence) == sequence, 'canonical_sequence')
        value['_v8_commit_seq'] = sequence
        value['kernel_commit_seq'] = sequence
        output.append((path, value))
    return output


def authenticated(row, claim, expected):
    from native_execution_result_custody import receipt_identity
    att = row.get('producer_attestation') or {}
    runtime = att.get('runtime_identity') or {}
    lineage = att.get('lineage') or {}
    require(row.get('node_id') == 'local-01' and att.get('attestation_status') == 'VERIFIED'
            and att.get('runtime_identity_match') is True
            and att.get('authenticated_scope') == 'node_bound' and not att.get('conflicts')
            and lineage.get('task_id') == row.get('task_id') == claim.get('task_id')
            and lineage.get('claim_id') == claim.get('claim_id')
            and runtime.get('runtime_instance_id') == claim.get('worker_generation'), 'claim_authentication')
    require(str(runtime.get('worker_version', '')).lstrip('Vv') == expected.get('version')
            and all(runtime.get(k) == expected.get(k) and runtime.get(k)
                    for k in ('source_hash', 'package_hash', 'manifest_identity_hash')), 'runtime_identity')
    require(0 < claim['_v8_commit_seq'] < row['_v8_commit_seq'], 'claim_order')
    if row.get('evidence_type'):
        receipt_identity(row, 'local-01')


def received(root, row):
    from qf_native_execution_artifact import read_bounded
    name = row.get('stored_as')
    require(isinstance(name, str) and name not in ('', '.', '..')
            and Path(name).name == name and '/' not in name and '\\' not in name, 'received_path')
    raw = read_bounded(Path(root)/'03_evidence/inbox'/name, 36*1024*1024, 'recovery_received')
    require(sha(raw) == row.get('content_sha256'), 'received_hash')
    return raw


def original(root, task_id, evidence_sha, lower=0):
    rows = history(root, task_id, lower)
    tasks = [v for p, v in rows if p.endswith('/tasks.jsonl')]
    require(tasks and tasks[-1].get('status') in {'partial', 'success', 'completed'}, 'original_not_terminal')
    task = tasks[-1]
    require(task.get('task_type') == 'freqtrade_min_backtest' and task.get('target_node') == 'local-01',
            'normal_worker_task')
    indexes = [v for p, v in rows if p.endswith('/evidence_index.jsonl')
               and v.get('evidence_type') == 'freqtrade_min_backtest'
               and v.get('content_sha256') == evidence_sha]
    require(len(indexes) == 1, 'unique_original_evidence')
    index = indexes[0]
    cid = index['producer_attestation']['lineage']['claim_id']
    claims = [v for v in tasks if v.get('status') == 'claimed' and v.get('claim_id') == cid]
    require(len(claims) == 1, 'unique_original_claim')
    claim = claims[0]
    params = task['params']
    require(all({k: v[k] for k in FIELDS} == {k: task[k] for k in FIELDS} for v in tasks),
            'historical_task_mutation')
    authenticated(index, claim, params['require_cashflow_worker_identity'])
    results = [v for p, v in rows if p.endswith('/results.jsonl') and v.get('status') == task['status']
               and (v.get('producer_attestation') or {}).get('lineage', {}).get('claim_id') == cid]
    require(len(results) == 1, 'unique_terminal_result')
    result = results[0]
    authenticated(result, claim, params['require_cashflow_worker_identity'])
    require(index['_v8_commit_seq'] < result['_v8_commit_seq'], 'result_order')
    raw = received(root, index)
    body = json.loads(raw)
    require(body.get('task_id') == task_id and body.get('node_id') == 'local-01'
            and body.get('result_status') == result['status'], 'original_body_binding')
    return task, claim, index, result, raw


def request_for(root, task_id, evidence_sha):
    from qf_normal_run_source_recovery import validate_request
    task, claim, index, result, raw = original(root, task_id, evidence_sha)
    projected = {key: task[key] for key in FIELDS}
    value = {'schema_version': SCHEMA, 'operation': 'inventory',
        'original_task': projected, 'original_task_sha256': digest(projected),
        'original_claim': {'task_id': task_id, 'claim_id': claim['claim_id'],
            'worker_generation': claim['worker_generation'], 'claimed_at': claim['claimed_at'],
            'commit_seq': claim['_v8_commit_seq'], 'commit_sha256': claim['_v8_commit_sha256']},
        'hub_evidence': {'evidence_id': index['evidence_id'], 'sha256': evidence_sha,
            'commit_seq': index['_v8_commit_seq'], 'received_at': index['timestamp']},
        'hub_result': {'result_id': result['result_id'], 'commit_sha256': result['_v8_commit_sha256'],
            'commit_seq': result['_v8_commit_seq'], 'received_at': result['timestamp'], 'status': result['status']},
        'original_evidence_base64': base64.b64encode(raw).decode('ascii')}
    validate_request(value, 'local-01', None)
    return value


def task_id_for(request):
    from qf_normal_run_source_recovery import maintenance_task_id
    return maintenance_task_id(request)


def maintenance_document(root, task_id, evidence_id=None):
    rows = history(root, task_id)
    tasks = [v for p, v in rows if p.endswith('/tasks.jsonl')]
    indexes = [v for p, v in rows if p.endswith('/evidence_index.jsonl') and v.get('evidence_type') == TYPE
               and (evidence_id is None or v.get('evidence_id') == evidence_id)]
    require(tasks and tasks[-1].get('status') in {'success', 'completed'} and len(indexes) == 1,
            'maintenance_not_received')
    index = indexes[0]
    cid = index['producer_attestation']['lineage']['claim_id']
    claims = [v for v in tasks if v.get('status') == 'claimed' and v.get('claim_id') == cid]
    require(len(claims) == 1, 'maintenance_claim')
    claim = claims[0]
    authenticated(index, claim, claim['recovery_worker_identity'])
    body = json.loads(received(root, index))
    expected = {k: claim[k] for k in ('task_id', 'claim_id', 'worker_generation')}
    require(body.get('schema_version') == 'normal_run_source_recovery_evidence_v2'
            and body.get('task_id') == task_id and body.get('node_id') == 'local-01'
            and body.get('maintenance_claim') == expected and body.get('status_ok') is True
            and body.get('result_status') == 'success' and body.get('engine_started') is False
            and body.get('economic_rerun') is False and body.get('model_called') is False
            and body.get('request_sha256') == digest(claim['params']), 'maintenance_body')
    return body, index, claim, rows


def validate_recovery_task(task, root, admission=True):
    from qf_normal_run_source_recovery import validate_request
    request = task.get('params') or {}
    validate_request(request, 'local-01', None)
    require(task.get('task_type') == TYPE and task.get('target_node') == 'local-01'
            and task.get('task_id') == task_id_for(request) and not task.get('claim_id')
            and not task.get('worker_generation'), 'new_maintenance_envelope')
    base = request_for(root, request['original_task']['task_id'], request['hub_evidence']['sha256'])
    require({k: request[k] for k in base if k != 'operation'} ==
            {k: v for k, v in base.items() if k != 'operation'}, 'original_canonical_binding')
    expected = task.get('recovery_worker_identity') or {}
    require(set(expected) == {'version', 'package_hash', 'source_hash', 'manifest_identity_hash'}
            and re.fullmatch(r'1\.1\.23\.[0-9]+', expected.get('version', ''))
            and all(re.fullmatch('[0-9a-f]{64}', expected.get(k, '')) for k in
                    ('package_hash', 'source_hash', 'manifest_identity_hash'))
            and task.get('require_worker_version', '').lstrip('Vv') == expected['version']
            and CAPABILITY in task.get('required_capabilities', []), 'recovery_runtime_binding')
    if admission:
        manifest = json.loads((Path(root)/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
        current = {'version': manifest['worker_version'].lstrip('Vv'), 'package_hash': manifest['package_hash'],
                   'source_hash': manifest['source_hash'], 'manifest_identity_hash':
                   sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())}
        require(expected == current and CAPABILITY in manifest.get('capabilities', []),
                'desired_recovery_runtime')
    if request['operation'] == 'recover' and 'inventory_reference' in request:
        ref = request['inventory_reference']
        require(ref['task_id'] == task_id_for(base), 'inventory_identity')
        body, index, claim, _ = maintenance_document(root, ref['task_id'], ref['evidence_id'])
        require(ref['sha256'] == index['content_sha256'] and ref['claim_id'] == claim['claim_id']
                and claim['params'] == base and body.get('operation') == 'inventory'
                and body.get('status') == 'SOURCE_INVENTORY'
                and body.get('source_pins') == request['source_pins'], 'authenticated_inventory_pins')


def recovered_sources(root, original_task_id, original_evidence_sha):
    base = request_for(root, original_task_id, original_evidence_sha)
    rid = task_id_for(dict(base, operation='recover'))
    if not history(root, rid):
        return None
    body, index, claim, rows = maintenance_document(root, rid)
    request = claim['params']
    validate_recovery_task({k: v for k, v in claim.items()
                           if k not in {'claim_id', 'worker_generation'}}, root, admission=False)
    require(body.get('operation') == 'recover' and body.get('status') == 'SOURCE_CAPSULE_READY'
            and ('source_pins' not in request or body.get('source_pins') == request['source_pins']), 'recovered_pins')
    capsules = [v for p, v in rows if p.endswith('/evidence_index.jsonl')
                and v.get('evidence_type') == CAPSULE_TYPE and v.get('content_sha256') == body['source_pins']['capsule']]
    require(capsules and len({v['content_sha256'] for v in capsules}) == 1, 'capsule_missing_or_conflicting')
    output = None
    for row in capsules:
        authenticated(row, claim, claim['recovery_worker_identity'])
        require(row['_v8_commit_seq'] < index['_v8_commit_seq'], 'capsule_before_receipt')
        raw = received(root, row)
        require(output is None or output == raw, 'capsule_replay_conflict')
        output = raw
    return output, body, index
