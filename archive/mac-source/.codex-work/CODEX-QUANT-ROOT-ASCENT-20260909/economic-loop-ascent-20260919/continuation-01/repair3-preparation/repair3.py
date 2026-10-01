"""Pure repair3 candidate construction. No I/O, deployment, refund or dispatch.

Trust boundary: Main supplies fresh Hub canonical records and a separately
reviewed frozen pin document; its digest is an out-of-band function argument.
Producer JSON must never be used to construct that pin document.
"""
import copy
import hashlib
import json
import re
from datetime import datetime

ORIGINAL_ID = 'economic-loop-supply-c01-20260919'
OLD_ID = ORIGINAL_ID + '-repair2'
NEW_ID = ORIGINAL_ID + '-repair3'
FAILED_TASK = OLD_ID + '-idea-01'
CLAIM = '83152afc65f542eaa800094eaf0d131b'
ORIGINAL_SHA = '7a3252b14039df30736b202fabe6acca587a77106bad989341b59caefed3d6f2'
OLD_SHA = '4fad455088b0fa9b13c4d57a62bd5e7b7cf8decb922f7967a57b0b1a1fe63fa5'
OLD_IDENTITY = '349c934241126ec80b2250c6fc1869941b011dda2670a4600909874fcb99fcff'
FAILED_SHA = 'e551671ca15db7c65909f9e89678a0229375107f21af1c6c3b1168be97428d1f'
REQUEST_SHA = '9af6a9c3eeb85105f7ba1456f358c88e2b609adc10f6f0510bd3f3fbe9ace149'
DECISION_SHA = '231afef00e53b0582590f837a405608bf43fdbc8c76a612c50f179a4ffda5ec3'
FIRST_REPAIR_SHA = '30498704c03c8c03058263fea1ae0312168b3f70a8ecef9621617e9b0df79cec'
FIRST_RECEIPT_SHA = 'fbdbab1237bf6f962ec6e799d3d92789c369cf9c3e46775ba17de735b225d869'
PREDECESSOR_RECEIPT_SHA = '78b821ad524e619675dd498b7ef43e36ad5c8e6eebba1bf2e673d4179c717a51'
ROOT_SHA = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
COMPLETION = {'contract': 'qf_structured_completion_v130',
              'reasoning_effort': 'none', 'response_format': 'json_object', 'thinking': 'disabled'}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def compact(value, ascii=True):
    return json.dumps(value, ensure_ascii=ascii, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return sha(compact(value))


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                       allow_nan=False) + '\n').encode()


def _pairs(items):
    out = {}
    for k, v in items:
        require(k not in out, 'duplicate_json_key')
        out[k] = v
    return out


def load(raw):
    def nonfinite(_):
        raise ValueError('nonfinite_json')
    value = json.loads(raw, object_pairs_hook=_pairs, parse_constant=nonfinite)
    require(isinstance(value, dict), 'json_object_required')
    return value


def exact(raw, expected, label):
    require(isinstance(raw, bytes) and sha(raw) == expected, label + '_bytes')
    return load(raw)


def same(a, b):
    return compact(a) == compact(b)


def instant(text):
    value = datetime.fromisoformat(text.replace('Z', '+00:00'))
    require(value.tzinfo is not None, 'timezone_required')
    return value


def flat(rows):
    return [row.get('payload', row) for row in rows]


def task_rows(history, task_id):
    rows = [r for r in flat(history['tasks']) if r.get('task_id') == task_id]
    require(bool(rows), 'task_absent')
    require(all(type(r.get('_v8_commit_seq')) is int for r in rows), 'commit_type')
    return sorted(rows, key=lambda r: (r['_v8_commit_seq'], r.get('_v8_projection_ordinal', 0)))


def authenticated(row, task_id, claim_id, worker):
    att = row.get('producer_attestation') or {}
    require(att.get('attestation_status') == 'VERIFIED'
            and att.get('authenticated_scope') == 'node_bound'
            and att.get('runtime_identity_match') is True
            and att.get('node_id') == 'local-01' and att.get('conflicts') == [],
            'hub_authentication_required')
    lineage = att.get('lineage') or {}
    require(lineage.get('task_id') == task_id and lineage.get('claim_id') == claim_id,
            'authenticated_claim_binding')
    runtime = att.get('runtime_identity') or {}
    require(str(runtime.get('worker_version', '')).lstrip('Vv') == worker['version']
            and all(runtime.get(k) == worker[k] for k in
                    ('source_hash', 'package_hash', 'manifest_identity_hash')),
            'authenticated_runtime_binding')
    require(row.get('task_id') == task_id and row.get('node_id') == 'local-01',
            'authenticated_row_identity')


def evidence_index(history, task_id, kind, raw, claim, worker):
    rows = [r for r in flat(history['evidence_index']) if r.get('task_id') == task_id
            and r.get('evidence_type') == kind]
    require(bool(rows) and len({r.get('content_sha256') for r in rows}) == 1,
            'evidence_absent_or_conflict')
    for row in rows:
        authenticated(row, task_id, claim, worker)
        require(row.get('content_sha256') == sha(raw), 'evidence_hash')
        name = row.get('stored_as', '')
        require(bool(re.fullmatch(r'[A-Za-z0-9_.-]+', name)) and name not in ('.', '..'),
                'evidence_path')
        binding = row['producer_attestation'].get('artifact_binding', {})
        require(binding.get('hub_computed') is True and binding.get('bound') is True
                and binding.get('artifact_sha256') == sha(raw), 'hub_content_binding')
    return min(rows, key=lambda r: r['_v8_commit_seq'])


def verify_preflight(history, raw, trust, worker, profile):
    task_id = trust['preflight_task_id']
    require(isinstance(task_id, str) and bool(task_id), 'main_preflight_task_binding_required')
    rows = task_rows(history, task_id)
    latest = rows[-1]
    claim = latest.get('claim_id')
    require(bool(claim) and latest.get('status') == 'completed', 'preflight_not_completed')
    require(latest.get('task_type') == 'deepseek_harness_attestation'
            and latest.get('target_node') == 'local-01', 'preflight_task_scope')
    params = latest.get('params', {})
    require(params.get('attestation_scope') == 'research_profile_v1'
            and params.get('expected_worker_version') == '1.1.23.130'
            and params.get('no_model_call') is True, 'preflight_request_scope')
    index = evidence_index(history, task_id, 'deepseek_harness_attestation', raw, claim, worker)
    claims = [r for r in rows if r.get('claim_id') == claim and r.get('status') == 'claimed']
    require(bool(claims) and claims[0]['_v8_commit_seq'] < index['_v8_commit_seq']
            <= latest['_v8_commit_seq'], 'preflight_commit_order')
    ev = load(raw)
    ev = ev.get('evidence', ev)
    require(ev.get('task_id') == task_id and ev.get('node_id') == 'local-01'
            and ev.get('status_ok') is True
            and ev.get('attestation_scope') == 'research_profile_v1', 'preflight_inner_failure')
    proof = ev.get('attestation') or {}
    require(proof.get('schema_version') == 'qf_research_profile_preflight_v1'
            and proof.get('scope') == 'research_profile_v1'
            and proof.get('status_ok') is True and proof.get('no_model_call') is True
            and type(proof.get('model_calls')) is int and proof['model_calls'] == 0,
            'preflight_not_model_free_success')
    for key in ('persistent_config_changed', 'credentials_read_or_copied',
                'model_process_started', 'agent_started', 'execution_authorization'):
        require(proof.get(key) is False, 'preflight_forbidden_effect_' + key)
    require(proof.get('temporary_files_cleaned') is True
            and proof.get('target_behavior') == 'NOT_RUN'
            and proof.get('process_identity') == {'account': 'SYSTEM', 'token_sid': 'S-1-5-18'},
            'preflight_process_cleanup')
    require(proof.get('helper_sha256') == trust['helper_sha256'], 'preflight_helper_identity')
    identity = proof.get('profile_identity') or {}
    require(all(same(identity.get(k), profile[k]) for k in
                ('contract', 'policy', 'guard_sha256', 'pins_sha256'))
            and identity.get('actual_execution') == 'MODEL_FREE_SOURCE_CHECK'
            and bool(re.fullmatch('[0-9a-f]{64}', identity.get('overlay_sha256', ''))),
            'preflight_profile_identity')
    # Prior129 whitelisted hashes/policy, not completion fields. Future130 is
    # externally pinned; absent fields remain unobserved, contradictions fail.
    # Missing completion fields are NOT observed proof; contradicting fields fail.
    if 'completion_policy' in identity or 'completion_policy_sha256' in identity:
        require(same(identity.get('completion_policy'), trust['completion_policy'])
                and identity.get('completion_policy_sha256') == trust['completion_policy_sha256'],
                'preflight_observed_completion_policy_mismatch')
    require(sha(raw) == trust['preflight_evidence_sha256']
            and index['_v8_commit_seq'] == trust['preflight_evidence_commit_seq']
            and claim == trust['preflight_claim_id'], 'main_preflight_exact_binding')
    return {'task_id': task_id, 'claim_id': claim, 'sha256': sha(raw),
            'commit_seq': index['_v8_commit_seq'], 'stored_as': index['stored_as'],
            'model_calls': 0, 'helper_sha256': trust['helper_sha256'],
            'profile_identity': copy.deepcopy(identity),
            'completion_policy_expected': copy.deepcopy(trust['completion_policy']),
            'completion_semantics_basis': 'SOURCE_DERIVED_MAIN_REVIEWED_HELPER_GUARD_MANIFEST',
            'completion_policy_observed_in_preflight': 'completion_policy' in identity,
            'actual_completion_and_wire': 'NOT_RUN',
            'paid_result_requires': 'independent request/nonce/input-bound guard proof of wire non-thinking/none/json, successful completed turn, schema and usage; no preflight substitution'}


def prepare(facts, trusted_input_raw, expected_trusted_input_sha256, now):
    """Return a policy candidate and proof, never an activation receipt.

    Main must collect facts under the existing observer/admission locks and CAS
    the returned fresh_state_sha256. No producer-provided expected pins allowed.
    """
    trust = exact(trusted_input_raw, expected_trusted_input_sha256, 'main_trusted_input')
    require(trust.get('schema_version') == 'repair3_main_frozen_inputs_v1'
            and trust.get('issuer') == 'MAIN_REVIEWED_RELEASE'
            and bool(trust.get('review_reference')), 'main_review_required')
    original = exact(facts['original_raw'], ORIGINAL_SHA, 'original_policy')
    old = exact(facts['predecessor_raw'], OLD_SHA, 'predecessor_policy')
    require(old['policy_id'] == OLD_ID and digest(old) == OLD_IDENTITY, 'predecessor_identity')
    first = exact(facts['repair1_policy_raw'], FIRST_REPAIR_SHA, 'first_repair_policy')
    first_receipt = exact(facts['repair1_receipt_raw'], FIRST_RECEIPT_SHA, 'first_repair_receipt')
    require(first_receipt['status'] == 'SAME_ALLOCATION_REPAIR_ACTIVE'
            and first_receipt['old_policy']['sha256'] == ORIGINAL_SHA
            and first_receipt['new_policy']['sha256'] == FIRST_REPAIR_SHA
            and first_receipt['new_policy_identity'] == digest(first)
            and first_receipt['reservation_refunded'] is False
            and first_receipt['expiry_unchanged'] == original['expires_at'], 'first_allocation_chain')
    receipt = exact(facts['repair2_receipt_raw'], PREDECESSOR_RECEIPT_SHA, 'predecessor_receipt')
    require(receipt['status'] == 'SAME_ALLOCATION_REPAIR2_ACTIVE'
            and receipt['old_policy']['sha256'] == FIRST_REPAIR_SHA
            and receipt['new_policy']['sha256'] == OLD_SHA
            and receipt['policy_identity'] == OLD_IDENTITY
            and receipt['total_failed_reservations_retained'] == 2
            and same(receipt['remaining_budget'], {'proposals': 4, 'economic': 4, 'worker_seconds': 8400})
            and receipt['reservation_refunded'] is False
            and receipt['expiry_unchanged'] == original['expires_at'], 'original_allocation_chain')
    require(old['same_contract_repair']['predecessor_policy_id'] == ORIGINAL_ID + '-repair1'
            and old['same_contract_repair']['predecessor_policy_sha256'] == FIRST_REPAIR_SHA
            and old['same_contract_repair']['predecessor_reserved_proposals'] == 1
            and old['same_contract_repair']['allocation_total_reserved_proposals'] == 2
            and same(old['same_contract_repair']['predecessor_repair_chain'], first['same_contract_repair']),
            'original_reservation_chain')
    for k in set(original) - {'policy_id', 'worker_version', 'worker_identity', 'research_profile',
                              'budget', 'resource_bound', 'same_contract_repair'}:
        require(same(old.get(k), original[k]), 'immutable_original_' + k)
    expected_budget = dict(original['budget'], max_proposals=4)
    require(same(old['budget'], expected_budget) and old['budget']['max_economic_executions'] == 4
            and old['budget']['max_model_seconds'] == 300
            and old['budget']['max_concurrent_executions'] == 1
            and old['resource_bound']['maximum_reserved_worker_seconds'] == 8400,
            'predecessor_budget')
    require(instant(old['not_before']) <= instant(now) < instant(old['expires_at']), 'allocation_expired')
    request = exact(facts['request_raw'], REQUEST_SHA, 'repair2_request')
    decision = exact(facts['decision_raw'], DECISION_SHA, 'repair2_decision')
    failure = exact(facts['failure_raw'], FAILED_SHA, 'repair2_failed_evidence')
    settlement = load(facts['settlement_raw'])
    require(settlement['state']['status'] == 'EXECUTION_FAILURE'
            and settlement['state']['policy_id'] == OLD_ID
            and settlement['state']['policy_sha256'] == OLD_IDENTITY
            and settlement['state']['task_id'] == FAILED_TASK
            and len(settlement['decisions']) == 1
            and settlement['decisions'][0]['sha256'] == DECISION_SHA
            and same(settlement['decisions'][0]['value'], decision), 'settlement_binding')
    require(decision['status'] == 'EXECUTION_FAILURE' and decision.get('program') is None
            and request['task']['task_id'] == FAILED_TASK
            and request['policy_sha256'] == OLD_IDENTITY and request['sequence'] == 1,
            'failed_round_binding')
    src = decision['source_reference']
    require(src['sha256'] == FAILED_SHA and src['task_id'] == FAILED_TASK
            and src['claim_id'] == CLAIM and src['commit_seq'] == 4295
            and src['economic_evidence'] is False, 'failed_decision_reference')
    history = facts['failure_history']
    rows = task_rows(history, FAILED_TASK)
    require(rows[-1].get('status') == 'failed' and rows[-1].get('claim_id') == CLAIM,
            'failed_task_not_terminal')
    require(all(same(row.get('params'), request['task']['params'])
                and row.get('task_type') == request['task']['task_type']
                and row.get('target_node') == request['task']['target_node']
                for row in rows if row.get('claim_id') == CLAIM),
            'failed_canonical_request_binding')
    index = evidence_index(history, FAILED_TASK, 'deepseek_harness_real_research',
                           facts['failure_raw'], CLAIM, old['worker_identity'])
    require(index['_v8_commit_seq'] == 4295 and src['path'].endswith('/' + index['stored_as']),
            'failed_index_reference')
    require(any(r.get('status') == 'claimed' and r.get('claim_id') == CLAIM
                and r['_v8_commit_seq'] == 4294 for r in rows), 'failed_claim_absent')
    results = [r for r in flat(history['results']) if r.get('task_id') == FAILED_TASK
               and r.get('event') == 'task_result']
    require(len(results) == 1 and results[0]['_v8_commit_seq'] == 4296
            and results[0]['status'] == 'failed', 'failed_result_binding')
    authenticated(results[0], FAILED_TASK, CLAIM, old['worker_identity'])
    require(results[0]['details']['evidence_upload']['content_sha256'] == FAILED_SHA
            and failure['status_ok'] is False and failure['task_id'] == FAILED_TASK
            and same(failure['usage'], src['usage']), 'failed_raw_and_usage_binding')
    fresh = facts['fresh_state']
    require(fresh['active_root_sha256'] == ROOT_SHA and fresh['worker_idle'] is True
            and fresh['active_policy'] == {'enabled': True,
                'path': '11_packages/research_supply/' + OLD_ID + '/policy.json', 'sha256': OLD_SHA},
            'fresh_target_or_policy_changed')
    age = (instant(now) - instant(fresh['observed_at'])).total_seconds()
    require(0 <= age <= 120, 'fresh_state_stale')
    require(fresh['repair3_exists'] is False and type(fresh['repair2_request_count']) is int
            and fresh['repair2_request_count'] == 1
            and fresh['allocation_publications'] == [] and fresh['active_research_tasks'] == []
            and fresh['repair2_round_files'] == ['decision.json', 'request.json'],
            'additional_round_publication_or_execution')
    require(same(fresh['allocation_round_counts'], {
        ORIGINAL_ID: 1, ORIGINAL_ID + '-repair1': 1, OLD_ID: 1}),
        'allocation_reservation_inventory_changed')
    require(type(fresh['canonical_head']) is int
            and fresh['canonical_head'] >= max(r['_v8_commit_seq'] for r in rows), 'canonical_head_stale')
    manifest = exact(facts['manifest_raw'], trust['formal_manifest_sha256'], 'formal_manifest')
    worker = {'version': '1.1.23.130', 'source_hash': manifest['source_hash'],
              'package_hash': manifest['package_hash'],
              'manifest_identity_hash': sha(compact(manifest, ascii=False))}
    require(str(manifest['worker_version']).lstrip('Vv') == worker['version']
            and same(worker, trust['worker_identity'])
            and same(worker, fresh['worker_identity']), 'trusted_worker_identity')
    profile = copy.deepcopy(old['research_profile'])
    profile.update(guard_sha256=trust['guard_sha256'], pins_sha256=trust['pins_sha256'],
                   completion_policy=copy.deepcopy(trust['completion_policy']),
                   completion_policy_sha256=trust['completion_policy_sha256'])
    guard = manifest['real_research_profile_guard']
    require(all(guard.get(k) == trust[k] for k in ('helper_sha256', 'guard_sha256', 'pins_sha256'))
            and guard.get('contract') == profile['contract']
            and guard.get('tools') == [] and guard.get('timeout_seconds') == 240
            and guard.get('model_requests') == 1 and guard.get('output_tokens') == 8192,
            'trusted_manifest_profile')
    require(same(guard.get('completion_policy'), COMPLETION)
            and same(trust['completion_policy'], COMPLETION)
            and guard.get('completion_policy_sha256') == trust['completion_policy_sha256']
            and trust['completion_policy_sha256'] == sha(json.dumps(COMPLETION, separators=(',', ':')).encode()),
            'completion_policy_binding')
    members = manifest['files']
    require(len({r['path'] for r in members}) == len(members), 'manifest_duplicate_members')
    member_map = {r['path']: r['sha256'] for r in members}
    for member, key in (('deepseek_harness_canary.py', 'helper_sha256'),
                        ('qf_research_profile_guard.mjs', 'guard_sha256'),
                        ('qf_research_profile_pins.json', 'pins_sha256')):
        require(member_map.get(member) == trust[key], 'manifest_member_' + key)
    for key in ('helper', 'guard', 'pins'):
        require(sha(facts['reviewed_' + key + '_raw']) == trust[key + '_sha256'],
                'reviewed_source_bytes_' + key)
    proof = verify_preflight(facts['preflight_history'], facts['preflight_raw'], trust, worker, profile)
    require(fresh['canonical_head'] >= proof['commit_seq'], 'preflight_not_in_fresh_head')
    new = copy.deepcopy(old)
    new.update(policy_id=NEW_ID, worker_version=worker['version'], worker_identity=worker,
               research_profile=profile)
    new['budget']['max_proposals'] = 3
    new['resource_bound']['maximum_reserved_worker_seconds'] = 8100
    new['same_contract_repair'] = {
        'authority': 'CONTINUATION-01 original bounded allocation; no refill or expiry extension',
        'original_policy_id': ORIGINAL_ID, 'original_policy_sha256': ORIGINAL_SHA,
        'predecessor_policy_id': OLD_ID, 'predecessor_policy_sha256': OLD_SHA,
        'predecessor_repair_chain': copy.deepcopy(old['same_contract_repair']),
        'predecessor_reserved_proposals': 1, 'allocation_total_reserved_proposals': 3,
        'predecessor_economic_executions': 0, 'reservation_refunded': False,
        'prior_task': FAILED_TASK, 'prior_claim_id': CLAIM, 'prior_request_sha256': REQUEST_SHA,
        'prior_decision': copy.deepcopy(decision), 'prior_decision_sha256': DECISION_SHA,
        'prior_result_commit_seq': 4296, 'proof': proof,
        'reviewed_release_input_sha256': sha(trusted_input_raw),
        'completion_policy': copy.deepcopy(COMPLETION),
        'legacy_usage': {'record': copy.deepcopy(src['usage']),
                         'interpretation': 'PRESERVED_V129_USAGE_WITH_ATTRIBUTION_ERRORS_NOT_BILLING_CERTIFICATION',
                         'correction': 'Future v130 provenance checks only; no historical rewrite or reservation refund'},
        'predecessor_failure_class': 'MODEL_COMPLETION_FAILURE_NOT_ECONOMIC_REJECT',
    }
    return {'status': 'CANDIDATE_ONLY_NOT_ACTIVATED', 'policy': new,
            'policy_file_sha256': sha(json_bytes(new)), 'policy_identity_sha256': digest(new),
            'fresh_state_sha256': digest(fresh), 'trusted_input_sha256': sha(trusted_input_raw),
            'activation_precondition': 'MAIN_MUST_VALIDATE_R5_RECEIVER_OPT_IN_COMPLETION_CHECKS_BEFORE_CAS; NO_PAID_CALL_BEFORE_R5',
            'evidence_class': 'ENGINEERING_MODEL_FREE_PREFLIGHT_NOT_ECONOMIC_EVIDENCE',
            'no_dispatch': True, 'budget_remaining': {'proposals': 3, 'economic': 4, 'worker_seconds': 8100},
            'expires_at': original['expires_at']}
