"""Private multi-store preimage. Contents never enter receipts or stdout."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat

EXCLUDED_DIRS = {'logs', 'image_cache', 'audio_cache', 'cache', 'sandboxes', 'lsp'}
CONTROL = {'ESTOP', '.drain_request.json', 'gateway.pid', 'gateway_state.json', 'gateway.sock',
           'dashboard.pid', 'gateway-starts.log', 'ticker_heartbeat', 'ticker_last_success',
           'ticker_error', 'ticker_last_error'}
RUNTIME_PATHS = {'state/gateway.heartbeat', 'state/gateway.lifecycle.json'}


def role(relative):
    p = Path(relative)
    if p.parts[0] in EXCLUDED_DIRS:
        return 'rebuildable-cache-or-runtime-directory'
    if p.name in CONTROL or str(p) in RUNTIME_PATHS or p.name.endswith('.lock'):
        return 'runtime-control-or-lock'
    if p.name.endswith(('-wal', '-shm', '-journal')):
        return 'sqlite-companion-covered-by-online-backup'
    if p.suffix in ('.db', '.sqlite', '.sqlite3'):
        return 'persistent-sqlite'
    if p.parts[0] in ('.env', 'auth.json', 'config.yaml', 'pairing'):
        return 'persistent-config-or-auth'
    if p.parts[0] in ('sessions', 'memories', 'skills', '.curator_backups', 'cron'):
        return 'persistent-history-or-business-state'
    return 'unclassified-preserve-strictly'


def managed(home):
    files = []
    for root, dirs, names in os.walk(home, followlinks=False):
        if Path(root) == home:
            dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
        if any((Path(root)/d).is_symlink() for d in dirs):
            raise RuntimeError('MANAGED_DIRECTORY_SYMLINK_REQUIRES_REVIEW')
        for name in names:
            path = Path(root)/name
            if str(path.relative_to(home)) in RUNTIME_PATHS:
                continue
            if name in CONTROL or name.endswith(('.lock', '-wal', '-shm', '-journal')):
                continue
            if path.is_symlink():
                raise RuntimeError('MANAGED_FILE_SYMLINK_REQUIRES_REVIEW')
            if path.is_file():
                files.append(path)
    return sorted(files)


def digest(path, guard=lambda: None):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while chunk := f.read(1024*1024):
            guard()
            h.update(chunk)
    return h.hexdigest()


def compress(path, target, guard=lambda: None):
    h = hashlib.sha256()
    with path.open('rb') as src, target.open('xb') as raw:
        with gzip.GzipFile(filename='', fileobj=raw, mode='wb', compresslevel=1, mtime=0) as out:
            while chunk := src.read(1024*1024):
                guard(); h.update(chunk); out.write(chunk)
        raw.flush(); os.fsync(raw.fileno())
    check = hashlib.sha256()
    with gzip.open(target, 'rb') as src:
        while chunk := src.read(1024*1024):
            guard(); check.update(chunk)
    assert h.digest() == check.digest()
    target.chmod(0o400)
    return h.hexdigest()


def copy_file(src, dst, guard=lambda: None):
    dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with src.open('rb') as inp, dst.open('xb') as out:
        while chunk := inp.read(1024*1024):
            guard(); out.write(chunk)
        out.flush(); os.fsync(out.fileno())


def inventory(home, guard=lambda: None):
    return {str(p.relative_to(home)): digest(p, guard) for p in managed(home)}


def snapshot(home, destination, guard=lambda: None, reusable_archives=(), reusable_file_preimage=None):
    assert not destination.exists()
    destination.mkdir(mode=0o700)
    files = managed(home)
    source_inventory = [dict(path=str(p.relative_to(home)), role=role(p.relative_to(home))) for p in files]
    private_inventory = destination/'source-inventory.private.json'
    private_inventory.write_text(json.dumps(source_inventory, indent=2)+'\n')
    private_inventory.chmod(0o400)
    dbs = [p for p in files if p.suffix in ('.db', '.sqlite', '.sqlite3')]
    rows = []
    reusable_files = {}
    if reusable_file_preimage is not None:
        previous = json.loads((reusable_file_preimage/'manifest.private.json').read_text())
        reusable_files = {r['path']:r for r in previous['rows'] if r['kind']=='file-gzip'}
    # Compress each SQLite snapshot before copying transcripts/configs to bound peak disk.
    for index, path in enumerate(dbs + [p for p in files if p not in dbs]):
        guard()
        rel = path.relative_to(home)
        # Record the exact source before stat/open; never guess a vanished path's role.
        progress = destination/'progress.private.json'
        progress.write_text(json.dumps(dict(index=index, path=str(rel), role=role(rel),
                                            completed_files=len(rows)))+'\n')
        progress.chmod(0o600)
        s = path.stat()
        target = destination/'files'/rel
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        row = dict(path=str(rel), mode=stat.S_IMODE(s.st_mode), uid=s.st_uid, gid=s.st_gid)
        if path in dbs:
            raw = target.with_name(target.name+'.sqlite-backup')
            source = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=1)
            dest = sqlite3.connect(raw)
            try:
                source.backup(dest, pages=128, progress=lambda *_: guard())
            finally:
                dest.close(); source.close()
            check=sqlite3.connect(raw.as_uri()+'?mode=ro',uri=True)
            try:
                check.set_progress_handler(lambda: (guard() or 0),10000)
                assert check.execute('PRAGMA quick_check').fetchone()==('ok',)
                row['quick_check_ok']=True
                if path.name=='state.db':
                    row['schema_version']=check.execute('SELECT version FROM schema_version').fetchone()[0]
                    assert row['schema_version']==26
            finally:check.close()
            target = target.with_name(target.name+'.gz')
            fresh_hash = digest(raw, guard)
            reused = False
            for archive in reusable_archives:
                # Reuse storage only after a NEW SQLite backup hashes byte-identically.
                # This is not permission to restore a historical snapshot over new writes.
                with archive.open('rb') as archive_file:
                    archive_file.seek(-4, os.SEEK_END)
                    if int.from_bytes(archive_file.read(4), 'little') != raw.stat().st_size:
                        continue
                check_hash = hashlib.sha256()
                with gzip.open(archive, 'rb') as inp:
                    while chunk := inp.read(1024*1024):
                        guard(); check_hash.update(chunk)
                if check_hash.hexdigest() == fresh_hash:
                    row['archive_reference'] = str(archive.resolve())
                    row['fresh_backup_matches_referenced_archive'] = True
                    target = archive
                    reused = True
                    break
            if not reused:
                assert compress(raw, target, guard) == fresh_hash
            row.update(kind='sqlite-backup-gzip', bytes=raw.stat().st_size,
                       sha256=fresh_hash, archive_sha256=digest(target, guard))
            raw.unlink()
        else:
            target = target.with_name(target.name+'.file.gz')
            before_hash = digest(path, guard)
            previous = reusable_files.get(str(rel))
            if previous and previous['sha256'] == before_hash:
                reference = (Path(previous['archive_reference']) if 'archive_reference' in previous
                             else reusable_file_preimage/previous['stored_path'])
                assert digest(reference, guard) == previous['archive_sha256']
                check_hash = hashlib.sha256()
                with gzip.open(reference, 'rb') as inp:
                    while chunk := inp.read(1024*1024):
                        guard(); check_hash.update(chunk)
                copied_hash = check_hash.hexdigest()
                assert copied_hash == before_hash
                target = reference
                row['archive_reference'] = str(reference.resolve())
                row['fresh_source_matches_referenced_archive'] = True
            else:
                copied_hash = compress(path, target, guard)
            assert before_hash == copied_hash == digest(path, guard), 'PERSISTENT_FILE_CHANGED_DURING_COPY'
            row.update(kind='file-gzip', bytes=s.st_size, sha256=copied_hash,
                       archive_sha256=digest(target, guard))
        if 'archive_reference' not in row:
            row['stored_path'] = str(target.relative_to(destination))
        rows.append(row)
    manifest = dict(home=str(home), rows=rows, excluded_directories=sorted(EXCLUDED_DIRS),
                    excluded_controls=sorted(CONTROL), excluded_runtime_paths=sorted(RUNTIME_PATHS),
                    no_contents_emitted=True)
    manifest_path = destination/'manifest.private.json'
    with manifest_path.open('x') as out:
        out.write(json.dumps(manifest, indent=2)+'\n'); out.flush(); os.fsync(out.fileno())
    manifest_path.chmod(0o400)
    for root, _, _ in os.walk(destination, topdown=False):
        fd = os.open(root, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    return manifest


def restore(home, preimage, quarantine, guard=lambda: None):
    """All writers must be stopped. Preserve changed generations before restoration."""
    manifest = json.loads((preimage/'manifest.private.json').read_text())
    assert manifest['home'] == str(home) and not quarantine.exists()
    quarantine.mkdir(mode=0o700)
    expected = {r['path']: r for r in manifest['rows']}
    for path in managed(home):
        rel = str(path.relative_to(home))
        row = expected.get(rel)
        if row and row['kind'] in ('file', 'file-gzip') and digest(path, guard) == row['sha256']:
            continue
        target = quarantine/rel
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if row and row['kind'] == 'sqlite-backup-gzip':
            for suffix in ('', '-wal', '-shm', '-journal'):
                current = Path(str(path)+suffix)
                if current.exists():
                    compress(current, Path(str(target)+suffix+'.gz'), guard)
                    current.unlink()
        else:
            os.replace(path, target)
    for row in manifest['rows']:
        target = home/row['path']
        source = Path(row['archive_reference']) if 'archive_reference' in row else preimage/row['stored_path']
        if row['kind'] in ('file', 'file-gzip') and target.exists():
            assert digest(target, guard) == row['sha256']; continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if row['kind'] in ('sqlite-backup-gzip', 'file-gzip'):
            assert digest(source, guard) == row['archive_sha256']
            with gzip.open(source, 'rb') as inp, target.open('xb') as out:
                while chunk := inp.read(1024*1024):
                    guard(); out.write(chunk)
                out.flush(); os.fsync(out.fileno())
        else:
            copy_file(source, target, guard)
        assert digest(target, guard) == row['sha256']
        os.chmod(target, row['mode']); os.chown(target, row['uid'], row['gid'])
