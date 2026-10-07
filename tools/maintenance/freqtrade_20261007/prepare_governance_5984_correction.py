"""Pure, exact-incident correction preparation; NO write/submission entrypoint.

Inputs are UTF-8 bytes of canonical outbox.payload_json, NOT a monitor report
or normalized/reformatted JSON. Only Main's separately reviewed writer may
submit the returned TASK projection through existing v8_submit_command,
holding TASK_CLAIM_LOCK, with guard_precommit as its transactional precondition.
Original results/signatures/costs/history are never rewritten or re-executed.
"""
from datetime import datetime
import hashlib
import json

TASK_ID = 'durable-autonomy-4ccc0487a4c13d18-d6578b46d7774959-governance-local-01'
CLAIM_ID = '99244413f68c41ddb75757054e822652'
GENERATION = '1313bf9e197948229c1c969c82540026'
RESULT_ID = 'result:da426f5dda9a322efed2e4e9e4b59703a6b30af25386cf7c17f7a4dd933ec579'
ACCEPTED_SHA256 = 'bb6d630a7d2331c55344a6e18e05cc6c089b800c0443ea595c19a287d1d57ae6'
CURRENT_SHA256 = '9729e9d5f698bcc286175b029f18f37a5bcd7ce5c837e08433ec0c27c04b44cf'
ACCEPTED_COMMIT = 'f9b8cf2a07da40ccad7e3f5bb1eb337fdf19949c9a8d64b2a659c4a9f5aecaaa'
CURRENT_COMMIT = '7c04b539f4611adf5600628f29afe2ffe4290548b665a87d62a5e053e8cee3ff'
LEDGER = '/opt/quant-fabric/14_ledgers/tasks.jsonl'
COMMAND_ID = 'task_terminal_projection_correction:' + TASK_ID + ':5984:5987'
RELEASE_FIELDS = ('current_task_release_id', 'current_task_release_status',
                  'current_task_cleanup_owner', 'released_at', 'release_reason', 'recovery_evidence')


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def document(raw, expected_hash):
    need(isinstance(raw, bytes) and len(raw) < 65536, 'exact_bounded_utf8_bytes_required')
    need(hashlib.sha256(raw).hexdigest() == expected_hash, 'canonical_original_bytes_mismatch')
    return json.loads(raw)


def originals(accepted_raw, current_raw):
    accepted, current = document(accepted_raw, ACCEPTED_SHA256), document(current_raw, CURRENT_SHA256)
    for value in (accepted, current):
        need(value.get('task_id') == TASK_ID and value.get('claim_id') == CLAIM_ID and
             value.get('worker_generation') == GENERATION, 'fixed_governance_claim_required')
    need(accepted.get('_v8_commit_seq') == 5984 and accepted.get('_v8_commit_sha256') == ACCEPTED_COMMIT
         and accepted.get('result_id') == RESULT_ID and accepted.get('result_status') == 'success'
         and accepted.get('status') == 'completed' and accepted.get('result_fence_status') == 'lease_fence_match'
         and accepted.get('producer_attestation_status') == 'VERIFIED', 'accepted_terminal_proof_required')
    need(current.get('_v8_commit_seq') == 5987 and current.get('_v8_commit_sha256') == CURRENT_COMMIT
         and current.get('status') == 'completed' and not current.get('result_id')
         and not current.get('result_fence_status'), 'exact_unrepaired_current_projection_required')
    return accepted, current


def prepare(accepted_raw, current_raw, *, corrected_at):
    accepted, current = originals(accepted_raw, current_raw)
    timestamp = datetime.fromisoformat(corrected_at)
    need(timestamp.utcoffset() is not None and timestamp >= datetime.fromisoformat(current['timestamp']),
         'explicit_nonretroactive_correction_timestamp_required')
    record = {key: value for key, value in accepted.items() if not key.startswith('_v8_')}
    for key in RELEASE_FIELDS:
        if key in current:
            record[key] = current[key]
    record['timestamp'] = corrected_at
    record['canonical_correction'] = {
        'kind': 'restore_previously_accepted_terminal_projection',
        'accepted_commit_seq': 5984, 'accepted_commit_sha256': ACCEPTED_COMMIT,
        'accepted_projected_utf8_sha256': ACCEPTED_SHA256,
        'superseded_projection_commit_seq': 5987, 'superseded_projected_utf8_sha256': CURRENT_SHA256,
        'retained_history_commit_seqs': [5984, 5985, 5987],
        'result_id': RESULT_ID, 'claim_id': CLAIM_ID, 'worker_generation': GENERATION,
        'new_execution': False, 'new_result_acceptance': False, 'new_attestation': False,
    }
    return {'command_id': COMMAND_ID, 'command_type': 'task_terminal_projection_correction',
            'ledger_path': LEDGER, 'record': record,
            'metadata': {'task_id': TASK_ID, 'source_result_id': RESULT_ID,
                         'source_commit_seq': 5984, 'replaces_latest_projection_seq': 5987}}


def guard_precommit(connection):
    """Read-only SELECTs called INSIDE v8_submit_command's BEGIN IMMEDIATE.

Bounded canonical head search fails closed if the original task is not within
the last 256 task projections after 5987. No hidden full history scan. This
does not acquire flock, call a writer, or recursively enter the kernel.
"""
    row = connection.execute('SELECT payload_json FROM outbox WHERE commit_seq=? AND ordinal=? AND ledger_path=?',
                             (5984, 1, LEDGER)).fetchone()
    need(row is not None, 'accepted_projection_not_found')
    accepted_raw = row[0].encode('utf-8')
    rows = connection.execute('SELECT payload_json FROM outbox WHERE ledger_path=? AND commit_seq>=? '
                              'ORDER BY commit_seq DESC, ordinal DESC LIMIT 256', (LEDGER, 5987)).fetchall()
    for item in rows:
        raw = item[0].encode('utf-8')
        need(len(raw) < 1024 * 1024, 'canonical_head_record_limit')
        if json.loads(raw).get('task_id') == TASK_ID:
            originals(accepted_raw, raw)
            return
    raise ValueError('task_head_not_found_in_bounded_window')
