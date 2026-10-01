#!/usr/bin/env python3
"""Read installed DNF deletion semantics and enumerate/hash its dbcache selection."""
import hashlib
import inspect
import json
import os
from pathlib import Path
import stat
import time
import dnf.cli.commands.clean as clean
import dnf.lock
import dnf.repo

root = Path('/var/cache/dnf')
files = []
started = time.monotonic()
for relative in clean._tree(str(root)):
    files.append(relative)
    if len(files) > 10000 or time.monotonic() - started > 30:
        raise RuntimeError('bounded_native_inventory')
selected = list(clean._filter(files, [dnf.repo.CACHE_FILES['dbcache']]))
if len(selected) > 100:
    raise RuntimeError('native_candidate_count')
rows, total = [], 0
for relative in sorted(selected):
    path = root / relative
    before = path.lstat()
    if path.resolve() != path or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise RuntimeError('native_selection_contains_alias_or_nonregular')
    total += before.st_size
    if before.st_size > 128 * 1024**2 or total > 512 * 1024**2:
        raise RuntimeError('native_hash_budget')
    h = hashlib.sha256()
    with path.open('rb') as handle:
        magic = handle.read(4)
        h.update(magic)
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(chunk)
    after = path.lstat()
    if (before.st_ino, before.st_dev, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_ino, after.st_dev, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
        raise RuntimeError('native_candidate_drift')
    rows.append({'relative': relative, 'path': str(path), 'size': before.st_size,
                 'allocated_bytes': before.st_blocks * 512, 'dev': before.st_dev, 'ino': before.st_ino,
                 'mtime_ns': before.st_mtime_ns, 'ctime_ns': before.st_ctime_ns, 'nlink': before.st_nlink,
                 'sha256': h.hexdigest(), 'solv_magic': magic == b'SOLV', 'classification': 'NATIVE_DNF_DBCACHE'})
semantics = {name: inspect.getsource(function) for name, function in
             (('tree', clean._tree), ('filter', clean._filter), ('clean', clean._clean), ('run', clean.CleanCommand.run))}
preserved = [{'path': str(p), 'size': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
             for p in root.glob('*/repodata/repomd.xml')]
print(json.dumps({'schema': 'native-dnf-dbcache-review-v1', 'created_unix': time.time(),
                  'native_pattern': dnf.repo.CACHE_FILES['dbcache'], 'items': rows,
                  'allocated_candidate_bytes': sum(x['allocated_bytes'] for x in rows), 'hashed_bytes': total,
                  'retained_repomd': preserved, 'native_source': semantics,
                  'lock_source_sha256': hashlib.sha256(Path(inspect.getsourcefile(dnf.lock)).read_bytes()).hexdigest(),
                  'clean_source_sha256': hashlib.sha256(Path(inspect.getsourcefile(clean)).read_bytes()).hexdigest(),
                  'authorization': 'READONLY_REVIEW_ONLY_FRESH_CONSUMER_PROOF_REQUIRED',
                  'native_locks_acquired': False, 'native_clean_executed': False}, sort_keys=True))
