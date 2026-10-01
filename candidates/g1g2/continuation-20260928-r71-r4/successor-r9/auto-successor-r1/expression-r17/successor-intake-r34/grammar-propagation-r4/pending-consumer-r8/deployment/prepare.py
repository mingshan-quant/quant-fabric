"""Main-only preparation: own reports only, no deployment or authority mutation."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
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


def prepare(resource_pin):
    C.actual_only()
    C.require(resource_pin == C.RESOURCE_PIN, 'Main_exact_prepared_resource_pin')
    factory, prior, proof = C.source58()
    resource_ref = {'path': str(C.RESOURCE.relative_to(C.ROOT)), 'sha256': resource_pin}
    resource = json.loads(C.checked(resource_ref))
    C.require(resource['schema_version'] == 'same_mission_delta_review_resource_v2'
        and resource['mission'] == 'CODEX-QUANT-ROOT-ASCENT-20260909'
        and resource['limits'] == dict(historical_debits=58, additional_calls=2, global_total=60,
            parallel=1, paid_retries=0, max_turns=24, run_seconds=300, timeout=330)
        and all(resource[k] is False for k in ('automatic_retry','economic_allocation','refund','refill'))
        and resource['native_sandbox_unchanged'] is True and resource['historical_charges_retained'] is True,
        'exact_r8_resource')
    C.require(C.ROOT/resource['runtime']['path'] == C.QUAL/'scoped_review_r8.py', 'r8_driver_path')
    C.checked(resource['runtime'])
    for phase, directory in (('qualification','review'),('runtime','runtime-review')):
        C.require(resource['purposes'][phase] == dict(run_id='pending-consumer-r8-'+phase+'-qual',
            target_path=str((C.HERE/directory/'manifest.json').relative_to(C.ROOT)),
            request_path=str((C.QUAL/(phase+'-request.txt')).relative_to(C.ROOT))), 'exact_r8_purposes')
    registry = C.raw(C.ROOT/'09_configs/research_programs_v1.json')
    pointer = json.loads(registry)['development_supply']
    scope = prior['consumer_migration_scope']
    C.require(pointer.get('enabled') is True and {k:pointer[k] for k in ('path','sha256')} == scope['policy'],
              'same_current_policy11')
    migration = json.loads(C.checked(pointer['consumer_migration']))
    C.require(migration['scope'] == scope, 'unchanged_active_migration')
    for name, pin in proof['source_pins'].items():
        C.require(C.sha(C.raw(C.ROOT/'10_scripts'/name)) == pin, 'current24')
    bridge = C.OWN/'candidate/10_scripts/observer_candidate_bridge.py'
    adapter = C.OWN/'pending_decision_adapter.py'
    C.require(C.sha(C.raw(bridge)) == C.BRIDGE_PIN and C.sha(C.raw(adapter)) == C.ADAPTER_PIN,
              'frozen_owner_candidates')
    probe = C.HERE/'runtime_probe.py'
    owners = C.owner_delta(prior['consumer_owner_scope'], C.BRIDGE_PIN, C.ADAPTER_PIN, C.sha(C.raw(probe)))
    original_bridge = C.ROOT/'10_scripts/observer_candidate_bridge.py'
    C.require(C.sha(C.raw(original_bridge)) == C.BRIDGE_OLD, 'original_bridge_CAS')
    C.exclusive(C.HERE/'preimage/observer_candidate_bridge.py', C.raw(original_bridge))
    C.exclusive(C.HERE/'review/consumer_owner_scope.json', owners)
    C.exclusive(C.HERE/'review/registry-before.json', registry)
    plan = json.loads(json.dumps(prior['launcher_plan']))
    old_prefix = plan['new_prefix']
    old_owner = C.R4/'deployment/review/consumer_owner_scope.json'
    C.require(json.loads(C.raw(old_owner)) == prior['consumer_owner_scope'], 'original_owner_file')
    old_owner_pin = C.sha(C.raw(old_owner))
    new_owner = C.HERE/'review/consumer_owner_scope.json'
    C.require(old_prefix.count(str(old_owner)) == 1 and old_prefix.count(old_owner_pin) == 1,
              'actual_existing_owner_prefix')
    new_prefix = old_prefix.replace(str(old_owner), str(new_owner), 1).replace(old_owner_pin, C.sha(C.raw(new_owner)), 1)
    old_scope = C.R4/'deployment/review/consumer_migration_scope.json'
    C.require(str(old_scope) in new_prefix and C.sha(C.raw(old_scope)) in new_prefix
              and json.loads(C.raw(old_scope)) == scope, 'source_scope_unchanged')
    C.require(len(plan['launchers']) == 4 and len({r['target'] for r in plan['launchers']}) == 4,
              'original_four_launchers')
    launchers = []
    for row in plan['launchers']:
        target = Path(row['target'])
        body = C.raw(target)
        C.require(C.sha(body) == row['after_sha256'], 'latest_original_launcher')
        staged = C.HERE/'launchers'/target.name
        replacement = C.prefix_only(body, row['after_sha256'], old_prefix, new_prefix)
        C.exclusive(C.HERE/'preimage/launchers'/target.name, body)
        C.exclusive(staged, replacement)
        launchers.append(dict(target=str(target), before_sha256=C.sha(body),
            after_sha256=C.sha(replacement), staged_path=str(staged.relative_to(C.ROOT))))
    # Bridge is the sole changed production owner; all other owner pins stay exact.
    unchanged = dict(plan['unchanged_production_owner_pins'])
    unchanged.pop(str(original_bridge), None)
    plan.update(old_prefix=old_prefix, new_prefix=new_prefix, launchers=launchers,
                unchanged_production_owner_pins=unchanged)
    C.checked(plan['receiver_config_unchanged'])
    C.exclusive(C.HERE/'review/launcher-plan.json', plan)
    history = dict(prior['history_unchanged'])
    request2 = C.ROOT/Path(scope['policy']['path']).parent/'requests/002/request.json'
    C.require(C.sha(C.raw(request2)) == C.REQUEST2_PIN and not request2.with_name('decision.json').exists(),
              'actual_pending002_not_already_decided')
    history[str(request2.relative_to(C.ROOT))] = C.REQUEST2_PIN
    model = C.R4/'worker-proposal002-evidence.json'
    C.require(C.sha(C.raw(model)) == C.MODEL_PIN, 'actual002_model_copy')
    for rel, pin in history.items():
        C.require(C.sha(C.raw(C.ROOT/rel)) == pin, 'unchanged_history')
    manifest = C.fresh_manifest(prior)
    manifest.update(manifest_id='pending-consumer-r8-owner-only',
        registry_role='CURRENT_FROZEN_DELIVERY', prior_manifest=C.ref(C.PRIOR),
        prior_acceptance=C.ref(C.ACTOR58), consumer_migration_scope=scope,
        consumer_owner_scope=owners, original_source_pins=dict(proof['source_pins']),
        candidate_sources={'observer_candidate_bridge.py': C.ref(bridge),
                           'pending_decision_adapter.py': C.ref(adapter)},
        launcher_plan=plan, history_unchanged=history,
        scoped_review_resource=resource, scoped_review_resource_reference=resource_ref,
        source24_unchanged=True, changed_source_count=0, changed_owner_count=1,
        program_registry_before=C.ref(C.HERE/'review/registry-before.json'),
        source_scope_reference=C.ref(old_scope), owner_scope_reference=C.ref(new_owner),
        pending_request=C.ref(request2), proposal002_evidence=C.ref(model),
        original_scope_acceptance_unchanged=pointer['consumer_migration'],
        future_receiver_authority='PENDING_NOT_CHANGED_OR_GRANTED',
        deployment_authorization='ONLY_GENUINE_H59_OWNER_ACCEPTANCE_AND_LOCKED_MAIN_CAS')
    C.gate(manifest, datetime.now(timezone.utc))
    actor = json.loads(C.raw(C.ACTOR58))
    paths = [C.PRIOR, C.ACTOR58, C.ROOT/actor['signature']['path'],
        C.ROOT/actor['registry_readback']['path'], C.FACTORY, C.R18, old_owner, old_scope,
        C.ROOT/pointer['consumer_migration']['path'], bridge, adapter, model, request2,
        C.RESOURCE, C.GUARD, C.ROOT/resource['runtime']['path'], C.QUAL/'consume_review_r8.py',
        C.QUAL/'qualification-request.txt', C.QUAL/'runtime-request.txt',
        *[C.HERE/n for n in ('common.py','prepare.py','deploy.py','runtime_probe.py','test_helpers.py','HANDOFF.md')],
        C.HERE/'review/consumer_owner_scope.json', C.HERE/'review/registry-before.json',
        C.HERE/'review/launcher-plan.json', C.HERE/'preimage/observer_candidate_bridge.py',
        *[C.ROOT/'10_scripts'/name for name in proof['source_pins']],
        *[C.ROOT/rel for rel in history],
        *[C.HERE/'launchers'/Path(r['target']).name for r in launchers],
        *[C.HERE/'preimage/launchers'/Path(r['target']).name for r in launchers]]
    manifest['files'] = C.unique(paths)
    C.exclusive(C.HERE/'review/manifest.json', manifest)
    return C.ref(C.HERE/'review/manifest.json')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--resource-sha256', required=True)
    print(json.dumps(prepare(p.parse_args().resource_sha256)))
