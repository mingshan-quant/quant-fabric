"""Offline Source60 -> policy12 transport plan. Never installs or signs."""
import copy
import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
R4 = HERE.parent
CAPTURE = R4 / 'closure-r12'
PREIMAGE = CAPTURE / 'preimage'
HUB = Path('/opt/quant-fabric')
REL = ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
       'r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/'
       'grammar-propagation-r4/transport-initial-r12')
REVIEW = 'review-v2'
LAUNCHERS = 'launchers-v2'
SOURCE60_SHA = 'a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6'
PRECONDITIONS_SHA = '8d4ba68e5d778ed261e1dd73b0df47dd3aa800ae4fb2ba2bd14dee03a47ba96e'
POLICY_SHA = 'cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c'
REGISTRY_SHA = '6837422a22f3ba437bf7f9bdd7da902794841496a8500f7d03922b6283b725bf'
CHANGED = ('research_development_supply.py', 'research_material_projection.py',
           'research_supply_migration.py')
OLD = {'research_development_supply.py': '382eb1fd906d0faba5c98d838fafb65cedd7b567e1e88a229d0f2fa92248f884',
       'research_material_projection.py': 'dd29b6cedc7094ada7533e32d40c73810dc9736feeb607d8e04d5c9b8b0dfdc5',
       'research_supply_migration.py': 'ca435e8f21e7207249652d35412ad8f1a4bd3a1fbaf46fce3b2fba6241f5ef8c'}
SOURCE_AUTHORITY = {
    'manifest': {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/pending-consumer-r8/deployment/runtime-review/manifest.json', 'sha256': SOURCE60_SHA},
    'signature': {'path': '15_hub_acceptance/41604fe3c409638c9ae7567606687f0e19729fd7172a1988b1735568709dc889.44250cd685c640dabf8bd5d9d2193e8e.json', 'sha256': 'cc07994a1ecfb1fcf361c5fefdfbba1f5de00e0dd83f0871395f81493f67ed0d'},
    'registry_event_id': 'd3c08650be6301be935024ea8249da69aefbdf077f1f35b27d1fab27aa7937ed',
}


def require(ok, reason):
    if not ok:
        raise ValueError('transport_assembly:' + reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def pinned(path, expected):
    data = path.read_bytes()
    require(sha(data) == expected, 'pin:' + str(path))
    return data


def ref(rel, body):
    return {'path': str(rel), 'sha256': sha(body)}


def existing(ref_value):
    path = PREIMAGE / ref_value['path']
    return json.loads(pinned(path, ref_value['sha256']))


def checked_snapshot():
    source = json.loads(pinned(CAPTURE / 'source60-manifest.actual.json', SOURCE60_SHA))
    preconditions = json.loads(pinned(CAPTURE / 'preconditions.actual.json', PRECONDITIONS_SHA))
    policy_ref = preconditions['policy']
    require(policy_ref['sha256'] == POLICY_SHA, 'policy_identity')
    policy = existing(policy_ref)
    registry = json.loads(pinned(PREIMAGE / preconditions['original_registry']['path'], REGISTRY_SHA))
    pointer = registry['development_supply']
    require(pointer['sha256'] == POLICY_SHA and 'consumer_migration' not in pointer,
            'policy12_no_prior_migration')
    old = source['consumer_migration_scope']['replacement_source_pins']
    require(len(old) == 24 and old == preconditions['source_proof']['source_pins']
            and all(old[name] == pin for name, pin in OLD.items()), 'current24_source60')
    require(source['owner_scope_reference']['sha256'] and len(source['launcher_plan']['launchers']) == 4,
            'source60_owner_launcher')
    return source, policy_ref, policy, preconditions


def build():
    source, policy_ref, policy, preconditions = checked_snapshot()
    original = source['consumer_migration_scope']['replacement_source_pins']
    replacement = dict(original)
    for name in CHANGED:
        replacement[name] = sha((HERE / 'candidate' / name).read_bytes())
        require(replacement[name] != original[name], 'three_changed')
    require(len(replacement) == 24 and set(replacement) == set(original)
            and {n for n in replacement if replacement[n] != original[n]} == set(CHANGED), '24_exact_three')
    descriptor_bytes = {}
    descriptor_refs = {}
    for key in ('consumer_version', 'proposal_interface', 'material_contract'):
        old_desc = existing(policy[key])
        desc = copy.deepcopy(old_desc)
        paths = [row['path'] for row in desc['sources']]
        require(len(paths) == len(set(paths)), 'descriptor_unique_sources')
        for row in desc['sources']:
            name = Path(row['path']).name
            require(row['path'] == '10_scripts/' + name and row['sha256'] == original[name],
                    'descriptor_old_pin')
            row['sha256'] = replacement[name]
        body = encoded(desc)
        # HUB path is explicit; local checkout never claims to be the installed source.
        rel = REL + '/' + REVIEW + '/' + key + '.json'
        descriptor_bytes[key] = body
        descriptor_refs[key] = ref(rel, body)
    request_rel = '11_packages/research_supply/' + policy['policy_id'] + '/requests/001/request.json'
    request_ref = ref(request_rel, (PREIMAGE / request_rel).read_bytes())
    decision_rel = '11_packages/research_supply/' + policy['policy_id'] + '/requests/001/decision.json'
    decision_body = (PREIMAGE / decision_rel).read_bytes()
    decision = json.loads(decision_body)
    require(decision['status'] in ('PROPOSAL_REJECTED', 'PROPOSAL_VALIDATED_NO_EXECUTION'), 'prior_rejection')
    scope = dict(schema_version='research_supply_consumer_migration_v4_initial_transport',
        policy=policy_ref, policy_id=policy['policy_id'],
        original_descriptors={key: policy[key] for key in descriptor_refs},
        replacement_descriptors=descriptor_refs, original_source_pins=original,
        replacement_source_pins=replacement,
        effects=dict(source['consumer_migration_scope']['effects']),
        source_authority=SOURCE_AUTHORITY,
        prior_rejection={'request': request_ref, 'decision': ref(decision_rel, decision_body)})
    scope['effects']['historical_negative_interpretation'] = 'verified_format_rejected_semantic_abstention_v2'
    owner = copy.deepcopy(source['consumer_owner_scope'])
    old_adapter = R4 / 'independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py'
    old_body = pinned(old_adapter, '84a4b57ad3605d980d2cfd0b4eda6a6602373337826ea0004e31adf58a79db10')
    require(old_body.count(OLD[CHANGED[0]].encode()) == 1, 'adapter_only_supply_pin')
    adapter_body = old_body.replace(OLD[CHANGED[0]].encode(), replacement[CHANGED[0]].encode(), 1)
    old_hub_adapter = str(HUB / (REL.rsplit('/transport-initial-r12', 1)[0] +
        '/independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py'))
    new_hub_adapter = str(HUB / REL / 'candidate/pending_decision_adapter.py')
    require(owner['entrypoints'].pop(old_hub_adapter) == sha(old_body), 'old_owner_adapter')
    owner['entrypoints'][new_hub_adapter] = sha(adapter_body)
    require(len(owner['entrypoints']) == len(source['consumer_owner_scope']['entrypoints'])
            and owner['import_modules'] == source['consumer_owner_scope']['import_modules'], 'owner_only_adapter')
    old_prefix = source['launcher_plan']['new_prefix']
    old_scope_ref = source['source_scope_reference']
    old_owner_ref = source['owner_scope_reference']
    new_scope_ref = ref(REL + '/' + REVIEW + '/consumer_migration_scope.json', encoded(scope))
    new_owner_ref = ref(REL + '/' + REVIEW + '/consumer_owner_scope.json', encoded(owner))
    new_prefix = old_prefix
    for old_value, new_value in ((str(HUB / old_scope_ref['path']), str(HUB / new_scope_ref['path'])),
                                 (old_scope_ref['sha256'], new_scope_ref['sha256']),
                                 (str(HUB / old_owner_ref['path']), str(HUB / new_owner_ref['path'])),
                                 (old_owner_ref['sha256'], new_owner_ref['sha256'])):
        require(new_prefix.count(old_value) == 1, 'launcher_prefix_identity')
        new_prefix = new_prefix.replace(old_value, new_value, 1)
    launchers = []
    for row in source['launcher_plan']['launchers']:
        target = Path(row['target'])
        require(target.is_absolute() and target.name not in {x['name'] for x in launchers},
                'four_unique_launchers')
        local = PREIMAGE / (str(target.relative_to(HUB)) if target.is_relative_to(HUB)
                            else '__host__' + str(target))
        body = pinned(local, row['after_sha256'])
        require(body.count(old_prefix.encode()) == 1, 'launcher_old_prefix_once')
        after = body.replace(old_prefix.encode(), new_prefix.encode(), 1)
        launchers.append(dict(name=target.name, target=str(target), before_sha256=sha(body),
            after_sha256=sha(after), staged_path=REL + '/' + LAUNCHERS + '/' + target.name,
            preimage_path=REL + '/preimage/' + LAUNCHERS + '/' + target.name,
            before=body, after=after))
    require(len(launchers) == 4, 'exact_four_launchers')
    return dict(source=source, policy=policy, preconditions=preconditions,
        descriptors=descriptor_bytes, descriptor_refs=descriptor_refs, scope=scope,
        adapter=adapter_body, owner=owner, replacement=replacement, launchers=launchers,
        old_prefix=old_prefix, new_prefix=new_prefix,
        old_scope_ref=old_scope_ref, old_owner_ref=old_owner_ref,
        new_scope_ref=new_scope_ref, new_owner_ref=new_owner_ref)


def freeze(path, body):
    require(path.is_relative_to(HERE) and path.resolve() == path, 'owned_output')
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes() == body, 'freeze_conflict')
        return
    with path.open('xb') as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())


def assemble():
    result = build()
    for key, body in result['descriptors'].items():
        freeze(HERE / REVIEW / (key + '.json'), body)
    freeze(HERE / REVIEW / 'consumer_migration_scope.json', encoded(result['scope']))
    freeze(HERE / REVIEW / 'consumer_owner_scope.json', encoded(result['owner']))
    freeze(HERE / 'candidate/pending_decision_adapter.py', result['adapter'])
    launcher_rows = []
    for row in result['launchers']:
        freeze(HERE / LAUNCHERS / row['name'], row['after'])
        freeze(HERE / 'preimage' / LAUNCHERS / row['name'], row['before'])
        launcher_rows.append({k: row[k] for k in ('target', 'before_sha256', 'after_sha256',
            'staged_path', 'preimage_path')})
    plan = dict(schema_version='prospective_transport_r12_assembly_v1',
        source60=SOURCE_AUTHORITY, policy_id=result['policy']['policy_id'],
        original_source_pins=result['source']['consumer_migration_scope']['replacement_source_pins'],
        replacement_source_pins=result['replacement'], changed_sources=list(CHANGED),
        original_descriptors={key: result['policy'][key] for key in result['descriptor_refs']},
        replacement_descriptors=result['descriptor_refs'],
        source_scope_reference=result['new_scope_ref'], owner_scope_reference=result['new_owner_ref'],
        original_scope_reference=result['old_scope_ref'], original_owner_reference=result['old_owner_ref'],
        adapter=ref(REL + '/candidate/pending_decision_adapter.py', result['adapter']),
        old_prefix=result['old_prefix'], new_prefix=result['new_prefix'],
        launchers=launcher_rows, registry_before=result['preconditions']['original_registry'],
        source24_installation='NOT_DONE', independent_acceptance='REQUIRED',
        production_mutated=False, signature_written=False)
    freeze(HERE / REVIEW / 'assembly-plan.json', encoded(plan))
    source = result['source']
    candidate = dict(schema_version=source['schema_version'], task_id=source['task_id'],
        builder='OpenAI Codex', registry_role='CANDIDATE_NOT_SUBMITTABLE',
        manifest_id='transport-initial-r12-policy12-candidate',
        scope='PROSPECTIVE_INITIAL_MATERIAL_TRANSPORT_ONLY',
        prior_accepted_source60=SOURCE_AUTHORITY,
        policy=result['preconditions']['policy'],
        consumer_migration_scope=result['scope'],
        consumer_owner_scope=result['owner'],
        original_source_pins=plan['original_source_pins'],
        candidate_sources={name: ref(REL + '/candidate/' + name,
                           (HERE / 'candidate' / name).read_bytes()) for name in CHANGED},
        owner_adapter=plan['adapter'], source_scope_reference=plan['source_scope_reference'],
        owner_scope_reference=plan['owner_scope_reference'],
        launcher_plan=plan, registry_before=plan['registry_before'],
        prior_rejection=result['scope']['prior_rejection'],
        changed_source_count=3, source24_set_unchanged=True,
        root_bootstrap_authority_unchanged=True,
        old_request001_unchanged=True, no_new_allocation=True,
        current_deployment_state='CANDIDATE_NOT_DEPLOYED',
        production_writes=False, economic_dispatch=False,
        independent_acceptance_required=True,
        scoped_review_resource='MISSING_REQUIRES_SEPARATE_TRANSPORT_DELEGATION',
        hmac_replay='NOT_RUN_ON_ACTUAL_HUB',
        production_cas='REQUIRES_LIVE_PREIMAGE_AND_LOCKED_RECHECK')
    paths = [HERE / REVIEW / (key + '.json') for key in result['descriptor_refs']]
    paths += [HERE / REVIEW / 'consumer_migration_scope.json',
              HERE / REVIEW / 'consumer_owner_scope.json',
              HERE / REVIEW / 'assembly-plan.json',
              HERE / 'candidate/pending_decision_adapter.py']
    paths += [HERE / 'candidate' / name for name in CHANGED]
    paths += [HERE / LAUNCHERS / row['name'] for row in result['launchers']]
    paths += [HERE / 'preimage' / LAUNCHERS / row['name'] for row in result['launchers']]
    rows = []
    for path in paths:
        body = path.read_bytes()
        rows.append(dict(**ref(REL + '/' + str(path.relative_to(HERE)), body), bytes=len(body)))
    candidate['files'] = rows
    freeze(HERE / REVIEW / 'qualification-manifest.candidate.json', encoded(candidate))
    return plan


def main():
    plan = assemble()
    print(json.dumps({'scope': plan['source_scope_reference'],
        'changed': {name: plan['replacement_source_pins'][name] for name in CHANGED},
        'adapter': plan['adapter'], 'production_written': False}, sort_keys=True))


if __name__ == '__main__':
    main()
