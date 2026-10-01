"""Record sidecar tests only; imports use -B and all outputs stay in this directory."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
cases=[('baseline122',[sys.executable,'-B','test_transport.py'],{}),
       ('diagnostic123',[sys.executable,'-B','test_diagnostic123.py'],{}),
       ('transport123',[sys.executable,'-B','test_transport.py'],{'QF_HELPER_UNDER_TEST':str(B.parent/'worker123-diagnostic/deepseek_harness_canary.py')})]
results=[]
for label,cmd,extra in cases:
    p=subprocess.run(cmd,cwd=B,capture_output=True,text=True,timeout=30,
                     env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',**extra))
    row={'label':label,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
    if label!='diagnostic123':row['structured']=json.loads(p.stdout)
    results.append(row)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'builder_test_only':True,
     'results':results,'paid_model_calls':0,'production_actions':0,'direct_windows_actions':0,
     'known_gaps_are_not_pass':True}
with (B/'test-results.json').open('x') as f:json.dump(out,f,indent=2)
print(json.dumps({'results':[{k:r[k] for k in ('label','returncode')} for r in results]}))
assert all(r['returncode']==0 for r in results)
