#!/usr/bin/env python3
"""Exercise proposed helpers in memory on Hub; only read existing cache files."""
import json
from pathlib import Path
import subprocess
BASE=Path(__file__).resolve().parent
payload={name:(BASE/file).read_text() for name,file in {
    'capacity':'capacity_guard.py','proof':'pre_mutation_consumer_proof.proposed.py',
    'retention':'maintenance_retention_v2.proposed.py','cleanup':'cleanup_candidates.py'}.items()}
bootstrap='''
import contextlib,io,json,sys,types
from pathlib import Path
bundle=json.load(sys.stdin)
result={"syntax":{},"live_writes":False,"remote_staging":False}
for name,source in bundle.items():
    compile(source,name,"exec");result["syntax"][name]="PASS"
capacity=types.ModuleType("capacity_guard")
exec(compile(bundle["capacity"],"capacity_guard","exec"),capacity.__dict__)
sys.modules["capacity_guard"]=capacity
result["capacity"]=capacity.current_policy()
proof=types.ModuleType("pre_mutation_consumer_proof")
exec(compile(bundle["proof"],"proof","exec"),proof.__dict__)
sys.modules["pre_mutation_consumer_proof"]=proof
candidate=next(Path("/var/cache/dnf").rglob("*.solv"))
with candidate.open("rb"):
    hits,unknown=proof._open_references(Path("/var/cache/dnf"))
result["directory_open_file_test"]={"candidate":str(candidate),"detected":any(str(candidate) in h for h in hits),"unknowns":unknown}
retention=types.ModuleType("retention")
exec(compile(bundle["retention"],"retention","exec"),retention.__dict__)
sys.argv=["retention"]
with contextlib.redirect_stdout(io.StringIO()) as captured:
    code=retention.main()
result["argument_free_retention"]={"rc":code,"result":json.loads(captured.getvalue())}
print(json.dumps(result,indent=2,sort_keys=True))
'''
args=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=15',
      'root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+__import__('shlex').quote(bootstrap)]
p=subprocess.run(args,input=json.dumps(payload),text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90)
if p.returncode:raise SystemExit(p.stderr)
print(p.stdout,end='')
