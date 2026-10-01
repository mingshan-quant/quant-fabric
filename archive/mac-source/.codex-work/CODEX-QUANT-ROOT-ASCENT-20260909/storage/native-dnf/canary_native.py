#!/usr/bin/env python3
"""Native DNF rebuild/clean canary; writes only this mission's storage fixture."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import dnf
import dnf.cli.commands.clean as clean
import dnf.lock
import dnf.repo

OWN = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/storage/native-dnf')
SOURCE = Path('/var/cache/dnf/alinux3-powertools-aa5580218919c372/repodata')


def hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def main():
    assert OWN.resolve() == OWN and SOURCE.resolve() == SOURCE
    run = OWN / ('canary-' + str(int(time.time())))
    run.mkdir(parents=True, mode=0o700)
    before = hashes(SOURCE)
    assert sum(p.stat().st_size for p in SOURCE.iterdir()) < 4 * 1024**2
    shutil.copytree(str(SOURCE), str(run / 'source/repodata'))
    assert hashes(run / 'source/repodata') == before
    for name in ('cache', 'persist', 'logs', 'root'):
        (run / name).mkdir()

    def load(cacheonly):
        conf = dnf.conf.Conf()
        for name, value in (('cachedir', str(run / 'cache')), ('persistdir', str(run / 'persist')),
                            ('logdir', str(run / 'logs')), ('installroot', str(run / 'root')),
                            ('reposdir', []), ('plugins', False), ('cacheonly', cacheonly)):
            setattr(conf, name, value)
        conf.module_platform_id = 'platform:el8'
        with dnf.Base(conf) as base:
            repo = base.repos.add_new_repo('storage-canary', conf,
                                          baseurl=['file://' + str(run / 'source')])
            repo.gpgcheck = False
            repo.repo_gpgcheck = False
            repo.metadata_expire = -1
            base.fill_sack(load_system_repo=False)
            return sorted(str(p) for p in base.sack.query().available())

    packages = load(False)
    assert packages
    selected = sorted(clean._filter(clean._tree(str(run / 'cache')), [dnf.repo.CACHE_FILES['dbcache']]))
    assert selected
    retained = {k: v for k, v in hashes(run / 'cache').items() if k not in selected}
    with ExitStack() as stack:
        for lock in (dnf.lock.build_metadata_lock(str(run / 'cache'), True),
                     dnf.lock.build_download_lock(str(run / 'cache'), True),
                     dnf.lock.build_rpmdb_lock(str(run / 'persist'), True)):
            stack.enter_context(lock)
        removed = clean._clean(str(run / 'cache'), selected)
        noop = clean._clean(str(run / 'cache'), list(clean._filter(
            clean._tree(str(run / 'cache')), [dnf.repo.CACHE_FILES['dbcache']])))
    assert removed == len(selected) and noop == 0
    assert hashes(run / 'cache') == retained
    # Remove access to even the owned file:// source: only retained cache may rebuild.
    (run / 'source').rename(run / 'source-retained')
    rebuilt = load(True)
    assert rebuilt == packages
    rebuilt_files = sorted(clean._filter(clean._tree(str(run / 'cache')), [dnf.repo.CACHE_FILES['dbcache']]))
    assert rebuilt_files == selected
    assert hashes(SOURCE) == before
    receipt = {'schema': 'native-dnf-isolated-canary-v1', 'status': 'PASS',
               'fixture': str(run), 'packages': len(packages), 'native_deleted_files': removed,
               'repeat_native_clean_files': noop, 'rebuilt_dbcache_files': rebuilt_files,
               'offline_rebuild': True, 'file_source_unavailable_during_rebuild': True,
               'package_list_sha256': hashlib.sha256('\n'.join(packages).encode()).hexdigest(),
               'production_repodata_unchanged': True, 'production_cache_deleted': False,
               'source_hashes': before}
    raw = json.dumps(receipt, indent=2, sort_keys=True) + '\n'
    with (run / 'receipt.json').open('x') as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    print(raw)


if __name__ == '__main__':
    main()
