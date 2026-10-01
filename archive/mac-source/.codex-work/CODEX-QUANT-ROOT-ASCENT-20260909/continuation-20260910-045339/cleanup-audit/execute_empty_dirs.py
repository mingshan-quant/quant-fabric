"""One-shot authorized empty-directory retirement. No file removal operation exists."""
import base64
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import time
import urllib.request

TARGET = Path('/tmp/qf-sidecar-dq-root-20260830')
ROOT = Path('/opt/quant-fabric')
OWNER = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260910-045339/cleanup-audit'
LOCK = Path('/run/lock/quant-fabric-pre-mutation-consumer-proof.lock')
SHARED = ROOT / '10_scripts/pre_mutation_consumer_proof.py'
SHARED_SHA = '21462bcf9f703388bbf06d9fb8ec5355348aab8cb0ff8635487ec3355649f2a0'
EXPECTED_META_SHA = '5abbbfd36d6ac53c9ff717de5f97df3c871bbc3c3bfaf310db55b852894247bb'
CRITICAL = ('10_scripts/owner_attention_gate.py', '10_scripts/worker_sleep_sentinel.sh',
            '10_scripts/operating_report.py', '09_configs/hermes/scripts/daily_report_deliver_existing.sh',
            '09_configs/hermes/scripts/evolution_sentinel.sh',
            '09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py',
            '06_services/hermes/hermes-agent/cron/scheduler.py', '10_scripts/pre_mutation_consumer_proof.py')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate_rows(expected, current):
    assert expected == current, 'APPROVED_PIN_OR_TOPOLOGY_CHANGED'
    for row in current:
        rel = PurePosixPath(row[0])
        assert not rel.is_absolute() and '..' not in rel.parts, 'PATH_ESCAPE'
        assert row[1] == 'directory', 'NON_DIRECTORY_OR_SYMLINK'


def fs():
    s = os.statvfs(TARGET)
    return {'available_bytes': s.f_bavail * s.f_frsize,
            'used_bytes': (s.f_blocks - s.f_bfree) * s.f_frsize, 'free_inodes': s.f_favail}


def metadata(path):
    s = path.lstat()
    assert stat.S_ISDIR(s.st_mode) and not stat.S_ISLNK(s.st_mode), 'NON_DIRECTORY_OR_SYMLINK'
    attrs = {k: base64.b64encode(os.getxattr(path, k, follow_symlinks=False)).decode()
             for k in sorted(os.listxattr(path, follow_symlinks=False))}
    return {'device': s.st_dev, 'inode': s.st_ino, 'size_bytes': s.st_size,
            'allocated_bytes': s.st_blocks * 512, 'mtime_ns': s.st_mtime_ns,
            'atime_ns': s.st_atime_ns, 'uid': s.st_uid, 'gid': s.st_gid,
            'mode': stat.S_IMODE(s.st_mode), 'xattrs': attrs}


def inventory():
    result = {}
    for directory, dirs, files in os.walk(TARGET, followlinks=False):
        assert not files, 'NEW_NON_DIRECTORY_ENTRY'
        for name in dirs:
            assert not (Path(directory) / name).is_symlink(), 'NEW_SYMLINK'
        p = Path(directory)
        result[str(p.relative_to(TARGET))] = metadata(p)
        assert len(result) <= 1403, 'NEW_DIRECTORY_ENTRY'
    rows = sorted([[rel, 'directory', v['device'], v['inode'], v['size_bytes'],
                    v['allocated_bytes'], v['mtime_ns']] for rel, v in result.items()])
    return rows, result


def stable_metadata(a, b):
    return all(a[k] == b[k] for k in ('device', 'inode', 'size_bytes', 'allocated_bytes',
                                     'mtime_ns', 'uid', 'gid', 'mode', 'xattrs'))


def open_parent(rootfd, rel, expected):
    fd = os.dup(rootfd)
    prefix = PurePosixPath('.')
    try:
        for component in PurePosixPath(rel).parts:
            nextfd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nextfd
            prefix = prefix / component
            s = os.fstat(fd)
            m = expected[str(prefix)]
            assert (s.st_dev, s.st_ino) == (m['device'], m['inode']), 'ANCESTOR_FD_PIN_DRIFT'
        return fd
    except BaseException:
        os.close(fd)
        raise


def consumers():
    hits, unknowns = [], []
    user = kernel = 0
    target = str(TARGET).encode()
    for p in Path('/proc').iterdir():
        if not p.name.isdigit() or int(p.name) in (os.getpid(), os.getppid()):
            continue
        try:
            cmd = (p / 'cmdline').read_bytes()
            if not cmd:
                kernel += 1
                continue
            user += 1
            fields = {'cmdline': cmd, 'environment': (p / 'environ').read_bytes(),
                      'maps': (p / 'maps').read_bytes()}
            for key in ('cwd', 'exe'):
                fields[key] = os.readlink(p / key).encode()
            fields['fds'] = b'\n'.join(os.readlink(fd).encode() for fd in (p / 'fd').iterdir())
            for key, content in fields.items():
                if target in content:
                    hits.append({'pid': int(p.name), 'edge': key})
        except OSError:
            if p.exists():
                unknowns.append({'pid': int(p.name), 'reason': 'LIVE_PROCESS_FIELD_UNREADABLE'})
    scanned = total = 0
    roots = [Path('/etc/systemd/system'), Path('/etc/cron.d'), Path('/var/spool/cron'),
             ROOT / '10_scripts', ROOT / '09_configs/hermes/scripts',
             ROOT / '09_configs/hermes/cron/jobs.json']
    for base in roots:
        paths = [base] if base.is_file() else base.rglob('*')
        for p in paths:
            if p.is_symlink():
                if str(p.resolve()).startswith(str(TARGET)):
                    hits.append({'path': str(p), 'edge': 'CONTROL_SYMLINK'})
                continue
            if not p.is_file() or p.suffix in ('.pyc', '.db', '.sqlite'):
                continue
            if p.stat().st_size > 4 * 1024 * 1024:
                unknowns.append({'path': str(p), 'reason': 'CONTROL_FILE_SIZE_LIMIT'})
                continue
            b = p.read_bytes()
            scanned += 1
            total += len(b)
            assert scanned < 6000 and total < 32 * 1024 * 1024, 'CONTROL_SCAN_LIMIT'
            if target in b or TARGET.name.encode() in b:
                hits.append({'path': str(p), 'sha256': digest(b), 'edge': 'DECLARED_CONTROL_REFERENCE'})
    for p in Path('/tmp').iterdir():
        if p.is_symlink() and str(p.resolve()).startswith(str(TARGET)):
            hits.append({'path': str(p), 'edge': 'TMP_ALIAS'})
    result = {'user_processes': user, 'kernel_or_empty_cmdline': kernel,
              'control_files': scanned, 'control_bytes': total, 'hits': hits, 'unknowns': unknowns,
              'environment_values_output': False, 'scope': 'Exact root process/control references and tmp aliases; empty-dir-only operation'}
    assert not hits and not unknowns, 'FRESH_CONSUMER_PROOF_BLOCKED:' + json.dumps(result)
    return result


def health():
    units = ('cloud-hub-api.service', 'cloud-hub-api-tls.service', 'cloud-hub-worker-transport-mux.service',
             'hermes-gateway-cloud-hub.service', 'quant-fabric-self-operating-daemon.service')
    p = subprocess.run(['systemctl', 'show', *units, '-p', 'Id', '-p', 'ActiveState', '-p', 'MainPID', '-p', 'NRestarts'],
                       capture_output=True, text=True, timeout=8)
    assert p.returncode == 0, 'HEALTH_UNIT_QUERY_FAILED'
    states = [line for line in p.stdout.splitlines() if line.startswith('ActiveState=')]
    assert len(states) == len(units) and all(s == 'ActiveState=active' for s in states), 'HEALTH_UNIT_NOT_ACTIVE'
    with urllib.request.urlopen('http://127.0.0.1:18080/health', timeout=4) as response:
        status = response.status
        body = response.read(65536)
    assert status == 200, 'HEALTH_HTTP_FAILED'
    return {'units': p.stdout.splitlines(), 'http': {'url': 'http://127.0.0.1:18080/health',
            'status': status, 'response_sha256': digest(body)}}


def critical():
    return {rel: digest((ROOT / rel).read_bytes()) for rel in CRITICAL}


def write_new(path, data):
    payload = json.dumps(data, sort_keys=True, indent=2).encode() + b'\n'
    with path.open('xb') as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return digest(payload)


def restore_test(work, meta):
    fixture = work / 'directory-restore-fixture'
    order = sorted(meta, key=lambda x: (len(PurePosixPath(x).parts), x))
    fixture.mkdir(mode=0o700)
    for rel in order:
        if rel != '.':
            (fixture / rel).mkdir(mode=0o700)
    for rel in reversed(order):
        p = fixture / rel
        m = meta[rel]
        os.chown(p, m['uid'], m['gid'], follow_symlinks=False)
        os.chmod(p, m['mode'], follow_symlinks=False)
        for key in os.listxattr(p, follow_symlinks=False):
            if key not in m['xattrs']:
                os.removexattr(p, key, follow_symlinks=False)
        for key, val in m['xattrs'].items():
            os.setxattr(p, key, base64.b64decode(val), follow_symlinks=False)
        os.utime(p, ns=(m['atime_ns'], m['mtime_ns']), follow_symlinks=False)
    for rel in order:
        restored = metadata(fixture / rel)
        assert all(restored[k] == meta[rel][k] for k in ('uid', 'gid', 'mode', 'xattrs', 'mtime_ns')), 'RESTORE_METADATA_MISMATCH'
    parent = fixture / order[-1]
    canary = parent / '.directory-write-canary'
    canary.mkdir(mode=0o700)
    assert canary.is_dir() and not canary.is_symlink(), 'RESTORE_CANARY_FAILED'
    os.rmdir(canary)
    for rel in reversed(order):
        os.rmdir(fixture / rel)
    assert not fixture.exists(), 'RESTORE_FIXTURE_NOT_CLEANED'
    return {'status': 'PASS', 'directories_restored_and_metadata_verified': len(meta),
            'uid_gid_mode_xattrs_mtime_verified': True, 'directory_create_rmdir_canary': True,
            'fixture_removed_by_rmdir_only': True, 'files_created_or_removed': 0}


def execute():
    identity = {}
    for key in ('instance-id', 'region-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as response:
            identity[key] = response.read().decode().strip()
    assert identity == {'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}, 'IDENTITY_MISMATCH'
    assert digest(SHARED.read_bytes()) == SHARED_SHA, 'SHARED_LOCK_SOURCE_DRIFT'
    raw = gzip.decompress(base64.b64decode(APPROVED_INVENTORY['entries_gzip_base64']))
    assert digest(raw) == EXPECTED_META_SHA, 'APPROVAL_CAPSULE_DRIFT'
    expected = json.loads(raw)
    assert len(expected) == 1403, 'APPROVAL_COUNT_CHANGED'
    validate_rows(expected, expected)
    lockfd = os.open(LOCK, os.O_RDWR | os.O_NOFOLLOW)
    wait_until = time.monotonic() + 10
    while True:
        try:
            fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            assert time.monotonic() < wait_until, 'EXISTING_MUTATION_LOCK_BUSY'
            time.sleep(.1)
    work = OWNER / RUN_ID
    result = {'run_id': RUN_ID, 'identity': identity, 'program_sha256': PROGRAM_SHA256,
              'authorization': 'Main explicit authorization: exact 1402 empty descendants, root preserved',
              'approved_metadata_sha256': EXPECTED_META_SHA, 'shared_lock_path': str(LOCK),
              'shared_lock_source_sha256': SHARED_SHA, 'removed_count': 0, 'status': 'PREFLIGHT'}
    journal = None
    try:
        rows, meta = inventory()
        validate_rows(expected, rows)
        result['consumer_before'] = consumers()
        result['health_before'] = health()
        result['critical_hashes_before'] = critical()
        result['fs_before_evidence'] = fs()
        work.mkdir(parents=True, exist_ok=False)
        print(json.dumps({'event': 'PREFLIGHT_PASSED', 'receipt_dir': str(work)}), flush=True)
        result['metadata_file_sha256'] = write_new(work / 'directory-metadata-preimage.json', meta)
        result['restore_test'] = restore_test(work, meta)
        rows, refreshed = inventory()
        validate_rows(expected, rows)
        assert all(stable_metadata(meta[rel], refreshed[rel]) for rel in meta), 'METADATA_CHANGED_DURING_RESTORE_TEST'
        result['consumer_after_restore'] = consumers()
        assert critical() == result['critical_hashes_before'], 'CRITICAL_SOURCE_DRIFT_BEFORE_PURGE'
        result['target_allocated_before'] = sum(m['allocated_bytes'] for m in meta.values())
        result['selected_allocated_before'] = sum(m['allocated_bytes'] for rel, m in meta.items() if rel != '.')
        result['fs_before_purge'] = fs()
        result['intent_sha256'] = write_new(work / 'purge-intent.json', result)
        journal = (work / 'rmdir-receipts.jsonl').open('x')
        rootfd = os.open(TARGET, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            order = sorted((r for r in meta if r != '.'), key=lambda x: (len(PurePosixPath(x).parts), x), reverse=True)
            current = dict(meta)
            for index, rel in enumerate(order, 1):
                p = TARGET / rel
                now = metadata(p)
                assert stable_metadata(current[rel], now), 'DIRECTORY_PIN_DRIFT:' + rel
                assert not any(p.iterdir()), 'DIRECTORY_NOT_EMPTY:' + rel
                parent = str(PurePosixPath(rel).parent)
                parent_pin = metadata(TARGET / parent)
                assert stable_metadata(current[parent], parent_pin), 'PARENT_PIN_DRIFT:' + parent
                parentfd = open_parent(rootfd, parent, current)
                try:
                    s = os.fstat(parentfd)
                    assert (s.st_dev, s.st_ino) == (parent_pin['device'], parent_pin['inode']), 'PARENT_FD_IDENTITY_CHANGED'
                    child = os.stat(PurePosixPath(rel).name, dir_fd=parentfd, follow_symlinks=False)
                    assert stat.S_ISDIR(child.st_mode) and (child.st_dev, child.st_ino) == (now['device'], now['inode']), 'CHILD_FD_PIN_DRIFT'
                    os.rmdir(PurePosixPath(rel).name, dir_fd=parentfd)
                    os.fsync(parentfd)
                finally:
                    os.close(parentfd)
                result['removed_count'] = index
                current[parent] = metadata(TARGET / parent)
                journal.write(json.dumps({'index': index, 'relative_path': rel, 'device': now['device'],
                    'inode': now['inode'], 'allocated_before_rmdir': now['allocated_bytes']}) + '\n')
                journal.flush()
                os.fsync(journal.fileno())
            after_rows, after = inventory()
            assert list(after) == ['.'], 'UNEXPECTED_REMAINING_ENTRIES'
            assert after['.']['inode'] == meta['.']['inode'] and after['.']['device'] == meta['.']['device'], 'ROOT_CHANGED'
            assert all(after['.'][k] == meta['.'][k] for k in ('uid', 'gid', 'mode', 'xattrs')), 'ROOT_METADATA_CHANGED'
            result['root_after'] = after['.']
            result['target_allocated_after'] = after['.']['allocated_bytes']
            result['target_allocation_freed_bytes'] = result['target_allocated_before'] - result['target_allocated_after']
            result['fs_immediate_after_purge'] = fs()
            result['overall_available_delta_during_purge'] = result['fs_immediate_after_purge']['available_bytes'] - result['fs_before_purge']['available_bytes']
            result['critical_hashes_after'] = critical()
            assert result['critical_hashes_after'] == result['critical_hashes_before'], 'CRITICAL_SOURCE_DRIFT_AFTER_PURGE'
            result['health_after'] = health()
            result['status'] = 'COMPLETED_EXACT_EMPTY_DESCENDANTS_ROOT_PRESERVED'
        finally:
            os.close(rootfd)
    except Exception as exc:
        result['status'] = 'STOPPED_FAIL_CLOSED'
        result['error'] = str(exc)
        if not work.exists():
            print(json.dumps(result), flush=True)
            raise
    finally:
        if journal:
            journal.close()
        if work.exists():
            result['no_old_1_5GB_credit'] = True
            result['files_unlinked'] = 0
            result['root_preserved'] = TARGET.is_dir() and not TARGET.is_symlink()
            result['receipt_sha256'] = write_new(work / 'execution-receipt.json', result)
            print(json.dumps({'event': 'FINAL_RECEIPT', 'path': str(work / 'execution-receipt.json'),
                              'sha256': result['receipt_sha256'], 'status': result['status'],
                              'removed_count': result['removed_count']}), flush=True)
        fcntl.flock(lockfd, fcntl.LOCK_UN)
        os.close(lockfd)
    assert result['status'] == 'COMPLETED_EXACT_EMPTY_DESCENDANTS_ROOT_PRESERVED', 'PURGE_NOT_COMPLETED'


if __name__ == '__main__':
    execute()
