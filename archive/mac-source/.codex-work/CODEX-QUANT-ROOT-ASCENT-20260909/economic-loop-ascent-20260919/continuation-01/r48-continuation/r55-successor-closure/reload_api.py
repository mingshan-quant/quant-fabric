"""Load tested validators into the existing API owners, with bounded recovery."""
import json
from pathlib import Path
import sys
N=Path(__file__).resolve().parent;sys.path.insert(0,str(N.parent.parent))
from context import run,save,REMOTE
revision=sys.argv[1]
v=run('BASE='+repr(REMOTE+'/r48-continuation/r55-successor-closure')+'\nREVISION='+repr(revision)+'\n'+r'''
import datetime,hashlib,json,os,subprocess,time,urllib.request
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/REVISION/'deployment'
assert not (D/'service-transition.json').exists(),'reconcile_existing_restart'
read=lambda p:json.loads(p.read_bytes())
node=read(R/'14_ledgers/latest_node_state.json')['workers']['local-01']
assert not node.get('current_task'),'worker_busy'
assert read(R/'09_configs/research_programs_v1.json')['development_supply']['enabled'] is False
receipt=read(D/'receipt.json')
for name,pin in receipt['after'].items():assert hashlib.sha256((R/'10_scripts'/name).read_bytes()).hexdigest()==pin
units=['cloud-hub-api.service','cloud-hub-api-tls.service']
state=lambda:subprocess.check_output(['systemctl','show',*units,'-p','Id','-p','MainPID','-p','ActiveState'],text=True)
out={'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'before':state(),
     'worker_before':{k:node.get(k) for k in ('timestamp','current_task','worker_version')},'rollback_applied':False}
start=time.monotonic()
try:
 subprocess.run(['systemctl','restart',*units],check=True,timeout=35)
 for i in range(120):
  try:
   with urllib.request.urlopen('http://127.0.0.1:18081/health',timeout=2) as h:out['health']=json.load(h)
   break
  except Exception:
   if i==119:raise
   time.sleep(0.5)
 out['after']=state();assert out['after'].count('ActiveState=active')==2
except BaseException as exc:
 out['failure']=repr(exc)
 original=read(B/'build-r6/deployment/receipt.json')['preimage']
 for name,pin in original.items():
  raw=(B/'build-r6/deployment/preimage'/name).read_bytes();assert hashlib.sha256(raw).hexdigest()==pin
  dst=R/'10_scripts'/name;tmp=dst.with_name('.rollback.'+name);tmp.write_bytes(raw);os.chmod(tmp,dst.stat().st_mode&0o777);os.replace(tmp,dst)
 subprocess.run(['systemctl','restart',*units],check=True,timeout=35)
 out.update(rollback_applied=True,after=state())
out['elapsed_seconds']=time.monotonic()-start
out['finished_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
(D/'service-transition.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out))
''',180)
save('r48-continuation/r55-successor-closure/'+revision+'/service-transition-readback.json',v)
print(json.dumps(v))
