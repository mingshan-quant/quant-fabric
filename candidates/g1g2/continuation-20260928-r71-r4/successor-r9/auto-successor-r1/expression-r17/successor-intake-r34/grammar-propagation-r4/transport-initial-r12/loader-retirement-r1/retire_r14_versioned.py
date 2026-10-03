"""Separate retirement candidate; never infer write authority from prewrite.

All mutation/CAS/rollback/proof/inventory/fence code is the fixed original
engine. A distinct original-Hermes accepted retirement manifest must adopt
the exact candidate and a real, current, single-event resource decision.
This module does not build a resource, sign, dispatch or change Registry.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import types

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
NAMESPACE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/loader-retirement-r1')
ENGINE = NAMESPACE.parent / 'loader-integration-r1/prewrite_r14.py'
ENGINE_SHA = 'ca15df1fbaf50418a4221d49e152425b47ddd830b80be5f26d209e18c987deab'
SCOPE = 'SOURCE24_LOADER_EXACT_R14_RETIREMENT_V1'
RESOURCE_SCHEMA = 'source24_exact_r14_retirement_resource_v1'


def require(ok, reason):
    if not ok:
        raise ValueError('loader_retirement:' + reason)


def load_engine(root):
    path = root / ENGINE
    require(root == ROOT and root.resolve() == root and path.resolve() == path
            and path.is_file(), 'fixed_engine_path')
    with path.open('rb') as stream:
        body = stream.read(131073)
    require(len(body) <= 131072 and hashlib.sha256(body).hexdigest() == ENGINE_SHA,
            'fixed_engine_pin')
    value = types.ModuleType('_fixed_readonly_prewrite_engine')
    value.__file__ = str(path)
    exec(compile(body, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def authorize(e, root, helper, args, plan, before, after):
    """Original signer/latest Registry first; distinct scope/resource second.

One new accepted manifest covers both this candidate and the supplied real
resource file/snapshot. No extra synthetic signing chain is introduced.
"""
    path = e.physical(root, Path(args.retirement_manifest))
    signature = e.physical(root, Path(args.retirement_signature))
    require(path.is_relative_to(root / NAMESPACE / 'qualification')
            and path.name == 'manifest.json'
            and signature.parent == root / '15_hub_acceptance', 'retirement_authority_paths')
    adapter, runtime, _, _ = helper.original_authority(root)
    h, _, _, registry, _, _ = runtime
    sig, event = adapter._accepted(h, registry, root, path, signature, args.retirement_event_id)
    raw = e.read(path)
    signed = h.decode(h.checked_ref(root, sig))
    require(signed['manifest_sha256'] == e.digest(raw)
            and signed['decision'] in {'ACCEPTED', 'ACCEPTED_WITH_NOTES'}, 'retirement_signed_bytes')
    value = e.decode(raw)
    candidate = e.ref(root, NAMESPACE / 'retire_r14_versioned.py')
    engine_ref = dict(path=str(ENGINE), sha256=ENGINE_SHA)
    require(value.get('scope') == SCOPE and value.get('registry_role') == 'CURRENT_FROZEN_DELIVERY'
            and value.get('production_execution') is True
            and value.get('transport_release') is False
            and value.get('economic_allocation') is False
            and value.get('resource_reuse') is False
            and value.get('new_allocation') is False
            and value.get('active_root_sha256') == registry.root_sha256()
            and value.get('candidate_sources') == {'loader_retirement_r1': candidate},
            'distinct_retirement_scope_not_prewrite')
    scope = value['loader_retirement_r1']
    qualification = {key: plan['qualification'][key]
                     for key in ('manifest', 'signature', 'registry_event_id')}
    targets = dict(active_config=str(e.ACTIVE), owned=str(e.OWNED),
                   registration=str(e.CONTROL / 'registration-result.json'),
                   completion=str(e.CONTROL / 'completion.json'))
    require(scope['candidate'] == candidate and scope['engine'] == engine_ref
            and scope['loader_binding'] == e.LOADER_BINDING_REF
            and scope['original_qualification'] == qualification
            and scope['event_id'] == e.EVENT and scope['targets'] == targets
            and scope['actions'] == ['RETIRE_EXHAUSTED_EXACT_EPOCH', 'ROLLBACK_OWNED_CONFIG_ONLY']
            and scope['config_before_sha256'] == e.digest(before)
            and scope['config_after_sha256'] == e.digest(after), 'retirement_exact_binding')
    resource_ref = scope['resource_decision']
    require(resource_ref['path'] == str(path.parent.relative_to(root) / 'resource-decision.json')
            and resource_ref != plan['qualified_resource_revision'], 'distinct_resource_not_spent_review')
    resource = e.decode(e.checked_ref(root, resource_ref))
    require(resource == scope['resource_snapshot'], 'signed_resource_snapshot')
    rollback_intent = (e.ref(root, e.OWNED / 'retirement-intent.json')
                       if args.rollback_config else None)
    require(scope['rollback_intent'] == resource['rollback_intent'] == rollback_intent,
            'explicit_owned_rollback_intent')
    for ref in (candidate, engine_ref, e.LOADER_BINDING_REF, resource_ref):
        e.checked_ref(root, ref)
        rows = [row for row in value['files'] if row.get('path') == ref['path']]
        require(len(rows) == 1 and rows[0]['sha256'] == ref['sha256'], 'signed_file:' + ref['path'])
    require(resource['schema_version'] == RESOURCE_SCHEMA
            and resource['mission'] == 'CODEX-QUANT-ROOT-ASCENT-20260909'
            and resource['issued_by'] == 'cloud-hub-01 / Hermes'
            and resource['status'] == 'AUTHORIZED'
            and isinstance(resource['resource_id'], str) and bool(resource['resource_id'])
            and resource['active_root_sha256'] == registry.root_sha256()
            and resource['event_id'] == e.EVENT
            and resource['candidate'] == candidate
            and resource['original_qualification'] == qualification
            and resource['actions'] == scope['actions']
            and resource['targets'] == targets
            and resource['config_before_sha256'] == e.digest(before)
            and resource['config_after_sha256'] == e.digest(after), 'real_resource_applicability')
    limits = dict(retirements=1, owned_config_rollbacks=1, paid_calls=0, Worker_runs=0)
    require(resource['limits'] == limits
            and all(type(resource['limits'][key]) is int for key in limits)
            and all(resource[key] is False for key in ('resource_reuse', 'new_allocation',
                'refill', 'refund', 'economic_allocation', 'transport_release', 'automatic_retry')),
            'resource_exact_zero_call_bounds')
    created, expires = map(e.timestamp, (resource['created_at'], resource['expires_at']))
    require(created <= datetime.now(timezone.utc) < expires, 'current_resource_window')
    return dict(manifest=e.ref(root, path.relative_to(root)), signature=sig,
                registry_event_id=args.retirement_event_id, registry_event_sha256=e.digest(event),
                resource_decision=resource_ref, scope=SCOPE)


def plan_inputs(e, root, helper, scope, qualification, proof):
    """Same original plan/replay checks; preserve all original plan fields."""
    intent_path = root / e.OWNED / 'retirement-intent.json'
    if not intent_path.exists():
        result = e.make_plan(root, helper, scope, qualification, proof)
        require(e.digest(e.encode(proof)) == result[0]['proof_sha256'], 'original_full_proof_hash')
        return result
    plan = e.decode(e.read(intent_path))
    e.require(plan['qualification'] == qualification and plan['event_id'] == e.EVENT,
              'replay_qualification_identity')
    before = e.read(e.physical(root, e.CONTROL / 'config.json'))
    after = e.encode(dict(e.decode(before), enabled=False))
    reg_bytes = e.encode(e.decode(e.read(e.physical(root, helper.POLICY / 'publication.json'))))
    completion_bytes = e.encode(dict(status='REGISTERED_AWAITING_ORIGINAL_OBSERVER', event_id=e.EVENT,
        registration={'path': str(e.CONTROL / 'registration-result.json'), 'sha256': e.digest(reg_bytes)},
        next_consumer='observer_candidate_bridge -> existing Worker API/lease/result',
        economic_result=False, autonomous_research_execution_proven=False))
    e.require(plan['config_before_sha256'] == e.digest(before)
        and plan['config_after_sha256'] == e.digest(after)
        and plan['registration_result_sha256'] == e.digest(reg_bytes)
        and plan['completion_sha256'] == e.digest(completion_bytes), 'replay_exact_plan')
    e.require(all(plan[key] == scope[key] for key in (
        'fenced_original_proof', 'qualified_resource_revision', 'qualified_native_intent',
        'failed_h64', 'retired_old_runtime_intent_path', 'recovery_contract', 'historical_qualification'))
        and e.digest(e.encode(proof)) == plan['proof_sha256'], 'replay_original_fenced_proof')
    return plan, proof, before, after, reg_bytes, completion_bytes


def run(root, args):
    e = load_engine(root)
    e.LOADER_BINDING_REF = dict(path=args.loader_binding_path, sha256=args.loader_binding_sha256)
    helper, scope, qualification = e.exact_scope(root, args.qualified_manifest,
        args.qualified_signature, args.qualified_event_id, e.OWNED / 'retire_epoch_r14.py')
    proof = e.fenced_baseline(root, helper)
    plan, proof, before, after, reg_bytes, completion_bytes = plan_inputs(
        e, root, helper, scope, qualification, proof)
    e.require(plan['config_before_sha256'] == scope['expected_config_sha256'], 'qualified_config_pin')
    authority = authorize(e, root, helper, args, plan, before, after)
    intent_path = root / e.OWNED / 'retirement-intent.json'
    if intent_path.exists():
        old_authority = plan.get('loader_retirement_authority')
        require(type(old_authority) is dict and old_authority.get('scope') == SCOPE,
                'owned_versioned_intent_authority')
        if not args.rollback_config:
            require(old_authority == authority, 'owned_versioned_intent_authority')
    else:
        require(not args.rollback_config, 'rollback_requires_owned_intent')
        plan = dict(plan, loader_retirement_authority=authority)
    e.wrapper_quiet(root)
    with e.fences():
        started = time.monotonic()
        e.recheck(root, helper, proof, plan, before, after, allow_after=intent_path.exists())
        e.wrapper_quiet(root)
        require(authorize(e, root, helper, args, plan, before, after) == authority,
                'retirement_authority_changed_under_fences')
        e.require(time.monotonic() - started <= 15, 'fenced_recheck_timeout_no_write')
        if args.rollback_config:
            result = e.restore_config_only(root, plan, before, after)
        else:
            # A completed retirement followed by a restored config is terminal,
            # even if rollback crashed before appending its receipt. Check under
            # the original fences; partial retirement without a receipt may resume.
            require(not (root / e.OWNED / 'retirement-receipt.json').exists()
                    or e.read(e.physical(root, e.ACTIVE)) == after,
                    'rolled_back_epoch_not_rearmed')
            result = e.phase_write(root, plan, before, after, reg_bytes, completion_bytes)
    return dict(result, loader_retirement_authority=authority,
                transport_released=False, economic_evidence=False)


def main():
    require(sys.platform == 'linux' and HERE == ROOT / NAMESPACE and HERE.resolve() == HERE,
            'actual_versioned_retirement_path_only')
    sys.path.insert(0, str(ROOT / '10_scripts'))
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('qualified-manifest', 'qualified-signature', 'qualified-event-id',
                 'loader-binding-path', 'loader-binding-sha256',
                 'retirement-manifest', 'retirement-signature', 'retirement-event-id'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--rollback-config', action='store_true')
    print(json.dumps(run(ROOT, parser.parse_args()), sort_keys=True))


if __name__ == '__main__':
    main()
