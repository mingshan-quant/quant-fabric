"""Correct an ambiguous local path in an operational request, preserve history."""
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,REMOTE
out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,json,os,signal,subprocess,sys,time
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);O=B/'abstention-governance-completion';D=B/'abstention-governance-completion-r2'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,encoded
if D.exists():raise ValueError('existing_completion_r2_reconcile')
if (O/'decision.json').exists():raise ValueError('original_already_decided_reuse_instead')
action='already_exited'
if not (O/'exit.json').exists():
 proc=json.loads((O/'process.json').read_bytes());pid=proc['pid']
 cmd=Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0',b' ').decode()
 assert str(O/'request.md') in cmd and 'timeout' in cmd
 os.kill(pid,signal.SIGTERM);action='terminated_only_exact_ambiguous_operational_request'
 for _ in range(20):
  if (O/'exit.json').exists():break
  time.sleep(.25)
 assert (O/'exit.json').exists(),'old_operation_not_stopped'
frozen(O/'entry-correction.json',encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'cause':'request used relative this directory but native process cwd is the runtime repository',
 'action':action,'old_session_will_not_resume':True,'research_dispatched':False}))
prompt=(O/'request.md').read_text()+'\nEXACT INPUT: '+str(O/'evidence-extract.json')+'\nEXACT OUTPUT: '+str(D/'decision.json')+'\nDo not interpret this directory as process cwd. Previous ambiguous completion was stopped; do not resume it.\n'
frozen(D/'request.md',prompt.encode());frozen(D/'runner.py',(O/'runner.py').read_bytes())
H=(R/'06_services/hermes/hermes-agent').resolve()
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),'-B',str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'directory':str(D),'entry_correction':action,'old_session_resumed':False,'automatic_retry':False}))
''',60)
save('r48-continuation/abstention-governance-entry-correction.json',out)
print(json.dumps(out))
