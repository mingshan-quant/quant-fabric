"""Deterministic local custody inventory and patch generation; never deploy."""
from pathlib import Path
import datetime
import difflib
import hashlib
import json

B=Path(__file__).resolve().parent

def identity(p):
    raw=p.read_bytes()
    return {'path':str(p.relative_to(B)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

if __name__=='__main__':
    changes=[];diff=[]
    latest_p0=sorted(B.glob('final-readonly-p0-*.json'))[-1]
    live=json.loads(latest_p0.read_bytes())['artifacts']
    for p in sorted((B/'stage').rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts:continue
        rel=p.relative_to(B/'stage');old=B/'preimage'/rel
        target='/opt/quant-fabric/'+str(rel)
        if old.is_file():assert live[target]['sha256']==identity(old)['sha256'],target+' changed since preimage'
        else:assert live[target].get('exists') is False,target+' no longer absent'
        changes.append({'target':target,'stage':identity(p),
                        'preimage':identity(old) if old.is_file() else {'expected':'ABSENT'},
                        'install_mode':live[target].get('mode','0o644'),
                        'activation':'CORE_THEN_GATE_THEN_WRAPPER; NEXT_NATURAL_20260914_0600_BJT_DUTY_CONTRACT'})
        diff.extend(difflib.unified_diff(old.read_text().splitlines(True) if old.exists() else [],
            p.read_text().splitlines(True),fromfile='a/'+str(rel) if old.exists() else '/dev/null',tofile='b/'+str(rel)))
    (B/'stage.diff').write_text(''.join(diff))
    tests=sorted(B.glob('tests-*.json'))[-1]
    t=json.loads(tests.read_bytes());assert t['failures']==t['errors']==t['shell_check_exit']==0
    combined=sorted(B.glob('combined-consumer-proof-*.json'))[-1]
    c=json.loads(combined.read_bytes())
    assert c['monitor_source_sha256']==identity(B/'stage/10_scripts/evolution_sentinel.py')['sha256']
    artifacts=[identity(p) for p in sorted(B.rglob('*')) if p.is_file() and '__pycache__' not in p.parts
               and p.name not in ('stage-manifest.json','stage-manifest.sha256')]
    manifest={'schema':'qf_scoped_builder_stage_v1','generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','continuation':'QF-20260913-RESEARCH-OPERATING-CLOSURE-R1',
        'branch':'evolution','status':'STAGE_READY_FOR_MAIN_INTEGRATION_NOT_DEPLOYED_NOT_ACCEPTED',
        'changes':changes,'artifacts':artifacts,'tests':{**identity(tests),'count':t['tests'],'passed':True},
        'combined_interface_proof':identity(combined),'scheduler':{'id':'a0d694f41de7','existing':True,
          'expression':'0 9,21 * * *','timezone':'Asia/Shanghai','mutation':False},
        'dependencies':{'report_branch':c['report_branch_source_hashes'],
            'main_governance_consumer':'CONSUMER_HANDOFF.md; third_eye current drought inference requires main merge',
            'enforcement_effective_at':'2026-09-14T06:00:00+08:00'},
        'predeploy_readonly_identity':identity(latest_p0),
        'live_writes':False,'qq_calls':0,'economic_model_calls':0,'independent_acceptance':'NOT_PERFORMED',
        'rollback':'DELIVERY.md; original-byte and restored-behavior isolated tests; live rollback NOT_RUN',
        'natural_acceptance':'Existing 06:00 seal -> existing 09:00 monitor; not yet observed'}
    raw=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode();target=B/'stage-manifest.json'
    if target.exists():assert target.read_bytes()==raw,'Frozen manifest already exists; use successor rather than overwrite'
    else:target.write_bytes(raw)
    sha=hashlib.sha256(raw).hexdigest();(B/'stage-manifest.sha256').write_text(sha+'  stage-manifest.json\n')
    print(json.dumps({'manifest':str(target),'sha256':sha,'tests':t['tests'],'changes':changes},ensure_ascii=False))
