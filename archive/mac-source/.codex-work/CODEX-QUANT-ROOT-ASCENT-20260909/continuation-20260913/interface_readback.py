"""Read actual current routing/intake/publication surfaces; never invoke approvals."""
import json
from pathlib import Path
import subprocess
import sys
B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent/'integrated-20260912'))
from context import SSH,PY

REMOTE=r'''
from pathlib import Path
import datetime,hashlib,json,os,re,socket,subprocess,urllib.request
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';H=R/'09_configs/hermes'
assert socket.gethostname()=='cloud-hub-01'
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
out['publisher_sources']={str(p):{'sha256':sha(p),'bytes':p.stat().st_size} for p in (R/'10_scripts/qf_knowledge_publication').glob('*.py')}
out['knowledge_files']=[{'name':p.name,'bytes':p.stat().st_size,'mtime':p.stat().st_mtime} for p in (D/'knowledge').iterdir() if p.is_file()]
for rel in ('knowledge/delivery-checkpoint.json','sop-closure-20260910T141900Z/native-google-preflight.json','integrated-20260912/frozen-receipt.json'):
 p=D/rel
 if p.is_file():out[rel]={'sha256':sha(p),'text':p.read_text()}
out['publication_processes']=[]
for p in Path('/proc').glob('[0-9]*'):
 try:
  raw=(p/'cmdline').read_bytes()
  if b'qf_knowledge_publication' in raw:out['publication_processes'].append({'pid':int(p.name),'exe':os.readlink(p/'exe')})
 except OSError:pass
jobs=json.loads((H/'cron/jobs.json').read_bytes())['jobs']
out['intake_jobs']=[{k:j.get(k) for k in ('id','name','enabled','no_agent','script','last_run_at','last_status','last_error')} for j in jobs if any(t in str(j.get('name','')).lower() for t in ('delivery','registry','knowledge','accept'))]
reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
out['scope_registry']=[d for d in reg['deliveries'] if d.get('delivery_id')=='QF-20260912-INTEGRATED-ASCENT-R1']
pid=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID','--value'],text=True).strip()
env={}
for item in (Path('/proc')/pid/'environ').read_bytes().split(b'\0'):
 if b'=' in item:
  k,v=item.split(b'=',1)
  if k.decode() in ('HERMES_MODEL','HERMES_INFERENCE_MODEL','HERMES_HOME','HERMES_PROFILE'):env[k.decode()]=v.decode()
out['Hermes_process']={'pid':pid,'cwd':os.readlink('/proc/'+pid+'/cwd'),'exe':os.readlink('/proc/'+pid+'/exe'),'safe_routing_env':env}
# Project log excerpts are filtered to metadata-only model event records.
out['model_metadata_events']=[]
for p in [H/'logs/agent.log',R/'05_logs/hermes-agent.log',H/'logs/gateway.log']:
 if not p.is_file():continue
 with p.open('rb') as f:f.seek(max(0,p.stat().st_size-512*1024));tail=f.read()
 events=[]
 for raw in tail.decode('utf-8','replace').splitlines():
  if 'deepseek-flash' in raw and any(k in raw.lower() for k in ('model=','model:','model\"','inference')):
   events.append({'timestamp':raw[:32],'model':'deepseek-flash','event_sha256':hashlib.sha256(raw.encode()).hexdigest()})
 out['model_metadata_events'].append({'path':str(p),'tail_bytes':len(tail),'matches':events[-8:]})
out['API_SERVER_KEY_present']=any(x.startswith(b'API_SERVER_KEY=') and len(x.split(b'=',1)[1])>0 for x in (Path('/proc')/pid/'environ').read_bytes().split(b'\0'))
out['native_old_session']={'session':'20260911_190947_477fda','matching_processes':[]}
for p in Path('/proc').glob('[0-9]*'):
 try:
  if b'20260911_190947_477fda' in (p/'cmdline').read_bytes():out['native_old_session']['matching_processes'].append(int(p.name))
 except OSError:pass
out['Google_preflight']={}
sys_path=str(R/'10_scripts')
import sys
sys.path.insert(0,sys_path)
try:
 from qf_knowledge_publication.native_backend import preflight
 out['Google_preflight']=preflight()
except Exception as e:out['Google_preflight']={'error_type':type(e).__name__}
print(json.dumps(out,ensure_ascii=False))
'''

if __name__=='__main__':
 r=subprocess.run(SSH+[PY+' -B -'],input=REMOTE,text=True,capture_output=True,check=True,timeout=50)
 data=json.loads(r.stdout)
 with (B/'interfaces.json').open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
 print(json.dumps(data,ensure_ascii=False))
