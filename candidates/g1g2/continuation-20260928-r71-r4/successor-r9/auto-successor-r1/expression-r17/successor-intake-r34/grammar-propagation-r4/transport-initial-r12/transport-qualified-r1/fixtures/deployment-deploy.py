"""Main-only signed source switch; capability remains held after runtime checks."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time

from contracts import ROOT, FLOOR, NAMES, KEYS, PRIOR_SHA, require, sha, encoded, source_delta, descriptor_delta, held_registry, validate_scope, launcher_replacement, unique_refs
from prepare import HERE, PRIOR, helpers, actual_only, freeze


def transition(U, P, acceptance, pin):
    path = HERE / 'review/manifest.json'
    P.accepted(U, acceptance, pin, path)
    manifest = json.loads(U.raw(path))
    U.verify_manifest_files(manifest)
    require(manifest['registry_role'] == 'CURRENT_FROZEN_DELIVERY' and manifest['changed_source_count'] == 6, 'signed_source_role')
    require(manifest['prior_manifest'] == U.ref(PRIOR / 'review/manifest.json') and
            manifest['prior_manifest']['sha256'] == PRIOR_SHA, 'Source35_predecessor_identity')
    P.accepted(U, ROOT / manifest['prior_acceptance']['path'], manifest['prior_acceptance']['sha256'], PRIOR / 'review/manifest.json')
    prior = json.loads(U.checked(manifest['prior_manifest']))
    scope = manifest['consumer_migration_scope']
    before_pins, after_pins = manifest['original_source_pins'], scope['replacement_source_pins']
    require(before_pins == prior['consumer_migration_scope']['replacement_source_pins'], 'current24_not_historical')
    policy = json.loads(U.checked(scope['policy']))
    validate_scope(scope, policy, before_pins, after_pins, prior['consumer_migration_scope']['effects'])
    require(datetime.now(timezone.utc) < datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00')), 'policy_deadline')
    before = U.raw(HERE / 'review/registry-before.json')
    require(U.raw(ROOT / '09_configs/research_programs_v1.json') == before, 'registry_CAS')
    for rel, expected in manifest['history_unchanged'].items():
        require(sha(U.raw(ROOT / rel)) == expected, 'history_CAS:' + rel)
    require(set(manifest['candidate_sources']) == NAMES, 'six_candidate_sources')
    changed = {}
    for name, expected in before_pins.items():
        target = ROOT / '10_scripts' / name
        require(sha(U.raw(target)) == expected, 'source_CAS:' + name)
        if name in NAMES:
            reference = manifest['candidate_sources'][name]
            require(ROOT / reference['path'] == HERE / 'candidate/10_scripts' / name and reference['sha256'] == after_pins[name], 'candidate_path_and_pin')
            changed[target] = U.checked(reference)
            require(U.raw(HERE / 'preimage/10_scripts' / name) == U.raw(target), 'source_preimage')
    for key in KEYS:
        reference = scope['replacement_descriptors'][key]
        require(ROOT / reference['path'] == HERE / 'review' / (key + '.json') and
            json.loads(U.checked(reference)) == descriptor_delta(json.loads(U.checked(policy[key])), before_pins, after_pins, key), 'three_descriptor_delta')
    require(json.loads(U.raw(HERE / 'review/consumer_migration_scope.json')) == scope, 'scope_file')
    owners = json.loads(U.raw(HERE / 'review/consumer_owner_scope.json'))
    expected_owners = json.loads(json.dumps(prior['consumer_owner_scope']))
    del expected_owners['entrypoints'][str(PRIOR / 'live_probe.py')]
    expected_owners['entrypoints'][str(HERE / 'runtime_probe.py')] = sha(U.raw(HERE / 'runtime_probe.py'))
    require(owners == manifest['consumer_owner_scope'] == expected_owners, 'owner_scope_probe_only')
    plan = manifest['launcher_plan']
    require(json.loads(U.raw(HERE / 'review/launcher-plan.json')) == plan, 'plan_file')
    old_plan = prior['launcher_plan']
    require(len(plan['launchers']) == 4 and [r['target'] for r in plan['launchers']] == [r['target'] for r in old_plan['launchers']], 'same_four_targets')
    require(plan['old_prefix'] == old_plan['new_prefix'] and all(plan[k] == old_plan[k] for k in old_plan if k not in {'old_prefix', 'new_prefix', 'launchers', 'receiver_config_unchanged'}), 'original_owner_plan')
    new_prefix = plan['old_prefix']
    for name in ('consumer_migration_scope.json', 'consumer_owner_scope.json'):
        old, new = PRIOR / 'review' / name, HERE / 'review' / name
        new_prefix = new_prefix.replace(str(old), str(new)).replace(sha(U.raw(old)), sha(U.raw(new)))
    require(plan['new_prefix'] == new_prefix, 'scope_prefix_only')
    U.checked(plan['receiver_config_unchanged'])
    require(ROOT / plan['receiver_config_unchanged']['path'] == ROOT / '09_configs/research_settlement_receiver.json'
        and U.raw(HERE / 'review/receiver-config-before.json') == U.checked(plan['receiver_config_unchanged']), 'current_receiver_config_CAS')
    for target, expected in plan['unchanged_production_owner_pins'].items():
        require(sha(U.raw(Path(target))) == expected, 'unchanged_owner')
    for row, old_row in zip(plan['launchers'], old_plan['launchers']):
        target = Path(row['target'])
        require(row['before_sha256'] == old_row['after_sha256'] and
            ROOT / row['staged_path'] == HERE / 'launchers' / target.name, 'launcher_identity')
        replacement = launcher_replacement(U.raw(target), row['before_sha256'], plan['old_prefix'], plan['new_prefix'])
        require(replacement == U.checked({'path': row['staged_path'], 'sha256': row['after_sha256']}) and
                U.raw(HERE / 'preimage/launchers' / target.name) == U.raw(target), 'launcher_bytes')
        changed[target] = replacement
    migration = {'schema_version': scope['schema_version'], 'scope': scope, 'acceptance': U.ref(acceptance)}
    destination = HERE / 'accepted/consumer_migration.json'
    migration_body = encoded(migration)
    migration_ref = {'path': str(destination.relative_to(ROOT)), 'sha256': sha(migration_body)}
    after = held_registry(before, scope, migration_ref)
    # Pure preflight: acceptance files are written only inside the fenced main.
    return manifest, changed, before, after, migration_body


def probe_command(U):
    scope, owners = HERE / 'review/consumer_migration_scope.json', HERE / 'review/consumer_owner_scope.json'
    return [str(ROOT / '06_services/cloud-hub-api/venv/bin/python'), '-B',
        str(ROOT / '10_scripts/research_consumer_bootstrap.py'), '--root', str(ROOT),
        '--scope', str(scope), '--scope-sha256', sha(U.raw(scope)), '--owner-scope', str(owners),
        '--owner-scope-sha256', sha(U.raw(owners)), '--entry', str(HERE / 'runtime_probe.py'), '--']


def guarded_recovery(U, R, old, changed, registry, before, after, started, error):
    original = R.restore_files
    def restore(owned, path, previous, installed):
        require(U.raw(path) in (previous, installed), 'rollback_registry_later_writer')
        for target, item in owned.items():
            require(U.raw(target) in (item[0], changed[target]), 'rollback_only_owned_bytes')
        return original(owned, path, previous, installed)
    R.restore_files = restore
    try:
        return R.recover_after_failure(old, registry, before, after, started, error)
    finally:
        R.restore_files = original


def run_probe(U):
    out, err = HERE / 'review/runtime.stdout', HERE / 'review/runtime.stderr'
    pending = None
    with out.open('xb') as stdout, err.open('xb') as stderr:
        try:
            result = subprocess.run(probe_command(U), stdout=stdout, stderr=stderr, timeout=240,
                env=dict(os.environ, PYTHONPATH=str(ROOT / '10_scripts')))
            outcome = {'returncode': result.returncode, 'timeout': False}
        except subprocess.TimeoutExpired:
            outcome = {'returncode': None, 'timeout': True}
        except BaseException as error:
            outcome = {'returncode': None, 'timeout': False, 'exception': type(error).__name__}
            pending = error
    probe = HERE / 'review/runtime-exit.json'
    freeze(probe, dict(outcome, stdout=U.ref(out), stderr=U.ref(err), no_retry=True))
    if pending is not None:
        raise pending
    require(outcome == {'returncode': 0, 'timeout': False}, 'runtime_failed_preserve_streams')
    return probe, json.loads(U.raw(out))


def commit(U, R, manifest, acceptance, probe, health):
    target, destination = HERE / 'review/deployment.json', HERE / 'runtime-review/manifest.json'
    require(not target.exists() and not destination.exists(), 'unique_runtime_outputs')
    receipt = {'status': 'DEPLOYED_HELD_PENDING_INDEPENDENT_RUNTIME_AND_RECEIVER_QUALIFICATION',
        'at': datetime.now(timezone.utc).isoformat(), 'historical_observation_only': True,
        'requires_current_pointer_and_pins': True, 'manifest': U.ref(HERE / 'review/manifest.json'),
        'qualification': U.ref(acceptance), 'probe': U.ref(probe), 'health': health,
        'owners': U.owner_observation(R), 'changed_source_count': 6, 'launcher_count': 4,
        'material_reopen_enabled': False, 'receiver_source_factory_dependency': manifest['receiver_source_factory_dependency'],
        'database_restored': False, 'model_calls': 0, 'economic_executions': 0, 'dispatch': False}
    body = encoded(receipt)
    receipt_ref = {'path': str(target.relative_to(ROOT)), 'sha256': sha(body)}
    runtime = dict(manifest, manifest_id=manifest['manifest_id'] + '-runtime',
        qualification_manifest=U.ref(HERE / 'review/manifest.json'), qualification_acceptance=U.ref(acceptance),
        qualification=U.ref(acceptance), actual_probe=U.ref(probe), deployment=receipt_ref,
        current_deployment_state='HELD_REQUIRES_INDEPENDENT_RUNTIME_AND_RECEIVER_QUALIFICATION',
        requires_final_deployment_receipt_identity=True, historical_runtime_probe_passed=True)
    proof = json.loads(U.raw(HERE / 'review/runtime.stdout'))
    require(proof['status'] == 'POLICY11_HELD_AUTHENTICATED_GRAMMAR_PASS'
        and proof['verify_only'] is False, 'owner_probe_not_native_replay')
    runtime['reopen_candidate'] = proof['prospective_reopen']
    require(ROOT / runtime['reopen_candidate']['path'] == HERE / 'runtime/reopen-descriptor.json', 'owned_reopen_candidate')
    runtime.pop('candidate_deployed', None)
    actor = json.loads(U.raw(acceptance))
    runtime['files'] = unique_refs([*manifest['files'], dict(**receipt_ref, bytes=len(body)),
        dict(**U.ref(probe), bytes=len(U.raw(probe))),
        *[dict(**U.ref(p), bytes=len(U.raw(p))) for p in (HERE / 'review/runtime.stdout', HERE / 'review/runtime.stderr',
            acceptance,
            HERE / 'runtime/reopen-descriptor.json',
            ROOT / actor['signature']['path'], ROOT / actor['registry_readback']['path'])]])
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Receipt-last: runtime manifest alone never establishes a committed deployment.
    R.atomic(destination, encoded(runtime))
    R.atomic(target, body)
    return {'deployment': receipt_ref, 'runtime_manifest': U.ref(destination), 'held': True}


def main():
    actual_only()
    parser = argparse.ArgumentParser()
    parser.add_argument('--acceptance', type=Path, required=True)
    parser.add_argument('--acceptance-sha256', required=True)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    P, U = helpers()
    R = U.retained_helpers()
    R.OUT = HERE / 'review'
    manifest, changed, before, after, migration_body = transition(U, P, args.acceptance, args.acceptance_sha256)
    require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= FLOOR, '4GiB_floor')
    P.quiescent(U, R)
    if args.check_only:
        print(json.dumps({'verified': True, 'deployed': False, 'material_reopen_enabled': False}))
        return
    registry = ROOT / '09_configs/research_programs_v1.json'
    old, started = {}, False
    with ExitStack() as locks:
        for path in lock_paths():
            stream = locks.enter_context(path.open('a'))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Exclusive, durable custody forbids reentry after interrupted/unknown effects.
        with (HERE / 'review/deployment-attempt.json').open('xb') as stream:
            stream.write(encoded({'manifest': U.ref(HERE / 'review/manifest.json'),
                'acceptance': U.ref(args.acceptance), 'no_retry': True, 'material_reopen_enabled': False}))
            stream.flush()
            os.fsync(stream.fileno())
        try:
            P.quiescent(U, R)
            require(not (HERE / 'review/deployment.json').exists() and not (HERE / 'runtime-review/manifest.json').exists(), 'no_reentry')
            require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= FLOOR, 'fenced_4GiB_floor')
            R.stop_owners()
            require(transition(U, P, args.acceptance, args.acceptance_sha256) == (manifest, changed, before, after, migration_body), 'fenced_transition_CAS')
            freeze(HERE / 'accepted/consumer_migration.json', migration_body)
            old = {p: (U.raw(p), p.stat().st_mode & 0o777) for p in changed}
            started = True
            for path, body in changed.items():
                R.atomic(path, body, old[path][1])
            require(U.raw(registry) == before, 'registry_last_CAS')
            R.atomic(registry, after)
            with (HERE / 'review/runtime-attempt.json').open('xb') as stream:
                stream.write(encoded({'manifest': U.ref(HERE / 'review/manifest.json'), 'dispatch': False, 'model_calls': 0}))
                stream.flush()
                os.fsync(stream.fileno())
            probe, proof = run_probe(U)
            require(proof['status'] == 'POLICY11_HELD_AUTHENTICATED_GRAMMAR_PASS' and proof['dispatch'] is False
                    and proof['raw_evidence_unchanged'] is True and proof['material_reopen_enabled'] is False, 'probe_contract')
            R.command('systemctl', 'daemon-reload')
            health = R.start_owners_serialized(R.owner_readiness_budget())
            require(U.raw(registry) == after, 'held_registry_after_restart')
            result = commit(U, R, manifest, args.acceptance, probe, health)
        except BaseException as error:
            guarded_recovery(U, R, old, changed, registry, before, after, started, error)
            raise
    print(json.dumps(result))


def lock_paths():
    return (Path('/run/lock/quant-fabric-research-observer.lock'), ROOT / '14_ledgers/.research_development_supply.lock',
            ROOT / '14_ledgers/.research_program_admission.lock', ROOT / '09_configs/research_settlement_receiver_state/.lock')


if __name__ == '__main__':
    main()
