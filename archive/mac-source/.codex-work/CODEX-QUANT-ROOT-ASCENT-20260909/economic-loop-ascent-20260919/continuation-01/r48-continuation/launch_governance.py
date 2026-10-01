"""One bounded native operational decision; not an independent acceptance."""
import json
import sys
from pathlib import Path

B = Path(__file__).resolve().parent
C = B.parent
sys.path.insert(0, str(C))
from context import run, save, stage_files, REMOTE

stage_files([B/'GOVERNANCE_REQUEST.md'])
result = run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime, json, os, subprocess
from pathlib import Path
B=Path(BASE);D=B/'governance-session'
if D.exists():raise ValueError('reconcile_existing_session')
H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
sha=subprocess.check_output(['git','-C',str(H),'rev-parse','HEAD'],text=True).strip()
D.mkdir(mode=0o700)
runner="""import datetime,hashlib,json,os,subprocess
from pathlib import Path
D=Path(__file__).resolve().parent;B=D.parent
H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
env=dict(os.environ)
for k in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):env.pop(k,None)
env['HERMES_HOME']='/opt/quant-fabric/09_configs/hermes'
cmd=['timeout','--kill-after=20s','480s','nice','-n','15',str(H/'venv/bin/hermes'),'chat','-Q','--provider','deepseek','--model','deepseek-flash','--reasoning','max','--toolsets','terminal,file','--max-turns','24','--run-budget','420','--query-file',str(B/'GOVERNANCE_REQUEST.md')]
with (D/'native-output.private.log').open('xb') as f:
 p=subprocess.Popen(cmd,cwd=H,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
 (D/'process.json').write_text(json.dumps({'pid':p.pid,'command':cmd,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'approval_override':False}));rc=p.wait()
(D/'exit.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':rc,'exit_is_not_decision':True}))
"""
(D/'runner.py').write_text(runner)
with (D/'launcher.log').open('xb') as f:p=subprocess.Popen([str(H/'venv/bin/python'),str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'runtime_path':str(H),'runtime_git_sha':sha,'role':'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR','automatic_retry':False,'approval_override':False}))
''',30)
save('r48-continuation/governance-launch.json',result)
print(json.dumps(result))
