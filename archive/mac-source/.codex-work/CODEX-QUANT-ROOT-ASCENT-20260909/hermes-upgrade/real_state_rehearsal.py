"""Opaque online snapshot, offline native migration, byte-exact old-state restore.

Never queries session/message data. All reports contain metadata only. The live
database is exposed solely through private read-only bind mounts for backup.
"""
import contextlib
import gzip
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import socket
import subprocess
import sys
import time
import traceback
import warnings
from urllib.parse import unquote, urlsplit

STAGE = Path(__file__).resolve().parent
assert STAGE == Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade')
sys.path.insert(0, str(STAGE))
from resource_guard import resources, breach

WORK = STAGE / 'realstate'
HOME = WORK / 'working'
DB = HOME / 'state.db'
SOURCE = Path('/opt/quant-fabric/09_configs/hermes/state.db')
OLD = Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.0-20260902T003000+0800')
FINAL = Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909')
REPORT = STAGE / 'real-state-rehearsal.json'
started = time.monotonic()
phase = 'initialization'
facts = []
logging.disable(logging.CRITICAL)
warnings.filterwarnings('ignore')


def guard_resources():
    reason = breach(resources(WORK))
    if reason:
        raise RuntimeError(reason)


def metadata(path):
    c = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    try:
        c.execute('PRAGMA query_only=ON')
        c.set_progress_handler(lambda: (guard_resources() or 0), 10000)
        return dict(schema_version=c.execute('SELECT version FROM schema_version').fetchone()[0],
                    page_count=c.execute('PRAGMA page_count').fetchone()[0],
                    page_size=c.execute('PRAGMA page_size').fetchone()[0],
                    quick_check_ok=c.execute('PRAGMA quick_check').fetchone() == ('ok',))
    finally:
        c.close()


def archive(path, destination):
    assert not destination.exists()
    digest = hashlib.sha256()
    with path.open('rb') as src, destination.open('xb') as raw:
        with gzip.GzipFile(filename='', mode='wb', compresslevel=1, mtime=0, fileobj=raw) as out:
            while chunk := src.read(1024 * 1024):
                guard_resources()
                digest.update(chunk)
                out.write(chunk)
        raw.flush()
        os.fsync(raw.fileno())
    check = hashlib.sha256()
    with gzip.open(destination, 'rb') as src:
        while chunk := src.read(1024 * 1024):
            guard_resources()
            check.update(chunk)
    assert check.digest() == digest.digest()
    compressed = hashlib.sha256()
    with destination.open('rb') as src:
        while chunk := src.read(1024 * 1024):
            guard_resources()
            compressed.update(chunk)
    destination.chmod(0o400)
    return dict(path=str(destination), uncompressed_bytes=path.stat().st_size,
                compressed_bytes=destination.stat().st_size, sha256=digest.hexdigest(),
                archive_sha256=compressed.hexdigest(), lossless_verified=True)


def emit(label, **data):
    entry = dict(data)
    entry.update(phase=label, total_elapsed_seconds=round(time.monotonic()-started, 3))
    facts.append(entry)
    print(json.dumps(entry), flush=True)


def native_phase(which):
    code = FINAL if which == 'migrate' else OLD
    assert Path(sys.prefix).resolve() == code / 'venv'
    assert os.environ['HERMES_HOME'] == str(HOME)
    assert not any(k.endswith(('_API_KEY', '_TOKEN', '_SECRET', '_PASSWORD')) for k in os.environ)
    def audit(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo'):
            raise PermissionError('network disabled')
        if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
            p = Path(os.fsdecode(args[0])).resolve()
            if p.is_relative_to('/opt/quant-fabric') and not any(
                    p.is_relative_to(v) for v in (STAGE, code, Path(sys.base_prefix))):
                raise PermissionError('production reads disabled')
            if p.is_relative_to('/root') or p.is_relative_to(WORK/'source-ro'):
                raise PermissionError('protected reads disabled')
        if event == 'sqlite3.connect':
            p = str(args[0])
            if p != ':memory:':
                path = unquote(urlsplit(p).path) if p.startswith('file:') else p
                assert Path(path).resolve() == DB, 'unexpected SQLite path'
    sys.addaudithook(audit)
    original_connect = sqlite3.connect
    def limited_connect(*args, **kwargs):
        c = original_connect(*args, **kwargs)
        c.set_progress_handler(lambda: (guard_resources() or 0), 10000)
        return c
    sqlite3.connect = limited_connect
    sys.path.insert(0, str(code))
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        from hermes_state import SessionDB
        from hermes_state_common import SCHEMA_VERSION
        handle = SessionDB(db_path=DB)
        handle.close()
        checkpoint = sqlite3.connect(DB)
        try:
            assert checkpoint.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0] == 0
        finally:
            checkpoint.close()
    data = metadata(DB)
    assert data['schema_version'] == SCHEMA_VERSION == (30 if which == 'migrate' else 26)
    assert data['quick_check_ok']
    return dict(native=which, interpreter=sys.executable, sqlite_version=sqlite3.sqlite_version,
                **data, elapsed_seconds=round(time.monotonic()-started, 3))


def native(which):
    code = FINAL if which == 'migrate' else OLD
    result = subprocess.run([str(code/'venv/bin/python'), '-I', '-B', str(Path(__file__)), which],
                            env=dict(HOME=str(WORK/'empty-home'), HERMES_HOME=str(HOME),
                                     TMPDIR=str(WORK/'tmp'), PATH='/usr/bin:/bin',
                                     PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1',
                                     HERMES_DISABLE_LAZY_INSTALLS='1', AWS_EC2_METADATA_DISABLED='true'),
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=300, text=True)
    payload = json.loads(result.stdout)
    (STAGE / ('real-native-' + which + '.json')).write_text(json.dumps(payload, indent=2)+'\n')
    if result.returncode:
        # Child emits controlled JSON only; no traceback or SQLite error strings.
        try:
            error_type = json.loads(result.stdout).get('error_type', 'NativeChildFailure')
        except Exception:
            error_type = 'NativeChildFailure'
        raise RuntimeError(error_type)
    return payload


def orchestrate():
    global phase
    assert not WORK.exists() and not REPORT.exists()
    assert os.getpriority(os.PRIO_PROCESS, 0) >= 15
    assert subprocess.check_output(['ionice', '-p', str(os.getpid())], text=True).strip() == 'idle'
    # Existing sysfs mounts may describe the host netns; query the kernel socket API.
    assert [name for _, name in socket.if_nameindex()] == ['lo']
    WORK.mkdir(mode=0o700)
    for p in (HOME, WORK/'source-ro', WORK/'empty-home', WORK/'tmp'):
        p.mkdir(mode=0o700)
    mounted = []
    phase = 'read_only_bind'
    for suffix in ('', '-wal', '-shm'):
        source = Path(str(SOURCE)+suffix)
        assert source.is_file()
        target = WORK/'source-ro'/source.name
        target.touch(mode=0o600, exist_ok=False)
        subprocess.run(['mount', '--bind', str(source), str(target)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        mounted.append(target)
        subprocess.run(['mount', '-o', 'remount,bind,ro', str(target)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        lines = Path('/proc/self/mountinfo').read_text().splitlines()
        assert any(line.split()[4] == str(target) and 'ro' in line.split()[5].split(',') for line in lines)
        assert source.stat().st_ino == target.stat().st_ino
    emit('read_only_bind_verified', files=3, network_namespace_interfaces=['lo'],
         source_write_permitted=False, nice=os.getpriority(os.PRIO_PROCESS, 0), ionice='idle')
    phase = 'online_backup'
    backup_start = time.monotonic()
    copies = 0
    def progress(status, remaining, total):
        nonlocal copies
        copies += 1
        guard_resources()
        if time.monotonic()-backup_start > 300:
            raise TimeoutError('online backup time limit')
        time.sleep(0.001)
    src = dst = None
    try:
        src = sqlite3.connect((WORK/'source-ro/state.db').as_uri()+'?mode=ro', uri=True, timeout=1)
        src.execute('PRAGMA query_only=ON')
        dst = sqlite3.connect(DB)
        src.backup(dst, pages=128, progress=progress, sleep=0.05)
    finally:
        if dst is not None:
            dst.close()
        if src is not None:
            src.close()
        for target in reversed(mounted):
            subprocess.run(['umount', str(target)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    DB.chmod(0o600)
    before = metadata(DB)
    assert before['schema_version'] == 26 and before['quick_check_ok']
    emit('online_backup_pass', **before, backup_seconds=round(time.monotonic()-backup_start, 3),
         callbacks=copies, sqlite_version=sqlite3.sqlite_version, bytes=DB.stat().st_size)
    phase = 'preimage_archive'
    preimage = archive(DB, WORK/'preimage-schema26.db.gz')
    emit('preimage_lossless_archive_pass', **preimage)
    phase = 'native_migration'
    migrated = native('migrate')
    emit('native_migration_pass', **migrated)
    phase = 'migrated_archive'
    postimage = archive(DB, WORK/'migrated-schema30.db.gz')
    emit('migrated_lossless_archive_pass', **postimage)
    phase = 'old_state_restore'
    # Both DB generations now have independently verified immutable archives.
    # Remove only this generated working copy before restoring; no third DB.
    for suffix in ('-wal', '-shm', ''):
        p = Path(str(DB)+suffix)
        if p.exists():
            p.unlink()
    digest = hashlib.sha256()
    with gzip.open(WORK/'preimage-schema26.db.gz', 'rb') as src, DB.open('xb') as dst:
        while chunk := src.read(1024*1024):
            guard_resources()
            digest.update(chunk)
            dst.write(chunk)
        dst.flush()
        os.fsync(dst.fileno())
    assert digest.hexdigest() == preimage['sha256']
    DB.chmod(0o600)
    restored = native('old-open')
    emit('old_state_restore_pass', byte_exact_before_old_open=True,
         restored_preimage_sha256=digest.hexdigest(), **restored)
    REPORT.write_text(json.dumps(dict(result='REAL_COPY_REHEARSAL_PASS_NOT_LIVE_ACCEPTANCE',
                                     source=str(SOURCE), copies_dir=str(WORK), facts=facts,
                                     no_session_message_queries=True, no_provider_calls=True,
                                     no_live_switch=True, elapsed_seconds=round(time.monotonic()-started, 3)), indent=2)+'\n')


if __name__ == '__main__':
    os.umask(0o077)
    try:
        if len(sys.argv) == 2:
            print(json.dumps(native_phase(sys.argv[1])), flush=True)
        else:
            orchestrate()
    except Exception as error:
        frames = [dict(file=Path(frame.filename).name, line=frame.lineno, function=frame.name)
                  for frame in traceback.extract_tb(error.__traceback__)]
        data = dict(result='STOPPED', phase=phase, error_type=type(error).__name__, facts=facts,
                    traceback_metadata_only=frames)
        print(json.dumps(data), flush=True)
        if len(sys.argv) == 1:
            REPORT.write_text(json.dumps(data, indent=2)+'\n')
        raise SystemExit(1)
