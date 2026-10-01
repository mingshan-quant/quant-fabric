"""Single-attempt successor. Native policy unchanged; observations never grant Acceptance."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone

from outcome import classify_tool_result, InvalidObservation

D = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
A = D / 'approval-attended-20260911-1107'
H = Path('/opt/quant-fabric/06_services/hermes/hermes-agent')
DB = Path('/opt/quant-fabric/09_configs/hermes/state.db')
OLD = D / 'continuation-20260910-045339/launch_existing_hermes.py'
SCANNER = Path('/opt/quant-fabric/09_configs/hermes/bin/tirith')
SCANNER_SHA = '238184331e951c393c43d764bd6813aa46541bdf2a2d54f607a128d9c912d7d9'
sha = lambda data: hashlib.sha256(data).hexdigest()


def record(path, data):
    with path.open('x') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write('\n'); f.flush(); os.fsync(f.fileno())


def scanner_preflight():
    if sha(SCANNER.read_bytes()) != SCANNER_SHA:
        raise RuntimeError('SCANNER_IDENTITY_CHANGED_REASSESS_NO_RETRY')
    r = subprocess.run([str(SCANNER), '--version'], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=8)
    if r.returncode != 0 or r.stdout.strip() != 'tirith 0.4.1':
        raise RuntimeError('SCANNER_OPERATIONAL_FAILURE_NOT_THREAT_OR_APPROVAL')
    return {'sha256': SCANNER_SHA, 'version': r.stdout.strip()}


def connect():
    c = sqlite3.connect(DB.as_uri() + '?mode=ro', uri=True, timeout=2)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA query_only=ON')
    return c


def snapshot(baseline, prompt):
    with connect() as c:
        sessions = c.execute('SELECT DISTINCT session_id FROM messages WHERE id>? AND role=? AND content=?',
                             (baseline, 'user', prompt)).fetchall()
        if len(sessions) > 1:
            raise RuntimeError('REQUEST_SESSION_AMBIGUITY')
        session = sessions[0][0] if sessions else None
        rows = [] if session is None else c.execute(
            'SELECT id,role,tool_name,content FROM messages WHERE session_id=? AND id>? ORDER BY id',
            (session, baseline)).fetchall()
    return session, [dict(r) for r in rows]


def classify(rows, child_code, stopped=None):
    states = []
    for row in rows:
        if row['role'] != 'tool':
            continue
        try:
            state = classify_tool_result(row['content'])
        except InvalidObservation:
            state = 'TOOL_RESULT_UNKNOWN'
        states.append({'message_id': row['id'], 'tool': row['tool_name'], 'state': state,
                       'content_sha256': sha(row['content'].encode())})
    for s in states:
        if s['state'] in ('NATIVE_TIMEOUT', 'NATIVE_DENIED', 'NATIVE_BLOCKED'):
            return s['state'], 124 if s['state'] == 'NATIVE_TIMEOUT' else 77, states
    if stopped:
        return stopped, 70, states
    if child_code not in (None, 0) or any(s['state'] in ('TOOL_FAILED', 'TOOL_RESULT_UNKNOWN') for s in states):
        return 'EXECUTION_FAILURE_NOT_ACCEPTANCE', 70, states
    # Only the existing independent registry can establish formal consumption.
    # A successful process, model PASS, or locally generated hash is not that receipt.
    return 'PROCESS_ENDED_RECEIPT_RECONCILIATION_REQUIRED', 65, states


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--machine-review', action='store_true',
                        help='Native oneshot, existing default DENY on protected actions; never a fallback after a block.')
    args = parser.parse_args()
    guard = D / 'research/deploy_api_pin_guard.py'
    assert sha(guard.read_bytes()) == '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
    sys.path.insert(0, str(guard.parent))
    from deploy_api_pin_guard import host_identity
    host = host_identity()
    scanner = scanner_preflight()
    assert sha(OLD.read_bytes()) == 'cbf2bbd6b599e72c7f9f46557bf6f9dcb090fa48f1c56300e2ff13ded2df5d8c'
    spec = importlib.util.spec_from_file_location('existing_route', OLD)
    route = importlib.util.module_from_spec(spec); spec.loader.exec_module(route)
    provider = route.existing_route()
    if not provider or provider.lower() == 'auto':
        raise RuntimeError('EXPLICIT_EXISTING_ROUTE_REQUIRED')
    prompt = (A / 'REVIEW_REQUEST_R1.md').read_text()
    identity = {'host': host, 'runtime': str(H.resolve()), 'provider': provider,
                'request_sha256': sha(prompt.encode()), 'launcher_sha256': sha(Path(__file__).read_bytes()),
                'scanner': scanner, 'approval_override': False, 'session_resume': False,
                'mode': 'NATIVE_ONESHOT_DEFAULT_DENY' if args.machine_review else 'ATTENDED_NATIVE_TTY',
                'config_mutation': False, 'stdin_approval_injection': False}
    if args.probe:
        print(json.dumps(identity)); return 0
    if not args.machine_review and not (sys.stdin.isatty() and sys.stdout.isatty()):
        print('TTY_UNAVAILABLE: no review started; no approval granted.'); return 66
    with (A / '.launcher.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (A / 'launch_started.json').exists():
            print('ATTEMPT_ALREADY_STARTED: reconcile existing result; no retry.'); return 73
        with connect() as c:
            baseline = c.execute('SELECT coalesce(max(id),0) FROM messages').fetchone()[0]
        record(A / 'launch_started.json', {**identity, 'at': datetime.now(timezone.utc).isoformat(),
                                          'message_watermark': baseline, 'attendance_is_not_approval': True})
        argv = [str(H / 'venv/bin/hermes'), '--profile', 'default', 'chat', '--cli',
                '--query-file', str(A / 'REVIEW_REQUEST_R1.md'), '--provider', provider,
                '--toolsets', 'terminal', '--max-turns', '16', '--run-budget', '600']
        if args.machine_review:
            argv += ['--oneshot']
        child = None; stopped = None; session = None; rows = []
        started = time.monotonic()
        try:
            child = subprocess.Popen(argv, cwd='/opt/quant-fabric',
                stdin=subprocess.DEVNULL if args.machine_review else None)
            while child.poll() is None:
                time.sleep(.25)
                session, rows = snapshot(baseline, prompt)
                state, _, _ = classify(rows, None)
                if state.startswith('NATIVE_') or time.monotonic() - started > 900:
                    stopped = state if state.startswith('NATIVE_') else 'BOUNDED_REVIEW_TIMEOUT'
                    child.terminate(); break
        except (Exception, KeyboardInterrupt) as error:
            stopped = 'OBSERVATION_OR_LAUNCH_FAILURE:' + type(error).__name__
        finally:
            if child is not None:
                if stopped and child.poll() is None:
                    child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill(); child.wait(timeout=5)
            # Final drain fixes the fast-exit blind spot in the original wrapper.
            try:
                session, rows = snapshot(baseline, prompt)
            except Exception:
                stopped = 'FINAL_OBSERVATION_FAILED'
            native_code = child.returncode if child is not None else None
            state, code, tools = classify(rows, native_code, stopped)
            record(A / 'launch_end.json', {**identity, 'at': datetime.now(timezone.utc).isoformat(),
                'session_id': session, 'pid': child.pid if child else None,
                'status': state, 'native_process_exit_code': native_code, 'launcher_exit_code': code,
                'tool_results': tools, 'raw_messages_sha256': sha(json.dumps(rows, sort_keys=True).encode()),
                'message_ids': [r['id'] for r in rows], 'automatic_retry': False,
                'independent_verdict': 'REQUIRES_QUALIFIED_RECEIPT', 'canonical_consumption': 'NOT_ASSERTED'})
            print('\nREVIEW STATUS: ' + state + '; formal Acceptance must be read from its own bound receipt.', flush=True)
        return code


if __name__ == '__main__':
    raise SystemExit(main())
