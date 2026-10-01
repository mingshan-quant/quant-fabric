"""Record this stopped attempt and update only the existing knowledge reference."""
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3

D = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
A = D / 'approval-20260911-054351'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    raw = (json.dumps(data, ensure_ascii=True, sort_keys=True, indent=2) + '\n').encode()
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    end = json.loads((A / 'launch_end.json').read_text())
    assert end['status'] == 'STOPPED_ON_NATIVE_BLOCK_NO_RETRY'
    assert end['session_id'] == '20260911_134604_e61558'
    assert not Path('/proc/' + str(end['pid'])).exists()
    connection = sqlite3.connect('file:/opt/quant-fabric/09_configs/hermes/state.db?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    rows = [dict(row) for row in connection.execute(
        'SELECT id,role,tool_name,content,tool_calls FROM messages WHERE session_id=? ORDER BY id',
        (end['session_id'],))]
    # This exact session contains only the authored checklist, one readonly
    # manifest request, its blocked response and interruption; no key bodies.
    tools = [row for row in rows if row['role'] == 'tool']
    assert len(tools) == 1 and tools[0]['tool_name'] == 'terminal'
    result = json.loads(tools[0]['content'])
    assert result['status'] == 'blocked' and result['exit_code'] == -1
    assert result.get('output') == ''
    for row in rows:
        row['content_sha256'] = hashlib.sha256((row['content'] or '').encode()).hexdigest()
    save(A / 'native_attempt_evidence.json', {'session_id': end['session_id'], 'messages': rows})
    receipt = {
        'mission': D.name, 'at': datetime.now(timezone.utc).isoformat(),
        'status': end['status'], 'session_id': end['session_id'],
        'owner_attendance_received': True, 'native_tool_approval_received': False,
        'first_command_executed': False, 'independent_acceptance': 'NOT_RUN',
        'canonical_acceptance_receipt': None, 'automatic_retry': False,
        'new_economic_attempts': 0, 'frozen_targets_modified': False,
        'production_service_stopped': False,
        'prompt_surface': 'NATIVE_HERMES_CLI_IN_MAC_SSH_TERMINAL',
        'actual_screen_visibility': 'UNKNOWN_CUA_TERMINAL_ACCESS_DENIED',
        'timeout_root_cause': 'NO_RESPONSE_RECORDED_VISIBILITY_OR_INPUT_CAUSE_UNPROVED',
        'next_action': 'AWAIT_OWNER_PROMPT_VISIBILITY_FEEDBACK_NO_RELAUNCH',
        'files': [{ 'path': name, 'sha256': sha(A / name)} for name in (
            'OWNER_ATTENDANCE.md', 'REVIEW_CHECKLIST.md', 'launch_attended_review.py',
            'launch_started.json', 'native_session_receipt.json', 'launch_end.json',
            'native_attempt_evidence.json')],
        'historical_attempt': {'path': 'approval-20260910-055218/launch_end.json',
            'sha256': sha(D / 'approval-20260910-055218/launch_end.json')},
    }
    save(A / 'outcome_receipt.json', receipt)
    spec = importlib.util.spec_from_file_location('index_writer', D / 'offline-collaboration-20260911/existing_index_writer.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    index = D / 'knowledge/delivery-checkpoint.json'
    with (D / 'knowledge/runtime/delivery-checkpoint.lock').open('a+') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        before = index.read_bytes()
        current = json.loads(before)
        assert current['mission'] == D.name and current['schema'] == 'mission-knowledge-index/v1'
        entries = {entry['role']: entry for entry in current['entries']}
        assert len(entries) == len(current['entries'])
        previous = entries['native_approval']
        assert previous['path'] == 'approval-20260910-055218/launch_end.json'
        assert previous['sha256'] == receipt['historical_attempt']['sha256']
        entries['native_approval'] = {
            'role': 'native_approval', 'path': str((A / 'launch_end.json').relative_to(D)),
            'sha256': sha(A / 'launch_end.json'), 'recorded_at': end['at'],
        }
        for entry in entries.values():
            mod.validate_entry(entry)
        with (A / 'delivery-checkpoint.preimage.json').open('xb') as stream:
            stream.write(before)
        mod.atomic_json(index, {**current, 'entries': list(entries.values())})
        save(A / 'knowledge_index_receipt.json', {
            'before_sha256': hashlib.sha256(before).hexdigest(), 'after_sha256': sha(index),
            'changed_role': 'native_approval', 'canonical_modified': False,
            'historical_record_preserved': True,
        })
    print(json.dumps({'outcome_receipt': str(A / 'outcome_receipt.json'),
                      'sha256': sha(A / 'outcome_receipt.json'), 'status': end['status']}))


if __name__ == '__main__':
    main()
