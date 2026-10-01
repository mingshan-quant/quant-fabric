"""Run bounded completion in memory over SSH; no code installed on Hub."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
for name in ('test_exact_purge.py','test_qualified_prune.py'):
    done=subprocess.run([sys.executable,'-B',str(HERE/name)],text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True)
    (HERE/(name+'.completion.log')).write_text(done.stdout)
sources={name:(HERE/(name+'.py')).read_text() for name in ('audit_stage','exact_purge','qualified_prune')}
entry=(HERE/'complete_retirement.py').read_text()
hashes={name+'.py':hashlib.sha256(source.encode()).hexdigest() for name,source in sources.items()}
hashes['complete_retirement.py']=hashlib.sha256(entry.encode()).hexdigest()
payload='import sys, types\nsys.dont_write_bytecode=True\nSOURCES='+repr(sources)+'\n'
payload+='for name,source in SOURCES.items():\n    module=types.ModuleType(name)\n    sys.modules[name]=module\n    exec(compile(source,"<owned-memory-"+name+">","exec"),module.__dict__)\n'
payload+='CUSTODY='+repr(json.loads((HERE/'unique-custody-receipt.json').read_text()))+'\n'
payload+='CODE_SHA256='+repr(hashes)+'\nAUTHORIZATION="USER_AUTHORIZED_QUALIFIED_CANDIDATE_ONLY_KEEP_HISTORY_AND_RECOVERY"\n'+entry
command=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=15',
    'root@47.239.19.85','/usr/bin/timeout -k 10s 390s /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
done=subprocess.run(command,input=payload,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=410)
label=time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())
if done.returncode:
    (HERE/('completion-error-'+label+'.txt')).write_text(done.stderr[-5000:])
    print(done.stderr[-5000:]);raise SystemExit(done.returncode)
result=json.loads(done.stdout)
path=HERE/('completion-'+label+'.json');path.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
print(json.dumps({'local_receipt':str(path),'remote_receipt':result['receipt'],
    'result':{k:v for k,v in result['result'].items() if k not in ('protected_roots_before','registry_refs','fresh_scope_consumers')}},indent=2))
