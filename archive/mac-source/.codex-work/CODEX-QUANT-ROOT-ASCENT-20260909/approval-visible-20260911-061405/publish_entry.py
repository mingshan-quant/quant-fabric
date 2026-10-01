"""Publish one scoped prepared entry through the existing knowledge index."""
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path

D = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
A = D / 'approval-visible-20260911-061405'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def main():
    assert not (A / 'launch_started.json').exists()
    now = datetime.now(timezone.utc).isoformat()
    original = D / 'approval-20260910-055218/launch_attended_review.py'
    assert digest(original) == '69b6bc06069a5b63575d6cafbdd45486d4a36b4cc039c8af3f7985c10d0bee9f'
    previous = json.loads((D / 'approval-20260911-054351/launch_end.json').read_text())
    assert previous['status'] == 'STOPPED_ON_NATIVE_BLOCK_NO_RETRY'
    assert not Path('/proc/' + str(previous['pid'])).exists()
    files = []
    for name in ('launch_attended_review.py', 'Open_Hub_Hermes.command', 'REVIEW_CHECKLIST.md',
                 'OWNER_CORRECTION.md', 'STATUS.md', 'test_visible_entry.py', 'test_result.json'):
        files.append({'path': name, 'sha256': digest(A / name)})
    receipt = {
        'mission': D.name, 'at': now, 'status': 'PREPARED_NOT_LAUNCHED',
        'previous_session': previous['session_id'], 'previous_still_stopped': True,
        'native_approval': 'REQUIRES_OWNER_NOT_FORGED', 'independent_acceptance': 'NOT_RUN',
        'canonical_acceptance_receipt': None, 'new_economic_attempts': 0,
        'guard_unchanged_sha256': digest(original), 'files': files,
        'confirmed_defect': 'TIMED_REVIEW_STARTED_WITHOUT_VISIBLE_READINESS_ACK',
        'display_or_focus_root_cause': 'UNKNOWN_NO_MATCHING_IO_ERROR_IN_BOUNDED_LOGS',
        'owner_report': 'PREVIOUS_NATIVE_PROMPT_NOT_SEEN',
        'local_entry': '/Users/dengmingshan/Desktop/Hub-Hermes-验收入口.command',
        'prompt_received_on_real_screen': False,
        'rollback': 'Remove only the new Desktop symlink and retire this unused entry. Prior frozen targets, stop records, guard and production remain unchanged.',
    }
    save(A / 'entry_receipt.json', receipt)
    save(A / 'coordination.json', {
        'mission': D.name, 'status': 'PREPARED_NATIVE_REVIEW_REQUIRES_HUMAN_INPUT',
        'entry_receipt': str(A / 'entry_receipt.json'), 'sha256': digest(A / 'entry_receipt.json'),
        'native_approval_status': 'PREVIOUS_ATTEMPT_STOPPED_NEW_ENTRY_NOT_LAUNCHED',
        'receiver': 'Owner starts visible native entry; existing independent Hub Hermes reviews separately',
        'acceptance_result': None, 'canonical_acceptance_receipt': None,
        'mature_standard_unchanged': True, 'offline_delta_separate_acceptance': True,
        'new_economic_attempts': 0, 'new_scheduler': False,
        'next_action': 'OPEN_DESKTOP_ENTRY_WHEN_READY_THEN_NATIVE_APPROVE_ONCE',
        'prior_coordination': 'knowledge-closure-20260911-offline/coordination.json',
    })
    spec = importlib.util.spec_from_file_location('index_writer', D / 'offline-collaboration-20260911/existing_index_writer.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    index = D / 'knowledge/delivery-checkpoint.json'
    with (D / 'knowledge/runtime/delivery-checkpoint.lock').open('a+') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        before = index.read_bytes()
        current = json.loads(before)
        assert current['mission'] == D.name and current['schema'] == 'mission-knowledge-index/v1'
        entries = {row['role']: row for row in current['entries']}
        assert len(entries) == len(current['entries'])
        assert entries['coordination']['path'] == 'knowledge-closure-20260911-offline/coordination.json'
        for role, name in (('coordination', 'coordination.json'), ('source_record', 'entry_receipt.json')):
            entries[role] = {'role': role, 'path': str((A / name).relative_to(D)),
                             'sha256': digest(A / name), 'recorded_at': now}
        for row in entries.values():
            mod.validate_entry(row)
        with (A / 'delivery-checkpoint.preimage.json').open('xb') as stream:
            stream.write(before)
        mod.atomic_json(index, {**current, 'entries': list(entries.values())})
        save(A / 'index_receipt.json', {'at': now, 'before_sha256': hashlib.sha256(before).hexdigest(),
             'after_sha256': digest(index), 'native_approval_stop_reference_preserved': True,
             'canonical_modified': False})
    print(json.dumps({'entry_receipt': str(A / 'entry_receipt.json'),
                      'sha256': digest(A / 'entry_receipt.json'), 'status': receipt['status']}))


if __name__ == '__main__':
    main()
