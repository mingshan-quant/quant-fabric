"""Read-only, network-isolated preview of the exact prospective R8 switch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import deploy_fenced as F


def child(parent_namespace, suffix):
    if os.readlink('/proc/self/ns/mnt') == parent_namespace:
        raise ValueError('private_mount_namespace_required')
    r, b, out = F.ROOT, F.BASE / 'finite-migration-r8', F.OUT
    def mount(*args):
        subprocess.run(['mount', *args], check=True, capture_output=True, timeout=10)
    mount('--bind', str(r), str(r))
    mount('-o', 'remount,bind,ro', str(r))
    # SQLite mode=ro still needs shared WAL coordination in its live directory.
    # Keep the database itself read-only; no snapshot or table writes are made.
    ledger = r / '14_ledgers'
    mount('--bind', str(ledger), str(ledger))
    mount('-o', 'remount,bind,rw', str(ledger))
    for name in ('v8_canonical_core.sqlite3', 'tasks.jsonl', 'evidence_index.jsonl'):
        file = ledger / name
        if file.is_file():
            mount('--bind', str(file), str(file))
            mount('-o', 'remount,bind,ro', str(file))
    mount('-t', 'overlay', 'overlay', '-o',
        'ro,lowerdir=' + str(b / '10_scripts') + ':' + str(r / '10_scripts'), str(r / '10_scripts'))
    mount('--bind', str(F.HERE / ('prospective-registry-' + suffix + '.json')), str(r / '09_configs/research_programs_v1.json'))
    mount('-o', 'remount,bind,ro', str(r / '09_configs/research_programs_v1.json'))
    args = [str(r / '06_services/cloud-hub-api/venv/bin/python'), '-B',
        str(r / '10_scripts/research_consumer_bootstrap.py'), '--root', str(r),
        '--scope', str(out / 'consumer_migration_scope.json'), '--scope-sha256', F.digest(out / 'consumer_migration_scope.json'),
        '--owner-scope', str(out / 'consumer_owner_scope.json'), '--owner-scope-sha256', F.digest(out / 'consumer_owner_scope.json'),
        '--entry', str(b / 'runtime_probe.py')]
    os.execve(args[0], args, dict(os.environ, PYTHONPATH=str(r / '10_scripts')))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--child-namespace')
    parser.add_argument('--suffix', default='r3b', choices=('r3b',))
    args = parser.parse_args()
    if args.child_namespace:
        child(args.child_namespace, args.suffix)
        return
    out, here = F.OUT, F.HERE
    manifest = json.loads(F.raw(out / 'manifest.json'))
    if F.digest(out / 'manifest.json') != F.MANIFEST_PIN:
        raise ValueError('frozen_manifest_identity')
    registry = json.loads(F.raw(F.ROOT / '09_configs/research_programs_v1.json'))
    pointer = registry['development_supply']
    scope = json.loads(F.raw(out / 'consumer_migration_scope.json'))
    if 'consumer_migration' in pointer or {key: pointer[key] for key in ('path', 'sha256')} != scope['policy']:
        raise ValueError('preview_requires_original_active_policy')
    staging = out / 'accepted-consumer-migration.json'
    pointer['consumer_migration'] = {'path': str(staging.relative_to(F.ROOT)), 'sha256': F.digest(staging)}
    pointer['material_reopen'] = manifest['material_revision']['descriptor']
    registry_path = here / ('prospective-registry-' + args.suffix + '.json')
    F.freeze(registry_path, registry)
    command = ['unshare', '--mount', '--net', '--propagation', 'private', sys.executable, '-B',
        str(Path(__file__).resolve()), '--child-namespace', os.readlink('/proc/self/ns/mnt')]
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    observation = {'schema_version': 'readonly_prospective_runtime_probe_v1',
        'simulated_registry': True, 'host_registry_written': False, 'private_mount_namespace': True,
        'network_isolated': True, 'project_readonly_except_sqlite_wal_coordination': True,
        'database_file_readonly': True, 'canonical_sql_queries_mode': 'ro', 'returncode': result.returncode,
        'stdout': result.stdout, 'stderr': result.stderr, 'command': command,
        'preview_registry_sha256': F.digest(registry_path),
        'deployment_or_formal_acceptance': False}
    F.freeze(here / ('prospective-probe-' + args.suffix + '.json'), observation)
    print(json.dumps(observation))
    if result.returncode:
        raise SystemExit(result.returncode)


if __name__ == '__main__':
    main()
