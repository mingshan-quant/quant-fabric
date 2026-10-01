#!/usr/bin/env python3
"""Main-only mux deployment. Default check; no automatic SSH or other API calls.

Normal apply restarts ONLY the mux once. Failure after mutation restores the
exact preimage, restarts ONLY the mux, and repeats the same full TLS smoke.
SIGINT/SIGTERM trigger rollback; SIGKILL/host loss cannot. Never blindly rerun
an incomplete transaction. This does not establish/fix the original read timeout.
"""
import argparse
import asyncio
import base64
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import time
import types

HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
TARGET = ROOT / '06_services/cloud-hub-api/worker_transport_mux.py'
UNIT = 'cloud-hub-worker-transport-mux.service'
UNIT_PATH = Path('/etc/systemd/system') / UNIT
BASE = '290d41cc4df55938993d487e9715a04de53cc8817e21b7a81d79954070a42d55'
NEW = 'e8b79a1156fe8ba66f8881ff8179d3a8778b0b471861e278f397a9025324c7ce'
UNIT_SHA = '2e75a9427734f6583ee40f28799cfbb1b9fa849c4ee5b32470bda415ca5c3611'
COLLECT_SHA = 'e1badc93f3a5b0c65b855482a29db84d9e30d951d38dc52ddfd10e52f92e6247'
HOST = {'hostname': 'cloud-hub-01', 'instance_id': 'i-j6c5p1lit9c8w4oq4wlr',
        'region': 'cn-hongkong', 'public_ip': '47.239.19.85',
        'machine_id_sha256': 'c930c5a4471d1e431db93f42329a721bf57c321b58d94e4efda13685d6d652dd'}
MANIFEST = ROOT / '11_packages/local-worker-client_windows_v1_manifest.json'
MANIFEST_SHA = 'f413b29902750d8393b5eeb7aa14f7df18ad8c7fa1e08bd278b33e9f1c87c7db'
MANIFEST_BYTES = 71524
CA = ROOT / '09_configs/cloud-hub-api/tls/worker-ca.pem'
CA_SHA = 'a2505b71aac3eaf562e59c25b208ea0df7927f83286ec6257d8852f096803c11'
META_KEYS = ('mode', 'uid', 'gid', 'mtime_ns', 'atime_ns', 'xattrs')
SMOKE_SECONDS = 15


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True) + '\n').encode()


def plain(path):
    path = Path(path).absolute()
    require(all(not p.is_symlink() for p in (path, *path.parents)), 'symlink path refused')
    return path


def bounded(path, limit=128 * 1024):
    path = plain(path)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    flags |= getattr(os, 'O_NOATIME', 0) if os.geteuid() == 0 else 0
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit,
                'bounded regular single-link file required: ' + str(path))
        with os.fdopen(os.dup(fd), 'rb') as handle:
            raw = handle.read(limit + 1)
        require(len(raw) == info.st_size and len(raw) <= limit, 'read size changed')
        return raw, info
    finally:
        os.close(fd)


def attrs(path):
    # Linux uses stdlib directly. Darwin fallback permits real local metadata tests.
    if hasattr(os, 'listxattr'):
        return {k: base64.b64encode(os.getxattr(path, k)).decode() for k in os.listxattr(path)}
    require(sys.platform == 'darwin', 'xattr API unavailable')
    keys = subprocess.check_output(['/usr/bin/xattr', str(path)], text=True).splitlines()
    return {k: base64.b64encode(bytes.fromhex(subprocess.check_output(
        ['/usr/bin/xattr', '-px', k, str(path)], text=True))).decode() for k in keys}


def snapshot(path, expected):
    raw, info = bounded(path)
    require(digest(raw) == expected, 'CAS hash mismatch: ' + str(path))
    meta = {'sha256': expected, 'size': len(raw), 'mode': stat.S_IMODE(info.st_mode),
            'uid': info.st_uid, 'gid': info.st_gid, 'mtime_ns': info.st_mtime_ns,
            'atime_ns': info.st_atime_ns, 'xattrs': attrs(path)}
    require(len(encoded(meta)) < 16384, 'metadata limit')
    return raw, meta


def metadata(path, saved):
    current = path.stat()
    if (current.st_uid, current.st_gid) != (saved['uid'], saved['gid']):
        os.chown(path, saved['uid'], saved['gid'])
    os.chmod(path, saved['mode'])
    for key in attrs(path):
        if key not in saved['xattrs']:
            if hasattr(os, 'removexattr'):
                os.removexattr(path, key)
            else:
                subprocess.run(['/usr/bin/xattr', '-d', key, str(path)], check=True, capture_output=True)
    for key, value in saved['xattrs'].items():
        raw = base64.b64decode(value)
        if hasattr(os, 'setxattr'):
            os.setxattr(path, key, raw)
        else:
            subprocess.run(['/usr/bin/xattr', '-wx', key, raw.hex(), str(path)], check=True, capture_output=True)
    os.utime(path, ns=(saved['atime_ns'], saved['mtime_ns']))


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def exclusive(path, raw):
    with path.open('xb') as handle:
        os.chmod(path, 0o600)
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    sync_dir(path.parent)


def atomic(path, raw, saved):
    path = plain(path)
    fd, name = tempfile.mkstemp(prefix='.mux-transaction-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(raw)
            handle.flush()
            metadata(temporary, saved)
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        sync_dir(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def restored(path, saved):
    _, actual = snapshot(path, BASE)
    for key in META_KEYS:
        require(actual[key] == saved[key], 'restoration metadata mismatch: ' + key)


def host_identity():
    # Cached local ECS identity only: no metadata-token PUT or other API request.
    cached = json.loads(Path('/run/cloud-init/instance-data.json').read_bytes())['ds']['meta-data']
    found = {'hostname': os.uname().nodename, 'instance_id': cached['instance-id'],
             'region': cached['region-id'], 'public_ip': cached['eipv4'],
             'machine_id_sha256': digest(Path('/etc/machine-id').read_bytes())}
    require(found == HOST, 'Hub identity mismatch')
    require(Path('/var/lib/cloud/data/instance-id').read_text().strip() == HOST['instance_id'], 'instance-ID disagreement')
    node = json.loads((ROOT / '01_registry/nodes/cloud-hub-01.json').read_bytes())
    require(node['node_id'] == HOST['hostname'] and node['public_ip'] == HOST['public_ip'], 'node identity disagreement')
    return found


def unit_state():
    require(digest(bounded(UNIT_PATH)[0]) == UNIT_SHA, 'mux unit CAS mismatch')
    fields = ('Id', 'MainPID', 'ActiveState', 'SubState', 'FragmentPath', 'DropInPaths',
              'Environment', 'EnvironmentFiles', 'InvocationID')
    result = subprocess.run(['systemctl', 'show', UNIT, '--no-pager',
                             *['--property=' + k for k in fields]], capture_output=True, text=True, timeout=10, check=True)
    state = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    require(state.get('Id') == UNIT and state.get('FragmentPath') == str(UNIT_PATH), 'wrong effective unit')
    require(not any(state.get(k) for k in ('DropInPaths', 'Environment', 'EnvironmentFiles')), 'unit overrides require review')
    require(state.get('ActiveState') == 'active' and state.get('SubState') == 'running', 'mux not running')
    require(int(state.get('MainPID', 0)) > 0, 'mux PID absent')
    # Inspect only transport overrides; never retain or print the environment.
    env = Path('/proc') / state['MainPID'] / 'environ'
    overrides = [v for v in env.read_bytes().split(b'\0') if v.startswith(b'QF_WORKER_')]
    require(not overrides, 'mux runtime transport overrides require review')
    return {k: state[k] for k in ('Id', 'MainPID', 'ActiveState', 'SubState', 'InvocationID')}


def module(path, expected):
    raw, _ = bounded(path)
    require(digest(raw) == expected, 'probe/source dependency changed: ' + str(path))
    result = types.ModuleType('isolated_' + path.stem)
    result.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), result.__dict__)
    return result


def full_probe(port=18080, host='47.239.19.85', tls=True):
    require(host in ('47.239.19.85', '127.0.0.1') and 0 < port < 65536, 'probe destination refused')
    raw, _ = bounded(MANIFEST)
    require(len(raw) == MANIFEST_BYTES and digest(raw) == MANIFEST_SHA, 'frozen 106 manifest drift')
    collector = module(HERE / 'collect.py', COLLECT_SHA)
    ca = bounded(CA)[0]
    require(digest(ca) == CA_SHA, 'public CA pin drift')
    result = collector.probe(host, port, tls, ca.decode(), connection='close')
    require(not result.get('error'), 'TLS/HTTP full-byte probe failed: ' + str(result.get('error')))
    require(len(result['reads']) == 1, 'probe response missing')
    read = result['reads'][0]
    require(read.get('status') == 200 and read.get('body_bytes') == MANIFEST_BYTES and
            read.get('body_sha256') == MANIFEST_SHA and read.get('length_matches') is True and
            read.get('header_hash_matches') is True and read.get('chunked') is False,
            'manifest body/framing identity mismatch; no legacy-body fallback')
    return result


async def isolated_protocol(path, expected):
    mux = module(path, expected)
    tasks = set()
    async def serve(reader, writer):
        tasks.add(asyncio.current_task())
        try:
            await mux.handle_client(reader, writer)
        finally:
            tasks.discard(asyncio.current_task())
    server = await asyncio.start_server(serve, '127.0.0.1', 0)
    port = server.sockets[0].getsockname()[1]
    try:
        tls = await asyncio.to_thread(full_probe, port, '127.0.0.1', True)
        http = await asyncio.to_thread(full_probe, port, '127.0.0.1', False)
        return {'source_sha256': expected, 'tls': tls, 'http': http, 'temporary_listener': True}
    finally:
        server.close()
        await server.wait_closed()
        for task in list(tasks):
            task.cancel()
        await asyncio.gather(*list(tasks), return_exceptions=True)


def child_probe(source=None, expected=None):
    args = ['--isolated-probe', str(source), expected] if source else ['--public-probe']
    result = subprocess.run([sys.executable, '-I', '-B', str(HERE / 'deploy.py'), *args],
        capture_output=True, text=True, timeout=SMOKE_SECONDS,
        env={'PATH': os.defpath, 'PYTHONDONTWRITEBYTECODE': '1'}, cwd=HERE)
    require(result.returncode == 0, 'bounded probe process failed: ' + result.stderr[-2000:])
    return json.loads(result.stdout)


def restart_mux():
    # Existing unit has 90s start/stop limits. Normal completion is immediate;
    # 200s bounds their combined worst-case wait, without changing configuration.
    subprocess.run(['systemctl', 'restart', UNIT], capture_output=True, text=True, timeout=200, check=True)
    return unit_state()


class TransactionFailed(RuntimeError):
    def __init__(self, report):
        self.report = report
        super().__init__(json.dumps(report, sort_keys=True))


@contextmanager
def rollback_signals():
    saved = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        for s in saved:
            signal.signal(s, signal.SIG_IGN)
        yield
    finally:
        for s, handler in saved.items():
            signal.signal(s, handler)


def transact(target, candidate, stage, *, identity=host_identity, state=unit_state,
             protocol=child_probe, restart=restart_mux, checkpoint=lambda event: None):
    """Only the CLI selects the real target/unit; injection is for local tests."""
    target, candidate, stage = map(plain, (target, candidate, stage))
    require(stage.is_dir() and stage.stat().st_dev == target.stat().st_dev, 'stage must exist on target filesystem')
    require(not ({'03_evidence', '14_ledgers', '09_configs'} & set(stage.parts)) and
            not (stage == target.parent or target.parent in stage.parents), 'unsafe receipt directory')
    before, meta = snapshot(target, BASE)
    after, _ = snapshot(candidate, NEW)
    require(os.statvfs(stage).f_bavail * os.statvfs(stage).f_frsize >= 1024 * 1024, 'need 1 MiB staging allowance')
    report = {'host': identity(), 'before_unit': state(), 'base_sha256': BASE, 'new_sha256': NEW,
              'manifest_sha256': MANIFEST_SHA, 'manifest_bytes': MANIFEST_BYTES,
              'original_read_timeout_fixed': False, 'formal_acceptance': False,
              'restoration': 'bytes/mode/uid/gid/xattrs/atime/mtime; inode/ctime necessarily differ',
              'interruption': 'SIGINT/SIGTERM roll back; SIGKILL/host loss require Main review of durable events'}
    archive = Path(tempfile.mkdtemp(prefix='mux-preimage-', dir=stage))
    report['preimage'] = str(archive)
    sync_dir(stage)
    def event(name, **details):
        value = {'event': name, 'unix_time': time.time(), **details}
        with (archive / 'events.jsonl').open('ab') as handle:
            handle.write(encoded(value))
            handle.flush()
            os.fsync(handle.fileno())
        sync_dir(archive)
        checkpoint(name)
    exclusive(archive / 'worker_transport_mux.py', before)
    exclusive(archive / 'metadata.json', encoded(meta))
    snapshot(archive / 'worker_transport_mux.py', BASE)
    event('COMPLETE_PREIMAGE', source_sha256=BASE, metadata_sha256=digest(encoded(meta)))
    mutation_started = False
    try:
        # Exercise the actual restore routine BEFORE touching the live pathname.
        trial = archive / 'isolated-restore.py'
        atomic(trial, after, meta)
        atomic(trial, before, meta)
        restored(trial, meta)
        report['isolated_restored_old_protocol'] = protocol(trial, BASE)
        report['isolated_candidate_protocol'] = protocol(candidate, NEW)
        report['public_before'] = protocol()
        event('ALL_PRECHECKS_PASS', old_restore_protocol=True, candidate_protocol=True, public_tls=True)
        require(identity() == report['host'], 'host changed before mutation')
        require(state() == report['before_unit'], 'unit changed before mutation')
        current, current_meta = snapshot(target, BASE)
        require(current == before and all(current_meta[k] == meta[k] for k in META_KEYS if k != 'atime_ns'), 'preimage CAS metadata drift')
        snapshot(candidate, NEW)
        event('SOURCE_SWITCH_INTENT')
        mutation_started = True  # Set before rename so an interruption cannot skip restoration.
        atomic(target, after, meta)
        snapshot(target, NEW)
        event('CANDIDATE_SOURCE_DURABLE')
        event('MUX_RESTART_INTENT', unit=UNIT)
        report['after_unit'] = restart()
        require(report['after_unit']['InvocationID'] != report['before_unit']['InvocationID'], 'mux was not restarted')
        event('MUX_RESTART_COMPLETE', state=report['after_unit'])
        report['public_after'] = protocol()
        snapshot(target, NEW)
        report['status'] = 'DEPLOYED'
        event('DEPLOYED', source_sha256=NEW)
        exclusive(archive / 'RECEIPT.json', encoded(report))
        return report
    except BaseException as failure:
        report['failure'] = type(failure).__name__ + ': ' + str(failure)
        report['rollback_errors'] = []
        with rollback_signals():
            if mutation_started:
                try:
                    try:
                        prior_restore_invocation = state()['InvocationID']
                    except Exception:
                        prior_restore_invocation = None  # A failed/stopped mux still needs recovery.
                    # No hash-derived shortcut: install the saved exact old bytes.
                    atomic(target, before, meta)
                    restored(target, meta)
                    event('OLD_SOURCE_RESTORED', source_sha256=BASE)
                    report['restored_unit'] = restart()
                    if prior_restore_invocation:
                        require(report['restored_unit']['InvocationID'] != prior_restore_invocation,
                                'old mux was not restarted after restoration')
                    event('OLD_MUX_RESTART_COMPLETE', state=report['restored_unit'])
                    report['public_restored'] = protocol()
                    # Starting Python may update atime; restore metadata again.
                    metadata(target, meta)
                    with target.open('rb') as handle:
                        os.fsync(handle.fileno())
                    restored(target, meta)
                except BaseException as exc:
                    report['rollback_errors'].append(type(exc).__name__ + ': ' + str(exc))
            report['status'] = ('ROLLBACK_FAILED' if report['rollback_errors'] else
                                'ROLLED_BACK' if mutation_started else 'ABORTED_BEFORE_SWITCH')
            try:
                event(report['status'], failure=report['failure'], rollback_errors=report['rollback_errors'])
                exclusive(archive / 'FAILED.json', encoded(report))
            except BaseException as exc:
                report['receipt_failure'] = type(exc).__name__ + ': ' + str(exc)
        raise TransactionFailed(report) from failure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--main-no-update-transfer-inflight', action='store_true')
    parser.add_argument('--public-probe', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--isolated-probe', nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.public_probe:
            print(json.dumps(full_probe()))
            return 0
        if args.isolated_probe:
            path, expected = args.isolated_probe
            require(expected in (BASE, NEW), 'unapproved isolated source')
            print(json.dumps(asyncio.run(isolated_protocol(Path(path), expected))))
            return 0
        require(sys.platform == 'linux' and sys.version_info >= (3, 10) and os.geteuid() == 0,
                'run on verified Hub with its existing venv Python as root')
        candidate = HERE / 'candidate/worker_transport_mux.py'
        report = {'host': host_identity(), 'unit': unit_state(), 'source_sha256': snapshot(TARGET, BASE)[1]['sha256'],
                  'candidate_sha256': snapshot(candidate, NEW)[1]['sha256'], 'status': 'CHECKED_NOT_APPLIED'}
        module(HERE / 'collect.py', COLLECT_SHA)
        raw, _ = bounded(MANIFEST)
        require(len(raw) == MANIFEST_BYTES and digest(raw) == MANIFEST_SHA, 'manifest identity drift')
        if args.apply:
            require(args.main_no_update_transfer_inflight, 'Main must explicitly exclude update transfer before apply')
            def interrupted(signum, frame):
                raise InterruptedError('signal %d' % signum)
            signal.signal(signal.SIGINT, interrupted)
            signal.signal(signal.SIGTERM, interrupted)
            # Lock an existing, pinned unit inode read-only; create no global lock/config.
            with UNIT_PATH.open('rb') as lock:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                report = transact(TARGET, candidate, HERE)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    except TransactionFailed as exc:
        print(json.dumps(exc.report, indent=2, sort_keys=True), file=sys.stderr)
        return 3 if exc.report['status'] == 'ROLLBACK_FAILED' else 2
    except BaseException as exc:
        print(json.dumps({'status': 'ABORTED', 'error': type(exc).__name__ + ': ' + str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
