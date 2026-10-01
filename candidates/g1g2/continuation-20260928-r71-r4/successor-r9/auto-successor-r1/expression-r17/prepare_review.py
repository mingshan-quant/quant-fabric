"""Prepare an immutable candidate closure, no active source/pointer changes."""
from datetime import datetime, timezone
import importlib
import copy
import json
from pathlib import Path
import shutil
import sys
import resource_runtime as R

ROOT=R.ROOT; HERE=R.HERE; OUT=HERE/'review'
def read(ref):return json.loads(R.checked(ref))
def save(name,value):
    path=OUT/name;R.freeze(path,value);return R.ref(path)

def main():
    registry_path=ROOT/'09_configs/research_programs_v1.json'
    registry_raw=R.raw(registry_path);pointer=json.loads(registry_raw)['development_supply']
    policy_ref={k:pointer[k] for k in ('path','sha256')};policy=read(policy_ref)
    R.require(policy['policy_id']=='economic-loop-c01-finite-governed-successor-10'
        and 'consumer_migration' not in pointer,'unmodified_current10_required')
    program=ROOT/Path(policy_ref['path']).parent
    R.require(sorted(p.name for p in (program/'requests').iterdir())==['001'],'no_inflight_competition')
    prior_ref=R.ref(program/'requests/001/request.json');decision_ref=R.ref(program/'requests/001/decision.json')
    prior=read(prior_ref);decision=read(decision_ref)
    R.require(decision['status']=='HONEST_ABSTAIN' and decision['source_reference']['economic_evidence'] is False,
        'original_honest_abstention_required')
    old_desc={k:read(policy[k]) for k in ('consumer_version','proposal_interface','material_contract')}
    old_pins={Path(ref['path']).name:ref['sha256'] for ref in old_desc['consumer_version']['sources']}
    for name in ('active_root_contract.py','canonical_delivery_registry.py','research_program_controller.py','research_development_publication.py'):
        old_pins[name]=R.ref(ROOT/'10_scripts'/name)['sha256']
    R.require(len(old_pins)==21,'original_21_closure')
    for name,pin in old_pins.items():
        source=ROOT/'10_scripts'/name
        R.require(R.ref(source)['sha256']==pin,'baseline_source_drift:'+name)
        R.freeze(HERE/'source/10_scripts'/name,R.raw(source))
        candidate=HERE/'candidate/10_scripts'/name
        if not candidate.exists():R.freeze(candidate,R.raw(source))
    old_template=read(policy['template'])
    renderer=old_template['materializer']['dsl_source']
    R.require(renderer['sha256']==old_pins['deterministic_hypothesis_dsl.py'],'original_template_renderer')
    archive=ROOT/'10_versions/research_supply/expression-r17'/('dsl-'+renderer['sha256']+'.py')
    R.freeze(archive,R.raw(ROOT/renderer['path']))
    sys.path[:0]=[str(HERE/'candidate/10_scripts'),str(ROOT/'10_scripts')]
    import research_supply_versions as V
    import research_proposal_interface as I
    import research_material_contract as C
    import research_supply_migration as M
    replacement={n:R.ref(HERE/'candidate/10_scripts'/n)['sha256'] for n in old_pins}
    descriptors={'consumer_version':V.consumer_descriptor(HERE/'candidate'),
                 'proposal_interface':I.interface_descriptor(HERE/'candidate'),
                 'material_contract':C.descriptor(HERE/'candidate')}
    scope=dict(schema_version=M.EXPRESSION_SCHEMA,policy=policy_ref,policy_id=policy['policy_id'],
        original_descriptors={k:policy[k] for k in descriptors},
        replacement_descriptors={k:save(k+'.json',v) for k,v in descriptors.items()},
        original_source_pins=old_pins,replacement_source_pins=replacement,effects=M.EFFECTS,
        expression_capability=M.EXPRESSION_CAPABILITY,
        renderer_revision=dict(original_template=policy['template'],historical_renderer=R.ref(archive),
            current_renderer=dict(path='10_scripts/deterministic_hypothesis_dsl.py',sha256=replacement['deterministic_hypothesis_dsl.py'])))
    save('consumer_migration_scope.json',scope)
    receiver=HERE.parent/'receiver-expression-r17'
    sys.path.insert(0,str(receiver/'candidate'))
    import receiver_identity17 as RI
    successor_template=copy.deepcopy(old_template)
    successor_template['materializer']['dsl_source']=scope['renderer_revision']['current_renderer']
    template_ref=save('successor-template.json',successor_template)
    binding=dict(migration_manifest=dict(path=str((OUT/'manifest.json').relative_to(ROOT))),
                 migration_scope=R.ref(OUT/'consumer_migration_scope.json'))
    engineering_ref=save('receiver-engineering.json',RI.engineering(binding,scope))
    artifacts={name:R.ref(receiver/'candidate'/name) for name in RI.ARTIFACTS}
    receiver_scope=dict(schema_version='receiver_expression_compatibility_v1',namespace=str(RI.HERE),
        policy=scope['policy'],artifacts=artifacts,engineering=engineering_ref,
        successor_template=template_ref,retained_source_pins=RI.RETAINED_SOURCE_PINS,authority=False)
    proof=dict(registry=dict(path=str(registry_path.relative_to(ROOT)),sha256=R.sha(registry_raw)),
        policy=policy_ref,prior_request=prior_ref,prior_decision=decision_ref,
        original_source_pins=old_pins,economic_result_delta=0,active_source_mutated=False)
    prior_proof=OUT/'production-before.json'
    if prior_proof.exists():
        saved=json.loads(R.raw(prior_proof));R.require({k:v for k,v in saved.items() if k!='at_utc'}==proof,
                                                     'production_proof_drift')
    else:save('production-before.json',dict(at_utc=datetime.now(timezone.utc).isoformat(),**proof))
    if R.RESOURCE.exists():
        resource=json.loads(R.raw(R.RESOURCE))
        R.require(resource['runtime']==R.ref(HERE/'resource_runtime.py')
                  and resource['source']==R.ref(HERE/'evidence/RECEIVED.txt')
                  and datetime.now(timezone.utc)<datetime.fromisoformat(resource['expires_at']),
                  'existing_resource_binding')
    else:resource=R.prepare()
    files=[]
    retained_runs=[]
    for parent in (HERE/'independent-review/runs',HERE/'independent-review/integration-r3/runs'):
        dirs=sorted(p for p in parent.iterdir() if p.is_dir()) if parent.exists() else []
        if dirs:retained_runs.append(dirs[-1])
    for lane in ('candidate/10_scripts','source/10_scripts','evidence','independent-review','review'):
        for path in sorted((HERE/lane).rglob('*')):
            if 'runs' in path.relative_to(HERE/lane).parts and not any(path.is_relative_to(run) for run in retained_runs):
                continue
            if (path.is_file() and path.suffix in ('.py','.json','.md','.txt')
                    and path.name!='manifest.json' and not path.name.startswith('._')):
                files.append({**R.ref(path),'bytes':path.stat().st_size})
    for path in [HERE/n for n in ('resource_runtime.py','prepare_review.py','test_expression_v3.py','test_migration_contract.py','test_request_transport.py','request-qualification.txt','request-runtime.txt')]:
        if path.exists():files.append({**R.ref(path),'bytes':path.stat().st_size})
    for path in [receiver/'candidate'/name for name in RI.ARTIFACTS]+[receiver/'DELIVERY.md',receiver/'test_receiver17.py']:
        files.append({**R.ref(path),'bytes':path.stat().st_size})
    report=HERE.parent/'report-human-front-r17'
    for path in [report/'candidate/10_scripts/operating_report.py',report/'test_human_front.py',report/'HANDOFF.md',
                 report/'evidence/VERIFICATION.json',report/'evidence/candidate-20260930.md']:
        if path.exists():files.append({**R.ref(path),'bytes':path.stat().st_size})
    files.append({**R.ref(archive),'bytes':archive.stat().st_size})
    files=list({x['path']:x for x in files}.values())
    R.require(len(files)<=128,'review_closure_bound')
    manifest=dict(schema_version='qf_scoped_builder_delivery_v1',
        manifest_id='CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/expression-r17',
        task_id='CODEX-QUANT-ROOT-ASCENT-20260909',registry_role='CURRENT_FROZEN_DELIVERY',
        status='CURRENT_FROZEN',builder='OpenAI Codex',
        scope='Explicit DSL v3 + signed same-policy expression capability migration/material reopen, old byte identities and resources preserved; separately human daily front screen',
        consumer_migration_scope=scope,scoped_review_resource=resource,
        receiver_expression_compatibility=receiver_scope,
        historical_review_runs='Preserved in place, not duplicated in this bounded current qualification; latest numerical and integration raw runs included',
        deployment=False,economic_acceptance=False,economic_or_resource_promotion=False,
        files=files)
    save('manifest.json',manifest)
    print(json.dumps(dict(manifest=R.ref(OUT/'manifest.json'),scope=R.ref(OUT/'consumer_migration_scope.json'),
        changed_sources=sorted(n for n in replacement if replacement[n]!=old_pins[n]),files=len(files),
        production_unchanged=True),ensure_ascii=False))

if __name__=='__main__':main()
