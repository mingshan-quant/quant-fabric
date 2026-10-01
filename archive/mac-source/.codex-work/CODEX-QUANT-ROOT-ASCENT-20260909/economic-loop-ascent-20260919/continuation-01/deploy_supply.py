"""Install the tested supply integration disabled, then explicitly activate it."""
import argparse,hashlib,json
from pathlib import Path
from context import B,REMOTE,run,save,stage_files

p=argparse.ArgumentParser();p.add_argument('--action',choices=['install','activate'],required=True);args=p.parse_args()
tested=json.loads((B/'native-tests-f7f7bf0bede36f56.json').read_bytes())
assert tested['exit_code']==0
files=sorted((B/'supply').glob('*.py'))
namespace=B/'supply-frozen-r2'
namespace.mkdir(exist_ok=True)
rows=[]
for f in files:
    raw=f.read_bytes();dest=namespace/f.name
    if dest.exists():assert dest.read_bytes()==raw
    else:
        with dest.open('xb') as s:s.write(raw)
    old=B/'source/10_scripts'/f.name
    rows.append({'name':f.name,'sha256':hashlib.sha256(raw).hexdigest(),
                 'preimage_sha256':hashlib.sha256(old.read_bytes()).hexdigest() if old.exists() else None})
payload={'files':rows,'tested_bundle':'f7f7bf0bede36f563ac9ca657b8a5bcfafb408dcd0ba9eb3b806033b52a9fbf6'}
mf=namespace/'manifest.json';mr=(json.dumps(payload,sort_keys=True,indent=2)+'\n').encode()
if mf.exists():assert mf.read_bytes()==mr
else:
    with mf.open('xb') as f:f.write(mr)
staged=sorted(namespace.glob('*'))+sorted((B/'supply-inputs').glob('*.json'))
if not (B/'supply-final-stage.json').exists():save('supply-final-stage.json',stage_files(staged))
code='BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+'\nROWS='+repr(rows)+r'''
import datetime,hashlib,importlib.util,json,os,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');BASE=Path(BASE);D=BASE/'supply-deployment'
s=importlib.util.spec_from_file_location('deployment_io',BASE.parent/'program_activation.py')
io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
assert io.sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
reg=R/'09_configs/research_programs_v1.json'
sys.path.insert(0,str(R/'10_scripts'))
def cold_check():
    import research_program_controller as c
    import research_development_supply as supply
    from research_development_supply_contract import validate_policy,model_request
    policy=json.loads((BASE/'supply-inputs/policy.json').read_bytes())
    validate_policy(policy,datetime.datetime.now(datetime.timezone.utc))
    template=json.loads(supply.checked(R,policy['template']).read_bytes())
    registry=c.load(reg);active=[x for x in registry['programs'] if x.get('enabled')];assert len(active)==1
    program=c.load(c.resolve(active[0]['path']));selection,evidence=c.program_runtime(program,R)
    context=supply.compact_context(program,selection,evidence,[],R)
    task=model_request(policy,1,context,template['model_observations'])
    assert selection['status']=='PROGRAM_COMPLETE'
    assert len(task['params']['research_request'])<=6200
    assert task['params']['require_research_worker_identity']==policy['worker_identity']
    return {'predecessor':program['program_id'],'status':selection['status'],
            'request_characters':len(task['params']['research_request']),'task_id':task['task_id'],
            'task_sha256':supply.digest(task),'canonical_write':False,'model_called':False}
with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'):
    D.mkdir(parents=True,exist_ok=True)
    if ACTION=='install':
        assert not json.loads(reg.read_bytes()).get('development_supply'),'already_active_or_foreign_supply'
        planned=[]
        for row in ROWS:
            target=R/'10_scripts'/row['name'];raw=(BASE/'supply-frozen-r2'/row['name']).read_bytes()
            assert io.sha(raw)==row['sha256'];compile(raw,str(target),'exec')
            if row['name']=='research_program_controller.py':
                assert io.sha(target.read_bytes())==row['sha256'];continue
            before=target.read_bytes() if target.exists() else None
            assert (io.sha(before) if before is not None else None)==row['preimage_sha256'],row['name']
            planned.append((target,before,raw))
        for target,before,raw in planned:
            if before is not None:io.frozen(D/(target.name+'.preimage'),before)
        replaced=[]
        try:
            for target,before,raw in planned:
                if before is None:io.frozen(target,raw)
                else:io.replace_checked(target,before,raw)
                replaced.append((target,before,raw))
            preview=cold_check()
            out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'INSTALLED_DISABLED',
                 'changes':ROWS,'cold_preview':preview,'dispatch':False,'existing_observer_owner':True}
            io.frozen(D/'install.json',io.encoded(out))
        except BaseException:
            if not (D/'install.json').exists():
                for target,before,raw in reversed(replaced):
                    if before is not None:io.replace_checked(target,raw,before)
                    else:
                        assert target.read_bytes()==raw;target.unlink()
            raise
    else:
        install=json.loads((D/'install.json').read_bytes())
        for row in ROWS:assert io.sha((R/'10_scripts'/row['name']).read_bytes())==row['sha256']
        preview=cold_check()
        from worker_dispatch_gate import evaluate_worker_dispatch
        gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,
            task_risk_class='RESEARCH_EXECUTION',task_type='deepseek_harness_real_research')
        assert gate.get('dispatch_eligible') is True,gate
        policy_path=BASE/'supply-inputs/policy.json';policy=json.loads(policy_path.read_bytes())
        node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
        expected=policy['worker_identity']
        for field,expect in [('worker_version',expected['version']),('runtime_source_hash',expected['source_hash']),
                             ('package_hash',expected['package_hash']),('manifest_identity_hash',expected['manifest_identity_hash'])]:
            assert node.get(field)==expect,('worker_identity',field,node.get(field))
        before=reg.read_bytes();registry=json.loads(before);assert not registry.get('development_supply')
        registry['development_supply']={'enabled':True,'path':str(policy_path.relative_to(R)),'sha256':io.sha(policy_path.read_bytes())}
        after=io.encoded(registry);io.frozen(D/'registry.preimage.json',before);io.frozen(D/'registry.successor.json',after)
        io.replace_checked(reg,before,after)
        try:
            import research_development_supply as supply
            import safe_task_ingestion as ingestion
            candidate=supply.observer_candidate(R)
            assert candidate and candidate['planned_task']['task_id']==preview['task_id']
            ingestion.validate_task_semantics(candidate['planned_task'])
            preview['native_semantic_admission']='PASS'
        except BaseException:
            io.replace_checked(reg,after,before)
            raise
        out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'ACTIVATED_EXISTING_OBSERVER',
             'registry_before_sha256':io.sha(before),'registry_after_sha256':io.sha(after),
             'policy_sha256':io.sha(policy_path.read_bytes()),'budget':policy['budget'],'cold_preview':preview,
             'worker_identity':expected,'native_gate':gate,'tasks_written_by_builder':0,
             'next_consumer':'existing observer_candidate_bridge cron; canonical/safe ingestion and native Worker'}
        io.frozen(D/'activation.json',io.encoded(out))
print(json.dumps(out))
'''
result=run(code,150);save('supply-'+args.action+'.json',result);print(json.dumps(result))
