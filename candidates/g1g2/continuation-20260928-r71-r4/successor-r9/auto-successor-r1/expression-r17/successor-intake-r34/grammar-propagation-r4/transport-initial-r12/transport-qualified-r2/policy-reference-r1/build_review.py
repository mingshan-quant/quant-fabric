"""Pure, unsigned review construction from fixed Git inputs; no deployment."""
import copy
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / 'transport-qualified-r1'
P = 'candidates/g1g2/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12'
REPO_PATH = P + '/transport-qualified-r2/policy-reference-r1'
HUB_R4 = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4'
HUB_REVIEW = HUB_R4 + '/transport-initial-r12/transport-qualified-r2/policy-reference-r1/review'
SOURCE_COMMIT = 'd5e08e5b955f826832a003f811de78d41965a128'
OLD_MIGRATION = '4732b76090c0abd08818ce9397d81905ba4cc1b004957e95d92ea1048cdd40eb'
OLD_SCOPE = 'f4e029c922dccd9ecda4c3bdf95d4ceef31d98ce07be7c77326fa9611f6b42d3'
KEYS = ('consumer_version', 'proposal_interface', 'material_contract')
CHANGED = {'research_development_supply.py', 'research_material_projection.py', 'research_supply_migration.py'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def checked(path, pin):
    raw = path.read_bytes()
    if sha(raw) != pin:
        raise ValueError('reference_review:input_pin:' + str(path))
    return raw


def build():
    original_body = checked(BASE / 'candidate/research_supply_migration.py', OLD_MIGRATION)
    old = json.loads(checked(BASE / 'review-v2/consumer_migration_scope.json', OLD_SCOPE))
    policy_ref = old['policy']
    policy_body = checked(BASE / 'inputs/policy.json', policy_ref['sha256'])
    if type(policy_ref.get('bytes')) is not int or len(policy_body) != policy_ref['bytes']:
        raise ValueError('reference_review:policy_bytes')
    policy = json.loads(policy_body)
    if old['original_descriptors'] != {key: policy[key] for key in KEYS}:
        raise ValueError('reference_review:original_descriptors')
    new_body = (HERE / 'candidate/research_supply_migration.py').read_bytes()
    if new_body == original_body:
        raise ValueError('reference_review:no_candidate_delta')
    scope = copy.deepcopy(old)
    scope['replacement_source_pins']['research_supply_migration.py'] = sha(new_body)
    before, after = old['replacement_source_pins'], scope['replacement_source_pins']
    original = scope['original_source_pins']
    if (len(before) != 24 or set(before) != set(after) or set(after) != set(original)
            or {n for n in after if before[n] != after[n]} != {'research_supply_migration.py'}
            or {n for n in after if original[n] != after[n]} != CHANGED):
        raise ValueError('reference_review:source24_closure')
    outputs = {}
    for key in KEYS:
        ref = old['replacement_descriptors'][key]
        desc = json.loads(checked(BASE / ('review-v2/' + key + '.json'), ref['sha256']))
        names = []
        for row in desc['sources']:
            name = Path(row['path']).name
            if row['path'] != '10_scripts/' + name or row['sha256'] != before.get(name):
                raise ValueError('reference_review:descriptor_source:' + key)
            names.append(name)
            row['sha256'] = after[name]
        if len(names) != len(set(names)):
            raise ValueError('reference_review:descriptor_duplicate:' + key)
        body = encoded(desc)
        outputs['review/' + key + '.json'] = body
        scope['replacement_descriptors'][key] = {'path': HUB_REVIEW + '/' + key + '.json', 'sha256': sha(body)}
    scope_body = encoded(scope)
    outputs['review/scope.json'] = scope_body
    if any(scope[k] != old[k] for k in old if k not in {'replacement_source_pins', 'replacement_descriptors'}):
        raise ValueError('reference_review:scope_semantics')
    definition = {
        'schema': 'quant-fabric/source24-policy-reference-qualification-migration/1',
        'task_id': 'source24-loader-offline-20261003',
        'candidate_version': 'policy-reference-r1',
        'construction': 'UNSIGNED_ENGINEERING_CANDIDATE',
        'production_execution': False,
        'source_repository': 'aba415319ming/quant-fabric', 'repository_id': 1400728485,
        'source_branch': 'codex/source24-loader-offline-20261003',
        'parent_payload_commit': SOURCE_COMMIT,
        'parent_accepted_review': {'path': HUB_R4 + '/transport-initial-r12/transport-qualified-r2/review-v2/manifest.json',
                                 'sha256': '0d375862478f4dc9768245045f55fac2c0f6885cf614f3882cfbd8a26aee8a8f'},
        'parent_scope': {'path': HUB_R4 + '/transport-initial-r12/transport-qualified-r1/review-v2/consumer_migration_scope.json', 'sha256': OLD_SCOPE},
        'parent_installed_migration': {'path': HUB_R4 + '/transport-initial-r12/transport-qualified-r1/accepted/consumer_migration.json',
                                     'sha256': 'f65722a48ae71b72d3877adb2e7a15c2262ea57532f2ebbf2f176985af000cb9'},
        'parent_installed_deployment': {'path': HUB_R4 + '/transport-initial-r12/transport-qualified-r1/accepted/deployment.json',
                                      'sha256': '9303d6ad16a459748fb679d05ef5f822cfe20172af500d11f3904210e02c2240'},
        'policy_unchanged': policy_ref,
        'prior_request_and_decision_unchanged': old['prior_rejection'],
        'scope_proposal': {'repo_path': REPO_PATH + '/review/scope.json', 'proposed_hub_path': HUB_REVIEW + '/scope.json', 'sha256': sha(scope_body)},
        'candidate_source': {'repo_path': REPO_PATH + '/candidate/research_supply_migration.py',
                             'installed_target': '10_scripts/research_supply_migration.py', 'sha256': sha(new_body), 'size_bytes': len(new_body)},
        'cas_source_preimage': {'10_scripts/research_supply_migration.py': OLD_MIGRATION},
        'replacement_source_pins': after,
        'source_delta_from_accepted_transport': ['research_supply_migration.py'],
        'source_delta_from_source60': sorted(CHANGED),
        'unique_loader_reuse': {'physical_hub_path': HUB_R4 + '/loader-integration-r1/installed_sources34.py',
                               'sha256': 'c367980c16a754e0eac664be6b2fe2a1cbe5a8052ebe9d7999c502c0d19c9def',
                               'physical_copy_created': False},
        'required_real_inputs_by_stage': {
            'review_start': ['fixed original scopes/source60/policy/old001 and candidate source/descriptors; no future own receipt required'],
            'held_adoption': ['real independent Hermes acceptance of this exact new scope and source24 pins',
                              'current Root/Registry and exact current ledger event',
                              'applicable engineering permission, exclusive lock, CAS preimages and durable intent/recovery',
                              'versioned CAS plan binding new scope, descriptors, migration wrapper and all four launcher prefixes; owner scope unchanged by this resolver-only delta'],
            'runtime_admission': ['separate real runtime qualification and authenticated complete no-dispatch proof for this new scope',
                                  'current exact installed sources/launchers/deployment, policy validity and original resource/consumption accounting']},
        'current_r2_deployer': 'FROZEN_PARENT_ONLY; its exact pins/runtime_plan do not directly adopt this proposal',
        'required_cas_edges': ['existing accepted source34 loader reads the new independently accepted source24 scope before import',
                              'signed migration wrapper uses the exact new scope; old signature is not reused',
                              'all three descriptor references move to this review namespace; only entries naming migration change their source SHA',
                              'all four existing launcher scope path/hash fields bind the new scope atomically with Registry and deployment receipts',
                              'original owner-route candidate remains independently pending; this fix does not prove full bridge compatibility'],
        'acceptance_provided': False, 'runtime_qualification_provided': False,
        'production_replay': 'NOT_RUN_NO_ACCEPTED_V4_SCOPE',
        'resource_or_cost_changes': False, 'request002_released': False,
        'onsite_integrator': 'original Mac', 'independent_acceptance_actor': 'original Hermes',
    }
    outputs['qualification-migration-definition.json'] = encoded(definition)
    return outputs


if __name__ == '__main__':
    for name, raw in build().items():
        path = HERE / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.read_bytes() != raw:
            raise ValueError('reference_review:frozen_output_drift:' + name)
        path.write_bytes(raw)
    print('UNSIGNED_REVIEW_CONSTRUCTED; no production execution')
