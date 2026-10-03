"""Rebuild the existing frozen plan using Hub artifacts and existing originals.

Historical capture/fixtures and pure assembler are construction dependencies,
not imports or required files of the adopted held runtime.
"""
import copy
import hashlib
import json
from pathlib import Path
import types

import bindings as B

CHANGED = ('research_development_supply.py','research_material_projection.py','research_supply_migration.py')
POLICY_SHA = 'cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c'
SOURCE60_SHA = 'a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6'
SOURCE_AUTHORITY = {
    'manifest': {'path':str(B.R4/'pending-consumer-r8/deployment/runtime-review/manifest.json'),'sha256':SOURCE60_SHA},
    'signature': {'path':'15_hub_acceptance/41604fe3c409638c9ae7567606687f0e19729fd7172a1988b1735568709dc889.44250cd685c640dabf8bd5d9d2193e8e.json','sha256':'cc07994a1ecfb1fcf361c5fefdfbba1f5de00e0dd83f0871395f81493f67ed0d'},
    'registry_event_id':'d3c08650be6301be935024ea8249da69aefbdf077f1f35b27d1fab27aa7937ed',
}


def retained():
    return types.SimpleNamespace(CHANGED=CHANGED,POLICY_SHA=POLICY_SHA,SOURCE60_SHA=SOURCE60_SHA,SOURCE_AUTHORITY=SOURCE_AUTHORITY)


def encoded(value):
    return (json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode()


def digest(body):
    return hashlib.sha256(body).hexdigest()


def build(root):
    index = B.index(root)
    rows = {r['hub_path']:r for r in index['runtime_owned_files']}
    def stage(relative):
        path = str(B.PAYLOAD/relative)
        return B.read(root,path,rows[path]['sha256'])
    source = json.loads(B.read(root,SOURCE_AUTHORITY['manifest']['path'],SOURCE60_SHA))
    plan = json.loads(stage('review-v2/assembly-plan.json'))
    scope = json.loads(stage('review-v2/consumer_migration_scope.json'))
    owner = json.loads(stage('review-v2/consumer_owner_scope.json'))
    policy = json.loads(B.read(root,scope['policy']['path'],POLICY_SHA))
    B.require(scope['source_authority'] == SOURCE_AUTHORITY and plan['source60'] == SOURCE_AUTHORITY,
              'existing_source60_authority')
    original = source['consumer_migration_scope']['replacement_source_pins']
    replacement = dict(original)
    for name in CHANGED:
        replacement[name] = digest(stage('candidate/'+name))
    B.require(len(original) == len(replacement) == 24
              and scope['original_source_pins'] == original and scope['replacement_source_pins'] == replacement
              and {n for n in original if original[n]!=replacement[n]} == set(CHANGED), 'source24_three')
    effects = dict(source['consumer_migration_scope']['effects'])
    effects['historical_negative_interpretation']='verified_format_rejected_semantic_abstention_v2'
    B.require(scope['effects'] == effects and scope['policy_id'] == policy['policy_id'], 'scope_effects_policy')
    descriptors = {}
    for key in ('consumer_version','proposal_interface','material_contract'):
        old_ref=policy[key]
        original_desc=json.loads(B.read(root,old_ref['path'],old_ref['sha256']))
        new_desc=copy.deepcopy(original_desc)
        names=[]
        for row in new_desc['sources']:
            name=Path(row['path']).name;names.append(name)
            B.require(row['path']=='10_scripts/'+name and row['sha256']==original[name], 'original_descriptor')
            row['sha256']=replacement[name]
        B.require(len(names)==len(set(names)) and scope['original_descriptors'][key]==old_ref,'descriptor_sources')
        body=encoded(new_desc);reference=scope['replacement_descriptors'][key]
        B.require(reference==dict(path=str(B.PAYLOAD/'review-v2'/(key+'.json')),sha256=digest(body))
                  and stage('review-v2/'+key+'.json')==body,'repin_only_descriptor')
        descriptors[key]=body
    old_owner=copy.deepcopy(source['consumer_owner_scope'])
    old_adapter=B.R4/'independent-review/pending-reconcile-r1/owner/pending_decision_adapter.py'
    old_body=B.read(root,old_adapter,'84a4b57ad3605d980d2cfd0b4eda6a6602373337826ea0004e31adf58a79db10')
    B.require(old_body.count(original[CHANGED[0]].encode())==1,'single_adapter_pin')
    adapter=old_body.replace(original[CHANGED[0]].encode(),replacement[CHANGED[0]].encode(),1)
    old_owner['entrypoints'].pop(str(B.ROOT/old_adapter))
    old_owner['entrypoints'][str(B.ROOT/B.PAYLOAD/'candidate/pending_decision_adapter.py')]=digest(adapter)
    B.require(owner==old_owner and stage('candidate/pending_decision_adapter.py')==adapter,'owner_adapter_only')
    old_prefix=source['launcher_plan']['new_prefix'];new_prefix=old_prefix
    for old_ref,new_path,new_body in (
        (source['source_scope_reference'],B.PAYLOAD/'review-v2/consumer_migration_scope.json',encoded(scope)),
        (source['owner_scope_reference'],B.PAYLOAD/'review-v2/consumer_owner_scope.json',encoded(owner))):
        for before,after in ((str(B.ROOT/old_ref['path']),str(B.ROOT/new_path)),(old_ref['sha256'],digest(new_body))):
            B.require(new_prefix.count(before)==1,'single_prefix_field');new_prefix=new_prefix.replace(before,after,1)
    B.require(plan['old_prefix']==old_prefix and plan['new_prefix']==new_prefix
              and plan['replacement_source_pins']==replacement,'exact_frozen_plan')
    launchers=[]
    old_rows=source['launcher_plan']['launchers']
    B.require(len(old_rows)==len(plan['launchers'])==4,'four_existing_launchers')
    for row,old_row in zip(plan['launchers'],old_rows):
        B.require(row['target']==old_row['target'] and row['before_sha256']==old_row['after_sha256'],'same_launcher_target')
        target=B.target(root,row['target']);before=B.target_bytes(target)
        B.require(digest(before)==row['before_sha256'] and before.count(old_prefix.encode())==1,'launcher_preimage')
        after=before.replace(old_prefix.encode(),new_prefix.encode(),1)
        B.require(digest(after)==row['after_sha256'] and stage('launchers-v2/'+target.name)==after,'prefix_only_launcher')
        launchers.append(dict(row,before=before,after=after))
    for ref in scope['prior_rejection'].values():
        B.read(root,ref['path'],ref['sha256'])  # Existing original request001; never construct it.
    B.require(plan['registry_before']['sha256']=='6837422a22f3ba437bf7f9bdd7da902794841496a8500f7d03922b6283b725bf','frozen_registry')
    return dict(scope=scope,policy=policy,owner=owner,adapter=adapter,descriptors=descriptors,
                launchers=launchers,old_prefix=old_prefix,new_prefix=new_prefix,
                preconditions=dict(original_registry=plan['registry_before']))


def construction(root):
    """Optional pure rebuild, using explicitly materialized Git source only."""
    value=B.index(root)['construction']
    path=root/value['original_assembler']['hub_materialize_path']
    body=B.read(root,value['original_assembler']['hub_materialize_path'],value['original_assembler']['sha256'])
    wrapper=value['existing_assembly_wrapper']
    raw=B.read(root,wrapper['hub_materialize_path'],wrapper['sha256'])
    module=types.ModuleType('_construction_only_transport');module.__file__=str(root/B.PAYLOAD/'assemble.py')
    exec(compile(raw,str(root/wrapper['hub_materialize_path']),'exec',dont_inherit=True),module.__dict__)
    module.ORIGINAL=path
    return module.build()  # Construction inputs explicitly indexed; no future receipt.
