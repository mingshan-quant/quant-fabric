"""Run the frozen local adversarial suite under the Hub's actual Python."""
import json
from context import B,REMOTE,run,save,stage_files

files=list((B/'supply').glob('*.py'))+list((B/'supply-tests').glob('*.py'))
files += [B/'source/10_scripts/deterministic_hypothesis_dsl.py',B/'initial-p0.json']
files += [B/'supply-materializer'/n for n in ('fixture_inputs.py','research_development_materializer.py','artifact_rebind_template.py')]
save('supply-native-stage.json',stage_files(files))
code='BASE='+repr(REMOTE)+r'''
import datetime,json,os,subprocess,sys
from pathlib import Path
B=Path(BASE)
p=subprocess.run([sys.executable,'-B',str(B/'supply-tests/run_tests.py')],capture_output=True,text=True,timeout=100,
 cwd=B,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','OPENBLAS_NUM_THREADS':'1'})
result_path=next((line[7:] for line in p.stdout.splitlines() if line.startswith('RESULT=')),None)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'exit_code':p.returncode,
 'stdout':p.stdout,'stderr':p.stderr,'result_path':result_path}
if result_path:out['result']=json.loads(Path(result_path).read_bytes())
print(json.dumps(out))
'''
result=run(code,150);save('supply-native-tests.json',result)
print(json.dumps({k:result.get(k) for k in ('at','exit_code','result_path')}))
if result.get('result'):print(json.dumps({k:result['result'].get(k) for k in ('tests_run','pass_count','failure_count','error_count','candidate_changed_during_run','failures','errors')}))
assert result['exit_code']==0
