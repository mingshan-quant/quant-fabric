"""One attended native review; never supplies stdin or approval to the child."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone

D = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
A = D / 'approval-20260910-055218'
H = Path('/opt/quant-fabric/06_services/hermes/hermes-agent')
DB = Path('/opt/quant-fabric/09_configs/hermes/state.db')
OLD = D / 'continuation-20260910-045339/launch_existing_hermes.py'
OLD_SHA = 'cbf2bbd6b599e72c7f9f46557bf6f9dcb090fa48f1c56300e2ff13ded2df5d8c'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def record(path, data):
    with path.open('x') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())


def blocked(content):
    try:
        d = json.loads(content)
    except (ValueError, TypeError):
        return False
    return isinstance(d, dict) and (d.get('status') == 'blocked' or
                                    str(d.get('error', '')).startswith('BLOCKED:'))


def connection():
    c = sqlite3.connect(DB.as_uri() + '?mode=ro', uri=True, timeout=1)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA query_only=ON')
    return c


def command(provider):
    if not provider or provider.lower() == 'auto':
        raise RuntimeError('EXISTING_EXPLICIT_ROUTE_REQUIRED')
    return [str(H / 'venv/bin/hermes'), '--profile', 'default', 'chat', '--cli',
            '--query-file', str(A / 'REVIEW_CHECKLIST.md'), '--provider', provider,
            '--toolsets', 'terminal', '--max-turns', '16', '--run-budget', '600']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe', action='store_true')
    args = parser.parse_args()
    if socket.gethostname() != 'cloud-hub-01':
        raise RuntimeError('WRONG_HOST')
    guard = D / 'research/deploy_api_pin_guard.py'
    assert sha(guard.read_bytes()) == '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
    sys.path.insert(0, str(guard.parent))
    from deploy_api_pin_guard import host_identity
    host = host_identity()
    assert sha(OLD.read_bytes()) == OLD_SHA
    spec = importlib.util.spec_from_file_location('existing_route_launcher', OLD)
    route = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(route)
    provider = route.existing_route()
    argv = command(provider)
    identity = {'host': host, 'runtime': str(H.resolve()), 'provider': provider,
                'model_override': False, 'config_mutation': False,
                'approval_override': False, 'session_resume': False,
                'native_toolset_for_this_review': 'terminal',
                'auth_state': 'EXISTING_ROUTE_REUSED_LIVE_AUTH_NOT_PROBED',
                'request_sha256': sha((A / 'REVIEW_CHECKLIST.md').read_bytes())}
    if args.probe:
        print(json.dumps(identity))
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise RuntimeError('ATTENDED_TTY_REQUIRED')
    with (A / '.launcher.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (A / 'launch_started.json').exists():
            raise RuntimeError('ATTEMPT_ALREADY_STARTED_NO_AUTOMATIC_RETRY')
        prompt = (A / 'REVIEW_CHECKLIST.md').read_text()
        with connection() as c:
            baseline = c.execute('SELECT coalesce(max(id),0) FROM messages').fetchone()[0]
        record(A / 'launch_started.json', {**identity, 'at': datetime.now(timezone.utc).isoformat(),
                                          'message_watermark': baseline,
                                          'attendance_is_not_tool_approval': True})
        print('Hub cloud-hub-01: native approval remains required. No automatic answers.', flush=True)
        child = subprocess.Popen(argv, cwd='/opt/quant-fabric')
        session = None
        last = baseline
        status = 'RUNNING'
        stop_message = None
        started = time.monotonic()
        try:
            while child.poll() is None:
                time.sleep(.25)
                with connection() as c:
                    if session is None:
                        row = c.execute('SELECT session_id FROM messages WHERE id>? AND role=? AND content=? ORDER BY id LIMIT 1',
                                        (baseline, 'user', prompt)).fetchone()
                        if row:
                            session = row[0]
                            record(A / 'native_session_receipt.json',
                                   {'session_id': session, 'pid': child.pid,
                                    'at': datetime.now(timezone.utc).isoformat(),
                                    'native_request_received': True, 'independent_acceptance': False})
                    rows = [] if session is None else c.execute(
                        'SELECT id,role,tool_name,content FROM messages WHERE session_id=? AND id>? ORDER BY id',
                        (session, last)).fetchall()
                for row in rows:
                    last = max(last, row['id'])
                    if row['role'] == 'tool' and blocked(row['content']):
                        stop_message = {'id': row['id'], 'tool': row['tool_name'],
                                        'content_sha256': sha(row['content'].encode())}
                        status = 'STOPPED_ON_NATIVE_BLOCK_NO_RETRY'
                        break
                if stop_message or time.monotonic() - started > 1200:
                    if not stop_message:
                        status = 'STOPPED_TEMPORARY_SESSION_TIME_BOUND'
                    child.terminate()
                    break
            if status == 'RUNNING':
                status = 'NATIVE_PROCESS_EXITED_NOT_ACCEPTANCE'
        except BaseException:
            status = 'STOPPED_LAUNCHER_OR_OBSERVATION_FAILURE'
            if child.poll() is None:
                child.terminate()
            raise
        finally:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
            record(A / 'launch_end.json', {'session_id': session, 'pid': child.pid, 'status': status,
                                          'blocked_message': stop_message, 'exit_code': child.returncode,
                                          'at': datetime.now(timezone.utc).isoformat(),
                                          'approval_injected': False, 'production_service_stopped': False})
            print('\nTemporary review ended: ' + status + '. No retry has been scheduled.', flush=True)


if __name__ == '__main__':
    main()
