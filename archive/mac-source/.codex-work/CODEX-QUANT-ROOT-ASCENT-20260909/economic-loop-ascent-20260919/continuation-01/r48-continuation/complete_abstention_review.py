"""Coordinate the unfinished independent fixture; never edit Acceptor code."""
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,stage_files,REMOTE
stage_files([W/'ABSTENTION_COMPLETION_REQUEST.md'])
out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);O=B/'abstention-independent-review';D=B/'abstention-independent-completion'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen
assert json.loads((O/'exit.json').read_bytes())['returncode']==0
assert not (O/'verdict.json').exists() and not D.exists()
prompt=(B/'ABSTENTION_COMPLETION_REQUEST.md').read_text()+'\nEXACT OUTPUT: '+str(D)+'\n'
frozen(D/'request.md',prompt.encode())
runner=(O/'runner.py').read_text().replace("'960s'","'600s'").replace("'64'","'24'").replace("'900'","'540'")
frozen(D/'runner.py',runner.encode())
H=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),'-B',str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'directory':str(D),'old_session_resumed':False,'builder_edited_evaluator':False,'frozen_target_unchanged':True}))
''',60)
save('r48-continuation/abstention-independent-completion-launch.json',out)
print(json.dumps(out))
