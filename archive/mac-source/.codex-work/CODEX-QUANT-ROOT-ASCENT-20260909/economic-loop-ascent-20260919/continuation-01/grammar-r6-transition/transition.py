"""Pure, one-allocation repair4 successor. Rejection is not execution failure."""
import base64
import copy
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent


def pinned_module(name, path, expected):
    import hashlib
    raw = path.read_bytes()
    if path.resolve() != path or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('PINNED_DEPENDENCY_CHANGED')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


r = pinned_module('repair4_prior_verifiers', HERE.parent/'repair3-preparation/repair3.py',
                  'b9faead8ce9bd403c5657ad1e72986f4ed0dee3b4dcb0dd9e3f7da9726a5b2f5')
require, sha, load, encoded, digest, same = r.require, r.sha, r.load, r.json_bytes, r.digest, r.same
ORIGINAL = r.ORIGINAL_ID
OLD = ORIGINAL+'-repair3'
NEW = ORIGINAL+'-repair4'
OLD_SHA = '5cb01d75cfe8d6e5b084ccefbec08e1b505a98d1962dbb1f76719db191ad3d1b'
OLD_IDENTITY = '6aecb3f424b1972bdd57c05191e99bf5f0d3285bf7999b0a189b87dd378b782c'
TASK = OLD+'-idea-01'
RAW_SHA = 'cf0b96526b0c01297af817db1d664833af70147b44e9426af07ed44a418da072'
DECISION_SHA = 'ca609963ab8393cad7c429c47823e7ed8a1e435b43b345a48c80c1a7270ecb88'
REQUEST_SHA = 'b8e50e8d19b05ead8f712e55fc2f474eb96cdf61af563323c3606bba03396064'
CLAIM = 'd0106bdb58ec4d2fa03ef2c193fb582b'
PROMPT = 'typed_dsl_guidance_v2'
REMAINING = {'proposals': 2, 'economic': 4, 'worker_seconds': 7800}


def blob(capture, path, expected=None):
    entry = capture['files'][path]
    raw = base64.b64decode(entry['base64'], validate=True)
    require(len(raw) == entry['bytes'] and sha(raw) == entry['sha256'], 'CAPTURE_CONTENT_BINDING')
    require(expected is None or sha(raw) == expected, 'EXACT_CAPTURE_' + path)
    return raw


def old_ref(enabled=True):
    return {'enabled': enabled, 'path': f'11_packages/research_supply/{OLD}/policy.json', 'sha256': OLD_SHA}


def successor(old):
    """Only prompt opt-in, policy id, remaining budgets, and honest custody change."""
    require(digest(old) == OLD_IDENTITY, 'OLD_POLICY_IDENTITY')
    new = copy.deepcopy(old)
    new['policy_id'] = NEW
    new['prompt_contract'] = PROMPT
    new['budget']['max_proposals'] = 2
    new['resource_bound']['maximum_reserved_worker_seconds'] = 7800
    new['same_contract_repair'] = {
        'authority': 'SAME_ORIGINAL_ALLOCATION_NO_REFUND',
        'original_policy_id': ORIGINAL, 'original_policy_sha256': r.ORIGINAL_SHA,
        'predecessor_policy_id': OLD, 'predecessor_policy_sha256': OLD_SHA,
        'predecessor_reserved_proposals': 1, 'predecessor_economic_executions': 0,
        'allocation_total_reserved_proposals': 4,
        'predecessor_classification': 'SUCCESSFUL_RESEARCH_PROPOSAL_REJECTED_BY_DSL_CONTRACT',
        'prior_task': TASK, 'prior_claim_id': CLAIM,
        'prior_request_sha256': REQUEST_SHA, 'prior_decision_sha256': DECISION_SHA,
        'prior_evidence_sha256': RAW_SHA, 'prior_decision': 'PROPOSAL_REJECTED',
        'reservation_refunded': False, 'economic_evidence': False,
        'predecessor_repair_chain': copy.deepcopy(old['same_contract_repair'])}
    return new


def hold_binding(registry_raw, capture, proof, proof_sha):
    registry = load(registry_raw)
    if same(registry.get('development_supply'), old_ref()):
        require(proof is None and proof_sha is None, 'UNNEEDED_HOLD_PROOF')
        return None
    directory = capture['base']+'/supply-grammar-hold/'
    held_ref = dict(old_ref(False), engineering_hold_reference=directory+'intent.json')
    require(same(registry.get('development_supply'), held_ref), 'FOREIGN_SUPPLY_REFERENCE')
    require(type(proof) is bytes and sha(proof) == proof_sha, 'AUDITED_HOLD_REQUIRED')
    require(proof == blob(capture, directory+'receipt.json'), 'ACTUAL_HOLD_RECEIPT_BINDING')
    receipt = load(proof)
    intent = load(blob(capture, directory+'intent.json'))
    require(receipt.get('status') == 'SCOPED_SUPPLY_HOLD_APPLIED'
            and same(receipt.get('policy_reference'), old_ref())
            and receipt.get('budget_refund') is False and receipt.get('old_requests_preserved') is True
            and receipt.get('economic_task_changed') is False
            and receipt.get('other_registry_fields_unchanged') is True
            and receipt.get('no_new_scheduler') is True
            and bool(receipt.get('reason'))
            and all(same(receipt.get(k), v) for k, v in intent.items()), 'HOLD_SCOPE')
    before_raw = blob(capture, directory+'registry.preimage.json')
    before = load(before_raw)
    require(sha(before_raw) == receipt['registry_before_sha256']
            and same(before.get('development_supply'), old_ref()), 'HOLD_PREIMAGE')
    expected = copy.deepcopy(before); expected['development_supply'] = held_ref
    require(same(registry, expected) and sha(registry_raw) == receipt['registry_after_sha256'],
            'HOLD_CHANGED_UNRELATED_REGISTRY')
    return {'sha256': proof_sha, 'reason': receipt['reason'], 'held_reference': held_ref}


def prepare(capture, now, hold_raw=None, hold_sha=None):
    require(capture['schema_version'] == 'repair4_readonly_capture_v1', 'CAPTURE_SCHEMA')
    require(0 <= (r.instant(now)-r.instant(capture['observed_at'])).total_seconds() <= 120, 'STALE_CAPTURE')
    root = blob(capture, '00_root_seed/current_root_package.json', r.ROOT_SHA)
    before = blob(capture, '09_configs/research_programs_v1.json')
    hold = hold_binding(before, capture, hold_raw, hold_sha)
    registry = load(before)
    policies = {}
    pins = {ORIGINAL: r.ORIGINAL_SHA, ORIGINAL+'-repair1': r.FIRST_REPAIR_SHA,
            ORIGINAL+'-repair2': r.OLD_SHA, OLD: OLD_SHA}
    for pid, pin in pins.items():
        policies[pid] = load(blob(capture, f'11_packages/research_supply/{pid}/policy.json', pin))
        require(capture['inventory'].get(pid) == {'001': ['decision.json', 'request.json']},
                'EXTRA_OR_UNSETTLED_RESERVATION')
        request = load(blob(capture, f'11_packages/research_supply/{pid}/requests/001/request.json'))
        decision = load(blob(capture, f'11_packages/research_supply/{pid}/requests/001/decision.json'))
        require(request['sequence'] == 1 and request['policy_sha256'] == digest(policies[pid])
                and request['task']['task_id'] == pid+'-idea-01', 'ROUND_POLICY_BINDING')
        require(decision.get('status') == ('PROPOSAL_REJECTED' if pid == OLD else 'EXECUTION_FAILURE')
                and decision.get('program') is None, 'ROUND_NOT_SETTLED_WITHOUT_PUBLICATION')
        require(decision['source_reference']['task_id'] == request['task']['task_id'], 'DECISION_TASK_BINDING')
    require(set(capture['inventory']) == set(pins), 'ALLOCATION_INVENTORY_SCOPE')
    require(not capture['repair4_exists'] and not capture['allocation_program_paths']
            and not any(ORIGINAL in p['path'] for p in registry['programs']), 'ECONOMIC_PUBLICATION_OR_SUCCESSOR_EXISTS')
    old, original = policies[OLD], policies[ORIGINAL]
    require(r.instant(old['not_before']) <= r.instant(now) < r.instant(old['expires_at']), 'ALLOCATION_EXPIRED')
    require(old['expires_at'] == original['expires_at'] and old['budget']['max_proposals'] == 3
            and original['budget']['max_proposals'] == 6
            and old['budget']['max_economic_executions'] == original['budget']['max_economic_executions'] == 4
            and old['budget']['max_model_seconds'] == 300
            and old['resource_bound']['maximum_reserved_worker_seconds'] == 8100
            and original['resource_bound']['maximum_reserved_worker_seconds'] == 9000,
            'ALLOCATION_CONSERVATION')
    receipt = load(blob(capture, capture['base']+'/same-allocation-repair3-v130/receipt.json'))
    require(receipt['status'] == 'SAME_ALLOCATION_REPAIR3_ACTIVE'
            and receipt['new_policy'] == old_ref() and receipt['policy_identity'] == OLD_IDENTITY
            and receipt['total_failed_reservations_retained'] == 3
            and receipt['remaining_budget'] == {'proposals': 3, 'economic': 4, 'worker_seconds': 8100}
            and receipt['reservation_refunded'] is False, 'PREDECESSOR_RECEIPT_BINDING')
    request = load(blob(capture, f'11_packages/research_supply/{OLD}/requests/001/request.json', REQUEST_SHA))
    decision = load(blob(capture, f'11_packages/research_supply/{OLD}/requests/001/decision.json', DECISION_SHA))
    source = decision['source_reference']
    require(source['sha256'] == RAW_SHA and source['claim_id'] == CLAIM
            and source['commit_seq'] == 4343 and source['economic_evidence'] is False
            and decision['reason'] == 'signals_missing', 'REJECTION_RAW_BINDING')
    raw = blob(capture, str(Path(source['path']).relative_to(capture['root'])), RAW_SHA)
    hist = capture['history']; worker = old['worker_identity']
    r.evidence_index(hist, TASK, 'deepseek_harness_real_research', raw, CLAIM, worker)
    rows = r.task_rows(hist, TASK)
    require(rows[-1]['status'] == 'completed' and rows[-1]['claim_id'] == CLAIM, 'RESEARCH_NOT_COMPLETED')
    claims = [x for x in rows if x.get('status') == 'claimed' and x.get('claim_id') == CLAIM]
    require(bool(claims) and claims[-1]['params'] == request['task']['params'], 'CLAIM_REQUEST_BINDING')
    results = [x for x in hist['results'] if x.get('task_id') == TASK and x.get('event') == 'task_result']
    require(len(results) == 1 and results[0]['status'] == 'success', 'REAL_RESULT_NOT_SUCCESS')
    r.authenticated(results[0], TASK, CLAIM, worker)
    require(results[0]['details']['evidence_upload']['content_sha256'] == RAW_SHA, 'RESULT_RAW_BINDING')
    evidence = load(raw); evidence = evidence.get('evidence', evidence)
    require(evidence.get('status_ok') is True, 'RAW_RESEARCH_FAILURE')
    latest = {}
    for row in sorted(hist['tasks'], key=lambda x: (x['_v8_commit_seq'], x['_v8_projection_ordinal'])):
        latest[row['task_id']] = row
    require(set(latest) == {pid+'-idea-01' for pid in pins}, 'UNEXPECTED_ALLOCATION_TASK')
    require(all(x['status'] in ('completed', 'failed') for x in latest.values()), 'ALLOCATION_TASK_INFLIGHT')
    node = load(blob(capture, '14_ledgers/latest_node_state.json'))['workers']['local-01']
    actual = {'version': str(node.get('worker_version', '')).lstrip('Vv'),
              'source_hash': node.get('runtime_source_hash'), 'package_hash': node.get('package_hash'),
              'manifest_identity_hash': node.get('manifest_identity_hash')}
    require(same(actual, worker) and worker['version'] == '1.1.23.130', 'WORKER_IDENTITY_CHANGED')
    new = successor(old); new_raw = encoded(new)
    return {'status': 'CANDIDATE_ONLY_NOT_ACTIVATED', 'policy': new,
            'policy_file_sha256': sha(new_raw), 'policy_identity_sha256': digest(new),
            'budget_remaining': REMAINING, 'expires_at': new['expires_at'],
            'capture_sha256': digest(capture), 'hold_proof': hold,
            'predecessor_policy': old, 'registry_before_sha256': sha(before),
            'total_reserved_proposals_retained': 4, 'execution_failure_reservations': 3,
            'proposal_rejection_reservations': 1, 'prior_decision': decision,
            'model_usage_preserved': copy.deepcopy(source['usage']),
            'reservation_refunded': False, 'economic_evidence': False}
