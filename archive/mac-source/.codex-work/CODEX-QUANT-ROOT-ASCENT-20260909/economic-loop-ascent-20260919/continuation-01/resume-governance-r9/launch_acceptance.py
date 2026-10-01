import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from context import B,REMOTE,PY,run,save,stage_files
N=B/'resume-governance-r9';remote=REMOTE+'/resume-governance-r9'
identity=json.loads((N/'frozen/identity.json').read_bytes())
brief=(N/'ACCEPTANCE_REQUEST.md').read_text()+'\nTarget and output:\n'+json.dumps({**identity,
       'working_directory':remote,'output_directory':remote+'/independent-review'},indent=2)+'\n'
with (N/'acceptance-bound-request.md').open('x') as f:f.write(brief)
save('resume-governance-r9/acceptance-stage.json',stage_files([N/name for name in
     ('ACCEPTANCE_REQUEST.md','acceptance_runner.py','acceptance-bound-request.md')]))
out=run('BASE='+repr(remote)+'\nPY='+repr(PY)+'\n'+'''
import datetime,json,os,subprocess
from pathlib import Path
N=Path(BASE)
if (N/'independent-review').exists():raise ValueError('reconcile_existing_review')
log=Path('/opt/quant-fabric/05_logs/hermes/economic-loop-c01-governed-r9-review-20260920.log')
with log.open('xb') as f:
 os.chmod(log,0o600)
 p=subprocess.Popen([PY,'-B',str(N/'acceptance_runner.py')],cwd=N,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'log':str(log),
 'new_uninvolved_acceptor_context':True,'old_session_resumed':False,'approval_bypass':False}))
''',45)
save('resume-governance-r9/acceptance-launch.json',out);print(json.dumps(out))
