"""Scoped continuation after a preserved, pre-write legacy-schema refusal."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types

import deploy_fenced as fences
import legacy_terminal_guard

FAILURE_PIN = '1d4890bcaabb18fca04506097a117e89d714e9eaefad569af0ad90eca418b49e'


def main():
    root, base, here, out = fences.ROOT, fences.BASE, fences.HERE, fences.OUT
    if (out / 'deployment.json').exists():
        raise ValueError('existing_deployment_observe_only')
    receipt = here / 'deployment-orchestration-r2.json'
    if receipt.exists() or (here / 'deployment-legacy-r2.stdout').exists():
        raise ValueError('existing_attempt_observe_only')
    if (fences.digest(out / 'manifest.json') != fences.MANIFEST_PIN
        or fences.digest(here / 'eligibility-binding.json') != fences.BINDING_PIN):
        raise ValueError('qualified_identity')
    failure_path = out / 'rollback-1790721197817942499.json'
    if fences.digest(failure_path) != FAILURE_PIN:
        raise ValueError('original_failure_changed')
    failure = json.loads(fences.raw(failure_path))
    if (failure.get('writes_started') is not False
        or failure.get('original_error') != "ValueError('unknown_receiver_intent_unit')"):
        raise ValueError('not_a_prewrite_legacy_refusal')
    original = base / 'finite-migration-r8/deploy_accepted.py'
    manifest = json.loads(fences.raw(out / 'manifest.json'))
    pin = next(row['sha256'] for row in manifest['files']
        if row['path'] == str(original.relative_to(root)))
    code = fences.raw(original)
    if hashlib.sha256(code).hexdigest() != pin:
        raise ValueError('original_deployer_changed')
    spec = importlib.util.spec_from_loader('qualified_original_r8_deployer_r2', loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(original)
    exec(compile(code, str(original), 'exec'), module.__dict__)
    delta = legacy_terminal_guard.install(code, module)
    stack, held = fences.acquire()
    with stack:
        pointer = json.loads(fences.raw(root / '09_configs/research_programs_v1.json'))['development_supply']
        scope = json.loads(fences.raw(out / 'consumer_migration_scope.json'))
        if ('consumer_migration' in pointer
            or {key: pointer[key] for key in ('path', 'sha256')} != scope['policy']):
            raise ValueError('active_pointer_changed')
        baseline = json.loads(fences.raw(out / 'preimage/source_pins.json'))
        launcher = json.loads(fences.raw(out / 'launcher-plan.json'))
        checks = {root / '10_scripts' / name: value for name, value in baseline.items()}
        checks.update({Path(name): value for name, value in launcher['before_sha256'].items()})
        generation = json.loads(fences.raw(base / 'finite-migration-r8/receiver-compat/GENERATION.json'))
        checks[root / '09_configs/research_settlement_receiver.json'] = generation['config_before_sha256']
        for path, expected in checks.items():
            if ((path.exists() and fences.digest(path) != expected)
                or (not path.exists() and expected is not None)):
                raise ValueError('production_preimage_changed:' + str(path))
        # Exercise all unchanged in-flight, queued-job and native-receipt guards
        # before interrupting healthy owners; repeat inside the original rollout.
        module.require_receiver_quiescence()
        health = module.healthy()
        recovery = here / 'baseline-recovery-observation-r2.json'
        if not recovery.exists():
            fences.freeze(recovery, {'at_utc': datetime.now(timezone.utc).isoformat(),
                'original_failure': str(failure_path), 'original_failure_sha256': FAILURE_PIN,
                'observation': 'Subsequent actual API health and all three owners active',
                'health': health, 'active_preimages_unchanged': True,
                'historical_failure_overwritten': False, 'database_restored': False})
        staging = out / 'accepted-consumer-migration.json'
        expected = {'schema_version': 'research_supply_consumer_migration_v1', 'scope': scope,
            'acceptance': {'path': str((here / 'eligibility-binding.json').relative_to(root)),
                'sha256': fences.BINDING_PIN}}
        if json.loads(fences.raw(staging)) != expected:
            raise ValueError('unknown_staging')
        stage_pin = fences.digest(staging)
        archive = here / ('unpublished-legacy-refusal-' + stage_pin + '.json')
        if archive.exists():
            raise ValueError('existing_legacy_recovery_observe_only')
        staging.rename(archive)
        fences.freeze(here / 'unpublished-legacy-staging-custody-r2.json', {
            'at_utc': datetime.now(timezone.utc).isoformat(), 'original': str(staging),
            'preserved': str(archive), 'sha256': stage_pin, 'failure_sha256': FAILURE_PIN,
            'production_preimages_unchanged': True, 'evidence_deleted': False})
        module.fcntl = types.SimpleNamespace(flock=fences.make_reentrant(held),
            LOCK_EX=fences.fcntl.LOCK_EX, LOCK_NB=fences.fcntl.LOCK_NB)
        sys.argv = [str(original), '--acceptance', str(here / 'eligibility-binding.json'),
            '--acceptance-sha256', fences.BINDING_PIN]
        with (here / 'deployment-legacy-r2.stdout').open('x') as stdout, (here / 'deployment-legacy-r2.stderr').open('x') as stderr:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                module.main()
        deployment = json.loads(fences.raw(out / 'deployment.json'))
        fences.freeze(receipt, {'at_utc': datetime.now(timezone.utc).isoformat(),
            'status': deployment['status'], 'original_deployer_sha256': pin,
            'adapter_sha256': fences.digest(Path(__file__).resolve()),
            'legacy_decoder_sha256': fences.digest(here / 'legacy_terminal_guard.py'),
            'quiescence_delta': delta, 'held_fences': [str(path) for path in held],
            'locks_disabled': False, 'database_restored': False,
            'deployment_sha256': fences.digest(out / 'deployment.json'),
            'failed_staging_preserved': str(archive)})
        print(json.dumps({'status': deployment['status'], 'receipt': str(receipt),
            'receipt_sha256': fences.digest(receipt)}))


if __name__ == '__main__':
    main()
