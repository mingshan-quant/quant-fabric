#!/usr/bin/env python3
"""Preserve small stage-only code metadata in owned remote custody; no deletion."""
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tarfile
import time
import urllib.request
import socket

ROOT = Path('/opt/quant-fabric')
STAGE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade/candidate'
OWN = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/storage/stage-retirement'


def preserve(request):
    ident = {'host': socket.gethostname()}
    for key in ('region-id', 'instance-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as r:
            ident[key] = r.read(256).decode().strip()
    if ident != request['identity'] or ident['instance-id'] != 'i-j6c5p1lit9c8w4oq4wlr':
        raise RuntimeError('identity_mismatch')
    if STAGE.resolve() != STAGE or OWN.resolve() != OWN:
        raise RuntimeError('custody_path_alias')
    rows = request['unique_rows']
    if len(rows) > 128 or sum(r['stage']['size'] for r in rows) > 8 * 1024**2:
        raise RuntimeError('unique_custody_bound')
    contents = {}
    for row in rows:
        rel = Path(row['relative'])
        if rel.is_absolute() or '..' in rel.parts or row['custody'] != 'PRESERVE_UNIQUE_FILE':
            raise RuntimeError('unexpected_custody_entry')
        p = STAGE / rel
        s = p.lstat()
        expected = row['stage']
        if p.resolve() != p or not stat.S_ISREG(s.st_mode) or any(getattr(s, 'st_' + k) != expected[k] for k in ('dev', 'ino', 'size', 'mode', 'nlink', 'mtime_ns', 'ctime_ns')):
            raise RuntimeError('stage_file_drift')
        data = p.read_bytes()
        if hashlib.sha256(data).hexdigest() != row['stage_sha256']:
            raise RuntimeError('stage_hash_drift')
        contents[row['relative']] = data
    OWN.mkdir(parents=True, exist_ok=True)
    label = request['audit_sha256'][:20]
    archive = OWN / ('unique-' + label + '.tar.gz')
    manifest_path = OWN / ('unique-' + label + '.manifest.json')
    if archive.exists() or manifest_path.exists():
        raise RuntimeError('existing_custody_inspect_before_retry')
    with archive.open('xb') as raw:
        os.fchmod(raw.fileno(), 0o600)
        with gzip.GzipFile(fileobj=raw, mode='wb', filename='', mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode='w|') as tar:
                for row in rows:
                    info = tar.gettarinfo(str(STAGE / row['relative']), arcname=row['relative'])
                    tar.addfile(info, io.BytesIO(contents[row['relative']]))
        raw.flush()
        os.fsync(raw.fileno())
    restored = []
    restore_root = OWN / ('restore-test-' + label)
    restore_root.mkdir(mode=0o700)
    with tarfile.open(str(archive), 'r:gz') as tar:
        members = tar.getmembers()
        if {m.name for m in members} != set(contents) or len(members) != len(contents):
            raise RuntimeError('archive_members_mismatch')
        for member in members:
            if not member.isfile():
                raise RuntimeError('archive_nonregular_member')
            data = tar.extractfile(member).read()
            if data != contents[member.name]:
                raise RuntimeError('archive_restore_mismatch')
            destination = restore_root / member.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open('xb') as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            restored.append({'relative': member.name, 'sha256': hashlib.sha256(destination.read_bytes()).hexdigest()})
    result = {'schema': 'stage-unique-custody-v1', 'identity': ident, 'source_stage': str(STAGE),
              'source_audit_sha256': request['audit_sha256'], 'created_unix': time.time(),
              'archive': str(archive), 'archive_bytes': archive.stat().st_size,
              'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
              'unique_source_bytes': sum(len(v) for v in contents.values()),
              'restored_files': restored, 'restore_test_path': str(restore_root),
              'restore_test_passed': True, 'source_deleted': False, 'rows': rows}
    with manifest_path.open('x') as handle:
        os.fchmod(handle.fileno(), 0o600)
        handle.write(json.dumps(result, sort_keys=True) + '\n')
        handle.flush()
        os.fsync(handle.fileno())
    result['manifest_path'] = str(manifest_path)
    result['manifest_sha256'] = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    # Do not transfer the archive or original file contents to the client.
    print(json.dumps({k: v for k, v in result.items() if k not in ('rows',)}, sort_keys=True))
