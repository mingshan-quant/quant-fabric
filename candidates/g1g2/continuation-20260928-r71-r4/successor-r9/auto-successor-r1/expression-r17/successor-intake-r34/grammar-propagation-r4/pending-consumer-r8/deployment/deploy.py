"""Main-only H59-qualified owner switch. Never writes program Registry or Source24."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
# This report helper is NOT a Source24 module; execute only its exact owned bytes.
import hashlib
import types
_COMMON = Path(__file__).resolve().with_name('common.py')
if _COMMON.resolve() != _COMMON or not _COMMON.is_file() or _COMMON.stat().st_size > 2097152:
    raise ValueError('pending_owner_r8:physical_common')
_COMMON_BYTES = _COMMON.read_bytes()
if hashlib.sha256(_COMMON_BYTES).hexdigest() != '0877d9977c39d49300d6a92ad1ac344ba22aa7a8be71a8205a194435a69663a3':
    raise ValueError('pending_owner_r8:common_pin')
C = types.ModuleType('_pending_owner_r8_common')
C.__file__ = str(_COMMON)
exec(compile(_COMMON_BYTES, str(_COMMON), 'exec', dont_inherit=True), C.__dict__)


def transition(manifest_ref, actor_ref):
    C.require(C.ROOT/manifest_ref['path'] == C.HERE/'review/manifest.json'
              and C.ROOT/actor_ref['path'] == C.HERE/'accepted/actor-receipt.json', 'exact_new_actor_namespace')
    manifest = json.loads(C.checked(manifest_ref))
    factory, prior, proof = C.source58()
    C.acceptance(factory, actor_ref, C.HERE/'review/manifest.json')
    consumption = json.loads(C.raw(C.QUAL/'native/qualification/consumption.json'))
    C.require(consumption['actor_receipt'] == actor_ref and consumption['manifest'] == manifest_ref
        and consumption['resource'] == manifest['scoped_review_resource_reference'], 'genuine_consumed_H59_target')
    C.checked(consumption['native_capture'])
    C.files(manifest['files'])
    C.gate(manifest, datetime.now(timezone.utc))
    C.require(manifest['prior_manifest'] == C.ref(C.PRIOR)
        and manifest['consumer_migration_scope'] == prior['consumer_migration_scope']
        and manifest['original_source_pins'] == proof['source_pins']
        and manifest['source24_unchanged'] is True and manifest['changed_source_count'] == 0, 'unchanged_current24')
    C.require(manifest['scoped_review_resource_reference'] == dict(path=str(C.RESOURCE.relative_to(C.ROOT)),
                                                               sha256=C.RESOURCE_PIN)
              and json.loads(C.checked(manifest['scoped_review_resource_reference'])) == manifest['scoped_review_resource'],
              'exact_current_resource')
    owner = manifest['consumer_owner_scope']
    C.require(owner == C.owner_delta(prior['consumer_owner_scope'], C.BRIDGE_PIN, C.ADAPTER_PIN,
                                    C.sha(C.raw(C.HERE/'runtime_probe.py')))
              and json.loads(C.checked(manifest['owner_scope_reference'])) == owner, 'qualified_owner_delta')
    C.require(manifest['source_scope_reference'] == C.ref(C.R4/'deployment/review/consumer_migration_scope.json'),
              'original_loader_scope_reference')
    guard = C.module(C.GUARD, C.GUARD_PIN)
    original_guard = guard.module(C.ROOT, dict(path=str(guard.ORIGINAL_GUARD), sha256=guard.ORIGINAL_GUARD_SHA))
    inventory = original_guard.inventory(C.ROOT)
    prior_intents = manifest['scoped_review_resource']['historical_intents']
    for value in prior_intents:
        C.checked(value)
    intent = C.RESOURCE.parent/'pending-consumer-r8-qualification-qual/native-attempts/acceptor/launch-intent.json'
    C.require(set(inventory) == {v['path'] for v in prior_intents} | {str(intent.relative_to(C.ROOT))}
        and len(inventory) == 59, 'exact_58_preserved_plus_single59_no60_or_foreign_intent')
    debit = json.loads(C.raw(intent))
    C.require(debit['authorization_ref'] == 'manifest-sha256:'+manifest_ref['sha256']
        and debit['resource_revision'] == manifest['scoped_review_resource_reference'], 'real59_debit_identity')
    registry = C.raw(C.ROOT/'09_configs/research_programs_v1.json')
    C.require(registry == C.checked(manifest['program_registry_before']), 'registry_byte_CAS')
    for rel, pin in manifest['history_unchanged'].items():
        C.require(C.sha(C.raw(C.ROOT/rel)) == pin, 'history_CAS')
    request = C.ROOT/manifest['pending_request']['path']
    C.require(not request.with_name('decision.json').exists(), 'pending002_required')
    target = C.ROOT/'10_scripts/observer_candidate_bridge.py'
    C.require(C.sha(C.raw(target)) == C.BRIDGE_OLD
              and C.raw(target) == C.raw(C.HERE/'preimage/observer_candidate_bridge.py'), 'bridge_CAS')
    bridge_ref = manifest['candidate_sources']['observer_candidate_bridge.py']
    adapter_ref = manifest['candidate_sources']['pending_decision_adapter.py']
    C.require(bridge_ref == C.ref(C.OWN/'candidate/10_scripts/observer_candidate_bridge.py')
        and bridge_ref['sha256'] == C.BRIDGE_PIN
        and adapter_ref == C.ref(C.OWN/'pending_decision_adapter.py')
        and adapter_ref['sha256'] == C.ADAPTER_PIN, 'exact_frozen_owner_sources')
    changed = {target: C.checked(bridge_ref)}
    plan = manifest['launcher_plan']
    C.require(plan == json.loads(C.raw(C.HERE/'review/launcher-plan.json')), 'plan_file')
    old = prior['launcher_plan']
    C.require(len(plan['launchers']) == 4 and [r['target'] for r in plan['launchers']] ==
              [r['target'] for r in old['launchers']] and plan['old_prefix'] == old['new_prefix'],
              'original_four_targets_prefix')
    owner_path = C.R4/'deployment/review/consumer_owner_scope.json'
    expected = plan['old_prefix'].replace(str(owner_path), str(C.HERE/'review/consumer_owner_scope.json'), 1)
    expected = expected.replace(C.sha(C.raw(owner_path)), C.sha(C.raw(C.HERE/'review/consumer_owner_scope.json')), 1)
    C.require(plan['new_prefix'] == expected, 'only_owner_scope_prefix_changes')
    C.require(plan['receiver_config_unchanged'] == old['receiver_config_unchanged'], 'receiver_unchanged')
    C.checked(plan['receiver_config_unchanged'])
    expected_pins = dict(old['unchanged_production_owner_pins'])
    expected_pins.pop(str(target), None)
    C.require(plan['unchanged_production_owner_pins'] == expected_pins, 'owner_inventory_unchanged')
    for name, pin in expected_pins.items():
        C.require(C.sha(C.raw(Path(name))) == pin, 'other_owner_unchanged')
    for row, old_row in zip(plan['launchers'], old['launchers']):
        path = Path(row['target'])
        C.require(row['before_sha256'] == old_row['after_sha256']
            and C.ROOT/row['staged_path'] == C.HERE/'launchers'/path.name, 'launcher_selected_identity')
        data = C.prefix_only(C.raw(path), row['before_sha256'], plan['old_prefix'], plan['new_prefix'])
        C.require(data == C.checked({'path':row['staged_path'],'sha256':row['after_sha256']})
            and C.raw(path) == C.raw(C.HERE/'preimage/launchers'/path.name), 'launcher_exact_staging')
        changed[path] = data
    C.authenticated002(manifest)
    return manifest, changed, registry


def quiescent(R):
    # Use the retained CURRENT guard's unit/job fence, not R13's obsolete
    # native-quiescence-history.json/single-R13-capture contract.
    guard = C.module(C.GUARD, C.GUARD_PIN)
    guard.quiet({'purposes': {'maintenance': {'wrapper_unit': '__no_native_unit_permitted__'}}}, 'maintenance')


def capture(command):
    pending = None
    out, err = C.HERE/'run/runtime.stdout', C.HERE/'run/runtime.stderr'
    out.parent.mkdir(parents=True, exist_ok=True)
    C.require(out.resolve() == out and err.resolve() == err, 'physical_streams')
    with out.open('xb') as stdout, err.open('xb') as stderr:
        try:
            p = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=240,
                               env=dict(os.environ, PYTHONPATH=str(C.ROOT/'10_scripts')))
            result = {'returncode':p.returncode,'timeout':False}
        except subprocess.TimeoutExpired:
            result = {'returncode':None,'timeout':True}
        except BaseException as error:
            result = {'returncode':None,'timeout':False,'exception':type(error).__name__}
            pending = error
        stdout.flush(); stderr.flush(); os.fsync(stdout.fileno()); os.fsync(stderr.fileno())
    exit_path = C.HERE/'run/runtime-exit.json'
    C.exclusive(exit_path, dict(result, stdout=C.ref(out), stderr=C.ref(err), command=command, no_retry=True))
    if pending is not None:
        raise pending
    C.require(result == {'returncode':0,'timeout':False}, 'probe_failed_preserve_custody')
    return exit_path, json.loads(C.raw(out))


def recovery(R, old, changed, before, started, error):
    original = R.restore_files
    def restore(owned, path, previous, installed):
        C.require(C.raw(path) == before == previous == installed, 'recovery_registry_CAS_no_write')
        for target, item in owned.items():
            C.require(item is not None and C.raw(target) in (item[0], changed[target]), 'recovery_owned_file_CAS')
        # Original recovery owner handles stop/restart/health; never rewrite Registry.
        for target, item in owned.items():
            R.atomic(target, item[0], item[1])
    R.restore_files = restore
    try:
        return R.recover_after_failure(old, C.ROOT/'09_configs/research_programs_v1.json',
                                      before, before, started, error)
    finally:
        R.restore_files = original


def command(manifest_ref):
    manifest = json.loads(C.checked(manifest_ref))
    return [str(C.ROOT/'06_services/cloud-hub-api/venv/bin/python'), '-B',
        str(C.ROOT/'10_scripts/research_consumer_bootstrap.py'), '--root', str(C.ROOT),
        '--scope', str(C.ROOT/manifest['source_scope_reference']['path']),
        '--scope-sha256', manifest['source_scope_reference']['sha256'],
        '--owner-scope', str(C.ROOT/manifest['owner_scope_reference']['path']),
        '--owner-scope-sha256', manifest['owner_scope_reference']['sha256'],
        '--entry', str(C.HERE/'runtime_probe.py'), '--',
        '--manifest-sha256', manifest_ref['sha256']]


def inert_proof(proof, manifest_ref):
    C.require(proof['status'] == 'R8_ORIGINAL002_RECONSTRUCTION_AND_REJECTION_PASS'
              and proof['manifest'] == manifest_ref
              and proof['request']['sha256'] == C.REQUEST2_PIN
              and proof['rejection'] == C.EXPECTED_ERROR
              and proof['authentic_original_worker_custody'] is True
              and proof['adapter_derived_not_invoked'] is True
              and proof['decision_written'] is False and proof['economic_executions'] == 0
              and proof['dispatch'] is False and proof['model_calls'] == 0
              and proof['registry_unchanged'] is True and proof['history_unchanged'] is True,
              'inert_runtime')


def commit(manifest, manifest_ref, actor_ref, exit_path, proof, health):
    inert_proof(proof, manifest_ref)
    C.require(health['status'] == 'ok', 'owner_health')
    receipt_path = C.HERE/'run/deployment.json'
    receipt = dict(status='OWNER_ONLY_DEPLOYED_PENDING_H60_RUNTIME_ACCEPTANCE',
        qualification_manifest=manifest_ref, qualification=actor_ref, actual_probe=C.ref(exit_path),
        at=datetime.now(timezone.utc).isoformat(), health=health,
        source24_unchanged=True, registry_unchanged=True, database_restored=False,
        model_calls=0, economic_executions=0, dispatch=False, future_receiver_authority='PENDING')
    receipt_body = C.encoded(receipt)
    receipt_ref = {'path':str(receipt_path.relative_to(C.ROOT)), 'sha256':C.sha(receipt_body)}
    runtime = dict(manifest, manifest_id=manifest['manifest_id']+'-runtime',
        qualification_manifest=manifest_ref, qualification=actor_ref,
        qualification_acceptance=actor_ref, deployment=receipt_ref, actual_probe=C.ref(exit_path),
        current_deployment_state='PENDING_GENUINE_H60_RUNTIME_ACCEPTANCE',
        requires_final_deployment_receipt_identity=True)
    actor = json.loads(C.checked(actor_ref))
    extra = [C.HERE/'run/attempt.json', exit_path, C.HERE/'run/runtime.stdout', C.HERE/'run/runtime.stderr',
             C.ROOT/actor_ref['path'], C.ROOT/actor['signature']['path'], C.ROOT/actor['registry_readback']['path']]
    rows = list(manifest['files']) + C.unique(extra) + [dict(**receipt_ref, bytes=len(receipt_body))]
    found = {}
    for row in rows:
        C.require(row['path'] not in found or found[row['path']] == row, 'runtime_reference_conflict')
        found[row['path']] = row
    C.require(len(found) <= 128, 'runtime_manifest_bound')
    runtime['files'] = list(found.values())
    C.require(all(runtime[k] == manifest[k] for k in C.EIGHT), 'eight_qualified_fields_exact')
    C.exclusive(C.HERE/'runtime-review/manifest.json', runtime)
    C.exclusive(receipt_path, receipt_body)  # Receipt last; an orphan manifest is not completion.
    return {'runtime_manifest': C.ref(C.HERE/'runtime-review/manifest.json'), 'deployment':receipt_ref}


def perform(R, manifest_ref, actor_ref):
    manifest, changed, before = transition(manifest_ref, actor_ref)
    quiescent(R)
    C.require(os.statvfs(C.ROOT).f_bavail*os.statvfs(C.ROOT).f_frsize >= C.FLOOR, '4GiB_floor')
    old, started, owner_stop_attempted = {}, False, False
    with ExitStack() as locks:
        for path in C.lock_paths():
            stream = locks.enter_context(path.open('a'))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        C.exclusive(C.HERE/'run/attempt.json', dict(manifest=manifest_ref, qualification=actor_ref, no_retry=True))
        try:
            quiescent(R)
            C.require(transition(manifest_ref, actor_ref) == (manifest, changed, before), 'fenced_preflight_CAS')
            C.require(os.statvfs(C.ROOT).f_bavail*os.statvfs(C.ROOT).f_frsize >= C.FLOOR, 'fenced_4GiB_floor')
            C.require(not (C.HERE/'run/deployment.json').exists()
                and not (C.HERE/'runtime-review/manifest.json').exists(), 'unique_attempt_outputs')
            owner_stop_attempted = True
            R.stop_owners()
            C.require(transition(manifest_ref, actor_ref) == (manifest, changed, before), 'post_drain_CAS')
            old = {p:(C.raw(p), p.stat().st_mode & 0o777) for p in changed}
            started = True
            for path, body in changed.items():
                R.atomic(path, body, old[path][1])
            C.require(C.raw(C.ROOT/'09_configs/research_programs_v1.json') == before, 'registry_unchanged_after_write')
            exit_path, proof = capture(command(manifest_ref))
            inert_proof(proof, manifest_ref)
            R.command('systemctl','daemon-reload')
            health = R.start_owners_serialized(R.owner_readiness_budget())
            C.require(C.raw(C.ROOT/'09_configs/research_programs_v1.json') == before, 'registry_unchanged_after_restart')
            return commit(manifest, manifest_ref, actor_ref, exit_path, proof, health)
        except BaseException as error:
            if owner_stop_attempted:
                recovery(R, old, changed, before, started, error)
            raise


if __name__ == '__main__':
    C.actual_only()
    p = argparse.ArgumentParser()
    p.add_argument('--manifest-sha256', required=True)
    p.add_argument('--actor-sha256', required=True)
    p.add_argument('--check-only', action='store_true')
    a = p.parse_args()
    manifest_ref = {'path':str((C.HERE/'review/manifest.json').relative_to(C.ROOT)), 'sha256':a.manifest_sha256}
    actor_ref = {'path':str((C.HERE/'accepted/actor-receipt.json').relative_to(C.ROOT)), 'sha256':a.actor_sha256}
    utility = C.module(C.R18, C.R18_PIN)
    R = utility.retained_helpers()
    R.OUT = C.HERE/'run'
    if a.check_only:
        manifest, changed, before = transition(manifest_ref, actor_ref)
        quiescent(R)
        print(json.dumps(dict(checked=True, deployed=False, changed_production_files=len(changed), registry_write=False)))
    else:
        print(json.dumps(perform(R, manifest_ref, actor_ref)))
