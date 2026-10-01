"""Resume the same qualified switch after a preserved probe-launch rollback."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import types

import deploy_fenced as F
import legacy_terminal_guard as G

FAILURE_NAME = 'rollback-1790722156251692986.json'
FAILURE_PIN = '0590112ad7f356d10e58981ae39fe6965a2611ee41d806212e9cb76d77add323'


def main():
    root, base, here, out = F.ROOT, F.BASE, F.HERE, F.OUT
    if (out / 'deployment.json').exists() or (here / 'deployment-probe-r3.stdout').exists():
        raise ValueError('existing_attempt_observe_only')
    if F.digest(out / 'manifest.json') != F.MANIFEST_PIN or F.digest(here / 'eligibility-binding.json') != F.BINDING_PIN:
        raise ValueError('qualified_identity')
    failure = json.loads(F.raw(out / FAILURE_NAME))
    if F.digest(out / FAILURE_NAME) != FAILURE_PIN or failure.get('writes_started') is not True or not failure.get('original_error', '').startswith('CalledProcessError(1, '):
        raise ValueError('not_the_preserved_probe_launch_failure')
    preview = json.loads(F.raw(here / 'prospective-probe-r3b.json'))
    if preview.get('returncode') != 0 or json.loads(preview['stdout']).get('status') != 'REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED':
        raise ValueError('full_prospective_behavior_not_proven')
    original = base / 'finite-migration-r8/deploy_accepted.py'
    manifest = json.loads(F.raw(out / 'manifest.json'))
    pin = next(row['sha256'] for row in manifest['files'] if row['path'] == str(original.relative_to(root)))
    code = F.raw(original)
    if hashlib.sha256(code).hexdigest() != pin:
        raise ValueError('original_deployer_changed')
    module = types.ModuleType('qualified_original_r8_deployer_r3')
    module.__file__ = str(original)
    exec(compile(code, str(original), 'exec'), module.__dict__)
    delta = G.install(code, module)
    original_command, original_health, original_encoded = module.command, module.healthy, module.encoded
    probe = base / 'finite-migration-r8/runtime_probe.py'
    def command(*args, timeout=30):
        if str(probe) not in args:
            return original_command(*args, timeout=timeout)
        expected = [str(root / '06_services/cloud-hub-api/venv/bin/python'), '-B',
            str(root / '10_scripts/research_consumer_bootstrap.py'), '--root', str(root),
            '--scope', str(out / 'consumer_migration_scope.json'), '--scope-sha256', F.digest(out / 'consumer_migration_scope.json'),
            '--owner-scope', str(out / 'consumer_owner_scope.json'), '--owner-scope-sha256', F.digest(out / 'consumer_owner_scope.json'),
            '--entry', str(probe)]
        if list(args) != expected:
            raise ValueError('unexpected_probe_command')
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
            env=dict(os.environ, COLUMNS='160', SYSTEMD_PAGER='cat', PYTHONPATH=str(root / '10_scripts')))
        F.freeze(here / 'actual-probe-command-r3.json', {'command': list(args), 'returncode': result.returncode,
            'stdout': result.stdout, 'stderr': result.stderr, 'PYTHONPATH': str(root / '10_scripts'),
            'fresh_process': True, 'original_verified_finder_and_owner_pins': True})
        result.check_returncode()
        return result.stdout
    def healthy():
        deadline = time.monotonic() + 20
        while True:
            try:
                return original_health()
            except Exception:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(1)
    handoff = here / 'runtime-maintenance-handoff-r3.json'
    def encoded(value):
        if isinstance(value, dict) and value.get('status') == 'DEPLOYED_HEALTHY_PENDING_BOUND_RUNTIME_ACCEPTANCE':
            value = dict(value, maintenance_handoff={'path': str(handoff.relative_to(root)), 'sha256': F.digest(handoff)})
        return original_encoded(value)
    module.command, module.healthy, module.encoded = command, healthy, encoded
    stack, held = F.acquire()
    with stack:
        pointer = json.loads(F.raw(root / '09_configs/research_programs_v1.json'))['development_supply']
        scope = json.loads(F.raw(out / 'consumer_migration_scope.json'))
        if 'consumer_migration' in pointer or {k: pointer[k] for k in ('path', 'sha256')} != scope['policy']:
            raise ValueError('active_pointer_changed')
        oldpins = json.loads(F.raw(out / 'preimage/source_pins.json'))
        launchers = json.loads(F.raw(out / 'launcher-plan.json'))
        checks = {root / '10_scripts' / name: value for name, value in oldpins.items()}
        checks.update({Path(name): value for name, value in launchers['before_sha256'].items()})
        generation = json.loads(F.raw(base / 'finite-migration-r8/receiver-compat/GENERATION.json'))
        checks[root / '09_configs/research_settlement_receiver.json'] = generation['config_before_sha256']
        for path, expected in checks.items():
            if (path.exists() and F.digest(path) != expected) or (not path.exists() and expected is not None):
                raise ValueError('restored_preimage_changed:' + str(path))
        module.require_receiver_quiescence()
        health = healthy()
        recovery = out / 'preimage/deployment'
        inventory = []
        total = 0
        for path in sorted(recovery.rglob('*')):
            if not path.is_file():
                continue
            target = Path('/') / path.relative_to(recovery)
            if target not in checks or F.digest(path) != checks[target]:
                raise ValueError('unrecognized_rollback_dependency')
            total += path.stat().st_size
            inventory.append({'path': str(path.relative_to(recovery)), 'sha256': F.digest(path)})
        if not inventory or len(inventory) > 32 or total > 2097152:
            raise ValueError('rollback_custody_bound')
        archived = here / 'deployment-preimage-rolledback-r2'
        if archived.exists():
            raise ValueError('existing_recovery_observe_only')
        staging = out / 'accepted-consumer-migration.json'
        expected = {'schema_version': 'research_supply_consumer_migration_v1', 'scope': scope,
            'acceptance': {'path': str((here / 'eligibility-binding.json').relative_to(root)), 'sha256': F.BINDING_PIN}}
        if json.loads(F.raw(staging)) != expected:
            raise ValueError('unknown_staging')
        stage_pin = F.digest(staging)
        preserved = here / ('unpublished-probe-refusal-' + stage_pin + '.json')
        if preserved.exists():
            raise ValueError('existing_staging_recovery')
        recovery.rename(archived)
        staging.rename(preserved)
        F.freeze(here / 'probe-rollback-custody-r3.json', {'at_utc': datetime.now(timezone.utc).isoformat(),
            'original_failure': FAILURE_NAME, 'original_failure_sha256': FAILURE_PIN, 'later_health': health,
            'baseline_sources_launchers_config_restored': True, 'database_restored': False,
            'backup_custody': str(archived), 'backup_inventory': inventory, 'bytes': total,
            'staging_custody': str(preserved), 'staging_sha256': stage_pin, 'history_deleted': False})
        module.fcntl = types.SimpleNamespace(flock=F.make_reentrant(held), LOCK_EX=F.fcntl.LOCK_EX, LOCK_NB=F.fcntl.LOCK_NB)
        sys.argv = [str(original), '--acceptance', str(here / 'eligibility-binding.json'), '--acceptance-sha256', F.BINDING_PIN]
        with (here / 'deployment-probe-r3.stdout').open('x') as stdout, (here / 'deployment-probe-r3.stderr').open('x') as stderr:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                module.main()
        F.freeze(here / 'deployment-orchestration-r3.json', {'at_utc': datetime.now(timezone.utc).isoformat(),
            'original_deployer_sha256': pin, 'adapter_sha256': F.digest(Path(__file__).resolve()),
            'quiescence_delta': delta, 'held_fences': [str(p) for p in held], 'locks_disabled': False,
            'deployment_sha256': F.digest(out / 'deployment.json'), 'maintenance_handoff_sha256': F.digest(handoff)})
        print(json.dumps({'deployment_sha256': F.digest(out / 'deployment.json'), 'status': 'DEPLOYED_PENDING_RUNTIME_REVIEW'}))


if __name__ == '__main__':
    main()
