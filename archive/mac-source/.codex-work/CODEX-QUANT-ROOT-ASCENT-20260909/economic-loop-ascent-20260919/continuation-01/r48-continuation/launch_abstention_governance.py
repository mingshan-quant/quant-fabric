"""One bounded native operational review; separate from engineering acceptance."""
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,stage_files,REMOTE
stage_files([W/'ABSTENTION_GOVERNANCE_REQUEST.md'])
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'abstention-governance-review'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen
if D.exists():raise ValueError('reconcile_existing_operational_review')
H=(R/'06_services/hermes/hermes-agent').resolve();D.mkdir(mode=0o700)
prompt=(B/'ABSTENTION_GOVERNANCE_REQUEST.md').read_text()+'\nSource base: '+str(B)+'\nOutput: '+str(D/'decision.json')+'\n'
frozen(D/'request.md',prompt.encode())
runner=r"""
import datetime,json,os,subprocess
from pathlib import Path
D=Path(__file__).resolve().parent;H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
env=dict(os.environ)
for k in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):env.pop(k,None)
env['HERMES_HOME']='/opt/quant-fabric/09_configs/hermes'
cmd=['timeout','--kill-after=20s','270s','nice','-n','15',str(H/'venv/bin/hermes'),'chat','-Q','--provider','deepseek','--model','deepseek-flash','--reasoning','max','--toolsets','terminal,file','--max-turns','16','--run-budget','240','--query-file',str(D/'request.md')]
with (D/'native-output.private.log').open('xb') as f:
 p=subprocess.Popen(cmd,cwd=H,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
 (D/'process.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'command':cmd,'approval_override':False}))
 rc=p.wait()
(D/'exit.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':rc,'exit_is_not_governance_decision':True}))
"""
frozen(D/'runner.py',runner.encode())
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),'-B',str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'directory':str(D),'role':'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR','no_research_dispatched':True,'automatic_retry':False}))
''',60)
save('r48-continuation/abstention-governance-launch.json',value)
print(json.dumps(value))
