"""Read-only activation preflight; freeze a HELD plan, never change a live pointer.

Receiver resource successor authority is deliberately not manufactured here.
Main integrates the existing governance CAS only after closing that dependency.
"""
import argparse
import copy
from datetime import datetime, timezone
import json
from pathlib import Path

from contracts import ROOT, require, encoded, sha, FLOOR
from prepare import HERE, actual_only, helpers, freeze


def prospective_pointer(before, scope, descriptor_ref):
    value = json.loads(before)
    pointer = value['development_supply']
    require({k: pointer[k] for k in ('path', 'sha256')} == scope['policy']
        and pointer.get('enabled') is True and pointer.get('material_reopen_admission_enabled') is False
        and 'material_reopen' not in pointer, 'exact_held_policy11')
    require(pointer['consumer_migration']['path'] == str((HERE / 'accepted/consumer_migration.json').relative_to(ROOT)),
        'same_owned_migration')
    pointer['material_reopen'] = copy.deepcopy(descriptor_ref)
    pointer['material_reopen_admission_enabled'] = True
    return encoded(value)


def assess(U, P, runtime_actor, runtime_pin):
    runtime_path = HERE / 'runtime-review/manifest.json'
    P.accepted(U, runtime_actor, runtime_pin, runtime_path)
    runtime = json.loads(U.raw(runtime_path))
    U.verify_manifest_files(runtime)
    source_path = HERE / 'review/manifest.json'
    require(runtime['qualification_manifest'] == U.ref(source_path), 'same_signed_source')
    source_actor = runtime['qualification']
    P.accepted(U, ROOT / source_actor['path'], source_actor['sha256'], source_path)
    source = json.loads(U.raw(source_path))
    for key in ('consumer_migration_scope', 'consumer_owner_scope', 'launcher_plan',
        'history_unchanged', 'scoped_review_resource', 'scoped_review_resource_reference'):
        require(runtime[key] == source[key], 'same_qualified_delta:' + key)
    scope = source['consumer_migration_scope']
    policy = json.loads(U.checked(scope['policy']))
    require(datetime.now(timezone.utc) < datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00')), 'policy_deadline')
    for name, pin in scope['replacement_source_pins'].items():
        require(sha(U.raw(ROOT / '10_scripts' / name)) == pin, 'current_source:' + name)
    for row in source['launcher_plan']['launchers']:
        require(sha(U.raw(Path(row['target']))) == row['after_sha256'], 'current_launcher')
    for rel, pin in source['history_unchanged'].items():
        require(sha(U.raw(ROOT / rel)) == pin, 'original_history')
    receipt = json.loads(U.checked(runtime['deployment']))
    require(receipt['manifest'] == U.ref(source_path) and receipt['qualification'] == source_actor
        and receipt['probe'] == runtime['actual_probe'] and receipt['material_reopen_enabled'] is False
        and receipt['dispatch'] is False, 'actual_held_commit')
    exit_record = json.loads(U.checked(runtime['actual_probe']))
    require(exit_record['returncode'] == 0 and exit_record['timeout'] is False, 'actual_owner_exit')
    proof = json.loads(U.checked(exit_record['stdout']))
    candidate = runtime['reopen_candidate']
    require(proof['status'] == 'POLICY11_HELD_AUTHENTICATED_GRAMMAR_PASS'
        and proof['verify_only'] is False and proof['dispatch'] is False
        and proof['prospective_reopen'] == candidate and proof['raw_evidence_unchanged'] is True, 'actual_owner_proof')
    descriptor = json.loads(U.checked(candidate))
    before = U.raw(ROOT / '09_configs/research_programs_v1.json')
    pointer = json.loads(before)['development_supply']
    require(descriptor['expression_migration_reference'] == pointer['consumer_migration']
        and descriptor['prior_governance_negative_interpretation'] == scope['reopen_basis']['negative_interpretation_reference']
        and descriptor['prior_request'] == scope['reopen_basis']['prior_request']
        and descriptor['prior_decision'] == scope['reopen_basis']['prior_decision']
        and descriptor['max_new_requests'] == 1, 'signed_actual_reopen')
    require(any({k: r[k] for k in ('path', 'sha256')} == candidate for r in runtime['files']), 'runtime_signed_candidate')
    proposed = prospective_pointer(before, scope, candidate)
    return {'status': 'HELD_RECEIVER_SUCCESSOR_AUTHORITY_REQUIRED', 'runtime_manifest': U.ref(runtime_path),
        'runtime_actor': U.ref(runtime_actor), 'registry_before_sha256': sha(before),
        'registry_prospective_sha256': sha(proposed), 'reopen_candidate': candidate,
        'production_writes': 0, 'dispatch': False, 'model_calls': 0,
        'receiver_source_factory_dependency': source['receiver_source_factory_dependency'],
        'activation_permitted': False}


def main():
    actual_only()
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime-acceptance', type=Path, required=True)
    parser.add_argument('--runtime-acceptance-sha256', required=True)
    args = parser.parse_args()
    P, U = helpers()
    import os
    require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= FLOOR, '4GiB_floor')
    result = assess(U, P, args.runtime_acceptance, args.runtime_acceptance_sha256)
    print(json.dumps({'assessment': U.ref(freeze(HERE / 'activation/held-plan.json', result)),
        'activation_permitted': False, 'production_writes': 0}))


if __name__ == '__main__':
    main()
