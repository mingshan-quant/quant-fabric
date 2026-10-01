"""Two-source parent binding delta; original frozen requests and resource debits remain."""
import copy
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import subprocess
ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent;BASE=HERE.parent
def raw(p):
    if not p.is_file()or p.resolve()!=p or p.stat().st_size>2097152:raise ValueError('small_physical_file:'+str(p))
    return p.read_bytes()
def sha(b):return hashlib.sha256(b).hexdigest()
def ref(p):return {'path':str(p.relative_to(ROOT)),'sha256':sha(raw(p))}
def enc(v):return (json.dumps(v,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
def freeze(p,v):
    b=v if isinstance(v,bytes)else enc(v);p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():
        if raw(p)!=b:raise ValueError('immutable:'+str(p))
    else:
        with p.open('xb')as f:f.write(b)
def main():
    prior=json.loads(raw(BASE/'descriptor-repair-r27/review/manifest.json'))
    scope=copy.deepcopy(prior['consumer_migration_scope'])
    before=raw(ROOT/'09_configs/research_programs_v1.json');pointer=json.loads(before)['development_supply']
    if pointer['consumer_migration']!=ref(BASE/'descriptor-repair-r27/accepted/consumer_migration.json')or pointer.get('proposal_layout_resume')!=scope['proposal_layout_resume']:
        raise ValueError('current_accepted_pointer_and_order_plan')
    for name,command in(('builder-parent-tests',[sys.executable,'-B',str(HERE/'test_parent_origin.py')]),
                         ('full-materialization-probe',[sys.executable,'-B',str(HERE/'full_probe.py')])):
        result=subprocess.run(command,capture_output=True,text=True,timeout=90)
        freeze(HERE/'review'/(name+'.json'),{'exit_code':result.returncode,'stdout':result.stdout,'stderr':result.stderr})
        result.check_returncode()
    original_pins=dict(scope['replacement_source_pins'])
    for name,pin in original_pins.items():
        if sha(raw(ROOT/'10_scripts'/name))!=pin:raise ValueError('source_drift:'+name)
    for name in('research_development_publication.py','research_development_supply.py'):
        freeze(HERE/'preimage'/name,raw(ROOT/'10_scripts'/name))
        scope['replacement_source_pins'][name]=sha(raw(HERE/name))
    # Use the exact accepted factory shapes and ordering; update affected source hashes only.
    for key,r in scope['replacement_descriptors'].items():
        value=json.loads(raw(ROOT/r['path']))
        for row in value['sources']:row['sha256']=scope['replacement_source_pins'][Path(row['path']).name]
        freeze(HERE/'review'/(key+'.json'),value)
        scope['replacement_descriptors'][key]=ref(HERE/'review'/(key+'.json'))
    freeze(HERE/'review/consumer_migration_scope.json',scope)
    owner=json.loads(raw(BASE/'layout-resume-r24/review/consumer_owner_scope.json'))
    owner['entrypoints'][str(HERE/'live_probe.py')]=sha(raw(HERE/'live_probe.py'))
    freeze(HERE/'review/consumer_owner_scope.json',owner)
    oldplan=prior['launcher_plan'];oldprefix=oldplan['new_prefix'];newprefix=oldprefix
    for file in('consumer_migration_scope.json','consumer_owner_scope.json'):
        oldfile=BASE/'layout-resume-r24/review'/file;newfile=HERE/'review'/file
        newprefix=newprefix.replace(str(oldfile),str(newfile)).replace(sha(raw(oldfile)),sha(raw(newfile)))
    launchers=[]
    for row in oldplan['launchers']:
        p=Path(row['target']);body=raw(p)
        if body.count(oldprefix.encode())!=1:raise ValueError('launcher_current_prefix:'+str(p))
        after=body.replace(oldprefix.encode(),newprefix.encode(),1)
        staged=HERE/'launchers'/p.name;freeze(staged,after);freeze(HERE/'preimage/launchers'/p.name,body)
        launchers.append({'target':str(p),'before_sha256':sha(body),'after_sha256':sha(after),'staged_path':str(staged.relative_to(ROOT))})
    plan={**oldplan,'old_prefix':oldprefix,'new_prefix':newprefix,'launchers':launchers}
    freeze(HERE/'review/launcher-plan.json',plan);freeze(HERE/'review/registry-before.json',before)
    manifest={k:copy.deepcopy(prior[k])for k in('schema_version','task_id','builder','root_sha256','active_root','root_pointer','business_timezone')if k in prior}
    manifest.update(manifest_id='g1g2-ascent-20260926-r29-v2-referenced-parent-contract',
        registry_role='CURRENT_FROZEN_DELIVERY',status='CURRENT_FROZEN',delivery_role='FROZEN_DELIVERY',
        generated_at=datetime.now(timezone.utc).isoformat(),
        scope='Referenced trial own lineage across new request context and every Publisher kind; no frozen input, formula, cost, budget or economic gate change',
        parent_binding_contract='REFERENCED_TRIAL_OWN_SEMANTIC_LINEAGE_R29_V2',
        legacy_explicit_grandparent_claim='FAIL_CLOSED_NO_SILENT_REBIND_OR_OLD_REQUEST_MUTATION',
        consumer_migration_scope=scope,consumer_owner_scope=owner,launcher_plan=plan,
        prior_migration=pointer['consumer_migration'],original_source_pins=original_pins,
        prior_manifest=ref(BASE/'descriptor-repair-r27/review/manifest.json'),
        prior_acceptance=ref(BASE/'descriptor-repair-r27/acceptance/actor-receipt.json'),
        history_unchanged=prior['history_unchanged'],economic_promotion=False,economic_result=None,
        new_model_proposals=0,new_allocation=False,candidate_deployed=False)
    paths=[HERE/name for name in('research_development_publication.py','research_development_supply.py','test_parent_origin.py','prepare.py','deploy.py','full_probe.py','live_probe.py','resource_runtime.py','request-qualification.txt','request-runtime.txt','INDEPENDENT_REVIEW_V2.md')]
    paths+=[p for folder in('review','preimage','launchers')for p in sorted((HERE/folder).rglob('*'))if p.is_file()and p.name!='manifest.json']
    paths+=[HERE/'resource.json',HERE/'history35.json',HERE/'native-invocation.json']
    paths += [BASE/'rollout-r18/deploy_accepted.py',BASE/'layout-resume-r24/deploy_accepted.py',BASE/'layout-resume-r24/review/manifest.json',BASE/'descriptor-repair-r27/review/manifest.json']
    paths += [ROOT/'10_scripts'/n for n in original_pins if n not in('research_development_publication.py','research_development_supply.py')]
    paths=list(dict.fromkeys(paths));manifest['files']=[{**ref(p),'bytes':len(raw(p))}for p in paths]
    if len(paths)>128:raise ValueError('bounded_manifest')
    freeze(HERE/'review/manifest.json',manifest)
    print(json.dumps({'manifest':ref(HERE/'review/manifest.json'),'files':len(paths)}))
if __name__=='__main__':main()
