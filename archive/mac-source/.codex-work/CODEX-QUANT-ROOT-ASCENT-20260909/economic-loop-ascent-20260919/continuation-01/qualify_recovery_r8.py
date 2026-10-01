"""Qualify the newly falsified intent/publication boundary in isolation."""
import json
from context import B, REMOTE, run, save, stage_files

paths=[]
for folder in ('proposal-feasibility-r8-review/high-intent-recovery','proposal-feasibility-r8-review/revision-01'):
    paths.extend(p for p in (B/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
save('r8-recovery-stage.json',stage_files(paths))
value=run('BASE='+repr(REMOTE)+'\n'+r'''
import datetime,hashlib,json,shutil,subprocess
from pathlib import Path
B=Path(BASE);D=B/'r8-recovery-native';C=D/'economic-loop-ascent-20260919/continuation-01'
if D.exists():raise ValueError('existing_native_tests_reconcile')
shutil.copytree(B/'r8-native-final/economic-loop-ascent-20260919',D/'economic-loop-ascent-20260919')
for name in ('high-intent-recovery','revision-01'):
 shutil.copytree(B/'proposal-feasibility-r8-review'/name,C/'proposal-feasibility-r8-review'/name)
script=C/'proposal-feasibility-r8-review/revision-01/qualify.py'
checks=[]
for optimized in (False,True):
 command=['nice','-n','15','/opt/quant-fabric/06_services/freqtrade/venv/bin/python','-B']+(['-O'] if optimized else [])+[str(script),'--predicates']
 p=subprocess.run(command,capture_output=True,text=True,timeout=120)
 checks.append({'optimized':optimized,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
 if p.returncode:break
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'NATIVE_PASS' if len(checks)==2 and all(x['returncode']==0 for x in checks) else 'NATIVE_FAIL',
 'checks':checks,'script_sha256':hashlib.sha256(script.read_bytes()).hexdigest(),'production_writes':0,'model_calls':0,'economic_attempts':0}
with (D/'qualification.json').open('x') as f:json.dump(out,f,indent=2);f.write('\n')
print(json.dumps(out))
''',300)
save('r8-native-recovery-qualification.json',value)
print(json.dumps({'at':value['at'],'status':value['status'],'checks':[{'optimized':r['optimized'],'returncode':r['returncode'],'stderr':r['stderr'][-600:]} for r in value['checks']]},indent=2))
if value['status']!='NATIVE_PASS':raise SystemExit(1)
