#!/usr/bin/env python3
"""One-shot native DNF cleanup receipt, not a deployed maintenance module."""
from contextlib import ExitStack
import hashlib
import inspect
import json
import os
from pathlib import Path
import socket
import stat
import sys
import time
import urllib.request
import dnf
import dnf.cli.commands.clean as clean
import dnf.lock
import dnf.repo

ROOT = Path('/opt/quant-fabric')
CACHE = Path('/var/cache/dnf')
OWN = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/storage/native-dnf'
sys.path.insert(0, str(ROOT / '10_scripts'))
from pre_mutation_consumer_proof import mutation_lock


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024**2), b''):
            h.update(block)
    return h.hexdigest()


def fs():
    s = os.statvfs(CACHE)
    used, available = (s.f_blocks - s.f_bfree) * s.f_frsize, s.f_bavail * s.f_frsize
    pct = 100.0 * used / (used + available)
    inode_pct = 100.0 * (s.f_files - s.f_favail) / s.f_files
    return {'sample_unix': time.time(), 'total_bytes': s.f_blocks * s.f_frsize,
            'used_bytes': used, 'available_bytes': available, 'reserved_bytes': (s.f_bfree-s.f_bavail)*s.f_frsize,
            'free_inodes': s.f_favail, 'total_inodes': s.f_files, 'usage_percent': pct,
            'inode_usage_percent': inode_pct, 'headroom_to_85_bytes': max(0, int(.85*(used+available)-used)),
            'headroom_to_90_bytes': max(0, int(.90*(used+available)-used)),
            'recovery_floor_bytes': 4*1024**3, 'pending_and_peak_reservations': 'UNKNOWN_NOT_ADMISSION_PROOF',
            'pressure': 'CRITICAL' if max(pct, inode_pct) >= 90 or available <= 4*1024**3 else
                        'WARNING' if max(pct, inode_pct) >= 85 else 'NORMAL'}


def consumers():
    hits, unknowns = [], []
    for p in Path('/proc').glob('[0-9]*'):
        if p.name == str(os.getpid()):
            continue
        try:
            comm = (p / 'comm').read_text().strip()
            if comm in ('dnf', 'yum', 'rpm', 'packagekitd'):
                hits.append({'pid': p.name, 'surface': 'package_manager', 'comm': comm})
            for name in ('cmdline', 'environ', 'maps'):
                if str(CACHE).encode() in (p / name).read_bytes():
                    hits.append({'pid': p.name, 'surface': name, 'comm': comm})
            for target in [p / 'cwd', p / 'exe'] + list((p / 'fd').iterdir()):
                try:
                    value = os.readlink(str(target))
                    if value == str(CACHE) or value.startswith(str(CACHE) + '/'):
                        hits.append({'pid': p.name, 'surface': target.parent.name + '/' + target.name, 'comm': comm})
                except FileNotFoundError:
                    pass
        except FileNotFoundError:
            pass
        except OSError as exc:
            unknowns.append({'pid': p.name, 'reason': type(exc).__name__})
    return {'hits': hits, 'unknowns': unknowns,
            'producer_serialization': 'native metadata/download/rpmdb locks + shared mutation lock',
            'scope': 'package-cache native consumer/producer proof; not generic dead-service proof'}


def snapshot(path):
    s = path.lstat()
    assert path.resolve() == path and stat.S_ISREG(s.st_mode) and s.st_nlink == 1
    value = {'path': str(path), 'relative': str(path.relative_to(CACHE)), 'size': s.st_size,
             'allocated_bytes': s.st_blocks*512, 'dev': s.st_dev, 'ino': s.st_ino,
             'mtime_ns': s.st_mtime_ns, 'ctime_ns': s.st_ctime_ns, 'nlink': s.st_nlink, 'sha256': sha(path)}
    t = path.lstat()
    assert (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink) == (
        t.st_dev, t.st_ino, t.st_size, t.st_mtime_ns, t.st_ctime_ns, t.st_nlink)
    return value


def persist(path, value):
    with path.open('x') as f:
        json.dump(value, f, indent=2, sort_keys=True)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())


def main(expected):
    identity = {'host': socket.gethostname()}
    for key in ('instance-id', 'region-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as r:
            identity[key] = r.read(256).decode().strip()
    assert identity == {'host': 'cloud-hub-01', 'region-id': 'cn-hongkong',
                        'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85'}
    assert CACHE.resolve() == CACHE and OWN.resolve() == OWN
    assert sha(Path(inspect.getsourcefile(clean))) == expected['clean_source_sha256']
    assert sha(Path(inspect.getsourcefile(dnf.lock))) == expected['lock_source_sha256']
    conf = dnf.conf.Conf()
    conf.read()
    assert conf.cachedir == str(CACHE) and conf.persistdir == '/var/lib/dnf'
    run = OWN / ('execution-' + str(int(time.time())))
    run.mkdir(mode=0o700)
    with ExitStack() as stack:
        shared = stack.enter_context(mutation_lock(ROOT))
        for lock in (dnf.lock.build_metadata_lock(conf.cachedir, True),
                     dnf.lock.build_download_lock(conf.cachedir, True),
                     dnf.lock.build_rpmdb_lock(conf.persistdir, True)):
            stack.enter_context(lock)
        selected = sorted(clean._filter(clean._tree(str(CACHE)), [dnf.repo.CACHE_FILES['dbcache']]))
        assert selected == sorted(x['relative'] for x in expected['items']) and len(selected) <= 100
        assert sum(x['size'] for x in expected['items']) <= 128*1024**2
        rows = [snapshot(CACHE / rel) for rel in selected]
        indexed = {r['relative']: r for r in expected['items']}
        for row in rows:
            assert all(row[k] == indexed[row['relative']][k] for k in row), 'candidate drift'
            with (CACHE / row['relative']).open('rb') as f:
                assert f.read(4) == b'SOLV'
        retained = {str(p): sha(p) for p in CACHE.rglob('*') if p.is_file()
                    and not p.is_symlink() and str(p.relative_to(CACHE)) not in selected
                    and not p.name.endswith('_lock.pid')}
        proof = consumers()
        assert not proof['hits'] and not proof['unknowns'], 'consumer proof blocked'
        before = fs()
        manifest = {'schema': 'authorized-native-clean-v1', 'identity': identity, 'items': rows,
                    'retained_sha256': retained, 'consumer_proof': proof, 'shared_lock': shared,
                    'statvfs_before': before, 'authorization': 'USER_EXPLICIT_BOUNDED_NATIVE_DNF_CLEANUP',
                    'classification': 'REGENERABLE_NATIVE_DNF_DBCACHE', 'recovery': 'retained repodata; native offline canary PASS'}
        persist(run / 'pre-delete.json', manifest)
        assert [snapshot(CACHE / rel) for rel in selected] == rows
        fresh = consumers()
        assert not fresh['hits'] and not fresh['unknowns'], 'fresh consumer proof blocked'
        assert sorted(clean._filter(clean._tree(str(CACHE)), [dnf.repo.CACHE_FILES['dbcache']])) == selected
        count = clean._clean(str(CACHE), selected)
        assert count == len(selected) and all(not (CACHE / rel).exists() for rel in selected)
        assert all(sha(Path(p)) == h for p, h in retained.items())
        noop = clean._clean(str(CACHE), list(clean._filter(clean._tree(str(CACHE)), [dnf.repo.CACHE_FILES['dbcache']])))
        assert noop == 0
        after = fs()
        result = {'schema': 'authorized-native-clean-receipt-v1', 'status': 'COMPLETE', 'identity': identity,
                  'files_deleted': count, 'exact_deleted_allocated_bytes': sum(r['allocated_bytes'] for r in rows),
                  'exact_deleted_logical_bytes': sum(r['size'] for r in rows), 'native_repeat_noop_files': noop,
                  'retained_files_verified': len(retained), 'statvfs_before': before, 'statvfs_after': after,
                  'statvfs_available_delta_bytes': after['available_bytes']-before['available_bytes'],
                  'statvfs_free_inode_delta': after['free_inodes']-before['free_inodes'], 'fresh_consumer_proof': fresh,
                  'predelete_manifest': str(run / 'pre-delete.json'), 'predelete_manifest_sha256': sha(run / 'pre-delete.json'),
                  'receipt_path': str(run / 'receipt.json'), 'ambient_workloads_can_affect_statvfs_delta': True}
        persist(run / 'receipt.json', result)
        print(json.dumps(result, indent=2, sort_keys=True))
