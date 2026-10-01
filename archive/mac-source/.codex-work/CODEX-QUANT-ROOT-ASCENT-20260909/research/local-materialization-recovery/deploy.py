"""CAS the existing two-file research reader; no queue or economic mutation."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys

R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
HERE = D/'research/local-materialization-recovery'
BEFORE = {
    'research_program_controller.py':'55193721be223e69f3c961b72a737da27c0a455b68a0b24ca2a14654ec059e78',
    'research_program_recovery.py':'84f02358c7da4a83570b110d7bf61dc38a4102f915ee3b3c83e88a0d5767a948'}
PROBE = r'''
import copy,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.path[:0]=[sys.argv[1],'/opt/quant-fabric/10_scripts']
import research_program_controller as c
import research_program_recovery as r
root=Path('/opt/quant-fabric')
result={}
for version in (6,7,8):
    p=c.load(root/f'11_packages/research_programs/carry-cashflow-development-20260909-v{version}/program.json')
    selected,refs=c.program_runtime(p,root)
    result[str(version)]={'selection':selected,'references':refs}
if hasattr(r,'pre_execution_local_materialization_failure'):
    ev=c.load(root/'03_evidence/inbox/2026-09-09T17-15-56_local-01_4955db116148_freqtrade_min_backtest_local-01_20260909T171553Z.json')
    assert r.pre_execution_local_materialization_failure(ev)
    for field,value in [('engine_started',True),('economic_outcome',True),('structured_backtest_result',{'total_trades':0})]:
        changed=copy.deepcopy(ev);changed[field]=value
        assert not r.pre_execution_local_materialization_failure(changed)
    changed=copy.deepcopy(ev);changed['research_input_artifact']['failure_stage']=[]
    assert not r.pre_execution_local_materialization_failure(changed)
    result['new_predicate']={'actual_preengine_failure':True,'exposed_and_malformed_denied':True}
print(json.dumps(result,sort_keys=True))
'''


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def probe(directory):
    p=subprocess.run([sys.executable,'-B','-c',PROBE,str(directory)],capture_output=True,text=True,timeout=90)
    if p.returncode:
        raise RuntimeError('behavior_probe_failed:'+p.stderr[-1400:])
    return json.loads(p.stdout)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--proof',type=Path,required=True)
    parser.add_argument('--proof-sha256',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    sys.path.insert(0,str(D/'research'))
    from deploy_api_pin_guard import host_identity,metadata,install,frozen,record,services,health
    host=host_identity()
    raw=args.proof.read_bytes()
    assert digest(raw)==args.proof_sha256
    proof=json.loads(raw)
    assert proof['passed'] is True and proof['tests']>=54 and proof['failures']==proof['errors']==0
    assert proof['formal_acceptance'] is False
    expected={name:proof['pins']['research/local-materialization-recovery/candidate/'+name] for name in BEFORE}
    live=R/'10_scripts'
    with Path('/run/lock/quant-fabric-research-observer.lock').open('a+b') as observer, \
            (R/'14_ledgers/.research_program_admission.lock').open('a+b') as admission:
        fcntl.flock(observer,fcntl.LOCK_EX|fcntl.LOCK_NB)
        fcntl.flock(admission,fcntl.LOCK_EX|fcntl.LOCK_NB)
        old={name:(live/name).read_bytes() for name in BEFORE}
        new={name:(HERE/'candidate'/name).read_bytes() for name in BEFORE}
        info={name:metadata(live/name) for name in BEFORE}
        for name in BEFORE:
            assert not (live/name).is_symlink()
            assert digest(old[name])==BEFORE[name] and digest(new[name])==expected[name]
            compile(new[name],name,'exec')
        before=probe(live)
        candidate=probe(HERE/'candidate')
        assert {k:v for k,v in candidate.items() if k!='new_predicate'}==before
        result={'host':host,'before':before,'candidate':candidate,'source_before':BEFORE,
                'source_after':expected,'proof_sha256':args.proof_sha256,
                'formal_acceptance':False,'task_created':False,'canonical_write':False,
                'services_before':services(),'health_before':health()}
        if not args.apply:
            print(json.dumps(dict(result,status='VALIDATED_NOT_DEPLOYED')));return
        operation=HERE/('transition-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
        operation.mkdir(mode=0o700)
        stage=operation/'isolated-restore';stage.mkdir()
        for name in BEFORE:
            frozen(operation/name,old[name])
            install(stage/name,new[name],info[name])
        assert probe(stage)==candidate
        for name in BEFORE:
            install(stage/name,old[name],info[name],expected[name])
            assert metadata(stage/name)==info[name]
        result['restored_behavior']=probe(stage)
        assert result['restored_behavior']==before
        record(operation/'intent.json',dict(result,metadata=info))
        changed=[]
        try:
            # Existing readers can load the added helper before its consumer.
            for name in ('research_program_recovery.py','research_program_controller.py'):
                install(live/name,new[name],info[name],BEFORE[name]);changed.append(name)
            result['after']=probe(live)
            assert result['after']==candidate
            assert host_identity()==host
            result['services_after']=services()
            assert result['services_after']==result['services_before']
            result['health_after']=health()
            result['status']='DEPLOYED_BEHAVIOR_AND_RESTORE_VERIFIED'
        except BaseException:
            for name in reversed(changed):
                install(live/name,old[name],info[name],expected[name])
            result['rollback_after_failure']=probe(live)
            assert result['rollback_after_failure']==before
            result['status']='FAILED_RESTORED'
            raise
        finally:
            result['receipt_path']=str(operation/'receipt.json')
            receipt_sha=record(operation/'receipt.json',result)
            print(json.dumps({'status':result.get('status'),'receipt':result['receipt_path'],'sha256':receipt_sha}))


if __name__=='__main__':
    main()
