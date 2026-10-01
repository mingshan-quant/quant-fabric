"""Frozen metadata-only repair; never rewrite the accepted R24 target."""
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
PREVIOUS=BASE/'layout-resume-r24'

def raw(p):
    if p.resolve()!=p or not p.is_file() or p.stat().st_size>2097152:
        raise ValueError('bounded_physical_file')
    return p.read_bytes()
def sha(b):return hashlib.sha256(b).hexdigest()
def ref(p):return {'path':str(p.relative_to(ROOT)),'sha256':sha(raw(p))}
def enc(v):return (json.dumps(v,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode()
def freeze(p,v):
    b=v if isinstance(v,bytes)else enc(v)
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():
        if raw(p)!=b:raise ValueError('immutable_conflict:'+str(p))
    else:
        with p.open('xb')as f:f.write(b)

def main():
    old=json.loads(raw(PREVIOUS/'runtime-review/manifest.json'))
    scope=copy.deepcopy(old['consumer_migration_scope'])
    before=raw(ROOT/'09_configs/research_programs_v1.json')
    pointer=json.loads(before)['development_supply']
    if pointer.get('consumer_migration')!=ref(PREVIOUS/'accepted/consumer_migration.json') or pointer.get('proposal_layout_resume')!=scope['proposal_layout_resume']:
        raise ValueError('exact_current_r24')
    sys.path.insert(0,str(ROOT/'10_scripts'))
    bs=importlib.util.spec_from_file_location('_descriptor_prepare_bootstrap',ROOT/'10_scripts/research_consumer_bootstrap.py')
    B=importlib.util.module_from_spec(bs);bs.loader.exec_module(B)
    B.install(ROOT,scope['replacement_source_pins'])
    import research_supply_versions as V
    import research_proposal_interface as I
    import research_material_contract as M
    expected=V.consumer_descriptor(ROOT)
    actual=json.loads(raw(ROOT/scope['replacement_descriptors']['consumer_version']['path']))
    if {k:v for k,v in expected.items()if k!='sources'}!={k:v for k,v in actual.items()if k!='sources'}:
        raise ValueError('non_source_semantics_changed')
    for row in expected['sources']:
        if scope['replacement_source_pins'].get(Path(row['path']).name)!=row['sha256']:
            raise ValueError('existing_whole_closure_pin')
    removed=sorted(set(r['path']for r in actual['sources'])-set(r['path']for r in expected['sources']))
    if removed!=['10_scripts/active_root_contract.py','10_scripts/canonical_delivery_registry.py','10_scripts/research_development_publication.py','10_scripts/research_program_controller.py']:
        raise ValueError('exact_descriptor_difference')
    freeze(HERE/'review/consumer_version.json',expected)
    scope['replacement_descriptors']['consumer_version']=ref(HERE/'review/consumer_version.json')
    factory_evidence={}
    for key,factory in (('proposal_interface',I.interface_descriptor),('material_contract',M.descriptor)):
        new=factory(ROOT)
        old_value=json.loads(raw(ROOT/scope['replacement_descriptors'][key]['path']))
        if {k:v for k,v in new.items()if k!='sources'}!={k:v for k,v in old_value.items()if k!='sources'}:
            raise ValueError('factory_semantics_changed:'+key)
        if {tuple(sorted(r.items()))for r in new['sources']}!={tuple(sorted(r.items()))for r in old_value['sources']}:
            raise ValueError('factory_members_changed:'+key)
        freeze(HERE/'review'/(key+'.json'),new)
        factory_evidence[key]={'old_source_order':[r['path']for r in old_value['sources']],
            'factory_source_order':[r['path']for r in new['sources']],
            'same_members_and_hashes':True,'same_non_source_fields':True}
        scope['replacement_descriptors'][key]=ref(HERE/'review'/(key+'.json'))
    freeze(HERE/'review/factory-order-counterexample.json',factory_evidence)
    freeze(HERE/'review/consumer_migration_scope.json',scope)
    freeze(HERE/'review/registry-before.json',before)
    freeze(HERE/'review/descriptor-counterexample.json',{'old_descriptor':actual,'expected_descriptor':expected,
        'removed_from_version_descriptor_but_retained_in_signed_source_closure':removed,
        'whole_source_closure':scope['replacement_source_pins'],'scope_sources_unchanged':True,
        'current_live_failure':'VersionDrift:supply_version:current_disk_identity',
        'new_model_calls':0,'new_allocation':False,'same_order_only_plan':scope['proposal_layout_resume']})
    manifest={k:copy.deepcopy(old[k])for k in ('schema_version','task_id','builder','root_sha256','active_root','root_pointer','business_timezone')if k in old}
    manifest.update(manifest_id='g1g2-ascent-20260926-r27-factory-exact-descriptor-repair',
        registry_role='CURRENT_FROZEN_DELIVERY',status='CURRENT_FROZEN',delivery_role='FROZEN_DELIVERY',
        generated_at=datetime.now(timezone.utc).isoformat(),
        scope='Metadata-only all3 exact production factories, including source list ordering; all24 source pins retained, no source/launcher/budget/formula changes',
        consumer_migration_scope=scope,parent_runtime_manifest=ref(PREVIOUS/'runtime-review/manifest.json'),
        parent_runtime_acceptance=ref(PREVIOUS/'acceptance-runtime/actor-receipt.json'),
        launcher_plan=old['launcher_plan'],history_unchanged=old['history_unchanged'],
        actual_live_before_registry=ref(HERE/'review/registry-before.json'),
        source_code_changed=False,whole_source_closure_changed=False,
        economic_result=None,economic_promotion=False,new_model_proposals=0,new_allocation=False,
        deployment_procedure='Qualified CAS of consumer_migration only; same source/launcher bytes. Verify actual _proposal_interface and await original natural observer. Restore previous exact pointer if new probe fails.')
    paths=[p for p in (HERE/'review').glob('*.json')if p.name!='manifest.json']
    paths += [HERE/'prepare.py',HERE/'deploy.py',HERE/'probe.py',HERE/'run.py',HERE/'request.txt',HERE/'resource.json',
        PREVIOUS/'runtime-review/manifest.json',PREVIOUS/'acceptance-runtime/actor-receipt.json',
        PREVIOUS/'deploy_accepted.py',PREVIOUS/'review/manifest.json',BASE/'rollout-r18/deploy_accepted.py',
        BASE/'descriptor-repair-r26/review/actual-interface-probe.json',BASE/'descriptor-repair-r26/acceptance/actor-receipt.json']
    paths += [ROOT/'10_scripts'/name for name in sorted(scope['replacement_source_pins'])]
    manifest['files']=[{**ref(p),'bytes':len(raw(p))}for p in paths]
    freeze(HERE/'review/manifest.json',manifest)
    print(json.dumps({'manifest':ref(HERE/'review/manifest.json'),'removed_version_only':removed,
        'source_closure_count':len(scope['replacement_source_pins']),'version_member_count':len(expected['sources'])}))

if __name__=='__main__':main()
