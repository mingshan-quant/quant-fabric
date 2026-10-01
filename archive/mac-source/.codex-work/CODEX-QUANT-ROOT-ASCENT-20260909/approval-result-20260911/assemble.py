"""Assemble scoped retrieval receipts; does not run acceptance or research."""
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
cap = json.loads((B/'runtime-capture.json').read_text())
mission = 'CODEX-QUANT-ROOT-ASCENT-20260909'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
def emit(name, value):
    p = B/name
    data = (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode()
    if p.exists():
        assert p.read_bytes() == data
    else:
        p.write_bytes(data)

receipt = {
 'mission': mission, 'at': cap['cutoff'], 'status': 'EXISTING_ATTEMPT_RESULT_COLLECTED_NOT_ACCEPTED',
 'source_url': 'https://drive.google.com/file/d/1Zwo7LUjrnAT1jdx9ui4XFx5TNMt8JL-m/view',
 'source_modified_at': '2026-09-11T06:31:55.178Z',
 'source_text_sha256': sha(B/'received-continuation.md'),
 'hash_scope': 'UTF8 readable connector response materialized locally; not independent binary raw download verification',
 'source_bytes': (B/'received-continuation.md').stat().st_size,
 'owner_statement': 'Owner reports personally allowed and observed desktop commands finish.',
 'observed_native_record': 'First and only terminal request blocked on native timeout; empty command output; tool exit -1.',
 'session_id': cap['session_id'], 'request_identity': '29f0d6192116b52844cb9fcb2e747d26641650d8ba11c20821a2ecbb37661d4d',
 'launcher_exit_code': 0, 'launcher_exit_scope': 'Launcher process completion, not terminal action success or acceptance.',
 'approval_input_delivery_cause': 'UNKNOWN; Owner claim retained, no inference of incorrect Owner action.',
 'independent_verdict': None, 'canonical_acceptance_receipt': None,
 'scope_registry': cap['registry'], 'capture_sha256': sha(B/'runtime-capture.json'),
 'actions': ['Read exact desktop-linked existing attempt and exact-request session search',
             'Read its original terminal response and per-scope registry; no acceptance replay',
             'Create successor custody records and correct stale knowledge references'],
 'new_native_sessions': 0, 'approval_injected': False, 'new_economic_attempts': 0,
 'independent_economic_evidence_produced_by_this_work': 0,
 'protected_state_modified': False,
 'remaining_obligation': 'Qualified independent review remains blocked before its first tool result. Frozen scopes unchanged.',
 'next_receiver': 'Existing cloud-hub-01 / Hermes native acceptance path; STOPPED, not claimed executing.',
 'owner_repeat_action_requested': False
}
emit('receipt.json', receipt)
emit('coordination.json', {
 'mission': mission, 'status': 'RESULT_COLLECTED_NATIVE_APPROVAL_CONFLICT_STOPPED',
 'native_approval_status': 'OWNER_REPORTED_ALLOWED_NATIVE_RECORDED_TIMEOUT',
 'session_id': cap['session_id'], 'receipt': 'approval-result-20260911/receipt.json',
 'sha256': sha(B/'receipt.json'), 'acceptance_result': None, 'canonical_acceptance_receipt': None,
 'receiver': 'Existing Hub Hermes native acceptance path, stopped; no new session or active claim',
 'next_action': 'Preserve stopped attempt; resolve approval input discrepancy before any separately authorized future review.',
 'owner_repeat_action_requested': False, 'new_economic_attempts': 0, 'new_scheduler': False,
 'prior_coordination': 'approval-visible-20260911-061405/coordination.json',
 'mature_standard_unchanged': True, 'offline_delta_separate_acceptance': True
})
emit('content-index.json', {
 'mission': mission, 'role': 'APPEND_ONLY_RESULT_CUSTODY_NOT_NEW_FROZEN_ENGINEERING_DELIVERY',
 'files': [{'path': n, 'sha256': sha(B/n), 'bytes': (B/n).stat().st_size} for n in
           ('received-continuation.md','runtime-capture.json','receipt.json','coordination.json','capture.py','assemble.py')],
 'historical_targets_modified': False, 'formal_acceptance': False
})
print(json.dumps({'receipt_sha256':sha(B/'receipt.json'),'content_index_sha256':sha(B/'content-index.json')}))
