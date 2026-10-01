"""One current native operational receipt, not a retry or an acceptance."""
import json
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent.parent))
from context import run,save,stage_files,REMOTE,SSH
if '-C' not in SSH:SSH.insert(1,'-C')
stage_files([HERE/'GOVERNANCE_HANDOFF.md'])
base=REMOTE+'/r48-continuation/r55-successor-closure'
result=run('BASE='+repr(base)+'\n'+r'''
import datetime,json,os,subprocess
from pathlib import Path
import yaml
B=Path(BASE);D=B/'governance-receipt'
H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
cfg=yaml.safe_load(Path('/opt/quant-fabric/09_configs/hermes/config.yaml').read_text())
assert cfg['approvals']['single_query_mode']=='approve'
assert not D.exists(),'reconcile_existing_session'
D.mkdir(mode=0o700)
runner="""import datetime,json,os,subprocess
from pathlib import Path
D=Path(__file__).resolve().parent;B=D.parent
H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
env=dict(os.environ)
for key in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):env.pop(key,None)
env['HERMES_HOME']='/opt/quant-fabric/09_configs/hermes'
cmd=['timeout','--kill-after=20s','270s','nice','-n','15',str(H/'venv/bin/hermes'),
'chat','-Q','--provider','deepseek','--model','deepseek-flash','--reasoning','max',
'--toolsets','terminal,file','--max-turns','16','--run-budget','240',
'--query-file',str(B/'GOVERNANCE_HANDOFF.md')]
with (D/'native-output.private.log').open('xb') as f:
 p=subprocess.Popen(cmd,cwd=H,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
 (D/'process.json').write_text(json.dumps({'pid':p.pid,'command':cmd,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'approval_override':False}))
 rc=p.wait()
(D/'exit.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'returncode':rc,'exit_is_not_acceptance':True}))
"""
(D/'runner.py').write_text(runner)
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),str(D/'runner.py')],cwd=D,
 stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'pid':p.pid,'directory':str(D),'runtime':str(H),'scope':'OPERATIONAL_NOT_ACCEPTANCE',
 'native_permission':'existing single_query_mode approve; no config mutation'}))
''',30)
save('r48-continuation/r55-successor-closure/governance-launch.json',result)
print(json.dumps(result))
