"""Actual preimage restore in private mount/net namespaces, aggregate evidence only."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import resource
import sqlite3
import subprocess
import sys
import time

B = Path(__file__).resolve().parent
S = B.parent
R = Path('/opt/quant-fabric')
H = R / '09_configs/hermes'
PRE = S / 'main-upgrade-attempt1/preimage'
OLD = R / '06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912'
SCRATCH = B / 'scratch'
LIMIT = int(1.8 * 1024**3)
FLOOR = 6 * 1024**3
started = time.monotonic()
last_guard = 0.0
peak = 0
phase = 'namespace-entry'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(name, data):
    tmp = B / (name + '.tmp')
    tmp.write_text(json.dumps(data, indent=2) + '\n')
    os.replace(tmp, B / name)


def allocated():
    total = 0
    for root, dirs, files in os.walk(SCRATCH, followlinks=False):
        total += Path(root).lstat().st_blocks * 512
        for name in files:
            total += (Path(root) / name).lstat().st_blocks * 512
    return total


def guard(force=False):
    global last_guard, peak
    if not force and time.monotonic() - last_guard < 1:
        return
    last_guard = time.monotonic()
    fs = os.statvfs(B)
    amount = allocated()
    peak = max(peak, amount)
    assert amount <= LIMIT, 'SCRATCH_LIMIT'
    assert fs.f_bavail * fs.f_frsize > FLOOR, 'FREE_SPACE_FLOOR'
    assert time.monotonic() - started < 1100, 'DEADLINE'
    save('progress.json', {'phase': phase, 'seconds': round(time.monotonic() - started, 2),
                          'scratch_allocated_bytes': amount, 'peak_bytes': peak,
                          'available_bytes': fs.f_bavail * fs.f_frsize})


def mount(*args):
    subprocess.run(['/usr/bin/mount', *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)


def safe_rows(manifest):
    assert manifest['home'] == str(H)
    seen = set()
    for row in manifest['rows']:
        rel = Path(row['path'])
        assert not rel.is_absolute() and '..' not in rel.parts and str(rel) not in seen
        seen.add(str(rel))
        assert row['kind'] in ('sqlite-cold-gzip', 'file-gzip') and 'archive_reference' not in row
        src = PRE / row['stored_path']
        assert src.resolve().is_relative_to(PRE) and not src.is_symlink()


def aggregate(rows):
    return hashlib.sha256(json.dumps(sorted(rows), separators=(',', ':')).encode()).hexdigest()


def group_for(path):
    if path == 'cron/jobs.json':
        return 'jobs'
    if path.startswith('memories/'):
        return 'memory'
    if path == 'config.yaml':
        return 'config'
    if path.startswith('skills/'):
        return 'skills'
    return None


def main():
    global phase
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_AS, (1536 * 1024**2, 1536 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (900, 930))
    before = json.loads((B / 'preflight.json').read_text())
    assert os.readlink('/proc/self/ns/mnt') != before['host_mount_ns']
    assert os.readlink('/proc/self/ns/net') != before['host_net_ns']
    assert json.loads((S / 'main-cutover-attempt1/receipt.json').read_text())['phase'] == 'complete'
    assert (S / 'main-cutover-attempt1/exit').read_text().strip() == '0'
    assert sha(PRE / 'manifest.private.json') == before['preimage_manifest_sha256']
    assert sha(S / 'retained_cutover_store.py') == before['store_source_sha256']
    host_home_identity = (H.stat().st_dev, H.stat().st_ino)
    mount('--make-rprivate', '/')
    mount('--bind', str(R), str(R))
    mount('-o', 'remount,bind,ro', str(R))
    mount('--bind', str(B), str(B))
    mount('-o', 'remount,bind,rw', str(B))
    mount('--bind', str(SCRATCH / 'restored-home'), str(H))
    mount('-o', 'remount,bind,rw', str(H))
    assert os.statvfs(PRE).f_flag & os.ST_RDONLY
    assert not os.statvfs(H).f_flag & os.ST_RDONLY
    assert (H.stat().st_dev, H.stat().st_ino) == ((SCRATCH / 'restored-home').stat().st_dev, (SCRATCH / 'restored-home').stat().st_ino)
    assert (H.stat().st_dev, H.stat().st_ino) != host_home_identity
    assert not any(H.iterdir())
    os.environ.clear()
    os.environ.update(HOME=str(SCRATCH / 'process-home'), HERMES_HOME=str(H), TMPDIR=str(SCRATCH / 'tmp'),
                      PATH='/usr/bin:/bin', PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1',
                      HERMES_DISABLE_LAZY_INSTALLS='1', AWS_EC2_METADATA_DISABLED='true')
    # Confirm network absence without sending application data or reaching a peer.
    import socket
    with socket.socket() as sock:
        sock.settimeout(1)
        try:
            sock.connect(('1.1.1.1', 443))
        except OSError as exc:
            assert exc.errno in (101, 1), 'UNEXPECTED_NETWORK_PROBE_RESULT'
        else:
            raise AssertionError('NETWORK_AVAILABLE')
    spec = importlib.util.spec_from_file_location('retained_store', S / 'retained_cutover_store.py')
    store = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(store)
    raw = (PRE / 'manifest.private.json').read_bytes()
    manifest = json.loads(raw)
    safe_rows(manifest)
    phase = 'validate-all-archives-and-restore'
    guard(True)
    store.restore(H, PRE, SCRATCH / 'empty-quarantine', guard)
    assert not any((SCRATCH / 'empty-quarantine').rglob('*'))
    phase = 'verify-all-restored-rows'
    rows = []
    groups = {k: [] for k in ('jobs', 'memory', 'config', 'skills')}
    for row in manifest['rows']:
        path = H / row['path']
        assert not path.is_symlink()
        stat = path.stat()
        value = store.digest(path, guard)
        assert value == row['sha256'] and stat.st_size == row['bytes']
        assert stat.st_mode & 0o7777 == row['mode'] and stat.st_uid == row['uid'] and stat.st_gid == row['gid']
        item = [row['path'], value, row['bytes'], row['mode'], row['uid'], row['gid']]
        rows.append(item)
        group = group_for(row['path'])
        if group:
            groups[group].append(item)
    assert all(groups.values())
    expected_files = {row['path'] for row in manifest['rows']}
    actual_files = {str(p.relative_to(H)) for p in H.rglob('*') if p.is_file()}
    assert expected_files == actual_files
    integrity = {'rows_verified': len(rows), 'all_rows_aggregate_sha256': aggregate(rows),
                 'groups': {k: {'files': len(v), 'aggregate_sha256': aggregate(v)} for k, v in groups.items()},
                 'original_home_binding_validated': True, 'all_modes_uids_gids_bytes_hashes_match': True}
    save('restoration-integrity.json', integrity)
    phase = 'original-runtime-native-functional'
    assert subprocess.check_output(['git', '-C', str(OLD), 'rev-parse', 'HEAD'], text=True).strip() == '939e45c91d751fadd94dcd1b873ac3cb44846213'
    sys.path.insert(0, str(OLD))
    from importlib import metadata
    import hermes_state
    assert Path(hermes_state.__file__).is_relative_to(OLD)
    assert metadata.version('hermes-agent') == '0.21.2'
    with sqlite3.connect((H / 'state.db').as_uri() + '?mode=ro', uri=True, timeout=5) as conn:
        conn.execute('PRAGMA cache_size=-32768')
        conn.set_progress_handler(lambda: (guard() or 0), 10000)
        assert conn.execute('PRAGMA quick_check').fetchone() == ('ok',)
        schema_before = conn.execute('SELECT version FROM schema_version').fetchone()[0]
    assert schema_before == 30
    sid = 'qf-real-restore-drill-20260919-synthetic'
    content = 'Synthetic isolated restore drill. No production event.'
    db = hermes_state.SessionDB(db_path=H / 'state.db')
    assert db.get_session(sid) is None
    db.create_session(session_id=sid, source='cli')
    db.append_message(sid, role='user', content=content)
    assert db.get_session(sid)['id'] == sid
    assert db.get_messages(sid)[0]['content'] == content
    db.close()
    guard(True)
    db = hermes_state.SessionDB(db_path=H / 'state.db')
    assert db.get_session(sid)['id'] == sid
    assert len(db.get_messages(sid)) == 1 and db.get_messages(sid)[0]['content'] == content
    db.close()
    with sqlite3.connect((H / 'state.db').as_uri() + '?mode=ro', uri=True, timeout=5) as conn:
        conn.execute('PRAGMA cache_size=-32768')
        conn.set_progress_handler(lambda: (guard() or 0), 10000)
        assert conn.execute('PRAGMA quick_check').fetchone() == ('ok',)
        assert conn.execute('SELECT version FROM schema_version').fetchone()[0] == schema_before
    for values in groups.values():
        for rel, value, *_ in values:
            assert store.digest(H / rel, guard) == value
    phase = 'verify-preimage-unchanged'
    archive_rows = []
    for row in manifest['rows']:
        value = store.digest(PRE / row['stored_path'], guard)
        assert value == row['archive_sha256']
        archive_rows.append([row['stored_path'], value])
    assert sha(PRE / 'manifest.private.json') == before['preimage_manifest_sha256']
    guard(True)
    phase = 'PASS'
    save('worker-result.json', {'status': 'ACTUAL_PREIMAGE_FUNCTIONAL_RESTORE_PASS',
         'preimage_manifest_sha256': before['preimage_manifest_sha256'],
         'archive_rows_reverified': len(archive_rows), 'archive_aggregate_sha256': aggregate(archive_rows),
         'restoration': integrity, 'runtime_version': '0.21.2', 'runtime_sha': '939e45c91d751fadd94dcd1b873ac3cb44846213',
         'python': sys.version.split()[0], 'sqlite': sqlite3.sqlite_version, 'schema': schema_before,
         'native_synthetic_create_read_write_close_reopen': True, 'quick_check_before_after': True,
         'jobs_memory_config_skills_unchanged_after_native_probe': True,
         'mount_namespace': os.readlink('/proc/self/ns/mnt'), 'net_namespace': os.readlink('/proc/self/ns/net'),
         'original_preimage_readonly_and_unchanged': True, 'network_denied': True,
         'peak_scratch_allocated_bytes': peak, 'elapsed_seconds': round(time.monotonic() - started, 2),
         'production_rewind': False, 'model_calls': False, 'secret_contents_emitted': False})


if __name__ == '__main__':
    try:
        main()
    except BaseException as exc:
        save('worker-failure.json', {'status': 'FAILED', 'phase': phase, 'error_type': type(exc).__name__,
             'peak_scratch_allocated_bytes': peak, 'no_contents_emitted': True})
        raise SystemExit(1)
