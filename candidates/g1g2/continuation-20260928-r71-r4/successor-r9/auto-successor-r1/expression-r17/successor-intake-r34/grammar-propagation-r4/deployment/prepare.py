"""Main-only Hub freeze. No service, registry, model or deployment operation."""
import argparse
import copy
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sys

from contracts import (ROOT, BASE_REL, EXPECTED, PRIOR_SHA, NAMES, KEYS, FLOOR,
    require, sha, encoded, descriptor_delta, validate_scope, unique_refs, launcher_replacement,
    transition_probe_inputs)

HERE = Path(__file__).resolve().parent
BASE = ROOT / BASE_REL
PRIOR = BASE / 'predecessor-source-r35'
HELPERS = {'layout-resume-r24/deploy_accepted.py': '1db585acab20a92ea7434bf071f043ac1003c1256442c71508f25ffe021f3a45',
           'rollout-r18/deploy_accepted.py': '259ee3bc6f15e1c0fb99c84ea851cf31fff6375c799e3b534541ff6fc27bac73'}
QUALIFICATION = EXPECTED.parent / 'qualification'
RESOURCE = ROOT / '09_configs/research_settlement_receiver_state/scoped-reviews-grammar-propagation-r4/resource-v3.json'
RESOURCE_PIN = '2ef4555eb31f5eacd9a696a2ec7ac75295e7f4f73226f0e1502d3352ad6b720f'
DRIVER_PIN = '7372b9832bbd5dd9aef2a0711373ec0b905b40fcd99efb8cee3353170e3d618f'


def qualification_inputs(U, refs, expected_pin):
    require(set(refs) == {'resource', 'runtime', 'request'}, 'qualification_refs_required')
    require(expected_pin == RESOURCE_PIN and isinstance(expected_pin, str) and len(expected_pin) == 64
        and all(c in '0123456789abcdef' for c in expected_pin), 'Main_final_resource_pin_required')
    require(refs['resource'] == {'path': str(RESOURCE.relative_to(ROOT)), 'sha256': expected_pin},
        'final_v3_protected_resource')
    require(ROOT / refs['runtime']['path'] == QUALIFICATION / 'scoped_review_r4.py'
        and refs['runtime']['sha256'] == DRIVER_PIN
        and ROOT / refs['request']['path'] == QUALIFICATION / 'qualification-request.txt', 'exact_qualification_namespace')
    body = U.checked(refs['resource'])
    resource = json.loads(body)
    require(set(resource) == {'schema_version', 'mission', 'created_at', 'expires_at', 'revised_at',
        'prior_prepared_resource', 'owner_source', 'upper_config', 'limits', 'historical_intents',
        'purposes', 'runtime', 'quantity_basis', 'native_sandbox_unchanged', 'historical_charges_retained',
        'automatic_retry', 'economic_allocation', 'refund', 'refill'}, 'resource_exact_fields')
    require(resource.get('schema_version') == 'same_mission_delta_review_resource_v2'
        and resource.get('mission') == 'CODEX-QUANT-ROOT-ASCENT-20260909'
        and resource.get('runtime') == refs['runtime'], 'resource_schema_exact')
    require(encoded(resource.get('limits')) == encoded({'historical_debits': 56, 'additional_calls': 2,
        'global_total': 58, 'parallel': 1, 'paid_retries': 0, 'max_turns': 40,
        'run_seconds': 450, 'timeout': 480}), 'two_engineering_calls_only')
    require(resource.get('native_sandbox_unchanged') is True and resource.get('historical_charges_retained') is True
        and all(resource.get(k) is False for k in ('automatic_retry', 'economic_allocation', 'refund', 'refill')),
        'resource_no_authority_expansion')
    require(U.raw(QUALIFICATION / 'resource-v3-readback.json') == body, 'exact_v3_readback')
    require(set(resource['purposes']) == {'qualification', 'runtime'}, 'only_two_review_purposes')
    for phase, target in (('qualification', HERE / 'review/manifest.json'), ('runtime', HERE / 'runtime-review/manifest.json')):
        require(resource['purposes'][phase] == {'run_id': 'grammar-propagation-r4-' + phase + '-qual',
            'target_path': str(target.relative_to(ROOT)),
            'request_path': str((QUALIFICATION / (phase + '-request.txt')).relative_to(ROOT))}, 'exact_review_purpose')
    files = [QUALIFICATION / n for n in ('scoped_review_r4.py', 'consume_review_r4.py',
        'qualification-request.txt', 'runtime-request.txt', 'resource-v3-readback.json')]
    for ref in refs.values():
        U.checked(ref)
    for path in files:
        U.raw(path)
    return resource, files


def actual_only():
    require(sys.platform == 'linux' and HERE == EXPECTED and HERE.resolve() == HERE, 'Main_actual_Hub_only')


def helpers():
    for rel, pin in HELPERS.items():
        path = BASE / rel
        require(path.resolve() == path and sha(path.read_bytes()) == pin, 'retained_helper:' + rel)
    spec = importlib.util.spec_from_file_location('_grammar_retained_r24', BASE / 'layout-resume-r24/deploy_accepted.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, module.helpers()


def freeze(path, value):
    require(path.is_relative_to(HERE) and path.resolve() == path, 'own_report_write_only')
    body = value if isinstance(value, bytes) else encoded(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes() == body, 'immutable_conflict:' + str(path))
    else:
        with path.open('xb') as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
    return path


def prepare(U, P, inputs, prior_acceptance, prior_pin, resource_pin):
    prior_path = PRIOR / 'review/manifest.json'
    require(sha(U.raw(prior_path)) == PRIOR_SHA, 'signed_Source35_manifest')
    actor = P.accepted(U, prior_acceptance, prior_pin, prior_path)
    prior = json.loads(U.raw(prior_path))
    before_pins = prior['consumer_migration_scope']['replacement_source_pins']
    require(prior['registry_role'] == 'CURRENT_FROZEN_DELIVERY' and len(before_pins) == 24, 'Source35_current24')
    before = U.raw(ROOT / '09_configs/research_programs_v1.json')
    pointer = json.loads(before)['development_supply']
    require(pointer.get('enabled') is True and 'consumer_migration' not in pointer and 'material_reopen' not in pointer, 'actual_policy11_pointer')
    policy_ref = {k: pointer[k] for k in ('path', 'sha256')}
    policy = json.loads(U.checked(policy_ref))
    require(datetime.now(timezone.utc) < datetime.fromisoformat(policy['expires_at'].replace('Z', '+00:00')), 'policy_deadline')
    require(set(inputs) == {'schema_version', 'scope_prototype', 'reopen_prototype', 'negative_interpretation',
        'probe_inputs', 'qualification'}, 'input_contract')
    require(inputs['schema_version'] == 'grammar_deployment_inputs_v2', 'input_schema')
    resource, qualification_files = qualification_inputs(U, inputs['qualification'], resource_pin)
    scope = json.loads(U.checked(inputs['scope_prototype']))
    require(scope['policy'] == policy_ref, 'prototype_actual_policy')
    require(scope['original_source_pins'] == before_pins, 'frozen_prototype_current24')
    after_pins = dict(before_pins)
    sources = {}
    for name, pin in before_pins.items():
        actual = ROOT / '10_scripts' / name
        require(sha(U.raw(actual)) == pin, 'source_CAS:' + name)
        if name in NAMES:
            folder = 'candidate' if name in {'research_proposal_interface.py', 'research_material_contract.py'} else 'transition/candidate'
            source = HERE.parent / folder / '10_scripts' / name
            body = U.raw(source)
            compile(body, str(source), 'exec', dont_inherit=True)
            freeze(HERE / 'candidate/10_scripts' / name, body)
            freeze(HERE / 'preimage/10_scripts' / name, U.raw(actual))
            after_pins[name] = sha(body)
            sources[name] = U.ref(HERE / 'candidate/10_scripts' / name)
    require(scope['replacement_source_pins'] == after_pins, 'frozen_six_candidate_pins')
    scope['original_source_pins'], scope['replacement_source_pins'] = dict(before_pins), after_pins
    scope['original_descriptors'] = {k: policy[k] for k in KEYS}
    scope['replacement_descriptors'] = {}
    for key in KEYS:
        value = descriptor_delta(json.loads(U.checked(policy[key])), before_pins, after_pins, key)
        scope['replacement_descriptors'][key] = U.ref(freeze(HERE / 'review' / (key + '.json'), value))
    negative = U.checked(inputs['negative_interpretation'])
    scope['reopen_basis']['negative_interpretation_reference'] = U.ref(freeze(HERE / 'review/negative-interpretation.json', negative))
    validate_scope(scope, policy, before_pins, after_pins, prior['consumer_migration_scope']['effects'])
    for key in ('prior_request', 'prior_decision', 'prior_evidence'):
        U.checked(scope['reopen_basis'][key])
    # Validate the future schema only after it is deployed through the signed loader.
    # Do not import in-progress transition sources to manufacture qualification.
    reopen = json.loads(U.checked(inputs['reopen_prototype']))
    require(reopen['expression_migration_reference']['sha256'] is None, 'unsigned_reopen_prototype')
    reopen['expression_migration_reference']['path'] = str((HERE / 'accepted/consumer_migration.json').relative_to(ROOT))
    reopen['prior_governance_negative_interpretation'] = scope['reopen_basis']['negative_interpretation_reference']
    freeze(HERE / 'review/reopen-prototype.json', reopen)
    freeze(HERE / 'review/probe-inputs.json', transition_probe_inputs(json.loads(U.checked(inputs['probe_inputs'])), scope))
    freeze(HERE / 'review/consumer_migration_scope.json', scope)
    owners = copy.deepcopy(prior['consumer_owner_scope'])
    old_entry = str(PRIOR / 'live_probe.py')
    require(old_entry in owners['entrypoints'], 'Source35_probe_entry')
    del owners['entrypoints'][old_entry]
    owners['entrypoints'][str(HERE / 'runtime_probe.py')] = sha(U.raw(HERE / 'runtime_probe.py'))
    freeze(HERE / 'review/consumer_owner_scope.json', owners)
    plan = copy.deepcopy(prior['launcher_plan'])
    # Receiver-r2 was accepted after Source35; preserve the actual current config,
    # not Source35's historical config CAS. No receiver config is installed here.
    plan['receiver_config_unchanged'] = U.ref(ROOT / '09_configs/research_settlement_receiver.json')
    freeze(HERE / 'review/receiver-config-before.json', U.raw(ROOT / plan['receiver_config_unchanged']['path']))
    old_prefix = plan['new_prefix']
    new_prefix = old_prefix
    for name in ('consumer_migration_scope.json', 'consumer_owner_scope.json'):
        old, new = PRIOR / 'review' / name, HERE / 'review' / name
        require(str(old) in new_prefix and sha(U.raw(old)) in new_prefix, 'retained_scope_prefix')
        new_prefix = new_prefix.replace(str(old), str(new)).replace(sha(U.raw(old)), sha(U.raw(new)))
    require(len(plan['launchers']) == 4, 'four_original_launchers')
    rows = []
    for row in plan['launchers']:
        target = Path(row['target'])
        body = U.raw(target)
        candidate = launcher_replacement(body, row['after_sha256'], old_prefix, new_prefix)
        staged = freeze(HERE / 'launchers' / target.name, candidate)
        freeze(HERE / 'preimage/launchers' / target.name, body)
        rows.append({'target': str(target), 'before_sha256': sha(body), 'after_sha256': sha(candidate),
                     'staged_path': str(staged.relative_to(ROOT))})
    plan.update(old_prefix=old_prefix, new_prefix=new_prefix, launchers=rows)
    freeze(HERE / 'review/launcher-plan.json', plan)
    freeze(HERE / 'review/registry-before.json', before)
    history = dict(prior['history_unchanged'])
    for reference in (policy_ref, policy['template'], *scope['reopen_basis'].values()):
        if isinstance(reference, dict) and set(reference) == {'path', 'sha256'}:
            U.checked(reference)
            history[reference['path']] = reference['sha256']
    for rel, pin in history.items():
        require(sha(U.raw(ROOT / rel)) == pin, 'history_preserved')
    manifest = {k: copy.deepcopy(prior[k]) for k in ('schema_version', 'task_id', 'builder')}
    manifest.update(manifest_id='grammar-propagation-r4-policy11-six-source', registry_role='CURRENT_FROZEN_DELIVERY',
        status='CURRENT_FROZEN', delivery_role='FROZEN_DELIVERY', generated_at=datetime.now(timezone.utc).isoformat(),
        consumer_migration_scope=scope, consumer_owner_scope=owners, launcher_plan=plan,
        original_source_pins=before_pins, candidate_sources=sources, changed_source_count=6,
        history_unchanged=history, prior_manifest=U.ref(prior_path), prior_acceptance=U.ref(prior_acceptance),
        qualification_refs=inputs['qualification'], scoped_review_resource=resource,
        scoped_review_resource_reference=inputs['qualification']['resource'],
        material_reopen_enabled=False, candidate_deployed=False,
        held_reopen_prototype=U.ref(HERE / 'review/reopen-prototype.json'),
        receiver_source_factory_dependency={'status': 'PENDING_NEW_SOURCE_AND_RECEIVER_QUALIFICATION',
            'historical_Source35_manifest': U.ref(prior_path), 'current_source_manifest': 'THIS_MANIFEST',
            'must_not_claim_Source35_current_after_deployment': True,
            'source_factory_code_change_required': False,
            'receiver_config_before': plan['receiver_config_unchanged'],
            'engineering_binding_required': 'finite_receiver_source_binding_v2_AND_EXACT_NEW_A1',
            'receiver_runtime_blocker': 'R34_R2_FIXED_REVISION_52_PLUS_3_MAX55_OLD_CONTROLS',
            'runtime58_is_not_receiver_resource_authority': True},
        new_model_proposals=0, new_allocation=False, economic_promotion=False, economic_result=None)
    paths = [prior_path, prior_acceptance, *[ROOT / actor[k]['path'] for k in ('signature', 'registry_readback')],
        *[BASE / rel for rel in HELPERS], BASE / 'layout-resume-r24/review/manifest.json']
    paths += qualification_files
    paths += [ROOT / plan['receiver_config_unchanged']['path']]
    paths += [HERE / n for n in ('contracts.py', 'prepare.py', 'deploy.py', 'runtime_probe.py', 'activation.py', 'test_deployment.py', 'tests.raw.txt', 'README.md', 'DEPENDENCIES.md')]
    paths += [p for folder in ('review', 'candidate', 'preimage', 'launchers') for p in sorted((HERE / folder).rglob('*')) if p.is_file() and p.name != 'manifest.json']
    references = [*inputs['qualification'].values(), *[inputs[k] for k in ('scope_prototype', 'reopen_prototype', 'negative_interpretation', 'probe_inputs')],
        policy_ref, policy['template'], *[scope['reopen_basis'][k] for k in ('prior_request', 'prior_decision', 'prior_evidence')]]
    paths += [ROOT / r['path'] for r in references]
    paths += [ROOT / resource['purposes']['runtime']['request_path']]
    manifest['files'] = unique_refs([dict(**U.ref(p), bytes=len(U.raw(p))) for p in dict.fromkeys(paths)])
    freeze(HERE / 'review/manifest.json', manifest)
    return {'manifest': U.ref(HERE / 'review/manifest.json'), 'prepared_only': True, 'deployed': False,
            'material_reopen_enabled': False, 'changed_source_count': 6}


def main():
    actual_only()
    parser = argparse.ArgumentParser()
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--inputs-sha256', required=True)
    parser.add_argument('--prior-acceptance', type=Path, required=True)
    parser.add_argument('--prior-acceptance-sha256', required=True)
    parser.add_argument('--resource-sha256', required=True)
    args = parser.parse_args()
    P, U = helpers()
    require(sha(U.raw(args.inputs)) == args.inputs_sha256, 'input_file_identity')
    require(os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize >= FLOOR, '4GiB_floor')
    result = prepare(U, P, json.loads(U.raw(args.inputs)), args.prior_acceptance, args.prior_acceptance_sha256, args.resource_sha256)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
