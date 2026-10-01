"""Freeze only the accepted-expression rollout delta and its pinned dependencies."""
import copy
import json
from pathlib import Path
import sys
import importlib.util

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE=BASE/'expression-r17/rollout-r18'
OLD=BASE/'expression-r17'
sys.path.insert(0,str(HERE))
import resource_runtime as R

def save(name,value):
    path=HERE/'review'/name;R.freeze(path,value);return R.ref(path)

def main():
    original=json.loads(R.raw(OLD/'review/manifest.json'))
    old_scope=original['consumer_migration_scope']
    registry_raw=R.raw(ROOT/'09_configs/research_programs_v1.json')
    pointer=json.loads(registry_raw)['development_supply']
    R.require({k:pointer[k] for k in ('path','sha256')}==old_scope['policy']
              and 'consumer_migration' not in pointer,'original_policy10_pointer')
    policy=json.loads(R.checked(old_scope['policy']))
    program=ROOT/Path(old_scope['policy']['path']).parent
    R.require(sorted(p.name for p in (program/'requests').iterdir())==['001'],'no_competing_request')
    for name,pin in old_scope['original_source_pins'].items():
        R.require(R.ref(ROOT/'10_scripts'/name)['sha256']==pin,'original_source_drift:'+name)
    sys.path[:0]=[str(HERE/'candidate/10_scripts'),str(ROOT/'10_scripts')]
    import research_supply_versions as V
    import research_proposal_interface as I
    import research_material_contract as C
    replacement={n:R.ref(HERE/'candidate/10_scripts'/n)['sha256'] for n in old_scope['original_source_pins']}
    descriptors={'consumer_version':V.consumer_descriptor(HERE/'candidate'),
                 'proposal_interface':I.interface_descriptor(HERE/'candidate'),
                 'material_contract':C.descriptor(HERE/'candidate')}
    scope=copy.deepcopy(old_scope)
    scope['replacement_source_pins']=replacement
    scope['replacement_descriptors']={k:save(k+'.json',v) for k,v in descriptors.items()}
    save('consumer_migration_scope.json',scope)
    R.require(R.ref(ROOT/scope['renderer_revision']['historical_renderer']['path'])==
              scope['renderer_revision']['historical_renderer'],'old_renderer_custody')
    owner=BASE/'expression-r17/supplement-owner'
    spec=importlib.util.spec_from_file_location('qualified_owner_plan',owner/'prepare_plan.py')
    if not spec:raise ValueError('owner_plan_spec')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.prepare(HERE)
    owners=json.loads(R.raw(HERE/'review/consumer_owner_scope.json'))
    plan=json.loads(R.raw(HERE/'review/launcher-plan.json'))
    resource=json.loads(R.raw(R.RESOURCE)) if R.RESOURCE.exists() else R.prepare()
    receiver=BASE/'receiver-expression-r17/candidate'
    sys.path.insert(0,str(receiver));import receiver_identity17 as RI
    template=copy.deepcopy(json.loads(R.checked(policy['template'])))
    template['materializer']['dsl_source']=scope['renderer_revision']['current_renderer']
    template_ref=save('successor-template.json',template)
    binding={'migration_manifest':{'path':str((HERE/'review/manifest.json').relative_to(ROOT))},
             'migration_scope':R.ref(HERE/'review/consumer_migration_scope.json')}
    engineering=save('receiver-engineering.json',RI.engineering(binding,scope))
    compatibility=dict(schema_version='receiver_expression_compatibility_v1',namespace=str(RI.HERE),
        policy=scope['policy'],artifacts={n:R.ref(receiver/n) for n in RI.ARTIFACTS},engineering=engineering,
        successor_template=template_ref,retained_source_pins=RI.RETAINED_SOURCE_PINS,authority=False)
    histories={str((program/'requests/001'/n).relative_to(ROOT)):R.ref(program/'requests/001'/n)['sha256']
               for n in ('request.json','decision.json')}
    histories[scope['policy']['path']]=scope['policy']['sha256']
    save('production-before.json',{'registry_sha256':R.sha(registry_raw),'source_pins':scope['original_source_pins'],
                                  'history_unchanged':histories})
    files=[]
    for directory in ('candidate/10_scripts','review','tests','evidence','launcher-after','retained'):
        parent=HERE/directory
        for path in sorted(parent.rglob('*')) if parent.exists() else []:
            if path.is_file() and path.name!='manifest.json' and not path.name.startswith('._'):
                files.append({**R.ref(path),'bytes':path.stat().st_size})
    for name in ('resource_runtime.py','request-qualification.txt','request-runtime.txt','deploy_accepted.py',
                 'prospective_probe.py','runtime_probe.py','prepare_material.py','rollback_test.py'):
        path=HERE/name
        if path.exists():files.append({**R.ref(path),'bytes':path.stat().st_size})
    for name in RI.ARTIFACTS:
        path=receiver/name;files.append({**R.ref(path),'bytes':path.stat().st_size})
    for path in (OLD/'review/manifest.json',OLD/'acceptance/actor-receipt.json',
                 OLD/'acceptance/registry-readback.json',OLD/'evidence/RECEIVED.txt'):
        files.append({**R.ref(path),'bytes':path.stat().st_size})
    report=BASE/'report-human-front-r17'
    report_binding={'target':'10_scripts/operating_report.py',
        'before_sha256':'66dc6f7496ad0bd980790735b73827fb9a6175eaf8d09803aad9d48e7a2c6a52',
        'candidate':R.ref(report/'candidate/10_scripts/operating_report.py'),
        'scheduled_delivery_changed':False,'historical_window_changed':False,
        'next_natural_delivery_verified':False}
    R.require(R.ref(ROOT/report_binding['target'])['sha256']==report_binding['before_sha256'],
              'unchanged_report_baseline')
    for rel in ('candidate/10_scripts/operating_report.py','test_human_front.py','HANDOFF.md',
                'evidence/VERIFICATION.json','evidence/candidate-20260930.md','preimage/test_reporting.py'):
        path=report/rel;files.append({**R.ref(path),'bytes':path.stat().st_size})
    files=list({x['path']:x for x in files}.values());R.require(len(files)<=128,'bounded_closure')
    manifest=dict(schema_version='qf_scoped_builder_delivery_v1',
        manifest_id='CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/expression-r17-rollout-r18',
        task_id='CODEX-QUANT-ROOT-ASCENT-20260909',registry_role='CURRENT_FROZEN_DELIVERY',
        status='CURRENT_FROZEN',builder='OpenAI Codex',
        parent_accepted_manifest=R.ref(OLD/'review/manifest.json'),
        scope='R17-P1 predecessor authentication and exact checked production owner transition; original accepted arithmetic delta reused',
        consumer_migration_scope=scope,consumer_owner_scope=owners,launcher_plan=plan,
        human_report_source=report_binding,
        scoped_review_resource=resource,receiver_expression_compatibility=compatibility,
        history_unchanged=histories,policy_unchanged=True,deployment=False,economic_acceptance=False,
        material_revision_semantics='After independent scope acceptance, derive v5 from unchanged initial source and original direct HONEST_ABSTAIN; no fixed signature hash cycle',
        files=files)
    save('manifest.json',manifest)
    print(json.dumps({'manifest':R.ref(HERE/'review/manifest.json'),'files':len(files),
                      'changed_sources':sorted(n for n in replacement if replacement[n]!=scope['original_source_pins'][n]),
                      'active_writes':False},ensure_ascii=False))

if __name__=='__main__':main()
