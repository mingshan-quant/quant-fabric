"""Main-owned HTTP diagnostic transition; exact 269d API rollback, no task writer."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import fcntl
import json
import os
from pathlib import Path
import socket
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from urllib.error import HTTPError

ROOT = Path('/opt/quant-fabric')
D = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/transport-health-candidate'
LIVE = ROOT / '06_services/cloud-hub-api/main.py'
BASE = '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'
CANDIDATE = 'f91c7403442b8e071b1723b77cde010ee6dbd94d276f917d37710c179ed07e53'
PROOF = '440acd99ea35810fa7e19e785b0f212f434c3d723b5e5061255a21e7588d8d2c'
POINTER = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
UNITS = ('cloud-hub-api.service', 'cloud-hub-api-tls.service')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def frozen(path, raw):
    with path.open('xb') as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    sync_dir(path.parent)
    return sha(raw)


def record(path, value):
    return frozen(path, (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n').encode())


def metadata(path):
    st = path.stat()
    return dict(mode=stat.S_IMODE(st.st_mode), uid=st.st_uid, gid=st.st_gid,
                xattrs={key:os.getxattr(path, key).hex() for key in os.listxattr(path)})


def install(path, raw, info, expected_sha256=None):
    fd, temporary = tempfile.mkstemp(prefix='.backoff-switch-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(raw)
            handle.flush()
            os.fchmod(handle.fileno(), info['mode'])
            os.fchown(handle.fileno(), info['uid'], info['gid'])
            os.fsync(handle.fileno())
        for key, value in info['xattrs'].items():
            os.setxattr(temporary, key, bytes.fromhex(value))
        if expected_sha256 is not None:
            require(not path.is_symlink() and sha(path.read_bytes()) == expected_sha256,
                    'install_foreign_source_conflict')
        os.replace(temporary, path)
        sync_dir(path.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def host_identity():
    require(socket.gethostname() == 'cloud-hub-01', 'wrong_hostname')
    out = {}
    for field, wanted in (('instance-id', 'i-j6c5p1lit9c8w4oq4wlr'),
                          ('region-id', 'cn-hongkong'), ('eipv4', '47.239.19.85')):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + field, timeout=3) as response:
            actual = response.read(256).decode().strip()
        require(actual == wanted, 'wrong_host:' + field)
        out[field] = actual
    require(sha((ROOT / '00_root_seed/current_root_package.json').read_bytes()) == POINTER,
            'root_pointer_changed')
    return out


def services(require_active=True):
    out = {}
    for unit in UNITS:
        result = subprocess.run(['systemctl', 'show', unit, '--no-pager', '-p', 'MainPID',
                                 '-p', 'ActiveState', '-p', 'ExecMainStartTimestamp', '-p', 'NRestarts'],
                                capture_output=True, text=True, timeout=15, check=True)
        out[unit] = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
        if require_active:
            require(out[unit]['ActiveState'] == 'active' and int(out[unit]['MainPID']) > 0,
                    'inactive_api:' + unit)
    return out


def health(deadline=None):
    import ssl
    results = []
    ca = ROOT / '09_configs/cloud-hub-api/tls/worker-ca.pem'
    for url in ('http://127.0.0.1:18081/health', 'https://47.239.19.85:18080/health'):
        context = ssl.create_default_context(cafile=str(ca)) if url.startswith('https:') else None
        started = time.monotonic()
        remaining = 12 if deadline is None else min(12, deadline - started)
        require(remaining > 0, 'health_deadline_exhausted')
        with urllib.request.urlopen(url, context=context, timeout=remaining) as response:
            body = response.read(65537)
            require(response.status == 200 and len(body) <= 65536, 'health_response')
        require(deadline is None or time.monotonic() <= deadline, 'health_deadline_exhausted')
        parsed = json.loads(body)
        require(isinstance(parsed, dict) and parsed.get('status') in ('ok', 'healthy'), 'health_status')
        results.append(dict(url=url, status=parsed['status'], bytes=len(body), sha256=sha(body),
                            elapsed_seconds=round(time.monotonic()-started, 3)))
    return results


def restart():
    subprocess.run(['systemctl', 'restart', *UNITS], capture_output=True, timeout=120, check=True)


class HealthBudgetExpired(TimeoutError):
    """A health phase exhausted its wall-clock budget, including body reads."""


@contextmanager
def hard_health_budget(seconds):
    require(0 < seconds <= 30, 'invalid_health_budget')
    require(signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0), 'existing_alarm_timer')
    previous = signal.getsignal(signal.SIGALRM)

    def expired(signum, frame):
        raise HealthBudgetExpired('health_wall_clock_budget_exhausted')

    signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def ready_health():
    deadline = time.monotonic() + 30
    with hard_health_budget(30):
        while True:
            try:
                return health(deadline=deadline)
            except Exception as exc:
                if isinstance(exc, HealthBudgetExpired):
                    raise
                if isinstance(exc, HTTPError) and 400 <= exc.code < 500:
                    raise  # A denied request is not a startup-readiness retry.
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                time.sleep(min(1, remaining))


def interrupted(signum, frame):
    raise KeyboardInterrupt('deployment_interrupted')


@contextmanager
def deployment_lock():
    # One deployment owner; advisory locking does not constrain an unrelated root writer.
    with (LIVE.parent / '.api-deployment.lock').open('a+b') as handle:
        os.fchmod(handle.fileno(), 0o600)
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main():
    if '--apply' not in sys.argv[1:]:
        execute()
        return
    host_identity()
    with deployment_lock():
        execute()


def execute():
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--candidate-sha256', required=True)
    parser.add_argument('--proof', type=Path, required=True)
    parser.add_argument('--proof-sha256', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    require(args.candidate_sha256 == CANDIDATE and args.proof_sha256 == PROOF, 'frozen_delivery_CAS')
    require(args.candidate.resolve().is_relative_to(D) and args.proof.resolve().is_relative_to(D), 'stage_scope')
    require(not LIVE.is_symlink() and not args.candidate.is_symlink(), 'unexpected_symlink')
    identity = host_identity()
    old, new = LIVE.read_bytes(), args.candidate.read_bytes()
    require(sha(old) == BASE and sha(new) == args.candidate_sha256, 'source_CAS')
    proof_bytes = args.proof.read_bytes()
    require(sha(proof_bytes) == args.proof_sha256, 'proof_CAS')
    compile(old, str(LIVE), 'exec')
    compile(new, str(args.candidate), 'exec')
    before, smoke = services(), ready_health()
    if not args.apply:
        print(json.dumps(dict(status='PREVIEW_ONLY', target=identity, before=before, health=smoke,
                              old_sha256=BASE, candidate_sha256=sha(new))))
        return
    operation = D / ('api-backoff-transition-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    operation.mkdir(mode=0o700)
    info = metadata(LIVE)
    frozen(operation / 'main.preimage.py', old)
    frozen(operation / 'main.candidate.py', new)
    record(operation / 'PREIMAGE.json', dict(target=identity, metadata=info, before=before, health=smoke,
                                            original_sha256=BASE, candidate_sha256=sha(new),
                                            proof_path=str(args.proof), proof_sha256=sha(proof_bytes)))
    # Exercise the same filesystem restore operation before touching production.
    fixture = operation / 'isolated-restore.py'
    install(fixture, new, info)
    install(fixture, old, info)
    require(fixture.read_bytes() == old and metadata(fixture) == info, 'isolated_restore_failed')
    receipt = dict(operation=str(operation), formal_acceptance=False, no_worker_package_change=True,
                   no_direct_claim_or_economic_admission_call=True, no_lease_token_recovery=True,
                   original_sha256=BASE, candidate_sha256=sha(new), before=before,
                   isolated_file_restore='PASS', behavior_proof_path=str(args.proof),
                   behavior_proof_sha256=sha(proof_bytes))
    changed = False
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        require(host_identity() == identity and sha(LIVE.read_bytes()) == BASE and metadata(LIVE) == info,
                'pre_switch_CAS')
        record(operation / 'SWITCH_INTENT.json', dict(at=datetime.now(timezone.utc).isoformat()))
        changed = True
        install(LIVE, new, info, expected_sha256=BASE)
        restart()
        after = services()
        require(all(after[u]['MainPID'] != before[u]['MainPID'] for u in UNITS), 'loaded_identity_unchanged')
        require(sha(LIVE.read_bytes()) == sha(new), 'post_switch_source_CAS')
        receipt.update(status='DEPLOYED_BUILDER_SMOKE_ONLY', after=after, health=ready_health(),
                       finished_at=datetime.now(timezone.utc).isoformat())
        require(sha((ROOT / '00_root_seed/current_root_package.json').read_bytes()) == POINTER, 'root_pointer_changed')
        receipt['root_pointer_unchanged'] = True
        digest = record(operation / 'RECEIPT.json', receipt)
        print(json.dumps(dict(receipt=receipt, receipt_sha256=digest)))
    except BaseException as exc:
        receipt['error_type'] = type(exc).__name__
        receipt['status'] = 'ABORTED_BEFORE_SWITCH'
        if changed:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                require(sha(LIVE.read_bytes()) in (BASE, sha(new)), 'rollback_foreign_source_conflict')
                failed_services = services(require_active=False)
                previous = sha(LIVE.read_bytes())
                require(previous in (BASE, sha(new)), 'rollback_foreign_source_conflict')
                install(LIVE, old, info, expected_sha256=previous)
                restart()
                restored_services = services()
                require(all(restored_services[u]['MainPID'] != failed_services[u]['MainPID'] for u in UNITS),
                        'restored_loaded_identity_unchanged')
                receipt.update(status='ROLLED_BACK', restored_services=restored_services, restored_health=ready_health())
                require(sha(LIVE.read_bytes()) == BASE and metadata(LIVE) == info, 'restore_identity')
                require(sha((ROOT / '00_root_seed/current_root_package.json').read_bytes()) == POINTER, 'root_pointer_changed')
                receipt['root_pointer_unchanged'] = True
            except BaseException as restore_error:
                receipt.update(status='ROLLBACK_INCOMPLETE', restore_error_type=type(restore_error).__name__)
        record(operation / 'FAILURE.json', receipt)
        print(json.dumps(receipt))
        raise


if __name__ == '__main__':
    main()
