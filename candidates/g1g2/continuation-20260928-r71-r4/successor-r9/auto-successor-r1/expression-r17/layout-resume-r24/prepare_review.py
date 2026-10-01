"""Small immutable R21 delta, no database copy or production writes."""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(HERE/'candidate/10_scripts'))
from research_proposal_layout_derivation import derive,digest

def raw(p):
    p=Path(p)
    if p.resolve()!=p or not p.is_file() or p.stat().st_size>1048576:raise ValueError('physical_small_file:'+str(p))
    return p.read_bytes()
def sha(b):return hashlib.sha256(b).hexdigest()
def ref(p):return {'path':str(p.relative_to(ROOT)),'sha256':sha(raw(p))}
def enc(v):return (json.dumps(v,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode()
def freeze(p,v):
    b=v if isinstance(v,bytes) else enc(v);p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():
        if raw(p)!=b:raise ValueError('immutable_conflict:'+str(p))
    else:
        with p.open('xb')as f:f.write(b)

def main():
    before=raw(ROOT/'09_configs/research_programs_v1.json');reg=json.loads(before)
    pointer=reg['development_supply'];oldmigration=json.loads(raw(ROOT/pointer['consumer_migration']['path']))
    scope=copy.deepcopy(oldmigration['scope']);policy=json.loads(raw(ROOT/scope['policy']['path']))
    if policy['policy_id']!='economic-loop-c01-finite-governed-successor-10':raise ValueError('same_policy')
    path=ROOT/Path(scope['policy']['path']).parent/'requests/002'
    request=json.loads(raw(path/'request.json'));decision=json.loads(raw(path/'decision.json'))
    if decision['status']!='PROPOSAL_REJECTED' or decision['reason']!='feature_basis_dev.transform_0.feature_not_prior:ratio_mean':
        raise ValueError('actual_order_rejection')
    source=Path(decision['source_reference']['path']);e=json.loads(raw(source));e=e.get('evidence',e)
    if sha(raw(source))!=decision['source_reference']['sha256']:raise ValueError('raw_source_pin')
    original=e['model_response']['freqtrade_followup']['execution_contract'];derived,trace=derive(original)
    plan={'schema_version':'proposal_layout_resume_v1','policy':scope['policy'],
        'request':ref(path/'request.json'),'original_decision':ref(path/'decision.json'),'source':ref(source),
        'raw_contract_sha256':digest(original),'derived_contract_sha256':digest(derived),
        'algorithm':'proposal_feature_layout_derivation_v1','expires_at':policy['expires_at'],
        'effects':{'original_requests_and_decisions_unchanged':True,'old_proposal_debits_retained':True,
            'new_model_calls':0,'new_allocation':False,'refund':False,'economic_retry':False,
            'permitted_change':'FEATURE_DECLARATION_ORDER_ONLY'}}
    out=HERE/'review';freeze(out/'layout-plan.json',plan)
    scope['proposal_layout_resume']=ref(out/'layout-plan.json')
    scope['historical_expression_migration']=pointer['consumer_migration']
    pins=dict(scope['replacement_source_pins']);original_pins=dict(pins)
    candidate=HERE/'candidate/10_scripts';preimage=HERE/'preimage/10_scripts'
    for p in sorted(candidate.glob('*.py')):
        pins[p.name]=sha(raw(p))
    # Keep all unchanged closure members by reference, not duplicate snapshots.
    for name,pin in original_pins.items():
        if sha(raw(ROOT/'10_scripts'/name))!=pin:raise ValueError('active_source_drift:'+name)
    before_pins={}
    for name in sorted(pins):
        p=ROOT/'10_scripts'/name
        before_pins[name]=sha(raw(p)) if p.exists() else None
        if p.exists() and before_pins[name]!=pins[name]:freeze(preimage/name,raw(p))
    scope['replacement_source_pins']=pins
    for key,oldref in list(scope['replacement_descriptors'].items()):
        value=json.loads(raw(ROOT/oldref['path']))
        if key=='consumer_version':value['version']='r21-scoped-layout-correction-and-arithmetic-identity'
        names={Path(row['path']).name for row in value['sources']}
        if key=='consumer_version':names=set(pins)
        value['sources']=[{'path':'10_scripts/'+name,'sha256':pins[name]}for name in sorted(names)]
        freeze(out/(key+'.json'),value);scope['replacement_descriptors'][key]=ref(out/(key+'.json'))
    freeze(out/'consumer_migration_scope.json',scope)
    freeze(out/'registry.preimage.json',before)
    owners=json.loads(raw(BASE/'rollout-r18/review/consumer_owner_scope.json'))
    owner_before=json.loads(raw(BASE/'rollout-r18/review/launcher-plan.json'))
    oldprefix=owner_before['new_prefix'];newprefix=oldprefix
    for filename in ('consumer_migration_scope.json','consumer_owner_scope.json'):
        oldfile=BASE/'rollout-r18/review'/filename
        newfile=out/filename
        if filename=='consumer_owner_scope.json':
            owners['entrypoints'][str(HERE/'runtime_probe.py')]=sha(raw(HERE/'runtime_probe.py'))
            freeze(newfile,owners)
        newprefix=newprefix.replace(str(oldfile),str(newfile)).replace(sha(raw(oldfile)),sha(raw(newfile)))
    launchers=[]
    for old in owner_before['launchers']:
        target=Path(old['target']);body=raw(target)
        if body.count(oldprefix.encode())!=1:raise ValueError('actual_launcher_prefix:'+str(target))
        after=body.replace(oldprefix.encode(),newprefix.encode(),1)
        staged=HERE/'launchers'/target.name;freeze(staged,after)
        freeze(HERE/'preimage/launchers'/target.name,body)
        launchers.append({'target':str(target),'before_sha256':sha(body),'after_sha256':sha(after),
            'staged_path':str(staged.relative_to(ROOT))})
    ownerplan={'launchers':launchers,'old_prefix':oldprefix,'new_prefix':newprefix,
        'unchanged_production_owner_pins':owner_before['unchanged_production_owner_pins'],
        'receiver_config_unchanged':owner_before['receiver_config_unchanged']}
    freeze(out/'launcher-plan.json',ownerplan)
    history={}
    for sequence in ('001','002'):
        for filename in ('request.json','decision.json'):
            p=path.parent/sequence/filename;history[str(p.relative_to(ROOT))]=sha(raw(p))
    freeze(out/'production-before.json',{'registry_sha256':sha(before),'source_pins':before_pins,'history_unchanged':history})
    parent=json.loads(raw(BASE/'rollout-r18/review/manifest.json'))
    manifest={k:copy.deepcopy(v)for k,v in parent.items()if k in
        ('schema_version','task_id','builder','root_sha256','active_root','root_pointer','business_timezone')}
    manifest.update(manifest_id='g1g2-ascent-20260926-r24-scoped-layout-resume',
        task_id='CODEX-QUANT-ROOT-ASCENT-20260909',registry_role='CURRENT_FROZEN_DELIVERY',status='CURRENT_FROZEN',
        delivery_role='FROZEN_DELIVERY',generated_at=datetime.now(timezone.utc).isoformat(),
        scope='R21 declaration-order derivation, v3 observed-behavior identity, original-observer correction/resume; no new model or allocation',
        parent_accepted_manifest=ref(BASE/'rollout-r18/review/manifest.json'),
        parent_runtime_accepted_manifest=ref(BASE/'rollout-r18/runtime-review/manifest.json'),
        consumer_migration_scope=scope,consumer_owner_scope=owners,launcher_plan=ownerplan,
        history_unchanged=history,economic_promotion=False,economic_result=None,
        candidate_deployed=False,layout_resume_enabled=False,source_digests_are_not_economic_evidence=True)
    files=[]
    for folder in ('candidate','preimage','tests','review','launchers'):
        for p in sorted((HERE/folder).rglob('*')):
            if p.is_file()and'__pycache__'not in p.parts and not p.name.startswith('._') and p.name!='manifest.json':
                files.append({**ref(p),'bytes':len(raw(p))})
    for p in (BASE/'rollout-r18/deploy_accepted.py',HERE/'prepare_review.py',HERE/'deploy_accepted.py',HERE/'runtime_probe.py',HERE/'resource_runtime.py',
              HERE/'resource.json',HERE/'history23.json',HERE/'native-qualification.json',HERE/'native-runtime.json',
              HERE/'request-qualification.txt',HERE/'request-runtime.txt',HERE/'pre-submission-failure.json',
              HERE/'test_recovery_r23.py',HERE/'recovery-r23-test.json',HERE/'test_resource_r23.py'):
        files.append({**ref(p),'bytes':len(raw(p))})
    if len(files)>128:raise ValueError('bounded_manifest')
    manifest['files']=files;freeze(out/'manifest.json',manifest)
    print(json.dumps({'manifest':ref(out/'manifest.json'),'files':len(files),'changed_existing':[k for k,v in pins.items()if before_pins[k]is not None and before_pins[k]!=v],
        'new_sources':[k for k in pins if before_pins[k]is None],'economic_result':None,'candidate_only':True}))

if __name__=='__main__':main()
