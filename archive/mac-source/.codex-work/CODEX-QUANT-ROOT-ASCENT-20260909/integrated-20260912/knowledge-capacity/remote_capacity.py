"""One-shot, source-backed DNF solver cache cleanup; no runtime/package changes."""
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import urllib.request

BASE = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
OUT = BASE / 'knowledge-closure-20260912-received-publication'
CACHE = Path('/var/cache/dnf')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def save(name, data):
    path = OUT / name
    if path.exists():
        assert json.loads(path.read_text()) == data, 'ARTIFACT_IDENTITY_COLLISION'
        return digest(path)
    with path.open('x') as f:
        json.dump(data, f, sort_keys=True, indent=2)
        f.write('\n'); f.flush(); os.fsync(f.fileno())
    return digest(path)


def identity():
    actual = {'host': subprocess.check_output(['hostname']).decode().strip()}
    for key in ('instance-id', 'region-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as r:
            actual[key] = r.read(256).decode().strip()
    assert actual == {'host': 'cloud-hub-01', 'instance-id': 'i-j6c5p1lit9c8w4oq4wlr',
                      'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}, 'HOST_IDENTITY'
    return actual


def snapshot(p):
    s = p.lstat()
    assert stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and p.resolve() == p
    value = {'path': str(p), 'inode': s.st_ino, 'device': s.st_dev, 'size': s.st_size,
             'allocated': s.st_blocks * 512, 'mtime_ns': s.st_mtime_ns,
             'ctime_ns': s.st_ctime_ns, 'sha256': digest(p)}
    t = p.lstat()
    assert (s.st_ino, s.st_mtime_ns, s.st_ctime_ns, s.st_size) == (t.st_ino, t.st_mtime_ns, t.st_ctime_ns, t.st_size)
    return value


def fs():
    s = os.statvfs(str(BASE))
    return {'total_bytes': s.f_blocks * s.f_frsize, 'available_bytes': s.f_bavail * s.f_frsize,
            'free_bytes': s.f_bfree * s.f_frsize, 'free_inodes': s.f_favail}


def consumers():
    opened, producers, unknown = [], [], []
    for proc in Path('/proc').glob('[0-9]*'):
        if proc.name == str(os.getpid()):
            continue
        try:
            comm = (proc / 'comm').read_text().strip()
            command = (proc / 'cmdline').read_bytes().split(b'\0')
            if comm in ('dnf', 'yum', 'rpm', 'packagekitd') or any(
                    x in (b'/usr/bin/dnf', b'/usr/bin/yum', b'/usr/bin/rpm') for x in command):
                producers.append({'pid': proc.name, 'comm': comm})
            for fd in (proc / 'fd').iterdir():
                try:
                    target = os.readlink(str(fd))
                    if target.startswith(str(CACHE) + '/'):
                        opened.append({'pid': proc.name, 'path': target})
                except FileNotFoundError:
                    pass
            for line in (proc / 'maps').read_text().splitlines():
                if str(CACHE) + '/' in line:
                    opened.append({'pid': proc.name, 'kind': 'mapped_cache'})
        except (FileNotFoundError, ProcessLookupError):
            pass
        except OSError:
            unknown.append(proc.name)
    return {'open_cache': opened, 'package_managers': producers, 'unreadable_processes': unknown}


def package_set(cache, scratch):
    import dnf
    (scratch / 'state').mkdir(exist_ok=True)
    (scratch / 'logs').mkdir(exist_ok=True)
    with dnf.Base() as base:
        base.conf.cachedir = str(cache)
        base.conf.persistdir = str(scratch / 'state')
        base.conf.logdir = str(scratch / 'logs')
        base.conf.cacheonly = True
        base.read_all_repos()
        repos = sorted(r.id for r in base.repos.iter_enabled())
        base.fill_sack(load_system_repo=False)
        rows = sorted((p.name, str(p.epoch), p.version, p.release, p.arch, p.reponame)
                      for p in base.sack.query().available())
        raw = json.dumps(rows, separators=(',', ':')).encode()
        return {'enabled_repos': repos, 'package_count': len(rows),
                'package_set_sha256': hashlib.sha256(raw).hexdigest(), 'cacheonly': True}


def references():
    hits, skipped, count = [], [], 0
    roots = [Path('/etc/systemd/system'), Path('/usr/lib/systemd/system'), Path('/etc/cron.d'),
             Path('/etc/cron.daily'), Path('/var/spool/cron'), Path('/opt/quant-fabric/09_configs/hermes/scripts'),
             Path('/opt/quant-fabric/10_scripts')]
    for root in roots:
        for parent, dirs, files in os.walk(str(root), followlinks=False):
            dirs[:] = [d for d in dirs if not (Path(parent) / d).is_symlink()
                       and d not in ('__pycache__', 'node_modules', '.git')]
            for name in files:
                p = Path(parent) / name
                if p.is_symlink() or not p.is_file():
                    continue
                count += 1
                if count > 12000:
                    raise RuntimeError('BOUNDED_REFERENCE_SCAN')
                if p.stat().st_size > 2 * 1024 * 1024:
                    skipped.append(str(p)); continue
                raw = p.read_bytes()
                if b'/var/cache/dnf' in raw:
                    hits.append({'path': str(p), 'sha256': hashlib.sha256(raw).hexdigest()})
    return {'roots': [str(x) for x in roots], 'files_checked': count, 'hits': hits,
            'oversized_not_read': skipped, 'scope': 'current scripts/startup only; no credentials, states, logs or raw economic scans'}


def main():
    host = identity()
    assert OUT.is_dir() and OUT.resolve() == OUT
    assert not (OUT / 'capacity-result.json').exists(), 'ALREADY_EXECUTED'
    import dnf.lock
    import dnf.repo
    retained = [p for p in CACHE.rglob('*') if p.is_file() and p.suffix not in ('.solv', '.solvx')
                and not p.name.endswith('_lock.pid')]
    candidates = [p for p in CACHE.iterdir() if p.suffix in ('.solv', '.solvx')]
    assert 0 < len(candidates) <= 30
    assert sum(p.stat().st_size for p in retained + candidates) <= 300 * 1024 * 1024
    proof = references()
    # Any bespoke live reference must be reviewed before deletion; do not infer it away.
    assert not proof['hits'] and not proof['oversized_not_read'], 'REFERENCE_REVIEW_REQUIRED'
    save('capacity-reference-proof-' + hashlib.sha256(json.dumps(proof, sort_keys=True).encode()).hexdigest()[:12] + '.json', proof)
    with contextlib.ExitStack() as locks:
        for lock in (dnf.lock.build_metadata_lock(str(CACHE), True),
                     dnf.lock.build_download_lock(str(CACHE), True),
                     dnf.lock.build_rpmdb_lock('/var/lib/dnf', True)):
            locks.enter_context(lock)
        consumer = consumers()
        assert not any(consumer.values()), 'ACTIVE_CONSUMER_OR_UNKNOWN'
        source = [snapshot(p) for p in retained]
        items = [snapshot(p) for p in candidates]
        assert all(re.match(dnf.repo.CACHE_FILES['dbcache'], p.name) for p in candidates)
        trial = OUT / 'capacity-recovery-test'
        trial.mkdir()
        trial_cache = trial / 'cache'
        trial_cache.mkdir()
        try:
            for p in retained + candidates:
                target = trial_cache / p.relative_to(CACHE)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(p), str(target))
            baseline = package_set(trial_cache, trial)
            for p in trial_cache.glob('*.solv*'):
                assert p.suffix in ('.solv', '.solvx')
                p.unlink()
            restored = package_set(trial_cache, trial)
            assert baseline == restored, 'OFFLINE_REGENERATION_MISMATCH'
            regenerated = {p.name for p in trial_cache.glob('*.solv*')}
            eligible = [i for i in items if Path(i['path']).name in regenerated]
            assert eligible, 'NO_PROVED_REGENERABLE_CACHE'
            assert [snapshot(Path(i['path'])) for i in source] == source, 'SOURCE_DRIFT'
            manifest = {'mission': BASE.name, 'created_at': datetime.datetime.utcnow().isoformat() + 'Z',
                        'identity': host, 'classification': 'REGENERABLE_DNF_SOLVER_CACHE',
                        'authority': 'same Mission explicit bounded regenerable-cache cleanup',
                        'consumer_proof': consumer, 'live_references': proof,
                        'native_metadata_download_rpmdb_locks': 'all acquired with ExitStack',
                        'retained_metadata': source, 'items': eligible,
                        'skipped_not_regenerated': [i for i in items if i not in eligible],
                        'baseline': baseline, 'offline_recovery': restored,
                        'recovery': 'DNF rebuilds these derived solver files from retained repository metadata; no RPM transaction',
                        'scope_excludes': ['Hermes environments/stage', 'raw evidence', 'rollback', 'research', 'canonical'],
                        'cadence': 'existing dnf-makecache.timer; solver files replaced by repo identity, not append-only backups'}
            manifest_sha = save('purge-manifest.json', manifest)
        finally:
            assert trial.parent == OUT and trial.resolve() == trial
            shutil.rmtree(str(trial))
        # The recovery test is removed before measuring net cache reclamation.
        before = fs()
        assert not any(consumers().values()), 'CONSUMER_APPEARED'
        assert [snapshot(Path(i['path'])) for i in eligible] == eligible, 'CACHE_DRIFT'
        journal = OUT / 'capacity-deletion.jsonl'
        with journal.open('x') as f:
            for item in eligible:
                assert snapshot(Path(item['path'])) == item
                f.write(json.dumps({'event': 'PRE_DELETE', 'item': item}) + '\n'); f.flush(); os.fsync(f.fileno())
                Path(item['path']).unlink()
                f.write(json.dumps({'event': 'DELETED', 'path': item['path'], 'absent': not Path(item['path']).exists()}) + '\n')
                f.flush(); os.fsync(f.fileno())
        after = fs()
        assert [snapshot(Path(i['path'])) for i in source] == source, 'RETAINED_SOURCE_CHANGED'
        result = {'status': 'BUILDER_CLEANUP_AND_OFFLINE_RECOVERY_VERIFIED', 'manifest_sha256': manifest_sha,
                  'before': before, 'after': after, 'fs_available_delta_bytes': after['available_bytes'] - before['available_bytes'],
                  'deleted_files': len(eligible), 'deleted_logical_bytes': sum(i['size'] for i in eligible),
                  'deleted_allocated_bytes': sum(i['allocated'] for i in eligible),
                  'scope_net_bytes': sum(i['allocated'] for i in eligible) - sum(p.stat().st_blocks * 512 for p in OUT.glob('capacity*') if p.is_file()) - (OUT / 'purge-manifest.json').stat().st_blocks * 512,
                  'retained_metadata_unchanged': True, 'recovery_behavior_match': True,
                  'recovery_trial_removed': not trial.exists(), 'canonical_acceptance': False,
                  'live_filesystem_delta_not_exact_attribution': True}
        save('capacity-result.json', result)
        print(json.dumps(result))


if __name__ == '__main__':
    main()
