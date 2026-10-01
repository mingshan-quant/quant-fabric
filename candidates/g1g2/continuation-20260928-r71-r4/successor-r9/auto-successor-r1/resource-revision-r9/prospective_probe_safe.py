"""Qualified, read-only prospective owner probe before an active switch."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'finite-migration-r9'))
import deploy_accepted as D


def mount(*args):
    subprocess.run(['mount', *args], check=True, capture_output=True, timeout=10)


def child(namespace, registry):
    if os.readlink('/proc/self/ns/mnt') == namespace:
        raise ValueError('private_namespace_required')
    root, here, out = D.ROOT, D.HERE, D.OUT
    mount('--bind', str(root), str(root))
    mount('-o', 'remount,bind,ro', str(root))
    ledger = root / '14_ledgers'
    # WAL contains canonical data: keep it RO. Only existing SHM coordination
    # can be writable; every directory entry and other ledger stays RO.
    for suffix in ('-wal', '-shm'):
        file = ledger / ('v8_canonical_core.sqlite3' + suffix)
        if file.resolve() != file or not file.is_file():
            raise ValueError('existing_sqlite_coordination_file_required:' + suffix)
        mount('--bind', str(file), str(file))
        mount('-o', 'remount,bind,' + ('rw' if suffix == '-shm' else 'ro'), str(file))
        readonly = bool(os.statvfs(file).f_flag & os.ST_RDONLY)
        if readonly != (suffix == '-wal'):
            raise ValueError('sqlite_file_mount_mode:' + suffix)
    if not os.statvfs(ledger).f_flag & os.ST_RDONLY:
        raise ValueError('ledger_directory_not_readonly')
    for name in ('v8_canonical_core.sqlite3', 'tasks.jsonl', 'evidence_index.jsonl'):
        if not os.statvfs(ledger / name).f_flag & os.ST_RDONLY:
            raise ValueError('ledger_file_not_readonly:' + name)
    mount('-t', 'overlay', 'overlay', '-o',
        'ro,lowerdir=' + str(here / '10_scripts') + ':' + str(root / '10_scripts'),
        str(root / '10_scripts'))
    target = root / '09_configs/research_programs_v1.json'
    mount('--bind', str(registry), str(target))
    mount('-o', 'remount,bind,ro', str(target))
    args = [str(root / '06_services/cloud-hub-api/venv/bin/python'), '-B',
        str(root / '10_scripts/research_consumer_bootstrap.py'), '--root', str(root),
        '--scope', str(out / 'consumer_migration_scope.json'),
        '--scope-sha256', D.sha(D.raw(out / 'consumer_migration_scope.json')),
        '--owner-scope', str(out / 'consumer_owner_scope.json'),
        '--owner-scope-sha256', D.sha(D.raw(out / 'consumer_owner_scope.json')),
        '--entry', str(here / 'runtime_probe.py')]
    os.execve(args[0], args, dict(os.environ, PYTHONPATH=str(root / '10_scripts')))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--acceptance', type=Path)
    parser.add_argument('--acceptance-sha256')
    parser.add_argument('--child-namespace')
    parser.add_argument('--registry', type=Path)
    args = parser.parse_args()
    if args.child_namespace:
        child(args.child_namespace, args.registry)
        return
    if args.acceptance is None or args.acceptance_sha256 is None:
        raise ValueError('independent_eligibility_required')
    scope = json.loads(D.raw(D.OUT / 'consumer_migration_scope.json'))
    _, manifest = D.trusted_acceptance(args.acceptance, args.acceptance_sha256, scope)
    for row in manifest['files']:
        if D.sha(D.raw(D.ROOT / row['path'])) != row['sha256']:
            raise ValueError('frozen_input_mutated:' + row['path'])
    directory = Path(__file__).resolve().parent / ('safe-prospective-' + str(time.time_ns()))
    directory.mkdir()
    migration = dict(schema_version='research_supply_consumer_migration_v1', scope=scope,
        acceptance=dict(path=str(args.acceptance.relative_to(D.ROOT)), sha256=args.acceptance_sha256))
    selected = directory / 'migration.json'
    selected.write_bytes(D.encoded(migration))
    registry = json.loads(D.raw(D.ROOT / '09_configs/research_programs_v1.json'))
    pointer = registry['development_supply']
    if {k: pointer[k] for k in ('path', 'sha256')} != scope['policy'] or 'consumer_migration' in pointer:
        raise ValueError('original_active_policy_required')
    pointer['consumer_migration'] = dict(path=str(selected.relative_to(D.ROOT)),
        sha256=D.sha(D.raw(selected)))
    pointer['material_reopen'] = manifest['material_revision']['descriptor']
    registry_file = directory / 'registry.json'
    registry_file.write_bytes(D.encoded(registry))
    command = ['unshare', '--mount', '--net', '--propagation', 'private', sys.executable, '-B',
        str(Path(__file__).resolve()), '--child-namespace', os.readlink('/proc/self/ns/mnt'),
        '--registry', str(registry_file)]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=60)
    record = dict(schema_version='qualified_prospective_owner_probe_v1', command=command,
        exit_code=completed.returncode, stdout=completed.stdout, stderr=completed.stderr,
        no_production_data_writes=True, project_readonly_except_existing_sqlite_shm_coordination=True,
        canonical_database_and_wal_readonly=True,
        production_ledger_directory_readonly=True, other_ledger_files_readonly=True,
        frozen_unsafe_helper_not_executed=True,
        network_isolated=True, database_file_readonly=True, database_queries_mode='ro',
        actual_deployment=False, economic_evidence=False)
    observation = directory / 'observation.json'
    observation.write_bytes(D.encoded(record))
    print(json.dumps(dict(observation=str(observation), exit_code=completed.returncode,
        stdout=completed.stdout, stderr=completed.stderr)))
    raise SystemExit(completed.returncode)


if __name__ == '__main__':
    main()
