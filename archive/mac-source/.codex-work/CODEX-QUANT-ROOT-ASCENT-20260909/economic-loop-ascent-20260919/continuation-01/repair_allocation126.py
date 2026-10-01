"""Pure, exact-identity same-allocation repair. No I/O or budget refund."""
import copy
import hashlib
import json
from pathlib import Path

TASK_ID = 'economic-loop-supply-c01-preflight-v126-001'
POLICY_SHA256 = '7a3252b14039df30736b202fabe6acca587a77106bad989341b59caefed3d6f2'
ROOT_SHA256 = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
MANIFEST_SHA256 = 'd496a3ae47acd6684902a5f019e0475a34c32b1415116a69edf90981e273dd9d'
HELPER_SHA256 = '70a1e6afcbd818eeee27133e3759eb396acb044345db19d054658308f21c6721'
WORKER = {
    'version': '1.1.23.126',
    'source_hash': 'da6e0f4592758acc5d9412d751b3d265a4c6e62890bf9c800595b0d90d297dbc',
    'package_hash': 'a045705848bb4250de8e72674e15e8b3fcb6b274861f514b4747e5eff83853fc',
    'manifest_identity_hash': '1f6d513d82cb26209298356624d8a842aa5695bd10568219be22f9c646c2392a',
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def preflight_index(history):
    rows = [r for r in history['evidence_index']
            if r.get('evidence_type') == 'deepseek_harness_attestation']
    require(bool(rows), 'preflight_evidence_absent')
    require(len({r.get('content_sha256') for r in rows}) == 1,
            'preflight_evidence_conflict')
    index = rows[-1]
    name = index['stored_as']
    require(bool(name) and name not in ('.', '..') and Path(name).name == name,
            'preflight_evidence_path')
    return index


def verified_repair_proof(old, history, raw, manifest_raw):
    """Validate canonical flat records and received exact bytes before any CAS."""
    require(sha(manifest_raw) == MANIFEST_SHA256, 'formal_manifest_bytes')
    manifest = json.loads(manifest_raw)
    identity = {
        'version': '1.1.23.126', 'source_hash': manifest['source_hash'],
        'package_hash': manifest['package_hash'],
        'manifest_identity_hash': sha(json.dumps(manifest, sort_keys=True,
            ensure_ascii=False, separators=(',', ':')).encode()),
    }
    require(identity == WORKER, 'formal_manifest_identity')
    require(bool(history['tasks']), 'preflight_task_absent')
    latest = history['tasks'][-1]
    require(latest.get('task_id') == TASK_ID and latest.get('status') == 'completed',
            'preflight_not_completed')
    require(latest.get('task_type') == 'deepseek_harness_attestation'
            and latest.get('target_node') == 'local-01', 'preflight_task_scope')
    params = latest.get('params', {})
    require(params.get('attestation_scope') == 'research_profile_v1'
            and params.get('expected_worker_version') == WORKER['version']
            and params.get('no_model_call') is True, 'preflight_request_scope')
    index = preflight_index(history)
    require(index.get('task_id') == TASK_ID and index.get('node_id') == 'local-01',
            'preflight_index_identity')
    require(sha(raw) == index.get('content_sha256'), 'preflight_evidence_hash')
    ev = json.loads(raw)
    ev = ev.get('evidence', ev)
    a = index.get('producer_attestation') or {}
    lineage = a.get('lineage') or {}
    require(a.get('attestation_status') == 'VERIFIED'
            and a.get('runtime_identity_match') is True
            and a.get('authenticated_scope') == 'node_bound'
            and a.get('node_id') == 'local-01' and not a.get('conflicts'),
            'preflight_unverified_producer')
    claims = [r for r in history['tasks'] if r.get('claim_id')
              and r.get('claim_id') == lineage.get('claim_id')]
    require(bool(claims) and lineage.get('task_id') == TASK_ID
            and lineage.get('claim_id') == latest.get('claim_id')
            and index['_v8_commit_seq'] > claims[0]['_v8_commit_seq'],
            'preflight_authenticated_claim_binding')
    runtime = a.get('runtime_identity') or {}
    require(str(runtime.get('worker_version', '')).lstrip('Vv') == WORKER['version']
            and all(runtime.get(k) == WORKER[k] for k in
                    ('source_hash', 'package_hash', 'manifest_identity_hash')),
            'preflight_runtime_binding')
    require(ev.get('task_id') == TASK_ID and ev.get('node_id') == 'local-01'
            and ev.get('status_ok') is True
            and ev.get('attestation_scope') == 'research_profile_v1',
            'preflight_failed_or_wrong_scope')
    proof = ev['attestation']
    require(proof.get('status_ok') is True
            and type(proof.get('model_calls')) is int and proof['model_calls'] == 0
            and proof.get('no_model_call') is True, 'preflight_not_model_free_success')
    require(proof.get('temporary_files_cleaned') is True
            and proof.get('persistent_config_changed') is False,
            'preflight_config_or_cleanup_changed')
    require(proof.get('helper_sha256') == HELPER_SHA256, 'preflight_helper_identity')
    profile = proof.get('profile_identity') or {}
    require(all(profile.get(k) == old['research_profile'][k]
                for k in ('guard_sha256', 'pins_sha256', 'contract', 'policy')),
            'preflight_profile_identity')
    return {
        'status_ok': True, 'scope': 'research_profile_v1', 'no_model_call': True,
        'model_calls': 0, 'persistent_config_changed': False,
        'temporary_files_cleaned': True, 'helper_sha256': HELPER_SHA256,
        'worker_identity': copy.deepcopy(WORKER), 'task_id': TASK_ID,
        'producer_attestation_status': 'VERIFIED',
        'evidence': {'path': '/opt/quant-fabric/03_evidence/inbox/' + index['stored_as'],
                     'sha256': sha(raw), 'commit_seq': index['_v8_commit_seq'],
                     'claim_id': lineage['claim_id']},
    }


def successor(old, rounds, worker, repair_proof):
    require(old['policy_id'] == 'economic-loop-supply-c01-20260919', 'predecessor_policy')
    require(old['budget']['max_proposals'] == 6
            and old['budget']['max_economic_executions'] == 4
            and old['budget']['max_model_seconds'] == 300
            and old['resource_bound']['maximum_reserved_worker_seconds'] == 9000,
            'predecessor_budget_drift')
    require(len(rounds) == 1 and rounds[0]['sequence'] == 1
            and rounds[0]['decision']['status'] == 'EXECUTION_FAILURE'
            and rounds[0]['decision'].get('program') is None, 'predecessor_round_state')
    require(worker == WORKER and repair_proof['worker_identity'] == WORKER,
            'successor_worker_identity')
    require(repair_proof['task_id'] == TASK_ID
            and repair_proof['status_ok'] is True and repair_proof['no_model_call'] is True
            and type(repair_proof['model_calls']) is int and repair_proof['model_calls'] == 0
            and repair_proof['scope'] == 'research_profile_v1'
            and repair_proof['persistent_config_changed'] is False
            and repair_proof['temporary_files_cleaned'] is True
            and repair_proof['helper_sha256'] == HELPER_SHA256
            and repair_proof['producer_attestation_status'] == 'VERIFIED',
            'successor_repair_proof')
    require(bool(repair_proof['evidence']['sha256'])
            and bool(repair_proof['evidence']['path']), 'successor_evidence_missing')
    new = copy.deepcopy(old)
    new['policy_id'] = old['policy_id'] + '-repair1'
    new['worker_version'] = worker['version']
    new['worker_identity'] = copy.deepcopy(worker)
    new['budget']['max_proposals'] = 5
    new['resource_bound']['maximum_reserved_worker_seconds'] = 8700
    new['same_contract_repair'] = {
        'predecessor_policy_id': old['policy_id'],
        'predecessor_reserved_proposals': 1, 'predecessor_economic_executions': 0,
        'consumed_reservation_retained_even_when_model_not_started': True,
        'authority': 'CONTINUATION-01 existing bounded allocation; no refill or expiry extension',
        'proof': copy.deepcopy(repair_proof),
        'prior_task': rounds[0]['request']['task']['task_id'],
        'prior_request_sha256': rounds[0]['request_reference']['sha256'],
        'prior_decision': copy.deepcopy(rounds[0]['decision']),
    }
    return new
