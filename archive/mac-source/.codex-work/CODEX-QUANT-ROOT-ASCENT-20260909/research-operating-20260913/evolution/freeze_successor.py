"""Freeze successor plus verifiable custody of the superseded un-deployed stage."""
from pathlib import Path
import datetime
import difflib
import hashlib
import json

B=Path(__file__).resolve().parent
OLD='86790b4511fd015bf98919a0a9fc35a317704218d01bcc9d80d1bcb56ef5b1ee'

def identity(p):
    raw=p.read_bytes()
    return {'path':str(p.relative_to(B)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

if __name__=='__main__':
    frozen=B/'superseded-stage-v1';oldraw=(frozen/'stage-manifest.json').read_bytes()
    assert hashlib.sha256(oldraw).hexdigest()==OLD
    for item in json.loads(oldraw)['artifacts']:
        assert hashlib.sha256((frozen/item['path']).read_bytes()).hexdigest()==item['sha256']
    fresh=sorted(B.glob('final-readonly-p0-*.json'))[-1]
    live=json.loads(fresh.read_bytes())['artifacts']
    changes=[];patch=[];compiles=[]
    for p in sorted((B/'stage').rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts:continue
        relative=p.relative_to(B/'stage');old=B/'preimage'/relative;target='/opt/quant-fabric/'+str(relative)
        if old.exists():assert identity(old)['sha256']==live[target]['sha256'],target
        else:assert live[target].get('exists') is False,target
        if p.suffix=='.py':compile(p.read_bytes(),str(p),'exec');compiles.append(identity(p))
        changes.append({'target':target,'stage':identity(p),'preimage':identity(old) if old.exists() else {'expected':'ABSENT'},
                        'install_mode':live[target].get('mode','0o644')})
        patch.extend(difflib.unified_diff(old.read_text().splitlines(True) if old.exists() else [],p.read_text().splitlines(True),
            fromfile='a/'+str(relative) if old.exists() else '/dev/null',tofile='b/'+str(relative)))
    assert len(changes)==5
    (B/'stage-successor.diff').write_text(''.join(patch))
    test=sorted(B.glob('tests-*.json'))[-1];tests=json.loads(test.read_bytes())
    assert tests['errors']==tests['failures']==tests['shell_check_exit']==0
    combined=sorted(B.glob('combined-consumer-proof-*.json'))[-1];combo=json.loads(combined.read_bytes())
    proof=sorted(B.glob('consumer-runtime-proof-*.json'))[-1];consumer=json.loads(proof.read_bytes())
    for change in changes:
        p=B/change['stage']['path']
        if p.suffix=='.py':assert consumer['sources'][p.name]==identity(p)['sha256']
    assert combo['monitor_source_sha256']==identity(B/'stage/10_scripts/evolution_sentinel.py')['sha256']
    excluded={'stage-successor-manifest.json','stage-successor-manifest.sha256'}
    artifacts=[identity(p) for p in sorted(B.rglob('*')) if p.is_file() and '__pycache__' not in p.parts
               and 'superseded-stage-v1' not in p.parts and p.name not in excluded]
    manifest={'schema':'qf_scoped_builder_stage_v2','generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','continuation':'QF-20260913-RESEARCH-OPERATING-CLOSURE-R1',
        'branch':'evolution','status':'SUCCESSOR_STAGE_READY_NOT_DEPLOYED_NOT_ACCEPTED',
        'supersedes':{'sha256':OLD,'role':'SUPERSEDED_STAGED_NEVER_DEPLOYED',
            'original_manifest_preserved':identity(B/'stage-manifest.json'),
            'verified_custody_root':str(frozen),'manifest':identity(frozen/'stage-manifest.json'),
            'artifacts_verified':len(json.loads(oldraw)['artifacts'])},
        'changes':changes,'artifacts':artifacts,'compilation':{'passed':True,'sources':compiles},
        'tests':{**identity(test),'count':tests['tests'],'passed':True},
        'producer_consumer_proof':identity(proof),'combined_report_proof':identity(combined),
        'predeploy_readonly_identity':identity(fresh),'report_dependencies':combo['report_branch_source_hashes'],
        'consumer_correction':'IMPLEMENTED_IN_STAGED_THIRD_EYE_AND_EXISTING_OBSERVER_CALLSITE',
        'effective_at':'2026-09-14T06:00:00+08:00','scheduler_changes':False,
        'consumers':{'observer':'existing */30 root cron; new bound child receipt',
                     'sentinel':'existing a0d694f41de7 0 9,21 * * * Asia/Shanghai',
                     'report':'existing 06:00 seal / 06:05 delivery'},
        'rollback':'DELIVERY_SUCCESSOR.md; original consumer behavior and original wrapper/gate tested; live rollback NOT_RUN',
        'live_writes':False,'model_calls':0,'qq_calls':0,'new_economic_evidence':0,
        'independent_acceptance':'NOT_PERFORMED','natural_runtime_proof':'PENDING_MAIN_DEPLOYMENT_AND_EXISTING_CYCLES'}
    raw=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode();target=B/'stage-successor-manifest.json'
    assert not target.exists(),'Never overwrite a frozen successor'
    target.write_bytes(raw);sha=hashlib.sha256(raw).hexdigest()
    (B/'stage-successor-manifest.sha256').write_text(sha+'  stage-successor-manifest.json\n')
    for row in artifacts:assert identity(B/row['path'])['sha256']==row['sha256']
    print(json.dumps({'manifest':str(target),'sha256':sha,'tests':tests['tests'],
        'old_custody_verified':True,'artifact_count':len(artifacts),'changes':changes},ensure_ascii=False))
