"""Separate Main maintenance CAS; no frozen r4 edits, native purpose or grant."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import types

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
R34 = BASE / 'successor-intake-r34'
R4 = R34 / 'grammar-propagation-r4'
HERE = Path(__file__).resolve().parent
EXPECTED = R4 / 'deployment-activation-r5'
DELIVERY = R4 / 'deployment'
RUNTIME = DELIVERY / 'runtime-review/manifest.json'
RUNTIME_PIN = '62b92e9e0ec56404b1e99e8e24bc158d2ea84eec76bb30d061351c08221df644'
DEPLOYMENT_PIN = 'adb0cb71399be8ab9771dd3f0e74180c94e1f877b0c52d934a4abf9288a2d067'
RUNTIME_ACTOR_PIN = '3bef433e874e8a413d8aa0d31f786463de14e91162752bcbef6ca9a84bd8985f'
CONSUMPTION = R4 / 'qualification/native/runtime/consumption.json'
CONSUMER_PIN = '7542e07459f15ae9452ab14b9e7c947319ca682d2fbc3fbcff28e5fa59b08b0a'
SOURCE = DELIVERY / 'review/manifest.json'
SOURCE_PIN = '045517bd004c0f3aed79eb82c7e0f1e018bba83d4133975d0ffd05f935bd7c46'
SOURCE_ACTOR_PIN = 'fcc3cff5fa6b4cf3a89974c75a66912cdac4a518fc3235e3cf130e81d600a928'
RECOVERY = R4 / 'deployment-recovery-r6'
POLICY_PATH = '11_packages/research_supply/economic-loop-c01-finite-governed-successor-11/policy.json'
POLICY_PIN = '58efa9477c40b52b94fd9dd6ea684a65bd27eda726c2fd76a27302b2a3134863'
SCOPE = 'SAME_POLICY11_SEQUENCE002_MAX_ONE_NO_RESOURCE_CHANGE_NO_FUTURE_RECEIVER_AUTHORITY'
FACTORY = R34 / 'installed_sources34.py'
FACTORY_PIN = 'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211'
UTILITY = BASE / 'rollout-r18/deploy_accepted.py'
UTILITY_PIN = '259ee3bc6f15e1c0fb99c84ea851cf31fff6375c799e3b534541ff6fc27bac73'
FLOOR = 4294967296
UNCHANGED = ('consumer_migration_scope', 'consumer_owner_scope', 'original_source_pins',
    'candidate_sources', 'launcher_plan', 'scoped_review_resource',
    'scoped_review_resource_reference', 'history_unchanged')


def require(ok, why):
    if not ok:
        raise ValueError('activation_r5:' + why)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()


def raw(path, limit=2097152):
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        body = stream.read(limit + 1)
    require(len(body) <= limit, 'read_bound')
    return body


def reference(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': sha(raw(path))}


def checked(ref):
    require(type(ref) is dict and set(ref) == {'path', 'sha256'}, 'reference_fields')
    rel = Path(ref['path'])
    require(not rel.is_absolute() and '..' not in rel.parts, 'reference_path')
    body = raw(ROOT / rel)
    require(sha(body) == ref['sha256'], 'reference_hash')
    return body


def module(path, pin):
    body = raw(path)
    require(sha(body) == pin, 'utility_identity')
    value = types.ModuleType('_activation_r5_' + path.stem)
    value.__file__ = str(path)
    exec(compile(body, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def exclusive(path, value):
    require(path.is_relative_to(HERE) and path.resolve() == path, 'own_custody_only')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(value if isinstance(value, bytes) else encoded(value))
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def software_review(ref):
    require((ROOT / ref['path']).is_relative_to(ROOT / '04_reports'), 'review_report_scope')
    review = json.loads(checked(ref))
    require(set(review) == {'schema_version', 'reviewer', 'approved', 'bundle', 'scope',
        'Hermes_acceptance', 'new_native_purpose', 'new_resource_authority'}, 'software_review_fields')
    require(review['schema_version'] == 'same_policy_activation_software_review_v1'
        and review['reviewer'] == 'Copernicus' and review['approved'] is True
        and review['scope'] == SCOPE
        and all(review[k] is False for k in ('Hermes_acceptance', 'new_native_purpose', 'new_resource_authority')),
        'independent_software_review_not_H_authority')
    require(ROOT / review['bundle']['path'] == HERE / 'bundle.json', 'exact_reviewed_bundle')
    bundle = json.loads(checked(review['bundle']))
    require(bundle['schema_version'] == 'same_policy_activation_builder_bundle_v1'
        and bundle['scope'] == SCOPE, 'bounded_bundle')
    names = {'activate.py', 'test_activation.py', 'README.md', 'tests.raw.txt'}
    require(len(bundle['files']) == len(names)
        and {row['path'] for row in bundle['files']} == {str((HERE / n).relative_to(ROOT)) for n in names},
        'exact_four_bundle_files')
    for row in bundle['files']:
        body = checked({k: row[k] for k in ('path', 'sha256')})
        require(type(row['bytes']) is int and row['bytes'] == len(body), 'reviewed_bytes')
    return review


def original_acceptance(factory, actor_ref, manifest_path):
    actor = json.loads(checked(actor_ref))
    require(set(actor) == {'schema_version', 'signature', 'registry_readback'}
        and actor['schema_version'] == 'research_supply_migration_acceptance_v1', 'original_actor_receipt')
    identity = module(ROOT / factory.ORIGINAL_IDENTITY, factory.ORIGINAL_IDENTITY_SHA)
    h, reader = identity.original(ROOT)
    registry = identity.authority_registry(ROOT, {'original_source_pins': factory.ORIGINAL_AUTHORITY})
    sig, event = reader._accepted(h, registry, ROOT, manifest_path)
    require(sig == actor['signature'] and json.loads(checked(actor['registry_readback'])) == h.decode(event),
        'latest_original_HMAC_and_registry')
    signed = h.decode(h.checked_ref(ROOT, sig))
    require(signed['reviewed_by'] == 'cloud-hub-01 / Hermes'
        and signed['decision'] in ('ACCEPTED', 'ACCEPTED_WITH_NOTES')
        and signed['manifest_path'] == str(manifest_path)
        and signed['manifest_sha256'] == sha(raw(manifest_path))
        and signed['active_root_sha256'] == registry.root_sha256(), 'exact_runtime_H_acceptance')
    return actor


def signed_files(manifest):
    rows = manifest['files']
    require(type(rows) is list and 0 < len(rows) <= 128
        and len({row['path'] for row in rows}) == len(rows), 'signed_file_bound')
    for row in rows:
        body = checked({k: row[k] for k in ('path', 'sha256')})
        require(type(row['bytes']) is int and row['bytes'] == len(body), 'signed_file_bytes')


def transform(before, policy, migration, descriptor):
    registry = json.loads(before)
    pointer = registry['development_supply']
    require(pointer.get('enabled') is True
        and {k: pointer[k] for k in ('path', 'sha256')} == policy, 'same_policy11')
    require(pointer.get('consumer_migration') == migration, 'exact_qualified_migration')
    require(pointer.get('material_reopen_admission_enabled') is False
        and 'material_reopen' not in pointer, 'explicit_unconsumed_hold')
    pointer['material_reopen'] = descriptor
    pointer['material_reopen_admission_enabled'] = True
    return encoded(registry)


def gate(policy, rows, descriptor, now):
    deadline = datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00'))
    start = datetime.fromisoformat(policy['not_before'].replace('Z', '+00:00'))
    require(start <= now < deadline, 'original_policy_window')
    require(policy['policy_id'] == 'economic-loop-c01-finite-governed-successor-11'
        and type(policy['budget']['max_proposals']) is int and policy['budget']['max_proposals'] == 2
        and type(policy['budget']['max_economic_executions']) is int
        and policy['budget']['max_economic_executions'] == 1, 'unchanged_original_caps')
    require(len(rows) == 1 and type(rows[0]['sequence']) is int and rows[0]['sequence'] == 1
        and type(rows[0]['request']['sequence']) is int and rows[0]['request']['sequence'] == 1
        and rows[0]['decision']['status'] == 'EXECUTION_FAILURE', 'only_original_spent_request001')
    require(type(descriptor['max_new_requests']) is int and descriptor['max_new_requests'] == 1
        and type(descriptor['source_sequence']) is int and descriptor['source_sequence'] == 1
        and type(descriptor['target_sequence']) is int and descriptor['target_sequence'] == 2
        and descriptor['expires_at'] == policy['expires_at'], 'only_unused_sequence002')
    require(sum(r['decision'].get('status') == 'PROGRAM_PUBLISHED' for r in rows) == 0, 'original_economic_slot_unused')
    for row in rows:
        require(not any((row['directory'] / name).exists() for name in
            ('publication.json', 'publication-intent.json', 'allocation.json')), 'no_economic_intent_or_publication')


def admission(S, F, Reopen, policy, prospective, descriptor, now):
    versions = importlib.import_module('research_supply_versions')
    require(versions.terminal_if_current(ROOT) is None, 'no_terminal_supply')
    rows = S.rounds_at(ROOT, policy)
    gate(policy, rows, descriptor, now)
    require(not (ROOT / Path(POLICY_PATH).parent / 'requests/002').exists(), 'no_partial_reservation002')
    F.verify_policy(ROOT, policy, prospective, for_admission=True)
    active = [row for row in prospective['programs'] if row.get('enabled') is True]
    require(len(active) == 1, 'same_original_single_program_owner')
    program = S.load(S.checked(ROOT, active[0]))
    controller = importlib.import_module('research_program_controller')
    selection, _ = controller.program_runtime(program, ROOT)
    planning = S.planning_rounds(ROOT, policy, rows)
    require(planning[-1]['decision']['status'] == 'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION'
        and planning[-1]['decision']['planning_disposition']['version'] == 'verified_format_rejected_semantic_abstention_v2',
        'authenticated_governance_negative_only')
    # Identical original observer edge: raw failure still owns its spent charge.
    choose = S.decision(policy, rows, selection['status'], now)
    require(choose['status'] == 'WAIT_SAME_CONTRACT_REPAIR', 'original_allocator_wait_edge')
    choose = {'status': 'WAIT_MATERIAL_INPUT_OR_GOVERNANCE', 'original_status': 'EXECUTION_FAILURE',
        'authority_scope': 'GOVERNANCE_ONLY', 'reopen_if': planning[-1]['decision']['reopen_if'],
        'next_consumer': policy['review_consumer']}
    selected = Reopen.eligible(ROOT, policy, prospective, rows, choose, now)
    require(selected is not None and selected['descriptor'] == descriptor
        and selected['request_grammar_projection']['execution_schema'] == 'deterministic_hypothesis_dsl_v3',
        'original_resolve_and_reopen_admission')
    S.verify_material_predecessor(ROOT, policy, selected)
    return selected


def assess(actor_ref, runtime_ref, review_ref):
    software_review(review_ref)
    require(ROOT / runtime_ref['path'] == RUNTIME and runtime_ref['sha256'] == RUNTIME_PIN, 'exact_runtime_target')
    require(ROOT / actor_ref['path'] == DELIVERY / 'runtime-accepted/actor-receipt.json'
        and actor_ref['sha256'] == RUNTIME_ACTOR_PIN, 'actual_H58_actor_only')
    runtime = json.loads(checked(runtime_ref))
    require(runtime['registry_role'] == 'CURRENT_FROZEN_DELIVERY', 'runtime_role')
    source_ref = runtime['qualification_manifest']
    require(ROOT / source_ref['path'] == SOURCE and source_ref['sha256'] == SOURCE_PIN, 'exact_frozen_57_source')
    source = json.loads(checked(source_ref))
    require(all(runtime[k] == source[k] for k in UNCHANGED), 'qualified_eight_fields_unchanged')
    factory = module(FACTORY, FACTORY_PIN)
    F, source_proof = factory.installed(ROOT, SOURCE, source_ref['sha256'])
    require(runtime['qualification'] == {'path': str((DELIVERY / 'accepted/actor-receipt.json').relative_to(ROOT)),
        'sha256': SOURCE_ACTOR_PIN}, 'actual_frozen_57_actor')
    original_acceptance(factory, runtime['qualification'], SOURCE)
    original_acceptance(factory, actor_ref, RUNTIME)
    consumption_ref = reference(CONSUMPTION)
    consumption = json.loads(checked(consumption_ref))
    require(consumption['actor_receipt'] == actor_ref and consumption['manifest'] == runtime_ref
        and consumption['resource'] == runtime['scoped_review_resource_reference']
        and consumption['consumer'] == {'path': str((R4 / 'qualification/consume_review_r4.py').relative_to(ROOT)),
            'sha256': CONSUMER_PIN}
        and consumption['builder_signing'] is False and consumption['economic_dispatch'] is False
        and consumption['economic_acceptance'] is False and consumption['original_failures_and_charges_preserved'] is True,
        'genuine_original_consumption_required')
    checked(consumption['consumer']); checked(consumption['native_capture'])
    actor = json.loads(checked(actor_ref))
    require(consumption['registry_event_id'] == json.loads(checked(actor['registry_readback']))['event_id'],
        'consumed_current_runtime_event')
    signed_files(runtime)
    scope = runtime['consumer_migration_scope']
    policy_ref = {'path': POLICY_PATH, 'sha256': POLICY_PIN}
    require(scope['policy'] == policy_ref and scope['policy_id'] == 'economic-loop-c01-finite-governed-successor-11',
        'same_policy_no_new_grant')
    require(source_proof['source_pins'] == scope['replacement_source_pins'], 'qualified_current24')
    policy = json.loads(checked(policy_ref))
    for rel, pin in runtime['history_unchanged'].items():
        require(sha(raw(ROOT / rel, 16777216)) == pin, 'original_history')
    for row in runtime['launcher_plan']['launchers']:
        require(sha(raw(Path(row['target']))) == row['after_sha256'], 'qualified_current_launcher')
    checked(runtime['launcher_plan']['receiver_config_unchanged'])
    before = raw(ROOT / '09_configs/research_programs_v1.json', 16777216)
    registry = json.loads(before)
    migration_ref = reference(DELIVERY / 'accepted/consumer_migration.json')
    migration = json.loads(checked(migration_ref))
    require(migration['scope'] == scope and migration['acceptance'] == runtime['qualification'],
        'exact_source_accepted_migration')
    descriptor_ref = runtime['reopen_candidate']
    require(ROOT / descriptor_ref['path'] == DELIVERY / 'runtime/reopen-descriptor.json'
        and any({k: row[k] for k in ('path', 'sha256')} == descriptor_ref for row in runtime['files']),
        'H58_bound_prospective_descriptor')
    descriptor = json.loads(checked(descriptor_ref))
    require(descriptor['schema_version'] == 'research_supply_material_reopen_v5_expression_capability'
        and descriptor['policy_reference'] == policy_ref
        and descriptor['expression_migration_reference'] == migration_ref
        and descriptor['prior_request'] == scope['reopen_basis']['prior_request']
        and descriptor['prior_decision'] == scope['reopen_basis']['prior_decision']
        and descriptor['prior_governance_negative_interpretation'] == scope['reopen_basis']['negative_interpretation_reference'],
        'original_assess_signed_actual_reopen')
    deployment = json.loads(checked(runtime['deployment']))
    require(ROOT / runtime['deployment']['path'] == RECOVERY / 'run/deployment.json'
        and runtime['deployment']['sha256'] == DEPLOYMENT_PIN
        and ROOT / runtime['actual_probe']['path'] == RECOVERY / 'run/runtime-exit.json'
        and deployment['status'] == 'DEPLOYED_HELD_PENDING_INDEPENDENT_RUNTIME_ACCEPTANCE'
        and deployment['manifest'] == source_ref and deployment['qualification'] == runtime['qualification']
        and deployment['probe'] == runtime['actual_probe']
        and deployment['material_reopen_enabled'] is False and deployment['dispatch'] is False,
        'actual_held_deployment')
    exit_record = json.loads(checked(runtime['actual_probe']))
    require(type(exit_record['returncode']) is int and exit_record['returncode'] == 0
        and exit_record['timeout'] is False and exit_record['no_retry'] is True
        and ROOT / exit_record['stdout']['path'] == RECOVERY / 'run/runtime.stdout'
        and ROOT / exit_record['stderr']['path'] == RECOVERY / 'run/runtime.stderr', 'real_new_owner_exit')
    checked(exit_record['stderr'])
    for ref in (runtime['deployment'], runtime['actual_probe'], exit_record['stdout'], exit_record['stderr']):
        require(any({k: row[k] for k in ('path', 'sha256')} == ref for row in runtime['files']), 'H58_bound_new_custody')
    proof = json.loads(checked(exit_record['stdout']))
    require(proof['status'] == 'POLICY11_HELD_AUTHENTICATED_GRAMMAR_PASS'
        and proof['verify_only'] is False and proof['raw_evidence_unchanged'] is True
        and proof['prospective_reopen'] == descriptor_ref and proof['dispatch'] is False
        and proof['complete_old_task_replay'] is True and proof['source_manifest'] == source_ref
        and proof['model_calls'] == 0 and proof['economic_executions'] == 0
        and proof['material_reopen_enabled'] is False, 'actual_authenticated_owner_proof')
    S = importlib.import_module('research_development_supply')
    M = importlib.import_module('research_supply_migration')
    Reopen = importlib.import_module('research_development_material_reopen')
    after = transform(before, policy_ref, migration_ref, descriptor_ref)
    prospective = json.loads(after)
    def recheck(expected):
        software_review(review_ref)
        require(reference(RUNTIME) == runtime_ref and reference(SOURCE) == source_ref, 'immutable_H_targets')
        original_acceptance(factory, runtime['qualification'], SOURCE)
        original_acceptance(factory, actor_ref, RUNTIME)
        checked(consumption_ref)
        signed_files(runtime)
        factory.recheck(ROOT, source_proof)
        for rel, pin in runtime['history_unchanged'].items():
            require(sha(raw(ROOT / rel, 16777216)) == pin, 'current_history_CAS')
        for row in runtime['launcher_plan']['launchers']:
            require(sha(raw(Path(row['target']))) == row['after_sha256'], 'current_four_launchers_CAS')
        checked(runtime['launcher_plan']['receiver_config_unchanged'])
        require(M.resolve(ROOT, policy) == scope, 'current_M_scope')
        admission(S, F, Reopen, policy, prospective, descriptor, datetime.now(timezone.utc))
        require(raw(ROOT / '09_configs/research_programs_v1.json', 16777216) == expected, 'current_locked_registry_CAS')
    recheck(before)
    return {'before': before, 'after': after, 'runtime': runtime_ref, 'actor': actor_ref,
        'consumption': consumption_ref,
        'review': review_ref, 'policy': policy_ref, 'descriptor': descriptor_ref,
        'receiver_config': runtime['launcher_plan']['receiver_config_unchanged'], '_recheck': recheck}


def locks():
    return (Path('/run/lock/quant-fabric-research-observer.lock'),
        ROOT / '14_ledgers/.research_development_supply.lock',
        ROOT / '14_ledgers/.research_program_admission.lock',
        ROOT / '09_configs/research_settlement_receiver_state/.lock')


def quiescent(retained):
    require(not retained.command('systemctl', 'list-units', 'qf-native-*', 'qf-settlement-*',
        '--state=active,activating,deactivating', '--no-legend', '--plain', '--no-pager').strip(),
        'no_native_or_receiver_parallel')


def commit(plan, retained):
    target = ROOT / '09_configs/research_programs_v1.json'
    require(not (HERE / 'activation/attempt.json').exists(), 'no_reentry_unknown_effects')
    require(raw(target, 16777216) == plan['before'], 'final_registry_CAS')
    checked(plan['receiver_config'])
    attempt = {'schema_version': 'same_policy_activation_attempt_v1', 'scope': SCOPE,
        'runtime': plan['runtime'], 'actor': plan['actor'], 'software_review': plan['review'],
        'consumption': plan['consumption'],
        'before_sha256': sha(plan['before']), 'after_sha256': sha(plan['after']), 'no_retry': True}
    exclusive(HERE / 'activation/registry-before.json', plan['before'])
    exclusive(HERE / 'activation/registry-prospective.json', plan['after'])
    exclusive(HERE / 'activation/attempt.json', attempt)
    owner_stop_attempted, writes_started = False, False
    try:
        quiescent(retained)
        plan['_recheck'](plan['before'])
        owner_stop_attempted = True
        retained.stop_owners()
        quiescent(retained)
        plan['_recheck'](plan['before'])
        require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= FLOOR, 'post_drain_4GiB_floor')
        writes_started = True
        retained.atomic(target, plan['after'], target.stat().st_mode & 0o777)
        require(raw(target, 16777216) == plan['after'], 'atomic_CAS_readback')
        checked(plan['receiver_config'])
        retained.command('systemctl', 'daemon-reload')
        health = retained.start_owners_serialized(retained.owner_readiness_budget())
        require(health['status'] == 'ok', 'original_owner_health')
        quiescent(retained)
        plan['_recheck'](plan['after'])
        receipt = dict(attempt, schema_version='same_policy_material_activation_v1',
            at=datetime.now(timezone.utc).isoformat(), policy=plan['policy'], material=plan['descriptor'],
            historical_observation_only=True, requires_current_readback=True,
            new_allocation=False, resource_change=False, refund=False, refill=False,
            manual_dispatch=False, model_call=False, database_restored=False,
            future_receiver_status='PENDING_SEPARATE_NOT_ADMISSION_GATE',
            next_consumer='Existing natural observer ONLY', health=health)
        # Receipt last, while all four locks still prevent a new reservation.
        exclusive(HERE / 'activation/receipt.json', receipt)
        return receipt
    except BaseException as error:
        recovery = {'status': 'OWNER_RECOVERY_UNKNOWN' if owner_stop_attempted else
            'NO_OWNER_OR_REGISTRY_ACTION_BEFORE_STOP', 'database_restored': False}
        try:
            if owner_stop_attempted:
                recovery = retained.recover_after_failure({}, target, plan['before'], plan['after'], writes_started, error)
        finally:
            exclusive(HERE / 'activation/failure.json', dict(attempt, error=type(error).__name__,
                recovery=recovery, receipt_not_current_proof=True, automatic_retry=False))
        raise


def main():
    require(sys.platform == 'linux' and ROOT.resolve() == ROOT and HERE == EXPECTED
        and HERE.resolve() == HERE and Path(__file__).resolve() == HERE / 'activate.py', 'Main_actual_Hub_only')
    parser = argparse.ArgumentParser()
    for name in ('runtime', 'acceptance', 'software-review'):
        parser.add_argument('--' + name, type=Path, required=True)
        parser.add_argument('--' + name + '-sha256', required=True)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    def ref(path, pin):
        require(path.is_relative_to(ROOT / '04_reports'), 'report_input')
        return {'path': str(path.relative_to(ROOT)), 'sha256': pin}
    runtime_ref = ref(args.runtime, args.runtime_sha256)
    actor_ref = ref(args.acceptance, args.acceptance_sha256)
    review_ref = ref(args.software_review, args.software_review_sha256)
    U = module(UTILITY, UTILITY_PIN)
    R = U.retained_helpers()
    R.OUT = HERE / 'activation'
    with ExitStack() as stack:
        for path in locks():
            stream = stack.enter_context(path.open('a'))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not (HERE / 'activation/attempt.json').exists(), 'no_reentry')
        require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= FLOOR, '4GiB_floor')
        quiescent(R)
        for service in U.SERVICES:
            R.command('systemctl', 'is-active', '--quiet', service)
        plan = assess(actor_ref, runtime_ref, review_ref)
        if args.check_only:
            print(json.dumps({'verified': True, 'activated': False, 'future_receiver_status': 'PENDING'}))
            return
        require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= FLOOR, 'fenced_4GiB_floor')
        print(json.dumps(commit(plan, R)))


if __name__ == '__main__':
    main()
