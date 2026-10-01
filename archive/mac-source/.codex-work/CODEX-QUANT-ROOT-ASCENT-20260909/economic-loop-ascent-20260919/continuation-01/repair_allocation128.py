"""Pure, exact-identity same-allocation repair. No I/O or budget refund."""
import copy
import hashlib
import json
from pathlib import Path

TASK_ID = 'economic-loop-supply-c01-preflight-v128-001'
POLICY_SHA256 = '7a3252b14039df30736b202fabe6acca587a77106bad989341b59caefed3d6f2'
ROOT_SHA256 = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
MANIFEST_SHA256 = '6bbe8266e71d49e2a0da36d892436a706d491ac4462edba491cfa726eaaf8f22'
HELPER_SHA256 = 'bd3c34d67ec1845ea59b1b7e9864ca6ed03fb9f97fabde1a2904f84e2d5391dc'
GUARD_SHA256 = '8f1ad197f1a553cd374788e1dc818e7706ddfb067d25a2d2651bbe3f15fcfdff'
PINS_SHA256 = '930a4ea42fd5428ca78320580b50de48a7d09382f469e663ebe5617599085102'
WORKER = {
    'version': '1.1.23.128',
    'source_hash': 'ee2fc53fc7186d9ecdd3e73b90b0b12221330bd432f00c1598cb6fa1632a032f',
    'package_hash': 'ac045bf23c6c97e6cb2b4b028087f6373714ab0cc7628305b96e78d19c9fd3c8',
    'manifest_identity_hash': 'ea4e46fc23c8def93f05a40ffaf8d70a833922c6fce7afcddfebfcecae38eef4',
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def reviewed_profile(old):
    profile = copy.deepcopy(old['research_profile'])
    profile['guard_sha256'] = GUARD_SHA256
    profile['pins_sha256'] = PINS_SHA256
    return profile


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
        'version': '1.1.23.128', 'source_hash': manifest['source_hash'],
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
    require(all(profile.get(k) == reviewed_profile(old)[k]
                for k in ('guard_sha256', 'pins_sha256', 'contract', 'policy')),
            'preflight_profile_identity')
    return {
        'status_ok': True, 'scope': 'research_profile_v1', 'no_model_call': True,
        'model_calls': 0, 'persistent_config_changed': False,
        'temporary_files_cleaned': True, 'helper_sha256': HELPER_SHA256,
        'worker_identity': copy.deepcopy(WORKER), 'task_id': TASK_ID,
        'reviewed_profile': reviewed_profile(old),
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
    require(repair_proof.get('reviewed_profile') == reviewed_profile(old),
            'successor_profile_drift')
    new = copy.deepcopy(old)
    new['policy_id'] = old['policy_id'] + '-repair1'
    new['worker_version'] = worker['version']
    new['worker_identity'] = copy.deepcopy(worker)
    new['research_profile'] = reviewed_profile(old)
    new['budget']['max_proposals'] = 5
    new['resource_bound']['maximum_reserved_worker_seconds'] = 8700
    new['same_contract_repair'] = {
        'predecessor_policy_id': old['policy_id'],
        'predecessor_reserved_proposals': 1, 'predecessor_economic_executions': 0,
        'consumed_reservation_retained_even_when_model_not_started': True,
        'authority': 'CONTINUATION-01 existing bounded allocation; no refill or expiry extension',
        'proof': copy.deepcopy(repair_proof),
        'profile_revision': {
            'reason': 'Official public dependency metadata rc.2 replaces reviewed rc.1 pins; executable bytes unchanged. Guard adds bounded public audit, not permissions.',
            'old_profile': copy.deepcopy(old['research_profile']),
            'new_profile': reviewed_profile(old),
            'limits_contract_and_policy_unchanged': True,
            'official_review': '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/runtime-pin-review/REVIEW.json',
        },
        'prior_task': rounds[0]['request']['task']['task_id'],
        'prior_request_sha256': rounds[0]['request_reference']['sha256'],
        'prior_decision': copy.deepcopy(rounds[0]['decision']),
    }
    return new
