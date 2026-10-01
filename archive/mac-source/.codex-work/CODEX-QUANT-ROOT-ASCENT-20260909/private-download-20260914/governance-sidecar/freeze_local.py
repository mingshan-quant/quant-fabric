"""Freeze local read-only audit, with deterministic consistency checks and no SSH."""
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
N = B.parent

def read(name):
    return json.loads((B / name).read_bytes())

def ref(path):
    raw = path.read_bytes()
    return {'path': str(path), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

def put(name, obj):
    raw = (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()
    p = B / name
    if p.exists():
        assert p.read_bytes() == raw, 'Refuse overwrite: ' + str(p)
    else:
        with p.open('xb') as f:
            f.write(raw)

discovery = read('native-receipt-discovery.json')
flow = read('native-flow-and-governance.json')
scope = read('source-and-scope.json')
bounds = read('final-bounds.json')
verified = read('verified-prior-receipts.json')
messages = {m['id']: m for m in flow['messages']}
assert messages[92938]['role'] == 'user' and messages[92938]['utc'] == '2026-09-13T16:07:56+00:00'
assert flow['session']['source'] == 'qqbot'
assert len(verified['receipts']) == 2 and all(r['registry_hash_match'] for r in verified['receipts'])
assert {r['delivery_id'] for r in verified['receipts']} == {r['delivery_id'] for r in discovery['registry']['records']}
for r in verified['receipts']:
    old = next(x for x in discovery['registry']['records'] if x['delivery_id'] == r['delivery_id'])
    assert old['acceptance_evidence_sha256'] == r['sha256'] and old['event_id'] == r['event_id']
assert messages[92947]['return_metadata'] == {'exit_code': -1, 'status': 'blocked'}
state = bounds['program_state']['matches'][0]['value']
economy = state['evidence']['paired-calibration']['development_interpretation']
assert state['status'] == 'BUDGET_COMPLETE'
assert economy['charged_attempts'] == 1 and economy['remaining_allocation'] == 0 and economy['economic_evidence'] is False
alloc_file = next(f for f in scope['files'] if f['path'].endswith('/allocation.json'))
allocation = json.loads(alloc_file['text'])
assert allocation['allocation'] == 1 and allocation['automatic_retries'] == 0
assert allocation['max_task_seconds'] == 1800 and allocation['worker_concurrency'] == 1
assert not allocation['real_funds'] and allocation['model_calls'] == 0 and allocation['new_external_paid_spend'] == 0
pins = bounds['task_template']['params']['paired_input']['pins']
assert pins['research_id'] == 'QF-R1-BASIS-SIGN-CALIBRATION-620b42b9e73a15f4'
assert pins['bundle_sha256'] == bounds['task_template']['params']['paired_input']['sha256']
assert pins['semantic_sha256'] == bounds['task_template']['params']['research_semantic_sha256']

report = {
    'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
    'scope': 'private-download-20260914/governance-sidecar',
    'status': 'READ_ONLY_AUDIT_COMPLETE_HANDOFF_PREPARED_NOT_SENT',
    'fact_cutoffs': {'native_session_and_governance': flow['ended_at'], 'canonical_and_runtime': bounds['ended_at'], 'prior_public_acceptance_hashes': verified['at']},
    'owner_intake': ref(N / 'OWNER_CONTINUATION.txt'),
    'prior_accepted_receipts': verified['receipts'],
    'signature_reverification': verified['signature_reverification'],
    'receiver': {'role': 'cloud-hub-01 / Hermes independent review and governed consumer', 'existing_native_lane': 'authenticated QQ attachment ingress', 'service': 'hermes-gateway-cloud-hub.service', 'native_session': flow['session']['id'], 'source': flow['session']['source'], 'request_message': messages[92938], 'request_attachment': next(f for f in scope['files'] if '/cache/documents/' in f['path']), 'handler': 'gateway.run_inbound._handle_message -> _hm_admit_event/auth -> active session slot -> _handle_message_with_agent', 'codex_callable_submission_proved': False, 'outbound_registry_notification_is_native_intake': False, 'stopped_session_resumed': False},
    'historical_execution_chain': {'read_request': [92939, 92940], 'main_sign_artifact': [92966, 92967], 'main_registry_consume': [92968, 92969], 'appendix_sign_and_consume': [92970, 92971], 'terminal_timeout': 92947, 'later_tool': 'execute_code', 'actual_later_approval_branch': 'UNVERIFIED', 'do_not_infer_bypass_or_permission_from_success': True, 'historical_registry_not_changed': True},
    'native_permission_boundary': {'fresh_config': scope['approval_config_observed'], 'configuration_is_not_loaded_branch_attestation': True, 'not_allowed': ['restart stopped approval', 'same-outcome alternate after native denial', 'fake Owner/native message', 'write Hermes session DB', 'Builder signing', 'new approval or model launch in this sidecar']},
    'current_budget': {'program_id': state['program_id'], 'program_status': state['status'], 'allocation': allocation, 'allocation_file': {k:v for k,v in alloc_file.items() if k != 'text'}, 'charged_attempts': 1, 'remaining_allocation': 0, 'temporal_validity_alone_is_not_budget': True, 'independent_economic_evidence_delta': 0, 'classification': economy['classification'], 'consumption_ref': {'evidence_id': state['evidence']['paired-calibration']['evidence_id'], 'evidence_kernel_commit': state['evidence']['paired-calibration']['kernel_commit_seq'], 'result_commit': 3377, 'canonical_head': bounds['canonical_head']}, 'separate_settlement_absence_currently_verified': False},
    'successor_scope': {'authority_basis': 'Current OWNER_CONTINUATION.txt, SOP2.13 conditional delegation to Hermes', 'allocation_issuer': 'Hermes via existing governed registration path; not this sidecar', 'precondition': 'qualified independent acceptance of new private-download repair plus fresh identity/scope/dedup/capability checks', 'same_research_and_73_events': True, 'preserved_input_pins': pins, 'worker': 'W117 or lawfully accepted technical successor', 'max_executions': 1, 'max_seconds': 1800, 'concurrency': 1, 'automatic_retry': 0, 'model_calls': 0, 'external_paid': 0, 'real_funds': False, 'old_allocation_mutable_or_reusable': False, 'runtime_change_requires_new_bound_intent': True, 'research_sample_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS', 'independent_mechanism_increment': False, 'new_owner_budget_question_required_inside_exact_conditions': False, 'native_permission_unchanged': True},
    'gaps': ['No proven Codex-callable authenticated new-freeze ingress into the demonstrated QQ receiver', 'No approval-branch/consent receipt for historical post-timeout execute_code calls in bounded stored trace', 'New Main freeze and its qualified independent acceptance not created by this sidecar'],
    'stop_conditions': ['new target not frozen/hash-bound', 'qualified acceptance absent or mandatory native permission unsatisfied', 'research/events/window/cost/input pins changed', 'duplicate successor already granted or in flight', 'new grant expired or scope/Worker identity unsupported'],
    'side_effects': {'hub_writes': 0, 'models': 0, 'economic_dispatches': 0, 'signatures': 0, 'approval_launches': 0, 'new_schedulers': 0, 'credentials_read': False, 'write_scope': str(B)},
    'next_consumer': 'Main integration; later qualified Hermes only through proved authorized receiving path',
    'checks': {'classification': 'LOCAL_METADATA_CROSS_REFERENCE_ASSERTIONS_NOT_BEHAVIORAL_ACCEPTANCE', 'passed': True, 'economic_computation': False},
}
put('governance-report.json', report)
files = [ref(p) for p in sorted(B.iterdir()) if p.is_file() and p.name != 'DELIVERY.json']
put('DELIVERY.json', {'mission': report['mission'], 'scope': report['scope'], 'status': report['status'], 'fact_cutoffs': report['fact_cutoffs'], 'files': files, 'external_input_refs': [ref(N / name) for name in ['OWNER_CONTINUATION.txt', 'context.py', 'fresh-p0.json', 'transport-facts.json']], 'not_part_of_original_frozen_targets': True, 'production_deployed': False, 'formal_acceptance': False})
print(json.dumps({'delivery': ref(B / 'DELIVERY.json'), 'files': len(files), 'checks': report['checks']}, ensure_ascii=False))
