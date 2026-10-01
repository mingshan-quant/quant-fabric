"""Read-only exercise of the candidate against actual original custody."""
import base64
import json
import sys
from pathlib import Path

X = Path(__file__).resolve().parent
C = X.parents[1]
sys.path.insert(0, str(C))
from context import run, save

mods = {
    'qf_normal_run_source_recovery': X.parent/'export-recovery-analysis/candidate/qf_normal_run_source_recovery.py',
    'normal_run_recovery_custody': X/'candidate/normal_run_recovery_custody.py',
}
encoded = {k: base64.b64encode(p.read_bytes()).decode() for k,p in mods.items()}
result = run('ENCODED=' + repr(encoded) + '\n' + r'''
import base64, json, sys, types, datetime, traceback
from pathlib import Path
sys.path.insert(0,'/opt/quant-fabric/10_scripts')
for name, raw in ENCODED.items():
 m=types.ModuleType(name);sys.modules[name]=m;exec(compile(base64.b64decode(raw),name,'exec'),m.__dict__)
try:
 from normal_run_recovery_custody import request_for, task_id_for
 request=request_for(Path('/opt/quant-fabric'),'economic-loop-c01-governed-r9-child-01-run-01-trial-001','85248ced79b860ab9341da34c397b4354caab011ba81a2af3de513be221e9ba1')
 request['operation']='recover'
 print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'ok':True,'request':request,'task_id':task_id_for(request)}))
except Exception as e:
 print(json.dumps({'ok':False,'error':str(e),'traceback':traceback.format_exc()}))
''', 45)
save('resume-governance-r9/native-export-recovery/custody-probe-'+__import__('datetime').datetime.now().strftime('%H%M%S')+'.json', result)
print(json.dumps({k:v for k,v in result.items() if k!='request'},indent=2))
