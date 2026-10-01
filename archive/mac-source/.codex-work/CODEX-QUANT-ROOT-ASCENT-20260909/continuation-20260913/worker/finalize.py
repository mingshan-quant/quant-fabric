"""Freeze local branch proof; no SSH, publication, task or model call."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

if __name__=='__main__':
    result=subprocess.run([sys.executable,str(B/'test_routing.py')],cwd=B,text=True,capture_output=True,timeout=90)
    (B/'tests.log').write_text(result.stdout+result.stderr)
    tests={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'PASS' if result.returncode==0 else 'FAIL',
           'returncode':result.returncode,'evidence_class':'BUILDER_OFFLINE_ACTUAL_OFFICIAL_COMPOSER_AND_ISOLATED_FAKES',
           'production_execution':False,'model_calls':0,'log_sha256':sha(B/'tests.log')}
    for name in ['local_worker_client.py','deepseek_harness_canary.py']:
        compile((B/name).read_bytes(),str(B/name),'exec')
    (B/'tests.json').write_text(json.dumps(tests,indent=2)+'\n')
    if result.returncode: print(result.stdout+result.stderr);sys.exit(result.returncode)
    diff=[]
    for name in ['local_worker_client.py','deepseek_harness_canary.py']:
        r=subprocess.run(['diff','-u',str(B/'baseline'/name),str(B/name)],capture_output=True,text=True)
        assert r.returncode in (0,1)
        diff.append(r.stdout)
    (B/'candidate.diff').write_text(''.join(diff))
    files={}
    for p in [B/'local_worker_client.py',B/'deepseek_harness_canary.py',B/'test_routing.py',B/'integration.md',
              B/'tests.json',B/'tests.log',B/'candidate.diff',B/'baseline/receipt.json',
              B/'test-runtime/package.json',B/'test-runtime/package-lock.json']+sorted((B/'official').rglob('*'))+sorted((B/'merged-response-proof').rglob('*')):
        if p.is_file(): files[str(p.relative_to(B))]={'sha256':sha(p),'bytes':p.stat().st_size}
    value={'at':tests['at'],'status':'FROZEN_LOCAL_CANDIDATE_FOR_MAIN_INTEGRATION',
           'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','worker_version':'1.1.23.112',
           'capability':'dsh_routing_attestation_v1','scope':'effective_routing_v1',
           'read_only':True,'side_effects_forbidden':True,'explicit_DSH_HOME_required':True,
           'SYSTEM_token_required':True,'model_calls':0,'published':False,
           'supersedes_local_candidate_sha256':sha(B/'superseded-routing-only/manifest.json'),
           'response_schema_challenger_patch_sha256':sha(B.parent/'research/candidate/response-schema.patch'),
           'baseline_files':{n:sha(B/'baseline'/n) for n in ['local_worker_client.py','deepseek_harness_canary.py']},
           'files':files}
    (B/'manifest.json').write_text(json.dumps(value,indent=2)+'\n')
    print(json.dumps({'manifest_sha256':sha(B/'manifest.json'),
                      'candidate':{n:files[n] for n in ['local_worker_client.py','deepseek_harness_canary.py']},
                      'tests':tests},indent=2))
