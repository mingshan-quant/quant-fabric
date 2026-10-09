"""Append recovered native output; never issue a grant or edit the cost journal."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path('/opt/quant-fabric')
STATE = ROOT/'04_reports/governance-receiving-20261009-r1/budget100-20261009'
ATTEMPT = STATE/'governance-repair-02'
TASK = 't_6d3eba11'
FINAL_SHA = 'ea64ea49aa5852b01dc0060fc75b2431a8aafacb1e3ff40639bdc36cfb783b01'
PROOF_SHA = '3c99e6fbcb9884f5d3d2e0abb852e1d51bb77b6f24338572ccc9d150e24dde3d'
RECEIPT_SHA = '9ea2fc613b655ab6d75769eebce8284fd8be0ae30ef4bc670d66fbad604a4d09'
KB_SHA = 'b51a4ea1d2fe614f9c69c79e8c9a5345e711b2f1171916840a4ada5edb106edf'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode()


def read(path, expected=None):
    assert path.resolve() == path and path.is_file() and not path.is_symlink()
    assert path.stat().st_uid == os.getuid() and path.stat().st_nlink == 1
    raw = path.read_bytes()
    assert len(raw) <= 131072
    assert expected is None or digest(raw) == expected
    return raw


def create_or_verify(path, raw):
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        assert read(path) == raw, 'create_only_conflict'
        return False
    with os.fdopen(fd, 'wb') as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    return True


def main():
    proof_path = STATE/'repair02-original-protocol-review.json'
    proof = json.loads(read(proof_path, PROOF_SHA))
    receipt_path = STATE/'repair02-result-receipt.json'
    original_receipt = json.loads(read(receipt_path, RECEIPT_SHA))
    final_raw = read(ATTEMPT/'governance-final-response.private.txt', FINAL_SHA)
    final = json.loads(final_raw)
    assert proof['decoded_terminal_qualified_with_actual_SDK_flags'] is True
    assert proof['provider_content_equals_SDK_final'] is True
    assert proof['provider_content_sha256'] == FINAL_SHA and proof['finish_reasons'] == ['stop']
    assert proof['actual_HTTPX_decoder']['first_finished_input_offset'] == proof['raw_bytes']
    assert proof['actual_HTTPX_decoder']['remaining_after_first_finished'] == 0
    assert proof['Provider_or_SDK_called'] is False and proof['original_files_modified'] is False
    assert original_receipt['sdk']['completed'] is True and original_receipt['sdk']['failed'] is False
    assert original_receipt['sdk']['final_response_sha256'] == FINAL_SHA
    assert original_receipt['provider_body']['sha256'] == proof['raw_sha256']
    read(ATTEMPT/'provider-response.private', proof['raw_sha256'])
    read(ATTEMPT/'execution-native-result.private.json', original_receipt['sdk']['raw_sha256'])
    assert final['schema_version'] == 'qf_budget100_operational_disposition_v1'
    assert final['role'] == 'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR'
    assert final['receiver_task_id'] == TASK and final['verdict'] == 'ADOPT_CURRENT_OWNER_TASK_CAP'
    assert final['owner_source_sha256'] == '96e2f567e331aeaf83fc66bc0be9603a8677e54b4655a0a10a13872bc337ddb2'
    assert final['sop_sha256'] == 'dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9'
    assert all(final[k] is False for k in ('machine_grant_effective', 'acceptance_signed',
                                          'registry_consumed', 'research_dispatched'))
    assert final['proposed_finite_resources']['status'] == 'APPROVE_BOUNDED_RESERVATION_PENDING_QUALIFICATION'
    final_path = STATE/'repair02-hermes-final.json'
    create_or_verify(final_path, final_raw)
    recovery = {
        'schema': 'qf_recovered_native_operational_disposition_v1',
        'native_session_id': '20261009_190000_2e3e3a', 'receiver_task_id': TASK,
        'original_capture_receipt': {'path': str(receipt_path), 'sha256': RECEIPT_SHA},
        'independent_protocol_review': {'path': str(proof_path), 'sha256': PROOF_SHA},
        'final_response': {'path': str(final_path), 'sha256': FINAL_SHA, 'bytes': len(final_raw)},
        'native_protocol_terminal_recovered': True,
        'root_cause': 'Raw Brotli HTTP body was parsed as decoded JSON or SSE',
        'decoding_evidence': 'Installed HTTPX brotlicffi decoder; exact complete frame and SDK final equality',
        'original_response_headers': 'NOT_RECORDED_NOT_RECONSTRUCTED',
        'original_exit2_and_HELD_observation_preserved': True,
        'new_provider_calls': 0, 'cost_journal_modified': False,
        'reserved_risk_retained_micro_cny': 4390912, 'actual_charge_micro_cny': None,
        'grant_effective': False, 'acceptance_signed': False, 'research_dispatched': False,
        'resource_disposition': 'APPROVE_BOUNDED_RESERVATION_PENDING_QUALIFICATION',
        'next_receiver': 'Original finite-allocation binding and affected qualification; Main integration and Cloud source',
    }
    recovery_raw = encoded(recovery)
    recovery_path = STATE/'repair02-protocol-recovery.json'
    create_or_verify(recovery_path, recovery_raw)
    marker = 'RECOVERED_NATIVE_GOVERNANCE_REPAIR02:'+FINAL_SHA
    body = marker+'\n'+json.dumps(recovery, ensure_ascii=False, sort_keys=True)
    install = (ROOT/'06_services/hermes/hermes-agent').resolve()
    assert digest((install/'hermes_cli/kanban_db.py').read_bytes()) == KB_SHA
    os.environ['HERMES_HOME'] = str(ROOT/'09_configs/hermes')
    sys.path.insert(0, str(install))
    from hermes_cli import kanban_db as kb
    db = ROOT/'09_configs/hermes/kanban.db'
    connection = sqlite3.connect(db.as_uri()+'?mode=rw', uri=True, timeout=5, isolation_level=None)
    connection.row_factory = sqlite3.Row
    with kb.write_txn(connection):
        before = dict(connection.execute('SELECT * FROM tasks WHERE id=?', (TASK,)).fetchone())
        rows = connection.execute('SELECT id,body FROM task_comments WHERE task_id=? AND body LIKE ?',
                                  (TASK, marker+'%')).fetchall()
        assert len(rows) <= 1
        if rows:
            assert rows[0]['body'] == body
            cid, created = rows[0]['id'], False
        else:
            cid = kb.add_comment(connection, TASK,
                'Codex onsite collector of actual Hermes operational output, not acceptance signer', body)
            created = True
        after = dict(connection.execute('SELECT * FROM tasks WHERE id=?', (TASK,)).fetchone())
        assert before == after
    assert connection.execute('SELECT body FROM task_comments WHERE id=?', (cid,)).fetchone()['body'] == body
    connection.close()
    result = {'schema': 'qf_native_recovered_disposition_reception_v1',
              'observed_utc': datetime.now(timezone.utc).isoformat(), 'task_id': TASK,
              'comment_id': cid, 'created': created, 'task_claim_and_body_unchanged': True,
              'comment_body_sha256': digest(body.encode()), 'recovery_sha256': digest(recovery_raw),
              'native_final_sha256': FINAL_SHA, 'new_provider_calls': 0,
              'grant_effective': False, 'acceptance_signed': False}
    name = 'repair02-recovered-reception.json' if created else 'repair02-recovered-reception-replay.json'
    target = STATE/name
    if target.exists():
        old = json.loads(read(target))
        assert all(old[k] == v for k, v in result.items() if k != 'observed_utc')
        result = old
    else:
        create_or_verify(target, encoded(result))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
