"""Bounded maintenance recovery using the existing canonical task authority.

This incident-specific reader cannot authorize an economic rerun. It binds a
new maintenance claim to one immutable, failed development execution.
"""
import hashlib
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

TYPE = 'freqtrade_original_export_recovery'
CAPABILITY = 'freqtrade_original_export_recovery_v1123_105'
RECOVERY_VERSIONS = {'1.1.23.105', '1.1.23.106'}
ORIGINAL_TASK = 'root-ascent-20260909-carry-001-r1-compat1'
ORIGINAL_RESULT_SHA = '11f885cc20fc54dc82d970c88e1620d3f86bebff1744969e899ddb4d518f26eb'
OLD_CLAIM = '245bc3d6fea74fcea50813972f58b2bb'
TASK_PREFIX = 'root-ascent-20260909-original-export-'


def require(condition, reason):
    if not condition:
        raise ValueError('original_recovery:' + reason)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def task_rows(root, task_id):
    db = Path(root)/'14_ledgers/v8_canonical_core.sqlite3'
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=3)) as connection:
        rows = connection.execute('SELECT ledger_path,payload_json,commit_seq FROM outbox WHERE '
            'json_extract(payload_json,?)=? ORDER BY commit_seq,ordinal LIMIT 129',
            ('$.task_id', task_id)).fetchall()
    require(len(rows) < 129, 'history_bound_exceeded')
    decoded = []
    for path, raw, sequence in rows:
        row = json.loads(raw)
        require('_v8_commit_seq' not in row or row['_v8_commit_seq'] == sequence,
            'canonical_payload_sequence_conflict')
        row['_v8_commit_seq'] = sequence
        if path.endswith('/evidence_index.jsonl'):
            row['kernel_commit_seq'] = sequence
        decoded.append((path, row))
    return decoded


def original_custody(root):
    rows = task_rows(root, ORIGINAL_TASK)
    tasks = [v for p, v in rows if p.endswith('/tasks.jsonl')]
    results = [v for p, v in rows if p.endswith('/results.jsonl')]
    require(bool(tasks) and bool(results), 'original_canonical_missing')
    task, result = tasks[-1], results[-1]
    require(task.get('status') == result.get('status') == 'failed', 'original_not_failed')
    require(result.get('_v8_commit_seq') == 2566 and
        result.get('_v8_commit_sha256') == ORIGINAL_RESULT_SHA and
        result.get('summary') == 'Object of type Decimal is not JSON serializable',
        'original_failure_identity')
    att = result.get('producer_attestation') or {}
    runtime = att.get('runtime_identity') or {}
    require(att.get('attestation_status') == 'VERIFIED' and
        att.get('runtime_identity_match') is True and not att.get('conflicts') and
        att.get('authenticated_scope') == 'node_bound' and
        (att.get('lineage') or {}).get('claim_id') == task.get('claim_id') == OLD_CLAIM,
        'original_authentication')
    params = task.get('params') or {}
    require(params.get('require_trade_cashflows') is True and
        (params.get('cashflow_evidence_contract') or {}).get('evidence_class') == 'development' and
        params.get('research_program_id') == 'carry-cashflow-development-20260909-v6',
        'original_development_scope')
    expected = params.get('require_cashflow_worker_identity') or {}
    require(runtime.get('worker_version', '').lstrip('Vv') == expected.get('version') == '1.1.23.104' and
        all(runtime.get(k) == expected.get(k) and runtime.get(k) for k in
            ('source_hash', 'package_hash', 'manifest_identity_hash')), 'original_runtime_identity')
    return task, result


def read_received(root, index, history, expected_type):
    require(index.get('evidence_type') == expected_type, 'evidence_type')
    name = index.get('stored_as')
    require(isinstance(name, str) and name not in {'', '.', '..'} and
        Path(name).name == name and '/' not in name and '\\' not in name, 'evidence_path')
    path = Path(root)/'03_evidence/inbox'/name
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), 'evidence_regular_file')
        raw = stream.read(40*1024*1024+1)
    require(len(raw) <= 40*1024*1024 and hashlib.sha256(raw).hexdigest() == index.get('content_sha256'),
        'received_bytes_hash_or_size')
    att = index.get('producer_attestation') or {}
    lineage = att.get('lineage') or {}
    claim_id = lineage.get('claim_id')
    require(isinstance(claim_id, str) and bool(re.fullmatch('[A-Za-z0-9_.:-]{1,160}', claim_id)) and
        claim_id != OLD_CLAIM, 'nonempty_new_claim')
    claims = [v for p, v in history if p.endswith('/tasks.jsonl') and
        v.get('claim_id') == claim_id and claim_id != OLD_CLAIM]
    require(att.get('attestation_status') == 'VERIFIED' and att.get('runtime_identity_match') is True and
        att.get('authenticated_scope') == 'node_bound' and not att.get('conflicts') and claims and
        lineage.get('task_id') == index.get('task_id') == claims[0].get('task_id') and
        index.get('node_id') == 'local-01' and claims[0].get('task_type') == TYPE, 'new_claim_binding')
    require(('node_id' not in att or att['node_id'] == index['node_id']) and
        ('evidence_id' not in lineage or lineage['evidence_id'] == index.get('evidence_id')),
        'attestation_index_identity')
    if 'artifact_binding' in att:
        binding = att['artifact_binding']
        require(isinstance(binding, dict) and binding.get('bound') is True and
            binding.get('hub_computed') is True and binding.get('artifact_id') == name and
            binding.get('artifact_sha256') == index.get('content_sha256'), 'attestation_artifact_binding')
    require(type(index.get('kernel_commit_seq')) is int and
        0 < claims[0].get('_v8_commit_seq', 0) < index['kernel_commit_seq'], 'new_claim_order')
    expected = claims[0].get('recovery_worker_identity') or {}
    runtime = att.get('runtime_identity') or {}
    generation = claims[0].get('worker_generation')
    require(isinstance(generation, str) and bool(re.fullmatch('[A-Za-z0-9_.:-]{1,160}', generation)),
        'nonempty_new_generation')
    require(runtime.get('worker_version', '').lstrip('Vv') == expected.get('version') and
        expected.get('version') in RECOVERY_VERSIONS and
        all(runtime.get(k) == expected.get(k) and runtime.get(k) for k in
            ('source_hash', 'package_hash', 'manifest_identity_hash')) and
        runtime.get('runtime_instance_id') == claims[0].get('worker_generation'), 'new_runtime_identity')
    if expected_type == 'freqtrade_original_export_archive':
        return raw, index
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            require(k not in obj, 'duplicate_json_key')
            obj[k] = v
        return obj
    def finite(value):
        raise ValueError('original_recovery:nonfinite_json')
    outer = json.loads(raw, object_pairs_hook=unique, parse_constant=finite)
    document = outer.get('evidence', outer)
    require(document.get('task_id') == index['task_id'] and document.get('node_id') == 'local-01',
        'received_document_identity')
    return document, index


def validate_recovery_task(task, root):
    if task.get('task_type') != TYPE:
        return
    params = task.get('params') or {}
    operation = params.get('operation')
    fields = {'schema_version', 'operation', 'original_custody', 'original_params',
        'original_params_sha256', 'original_identity', 'strategy'}
    if operation == 'recover':
        fields |= {'export_basename', 'export_sha256', 'local_audit_pins'}
    require(set(params) == fields and params.get('schema_version') == 'original_export_recovery_request_v1'
        and operation in {'inventory', 'recover'}, 'closed_request_schema')
    require(task.get('task_id') in {TASK_PREFIX+operation+'-'+str(i).zfill(3) for i in range(1, 4)} and
        task.get('target_node') == 'local-01' and not task.get('claim_id') and not task.get('worker_generation'),
        'new_maintenance_envelope')
    old, result = original_custody(root)
    original_params = old['params']
    runtime = result['producer_attestation']['runtime_identity']
    custody = dict(task_id=ORIGINAL_TASK, node_id='local-01', claim_id=OLD_CLAIM,
        result_id=result['result_id'], result_commit_sequence=2566, result_sha256=ORIGINAL_RESULT_SHA,
        finished_at='2026-09-09T08:15:43.615061Z', worker_version='1.1.23.104',
        worker_source_sha256=runtime['source_hash'], worker_package_sha256=runtime['package_hash'],
        runtime_instance_id=runtime['runtime_instance_id'])
    require(params['original_custody'] == custody and params['original_params'] == original_params and
        params['original_params_sha256'] == digest(original_params), 'original_canonical_binding')
    artifact = original_params['research_input_artifact']
    identity = {k: original_params[k] for k in ('strategy_artifact_sha256',
        'strategy_contract_sha256', 'execution_contract_sha256')}
    identity.update(input_bundle_sha256=artifact['bundle_sha256'], input_manifest_sha256=artifact['manifest_sha256'])
    require(params['original_identity'] == identity and params['strategy'] == original_params['strategy_class'],
        'original_input_strategy_binding')
    manifest = json.loads((Path(root)/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
    require(task.get('require_worker_version', '').lstrip('Vv') in RECOVERY_VERSIONS and
        CAPABILITY in (task.get('required_capabilities') or []) and
        CAPABILITY in (manifest.get('capabilities') or []), 'recovery_capability')
    expected = task.get('recovery_worker_identity') or {}
    manifest_identity = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode()).hexdigest()
    require(expected.get('version') == manifest.get('worker_version', '').lstrip('Vv') ==
        task.get('require_worker_version', '').lstrip('Vv') and
        expected.get('version') in RECOVERY_VERSIONS and
        expected.get('package_hash') == manifest.get('package_hash') and
        expected.get('source_hash') == manifest.get('source_hash') and
        expected.get('manifest_identity_hash') == manifest_identity and
        all(expected.values()), 'recovery_desired_runtime')
    if operation == 'recover':
        inventory_id = task.get('recovery_inventory_task_id')
        require(inventory_id in {TASK_PREFIX+'inventory-'+str(i).zfill(3) for i in range(1, 4)},
            'inventory_task_required')
        history = task_rows(root, inventory_id)
        indexes = [v for _, v in history if v.get('evidence_type') == TYPE and
            v.get('evidence_id') == task.get('recovery_inventory_evidence_id')]
        require(len(indexes) == 1, 'unique_inventory_evidence')
        document, _ = read_received(root, indexes[0], history, TYPE)
        payload = document.get('original_export_recovery') or document
        inventory_tasks = [v for p, v in history if p.endswith('/tasks.jsonl')]
        require(payload.get('status_ok') is True and payload.get('operation') == 'inventory' and
            payload.get('schema_version') == 'original_export_recovery_evidence_v1' and inventory_tasks and
            payload.get('recovery_request_sha256') == digest(inventory_tasks[-1]['params']),
            'inventory_success_and_request_binding')
        matches = [v for v in payload.get('original_exports', []) if v.get('basename') == params['export_basename']]
        require(len(matches) == 1 and matches[0].get('sha256') == params['export_sha256'] and
            matches[0].get('local_audit_pins') == params['local_audit_pins'] and
            payload.get('original_custody') == custody, 'authenticated_inventory_selection')
