"""Emit unsigned preparation prototypes to stdout; never write an authority file."""
import copy
import hashlib
import json
from pathlib import Path
import replay_real as replay

def build():
    replay.setup()
    migration=replay.module('research_supply_migration',replay.HERE/'candidate/10_scripts/research_supply_migration.py')
    reopen=replay.module('prototype_reopen',replay.HERE/'candidate/10_scripts/research_development_material_reopen.py')
    contract=__import__('research_development_supply_contract')
    def load(path):return json.loads(path.read_bytes())
    policy=load(replay.HERE/'baseline/policy11.json')
    negative=replay.prototype_negative()
    package='11_packages/research_supply/'+policy['policy_id']+'/migration-grammar-r4/'
    def ref(name,value):return {'path':package+name,'sha256':contract.sha(contract.encoded(value))}
    predecessor=load(replay.EXPR/'predecessor-source-r35/accepted/consumer_migration.json')['scope']['replacement_source_pins']
    observed=load(replay.HERE/'baseline/read_binding.json')['source_pins']
    original=copy.deepcopy(predecessor)
    for name in original:
        if name in observed:assert original[name]==observed[name],name
    assert len(original)==24
    current=copy.deepcopy(original)
    changed=list((replay.HERE/'candidate/10_scripts').glob('*.py'))
    changed+=list((replay.HERE.parent/'candidate/10_scripts').glob('*.py'))
    assert {p.name for p in changed}=={'research_proposal_abstention.py','research_development_supply.py',
        'research_supply_migration.py','research_development_material_reopen.py',
        'research_proposal_interface.py','research_material_contract.py'}
    for path in changed:current[path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
    files={'negative-interpretation.prototype.json':negative}
    descriptors={}
    for key in migration.DESCRIPTORS:
        value=load(replay.HERE/('baseline/'+key+'.json'))
        for source in value['sources']:
            name=Path(source['path']).name
            assert source['sha256']==original[name]
            source['sha256']=current[name]
        if key=='consumer_version':value['version']='r34-prospective-request-grammar-transition-v1'
        else:value['request_grammar']=copy.deepcopy(migration.REQUEST_GRAMMAR)
        name=key+'.prototype.json';files[name]=value;descriptors[key]=ref(name,value)
    prior=load(replay.R34/'remaining-review-r3/economic-loop-c01-finite-governed-successor-11/requests/001/request.json')
    initial=load(replay.R34/'remaining-review-r3/economic-loop-c01-finite-governed-successor-11/initial-material.json')
    assert policy['budget']['max_proposals']==2 and policy['budget']['max_economic_executions']==1
    scope={'schema_version':migration.PROMPT_CAPABILITY_SCHEMA, 'policy':initial['policy_reference'],
        'policy_id':policy['policy_id'], 'original_descriptors':{k:policy[k] for k in migration.DESCRIPTORS},
        'replacement_descriptors':descriptors, 'original_source_pins':original,'replacement_source_pins':current,
        'expression_capability':copy.deepcopy(migration.EXPRESSION_CAPABILITY),
        'renderer_projection':{'template':policy['template'],
            'renderer':{'path':'10_scripts/deterministic_hypothesis_dsl.py','sha256':migration.EXISTING_V3_RENDERER_SHA},
            'baseline_interface':'research_proposal_interface_v2','baseline_material':'research_material_contract_v2',
            'renderer_math_changed':False},
        'reopen_basis':{'prior_request':negative['prior_request'],'prior_decision':negative['prior_decision'],
            'prior_evidence':{'path':str(Path(negative['source_reference']['path']).relative_to('/opt/quant-fabric')),
                              'sha256':negative['original_evidence_sha256']},
            'addressed_limitation_sha256':reopen.limitation_digest(negative['limitations'][0]),
            'negative_interpretation_reference':ref('negative-interpretation.prototype.json',negative)}}
    scope['effects']=migration.scope_effects(scope)
    files['migration-scope.prototype.json']=scope
    value={k:copy.deepcopy(initial[k]) for k in ('authority_reference','expires_at','material_fingerprint',
        'policy_reference','policy_sha256','projection_reference','source_inputs','specification_reference')}
    value.update(schema_version=reopen.EXPRESSION_SCHEMA, max_new_requests=1, source_sequence=1,target_sequence=2,
        prior_request=negative['prior_request'],prior_decision=negative['prior_decision'],
        prior_evidence_sha256=negative['original_evidence_sha256'],
        addressed_limitation_sha256=scope['reopen_basis']['addressed_limitation_sha256'],
        relevance_basis='NEW_INDEPENDENTLY_ACCEPTED_EXPRESSION_CAPABILITY',request_contract=reopen.REQUEST_CONTRACT,
        prior_governance_negative_interpretation=scope['reopen_basis']['negative_interpretation_reference'],
        previous_material_fingerprint=initial['material_fingerprint'],
        previous_capability_fingerprint=reopen.capability_material_fingerprint(initial['material_fingerprint']),
        capability_fingerprint=reopen.capability_material_fingerprint(initial['material_fingerprint'],migration.expression_context(scope)),
        expression_migration_reference={'path':package+'consumer-migration.json','sha256':None})
    files['material-reopen.prototype.json']=value
    files['prototype-status.json']={'status':'UNSIGNED_NONACTIVATING_PREPARATION_PROTOTYPES',
        'authority':'NONE', 'scope_receipt':'MISSING', 'reopen_migration_hash':'UNRESOLVED_UNTIL_ACCEPTANCE',
        'source35':'PREDECESSOR_READBACK_ONLY_NOT_CURRENT_AFTER_SIX_SOURCE_CHANGES',
        'closure_sources':24,'changed_sources':6,'proposal_cap':2,'economic_cap':1,
        'original_model_keys':13,'raw_history_unchanged':True,
        'requires_main_live_pin_refresh_and_canonical_custody':True,
        'prospective_package_path':package}
    return files

if __name__=='__main__':
    print(json.dumps(build(),sort_keys=True,indent=2))
