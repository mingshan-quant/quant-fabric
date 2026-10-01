"""Model-free local qualification. Never dispatch or use credentials/network."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from build_candidate import HERE, sha, enc, freeze

def main():
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    output=HERE/'qualification'/stamp
    runs=[]
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'}
    def run(name,args,count):
        p=subprocess.run(args,cwd=HERE,env=env,capture_output=True,timeout=90)
        freeze(output/(name+'.stdout.txt'),p.stdout)
        freeze(output/(name+'.stderr.txt'),p.stderr)
        if p.returncode:raise RuntimeError(name+':'+p.stderr.decode()[-3000:])
        result={'name':name,'tests':count,'returncode':0,'command':args,
                'stdout_sha256':sha(p.stdout),'stderr_sha256':sha(p.stderr)}
        runs.append(result)
        return p,result
    run('released-format',['node','--import','./fixture/deny_network.mjs','./fixture/test_released_provenance.mjs'],1)
    p,official=run('official-runtime',['node','--import','./fixture/deny_network.mjs','./fixture/test_completion.mjs'],13)
    paths=re.findall(r'^RESULT (.+)$',p.stderr.decode(),re.M)
    if len(paths)!=1:raise RuntimeError('official result count')
    result_path=Path(paths[0]);value=json.loads(result_path.read_bytes())
    if value['status']!='PASS' or len(value['results'])!=13 or value['paid_model_calls']!=0:raise RuntimeError('official cases')
    official['result']={'path':str(result_path.relative_to(HERE)),'sha256':sha(result_path.read_bytes())}
    env['QF_OFFICIAL_FIXTURE_PROOF']=str(result_path.parent)
    (HERE/'proofs/last-candidate.json').write_bytes(enc({'directory':str(result_path.parent)})+b'\n')
    run('boundary',['node','--import','./fixture/deny_network.mjs','./fixture/test_boundary.mjs'],10)
    run('accounting',[sys.executable,'-B','test_accounting.py'],17)
    run('provenance',[sys.executable,'-B','test_provenance_r2.py'],9)
    run('regression',[sys.executable,'-B','-m','unittest','discover','-s','regression','-v'],68)
    run('accounting-optimized',[sys.executable,'-B','-O','test_accounting.py'],17)
    files={str(p.relative_to(HERE)):{'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
           for folder in ['candidate','fixture','regression'] for p in sorted((HERE/folder).rglob('*')) if p.is_file()}
    for name in ['test_accounting.py','test_provenance_r2.py','run_qualification.py','build_candidate.py','review_extension.py']:
        p=HERE/name;files[name]={'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
    runtime=HERE.parent/'runtime-pin-review/isolated-runtime/node_modules/@deepseek-ai'
    evidence={str(p.relative_to(runtime)):{'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
        for n in ['dsh-llm-deepseek','dsh-agent','dsh-agent-loop','dsh-session-format-v0-to-v1','dsh-deepseek-llm-api-extensions']
        for p in [runtime/n/'package.json',runtime/n/'lib/index.js']}
    proof={'schema':'worker130_offline_completion_qualification_v1','status':'PASS','at':stamp,
           'unique_test_cases':118,'optimized_repeat_cases':17,'runs':runs,'files':files,
           'official_source_inputs':evidence,'paid_model_calls':0,'production_writes':0,
           'http_boundary':'synthetic in-memory SSE; real official serializer/adapter/agent/session',
           'raw_test_directory':str(output.relative_to(HERE)),
           'runtime_windows_proved':False,'production_completion_guaranteed':False,'independent_acceptance':False}
    freeze(output/'RESULT.json',enc(proof)+b'\n')
    freeze(HERE/'closure-proof.json',enc(proof)+b'\n')
    print(json.dumps({'status':'PASS','unique_tests':118,'optimized_repeat':17,'proof':str(HERE/'closure-proof.json'),'sha256':sha(enc(proof)+b'\n')}))

if __name__=='__main__':main()
