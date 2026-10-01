"""Deliver one original-Mission governance request through the existing native entry."""
from pathlib import Path
import sys
import json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import B,REMOTE,PY,run,save,stage_files

save('resume-governance-r9/governance-stage.json',stage_files([
 B/'resume-governance-r9/GOVERNANCE_REQUEST.md',B/'resume-governance-r9/governance_runner.py']))
result=run('BASE='+repr(REMOTE+'/resume-governance-r9')+'\nPY='+repr(PY)+'\n'+r'''
import datetime,json,os,subprocess
from pathlib import Path
B=Path(BASE)
if (B/'governance-session').exists():raise ValueError('reconcile_existing_governance')
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-c01-governance-r9-20260920.log')
with log.open('xb') as stream:
 os.chmod(log,0o600)
 process=subprocess.Popen([PY,'-B',str(B/'governance_runner.py')],cwd=B,stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':process.pid,'log':str(log),'role':'GOVERNANCE_NOT_ACCEPTANCE','new_session':True,'automatic_retry':False,'approval_override':False}))
''',45)
save('resume-governance-r9/governance-launch.json',result)
print(json.dumps(result))
