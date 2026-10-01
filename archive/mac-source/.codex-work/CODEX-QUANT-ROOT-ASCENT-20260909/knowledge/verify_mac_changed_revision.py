#!/usr/bin/env python3
"""Arm before main deploys, then verify changed-note writes by the exact agent.

Never foreground-writes the note and never writes Hub. A still-old remote is
WAITING_FOR_MAIN_DEPLOY, not success. All local evidence stays in knowledge.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

import mac_handoff_pull as pull
from publication_contract import ContractError, MISSION, digest, load_projection, write_json

HERE = Path(__file__).resolve().parent
ARM = pull.STATE_DIR / 'mac-changed-revision-arm.json'
REPORT = pull.STATE_DIR / 'mac-changed-revision-verification.json'
TARGET = 'gui/501/' + pull.LABEL


def now():
    return datetime.now(timezone.utc).isoformat()


def agent_state(timeout=5):
    p = subprocess.run(['/bin/launchctl', 'print', TARGET], capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise ContractError('OWNED_AGENT_NOT_LOADED')
    result = {}
    for line in p.stdout.splitlines():
        key, sep, value = line.strip().partition(' = ')
        if sep and key in {'state', 'runs', 'last exit code', 'pid', 'run interval'} and key not in result:
            result[key] = value
    return result


def expected():
    manifest, docs = load_projection(HERE / 'publication.json')
    if len(docs) != 1 or docs[0]['key'] != 'latest_handoff':
        raise ContractError('EXACT_HANDOFF_REQUIRED')
    return {'revision': manifest['revision'], 'sha256': docs[0]['sha256']}


def arm(retarget=False):
    target = expected()
    note = pull.ENTRY.read_bytes()
    state = pull.state_read(pull.STATE_DIR)
    if state.get('pending_mirror') or digest(note) != state.get('entry_sha256'):
        raise ContractError('UNCLEAN_LOCAL_BASELINE')
    if (state.get('remote_revision') or 0) >= target['revision']:
        raise ContractError('BASELINE_ALREADY_AT_OR_ABOVE_TARGET')
    report = {'mission': MISSION, 'armed_at': now(), 'target': target,
              'baseline_entry_sha256': digest(note), 'baseline_state': state,
              'baseline_mtime_ns': pull.ENTRY.stat().st_mtime_ns, 'agent': agent_state()}
    if ARM.exists():
        old = json.loads(ARM.read_text())
        if retarget and old.get('target') != target:
            if (old.get('mission') != MISSION or old.get('baseline_entry_sha256') != digest(note)
                    or old.get('baseline_state', {}).get('remote_revision') != state.get('remote_revision')
                    or old.get('baseline_state', {}).get('remote_sha256') != state.get('remote_sha256')
                    or target['revision'] <= old.get('target', {}).get('revision', 0)):
                raise ContractError('RETARGET_BASELINE_OR_REVISION_CONFLICT')
            old.update(previous_target=old['target'], target=target, retargeted_at=now())
            write_json(ARM, old)
            return {'status': 'RETARGETED_UNCHANGED_BASELINE', 'target': target}
        if old.get('target') != target or old.get('baseline_entry_sha256') != digest(note):
            raise ContractError('EXISTING_ARM_CONFLICT')
        return {'status': 'ALREADY_ARMED', 'target': target}
    write_json(ARM, report)
    return {'status': 'ARMED_WAITING_FOR_MAIN_DEPLOY', 'target': target}


def kick_and_wait():
    before = agent_state()
    if before.get('state') != 'not running':
        raise ContractError('OWNED_AGENT_BUSY')
    start = time.monotonic()
    deadline = start + 85
    response_timed_out = False
    try:
        p = subprocess.run(['/bin/launchctl', 'kickstart', TARGET], capture_output=True, timeout=5)
    except subprocess.TimeoutExpired:
        # launchd may already have accepted the request. Reconcile, never resubmit.
        response_timed_out = True
    else:
        if p.returncode != 0:
            raise ContractError('OWNED_AGENT_KICKSTART_FAILED')
    for _ in range(43):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        after = agent_state(timeout=min(5, remaining))
        if (after.get('state') == 'not running'
                and int(after.get('runs', '0')) > int(before.get('runs', '0'))):
            return {'before': before, 'after': after, 'elapsed_seconds': round(time.monotonic() - start, 3),
                    'kickstart_response_timed_out': response_timed_out,
                    'reconciled_without_resubmit': response_timed_out}
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(2, remaining))
    raise ContractError('OWNED_AGENT_WAIT_BUDGET_EXCEEDED')


def verify():
    target = expected()
    armed = json.loads(ARM.read_text())
    if armed.get('mission') != MISSION or armed.get('target') != target:
        raise ContractError('ARM_TARGET_CONFLICT')
    remote = pull.ssh_read(armed['baseline_state'].get('remote_sha256'))
    if (remote.get('host_identity_verified') is not True
            or remote.get('sha256') != target['sha256'] or remote.get('revision') != target['revision']):
        result = {'status': 'WAITING_FOR_MAIN_DEPLOY', 'checked_at': now(), 'target': target,
                  'remote_status': remote.get('status'), 'remote_revision': remote.get('revision'),
                  'changed_revision_background_verified': False, 'hub_writes': 0}
        write_json(REPORT, result)
        return result
    before = pull.ENTRY.read_bytes()
    if digest(before) != armed['baseline_entry_sha256']:
        raise ContractError('NOTE_CHANGED_BEFORE_CONTROLLED_BACKGROUND_RUN')
    first = kick_and_wait()
    note = pull.ENTRY.read_bytes()
    receipt = json.loads((pull.STATE_DIR / 'last-run.json').read_text())
    state = pull.state_read(pull.STATE_DIR)
    body = note.split(b'\n\n', 1)[1]
    passed = (first['after'].get('last exit code') == '0' and receipt.get('status') == 'UPDATED'
              and receipt.get('remote_sha256') == target['sha256']
              and receipt.get('remote_revision') == target['revision']
              and digest(body) == target['sha256'] and digest(note) != digest(before)
              and digest(note) == state.get('entry_sha256') and not state.get('pending_mirror'))
    result = {'status': 'CHANGED_WRITE_PASS' if passed else 'CHANGED_WRITE_FAILED', 'checked_at': now(),
              'target': target, 'first_agent_run': first, 'first_receipt': receipt,
              'body_sha256': digest(body), 'entry_sha256': digest(note),
              'changed_revision_background_verified': passed, 'hub_writes': 0}
    if passed:
        stamp = pull.ENTRY.stat().st_mtime_ns
        repeat = kick_and_wait()
        second_receipt = json.loads((pull.STATE_DIR / 'last-run.json').read_text())
        repeat_passed = (repeat['after'].get('last exit code') == '0'
                         and second_receipt.get('status') == 'UNCHANGED'
                         and second_receipt.get('transferred_bytes') == 0
                         and pull.ENTRY.read_bytes() == note and pull.ENTRY.stat().st_mtime_ns == stamp)
        result.update(repeated_agent_run=repeat, repeated_receipt=second_receipt,
                      repeated_noop_verified=repeat_passed,
                      status='PASS' if repeat_passed else 'REPEAT_FAILED')
    write_json(REPORT, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm', action='store_true')
    parser.add_argument('--retarget', action='store_true', help='With --arm, advance only the target while preserving an unchanged baseline')
    args = parser.parse_args()
    if args.retarget and not args.arm:
        parser.error('--retarget requires --arm')
    try:
        result = arm(args.retarget) if args.arm else verify()
    except ContractError as exc:
        result = {'status': str(exc), 'changed_revision_background_verified': False}
        write_json(REPORT, result)
    except Exception:
        result = {'status': 'CHANGED_REVISION_VERIFY_FAILURE_REDACTED', 'changed_revision_background_verified': False}
        write_json(REPORT, result)
    print(json.dumps(result, indent=2))
    return 0 if result['status'] in {'ARMED_WAITING_FOR_MAIN_DEPLOY', 'ALREADY_ARMED', 'RETARGETED_UNCHANGED_BASELINE', 'PASS'} else 3


if __name__ == '__main__':
    raise SystemExit(main())
