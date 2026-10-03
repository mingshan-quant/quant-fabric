"""Versioned engineering drycheck/CAS candidate. Cloud never executes main.

Construction is unsigned. Adoption requires real original-Hermes acceptance;
the installed code remains held without separate current runtime permission.
Original service/drain/recovery helpers are mandatory, never recreated here.
"""
import argparse
import ast
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import types

import assemble as A

ROOT = Path('/opt/quant-fabric')
NS = Path(A.REL)
R4 = NS.parent.parent
BASE = R4.parent.parent
REGISTRY = Path('09_configs/research_programs_v1.json')
FLOOR = 4294967296
SCOPE = 'SOURCE24_INITIAL_TRANSPORT_V2_HELD_CODE_SWITCH'
PINS = {
    'common': ('pending-consumer-r8/deployment/common.py', '0877d9977c39d49300d6a92ad1ac344ba22aa7a8be71a8205a194435a69663a3'),
    'recovery': ('deployment/deploy.py', '00f05b65fb58a7bedf9b08a882b060c369c9a49ccec3fa35f58385a24bad012e'),
}


def require(ok, reason):
    if not ok:
        raise ValueError('transport_qualified:' + reason)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False)+'\n').encode()


def raw(path):
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        body = stream.read(2097153)
    require(len(body) <= 2097152, 'read_bound')
    return body


def checked(root, ref):
    require(type(ref) is dict and set(ref) == {'path','sha256'}, 'reference_shape')
    p = Path(ref['path'])
    require(not p.is_absolute() and '..' not in p.parts, 'reference_path')
    body = raw(root/p)
    require(sha(body) == ref['sha256'], 'reference_pin')
    return body


def load(path, pin):
    body = raw(path)
    require(sha(body) == pin, 'helper_pin:' + str(path))
    m = types.ModuleType('_transport_fixed_' + path.stem)
    m.__file__ = str(path)
    exec(compile(body, str(path), 'exec', dont_inherit=True), m.__dict__)
    return m


def held_registry(before, scope, migration_ref):
    registry = json.loads(before)
    pointer = registry['development_supply']
    require(pointer.get('enabled') is True
            and {k:pointer[k] for k in ('path','sha256')}
                == {k:scope['policy'][k] for k in ('path','sha256')}, 'current_enabled_policy')
    require('consumer_migration' not in pointer and 'initial_transport_runtime' not in pointer,
            'unfenced_existing_migration_or_runtime')
    pointer['consumer_migration'] = migration_ref
    pointer['material_reopen_admission_enabled'] = False
    pointer['initial_transport_admission_enabled'] = False
    return encode(registry)


def acceptance(root, factory, actor_ref, manifest_ref):
    name, pin = PINS['common']
    common = load(root/R4/name, pin)
    # Exact existing Root/HMAC/latest Registry/actor implementation.
    return common.acceptance(factory, actor_ref, root/manifest_ref['path'])


def drycheck(root, manifest_ref, actor_ref, factory, built=None):
    """No durable writes, services, reservations or future runtime receipt."""
    require(manifest_ref['path'] == str(NS/'review-v2/manifest.json'), 'owned_qualification_path')
    signed = checked(root, manifest_ref)
    actor = acceptance(root, factory, actor_ref, manifest_ref)
    manifest = json.loads(signed)
    require(manifest.get('scope') == SCOPE and manifest.get('registry_role') == 'CURRENT_FROZEN_DELIVERY'
            and manifest.get('deployment_authorization') == 'INSTALL_EXACT_SOURCE24_V2_HELD'
            and manifest.get('paid_calls') == 0 and type(manifest.get('paid_calls')) is int
            and manifest.get('Worker_runs') == 0 and type(manifest.get('Worker_runs')) is int
            and manifest.get('request002_release') is False
            and manifest.get('new_allocation') is False and manifest.get('economic_dispatch') is False,
            'exact_held_engineering_permission')
    required_code = [NS/'qualified_deploy.py',NS/'assemble.py',NS/'inputs/index.json',
                     NS.parent/'assemble_transport_candidate.py',
                     NS.parent/'loader-integration-r1/prewrite_r14.py',
                     NS.parent/'loader-reentry-r2/installed_sources34.py',
                     R4/PINS['common'][0],R4/PINS['recovery'][0],
                     BASE/'rollout-r18/deploy_accepted.py',BASE/'layout-resume-r24/deploy_accepted.py',
                     BASE/'rollout-r18/retained/deploy_accepted.py',
                     BASE/'rollout-r18/retained/legacy_terminal_guard.py']
    rows = manifest['files']
    require(type(rows) is list and 0 < len(rows) <= 128
            and len({r['path'] for r in rows}) == len(rows), 'unique_bounded_files')
    for path in required_code:
        matching = [r for r in rows if r['path'] == str(path)]
        require(len(matching) == 1 and matching[0]['sha256'] == sha(raw(root/path)),
                'signed_deployment_code:' + str(path))
    # This is an adoption gate, not a construction/review prerequisite and not
    # a research financial quota. Cloud never creates the referenced decision.
    permission = manifest['engineering_permission']
    resource = json.loads(checked(root,permission['resource']))
    require(resource == permission['resource_snapshot']
            and resource.get('mission') == 'CODEX-QUANT-ROOT-ASCENT-20260909'
            and resource.get('status') == 'AUTHORIZED'
            and resource.get('issued_by') == 'cloud-hub-01 / Hermes', 'genuine_engineering_decision')
    limits = dict(held_code_switches=1,paid_calls=0,Worker_runs=0,economic_executions=0)
    purpose = dict(namespace=str(NS),deployer_sha256=sha(raw(root/NS/'qualified_deploy.py')),
                   limits=limits,request002_release=False,new_allocation=False)
    require(resource.get('purposes',{}).get('transport-held-code-switch') == purpose
            and permission.get('limits') == limits
            and all(type(permission['limits'][key]) is int for key in limits),
            'applicable_transport_permission_not_retirement_or_spent_review')
    at = datetime.now(timezone.utc)
    created = datetime.fromisoformat(resource['created_at'].replace('Z','+00:00'))
    expires = datetime.fromisoformat(resource['expires_at'].replace('Z','+00:00'))
    require(created.tzinfo is not None and expires.tzinfo is not None
            and created <= at < expires, 'current_engineering_decision')
    built = A.build() if built is None else built
    scope, policy = built['scope'], built['policy']
    require(manifest['consumer_migration_scope'] == scope and manifest['consumer_owner_scope'] == built['owner'], 'exact_rebuilt_scope_owner')
    require(scope['schema_version'] == 'research_supply_consumer_migration_v4_initial_transport'
            and len(scope['original_source_pins']) == len(scope['replacement_source_pins']) == 24
            and set(scope['original_source_pins']) == set(scope['replacement_source_pins'])
            and {n for n in scope['original_source_pins'] if scope['original_source_pins'][n] != scope['replacement_source_pins'][n]}
                == set(A.retained().CHANGED), '24_exact_three')
    now = datetime.now(timezone.utc)
    require(datetime.fromisoformat(policy['not_before'].replace('Z','+00:00')) <= now
            < datetime.fromisoformat(policy['expires_at'].replace('Z','+00:00')), 'current_research_policy')
    require(sha(checked(root, {k:scope['policy'][k] for k in ('path','sha256')}))
            == A.retained().POLICY_SHA, 'unchanged_successor12_policy')
    # Current source proof uses the fixed source identity, not policy epoch or
    # old engineering-review resource. No claims about remaining research quota.
    if not hasattr(factory, '_transport_proof'):
        _, proof = factory.installed(root, root/A.retained().SOURCE_AUTHORITY['manifest']['path'], A.retained().SOURCE60_SHA)
        factory._transport_proof = proof
    else:
        proof = factory.recheck(root, factory._transport_proof)
    require(proof['source_pins'] == scope['original_source_pins'], 'current_source60_closure')
    receiver = manifest['receiver_config_unchanged']
    require(receiver['path'] == '09_configs/research_settlement_receiver.json'
            and json.loads(checked(root,receiver)).get('enabled') is False,
            'preserve_current_accepted_retired_receiver')
    before = raw(root/REGISTRY)
    require(sha(before) == built['preconditions']['original_registry']['sha256'], 'registry_CAS')
    for reference in scope['prior_rejection'].values():
        checked(root, reference)  # Preserved old request001/decision, never rebuilt.
    require(set(manifest['candidate_sources']) == set(A.retained().CHANGED), 'three_candidate_sources')
    changed = {}
    for name, pin in scope['original_source_pins'].items():
        target = root/'10_scripts'/name
        require(sha(raw(target)) == pin, 'source_CAS:' + name)
        if name in manifest['candidate_sources']:
            ref = manifest['candidate_sources'][name]
            require(ref == dict(path=str(NS/'candidate'/name),sha256=scope['replacement_source_pins'][name]), 'candidate_pin_and_path')
            changed[target] = checked(root, ref)
    for key, body in built['descriptors'].items():
        require(checked(root, scope['replacement_descriptors'][key]) == body, 'descriptor_exact:' + key)
    require(len(built['launchers']) == 4, 'four_launchers')
    for row in built['launchers']:
        target = Path(row['target'])
        require(raw(target) == row['before'] and sha(row['before']) == row['before_sha256'], 'launcher_CAS')
        require(row['after'] == row['before'].replace(built['old_prefix'].encode(), built['new_prefix'].encode(), 1)
                and row['before'].count(built['old_prefix'].encode()) == 1, 'prefix_only')
        changed[target] = row['after']
    require(checked(root, manifest['owner_adapter']) == built['adapter']
            and manifest['owner_adapter']['path'] == str(NS/'candidate/pending_decision_adapter.py'), 'owner_adapter')
    for path, pin in built['owner']['entrypoints'].items():
        require(sha(raw(Path(path))) == pin, 'current_owner_pin')
    for row in manifest['files']:
        body = checked(root, {k:row[k] for k in ('path','sha256')})
        require(row['bytes'] == len(body) and type(row['bytes']) is int, 'qualified_file_bytes')
    migration = encode(dict(schema_version=scope['schema_version'],scope=scope,acceptance=actor_ref))
    migration_ref = dict(path=str(NS/'accepted/consumer_migration.json'),sha256=sha(migration))
    after = held_registry(before, scope, migration_ref)
    require(json.loads(after)['development_supply']['enabled'] is True, 'resolver_stays_enabled')
    require(os.statvfs(root).f_bavail * os.statvfs(root).f_frsize >= FLOOR, '4GiB_floor')
    return dict(manifest=manifest_ref,actor=actor_ref,scope=scope,changed=changed,
                before=before,after=after,migration=migration,migration_ref=migration_ref,
                authorization_actor=actor,receiver_config_unchanged=receiver)


def lock_paths(root):
    return (Path('/run/lock/quant-fabric-research-observer.lock'),
            root/'14_ledgers/.research_development_supply.lock',
            root/'14_ledgers/.research_program_admission.lock',
            root/'09_configs/research_settlement_receiver_state/.lock')


def guarded_recovery(root):
    name, pin = PINS['recovery']
    body = raw(root/R4/name)
    require(sha(body) == pin, 'original_recovery_pin')
    functions = [n for n in ast.parse(body).body if isinstance(n,ast.FunctionDef) and n.name == 'guarded_recovery']
    require(len(functions) == 1, 'original_recovery_shape')
    namespace = {'require':require}
    exec(compile(ast.Module(body=functions,type_ignores=[]),str(root/R4/name),'exec'),namespace)
    return namespace['guarded_recovery']


def transact(root, verify, quiescent, R, recovery, locks=None, cas=None):
    """Original four fences, exclusive attempt, redrain/CAS, registry last.

    A hard process death preserves intent/preimages and forbids automatic
    reentry. Original onsite integrator must resolve it; no new recovery daemon.
    """
    plan = verify()
    quiescent()
    if cas is None:
        # Reuse the immutable existing byte-CAS implementation; no retirement
        # entry or retirement scope is invoked. Its pre-replace/readback checks
        # also protect these exact code/launcher/registry files under four locks.
        cas = load(root/NS.parent/'loader-integration-r1/prewrite_r14.py',
                   'ca15df1fbaf50418a4221d49e152425b47ddd830b80be5f26d209e18c987deab').atomic_exact
    with ExitStack() as stack:
        for path in lock_paths(root) if locks is None else locks:
            require(path.resolve() == path and path.is_file(), 'existing_original_lock')
            stream = stack.enter_context(path.open('rb'))
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        plan = verify()
        quiescent()
        owned = root/NS/'accepted'
        attempt = owned/'deployment-attempt.json'
        require(not attempt.exists(), 'attempt_exists_no_automatic_retry')
        old = {p:(raw(p),p.stat().st_mode & 0o777) for p in plan['changed']}
        for index,(path,(body,mode)) in enumerate(old.items()):
            R.atomic(owned/'preimages'/str(index),body,mode)
        # Retained atomic helper creates a durable attempt before service effects.
        R.atomic(attempt,encode(dict(manifest=plan['manifest'],actor=plan['actor'],
            preimages=[dict(target=str(p),file='preimages/'+str(i),sha256=sha(b),mode=m)
                       for i,(p,(b,m)) in enumerate(old.items())],
            registry_before_sha256=sha(plan['before']),registry_after_sha256=sha(plan['after']),
            automatic_retry=False,dispatch=False,paid_calls=0,Worker_runs=0)))
        U = types.SimpleNamespace(raw=raw)
        started = False
        try:
            R.stop_owners()
            quiescent()
            require(verify() == plan, 'fenced_redrain_recheck')
            R.atomic(owned/'consumer_migration.json',plan['migration'])
            started = True
            for path,body in plan['changed'].items():
                require(raw(path) == old[path][0], 'last_source_CAS')
                cas(path,old[path][0],body)
                require(raw(path) == body, 'source_readback')
            require(raw(root/REGISTRY) == plan['before'], 'registry_last_CAS')
            cas(root/REGISTRY,plan['before'],plan['after'])
            for path,body in plan['changed'].items():
                require(raw(path) == body, 'before_restart_owned_bytes')
            require(raw(root/REGISTRY) == plan['after'], 'held_registry_readback')
            R.command('systemctl','daemon-reload')
            health = R.start_owners_serialized(R.owner_readiness_budget())
            require(raw(root/REGISTRY) == plan['after'], 'held_registry_after_restart')
            for path,body in plan['changed'].items():
                require(raw(path) == body, 'after_restart_owned_bytes')
            result = dict(status='SOURCE24_TRANSPORT_DEPLOYED_HELD',manifest=plan['manifest'],
                migration=plan['migration_ref'],scope_sha256=sha(encode(plan['scope'])),
                replacement_source_pins=plan['scope']['replacement_source_pins'],
                launcher_pins={str(p):sha(b) for p,b in plan['changed'].items() if p.name not in plan['scope']['replacement_source_pins']},
                health=health,initial_transport_admission_enabled=False,
                runtime_qualified=False,request002_release=False,dispatch=False,paid_calls=0,Worker_runs=0)
            if 'receiver_config_unchanged' in plan:
                checked(root,plan['receiver_config_unchanged'])
                result['receiver_config_unchanged'] = plan['receiver_config_unchanged']
            R.atomic(owned/'deployment.json',encode(result))
            return result
        except BaseException as error:
            recovery(U,R,old if started else {},plan['changed'],root/REGISTRY,
                     plan['before'],plan['after'],True,error)
            raise


def native_helpers(root):
    P = load(root/BASE/'layout-resume-r24/deploy_accepted.py',
             '1db585acab20a92ea7434bf071f043ac1003c1256442c71508f25ffe021f3a45')
    U = load(root/BASE/'rollout-r18/deploy_accepted.py',
             '259ee3bc6f15e1c0fb99c84ea851cf31fff6375c799e3b534541ff6fc27bac73')
    # Original R24.helpers selects this same R18 through an old manifest row.
    # Pin selection is explicit here and must be adopted in the NEW signature;
    # no old review-resource/manifest is treated as current permission.
    require((root/BASE/'rollout-r18/retained/deploy_accepted.py').is_file(),
            'exact_observed_retained_first_branch')
    R = U.retained_helpers()
    require(R.SERVICES == ('quant-fabric-self-operating-daemon.service','cloud-hub-api.service','cloud-hub-api-tls.service'), 'exact_original_service_owners')
    R.OUT = root/NS/'accepted'
    factory = load(root/NS.parent/'loader-reentry-r2/installed_sources34.py',
                   'c367980c16a754e0eac664be6b2fe2a1cbe5a8052ebe9d7999c502c0d19c9def')
    return factory,R,lambda:P.quiescent(U,R)


def main():
    require(sys.platform == 'linux' and Path(__file__).resolve() == ROOT/NS/'qualified_deploy.py', 'original_Mac_actual_Hub_only')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest-sha256',required=True)
    parser.add_argument('--actor-path',required=True)
    parser.add_argument('--actor-sha256',required=True)
    parser.add_argument('--apply-held',action='store_true')
    args = parser.parse_args()
    factory,R,quiet = native_helpers(ROOT)
    verify = lambda:drycheck(ROOT,dict(path=str(NS/'review-v2/manifest.json'),sha256=args.manifest_sha256),
                            dict(path=args.actor_path,sha256=args.actor_sha256),factory)
    if not args.apply_held:
        verify();quiet()
        print(json.dumps(dict(status='QUALIFIED_DRYCHECK_HELD_ONLY',production_written=False,runtime_qualified=False,request002_release=False)))
    else:
        print(json.dumps(transact(ROOT,verify,quiet,R,guarded_recovery(ROOT))))


if __name__ == '__main__':
    main()
