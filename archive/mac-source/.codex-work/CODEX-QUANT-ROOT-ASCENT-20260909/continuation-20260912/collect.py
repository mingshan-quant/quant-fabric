"""Bounded fresh readback. No task, process, configuration or budget mutation."""
import datetime
import json
from pathlib import Path
import subprocess

B=Path(__file__).resolve().parent
SSH=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),
     '-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none',
     '-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','LogLevel=ERROR','root@47.239.19.85']
REMOTE=r'''
import datetime,hashlib,json,os,signal,socket,sqlite3,subprocess,time,urllib.request
from pathlib import Path
signal.alarm(50)
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True}
sha=lambda b:hashlib.sha256(b).hexdigest()
out['host']={'hostname':socket.gethostname()}
for k in ('instance-id','region-id','eipv4'):
 out['host'][k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()
assert out['host']=={'hostname':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
def read(p):
 b=p.read_bytes();return {'path':str(p),'sha256':sha(b),'bytes':len(b),'content':json.loads(b)}
out['root']=read(R/'00_root_seed/current_root_package.json')
b=(D/'MISSION.md').read_bytes();out['mission']={'path':str(D/'MISSION.md'),'sha256':sha(b),'bytes':len(b)}
v=os.statvfs(R);out['capacity']={'total_bytes':v.f_blocks*v.f_frsize,'available_bytes':v.f_bavail*v.f_frsize,'free_inodes':v.f_favail,'load':os.getloadavg(),'cpus':os.cpu_count(),'meminfo':Path('/proc/meminfo').read_text()}
for name in ('research_program_state.json','durable_worker_autonomy_orchestrator_state.json','research_lifecycle_truth_state.json'):
 out[name]=read(R/'14_ledgers'/name)
n=read(R/'14_ledgers/latest_node_state.json');node=n['content'].get('workers',{}).get('local-01',{})
out['worker']={'source_sha256':n['sha256'],'fields':{k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','current_claim_id','generation','last_seen','status','online')}}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
deadline=time.monotonic()+20;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
ledger=str(R/'14_ledgers/tasks.jsonl')
rows=c.execute('SELECT commit_seq,ordinal,payload_sha256,payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 100',(ledger,)).fetchall()
current={}
for row in rows:
 p=json.loads(row['payload_json']);tid=p.get('task_id')
 if tid and tid not in current:current[tid]={'commit_seq':row['commit_seq'],'payload_sha256':row['payload_sha256'],'record':p}
out['recent_tasks']=list(current.values())
hits=c.execute("SELECT commit_seq,payload_sha256,payload_json FROM outbox WHERE ledger_path=? AND lower(json_extract(payload_json,'$.task_id')) LIKE '%discovery%003%' ORDER BY commit_seq DESC LIMIT 10",(ledger,)).fetchall()
out['discovery_003_tasks']=[{'commit_seq':x['commit_seq'],'sha256':x['payload_sha256'],'record':json.loads(x['payload_json'])} for x in hits]
ids={x['record']['task_id'] for x in out['discovery_003_tasks']}
out['discovery_returns']={}
for tid in sorted(ids):
 entry={}
 for name in ('results.jsonl','evidence_index.jsonl'):
  found=c.execute("SELECT commit_seq,payload_sha256,payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC LIMIT 10",(str(R/'14_ledgers'/name),tid)).fetchall()
  entry[name]=[{'commit_seq':x['commit_seq'],'sha256':x['payload_sha256'],'record':json.loads(x['payload_json'])} for x in found]
 out['discovery_returns'][tid]=entry
c.close()
needle=b'1Pid4mZbfsztFL7KqSb-V2-OCqjEnEgu5';matches=[];scanned=0
for parent,dirs,files in os.walk(D):
 dirs[:]=[x for x in dirs if not any(y in x.lower() for y in ('preimage','frozen','candidate','site-packages','venv','.git'))]
 for name in files:
  p=Path(parent)/name
  if p.suffix.lower() not in ('.json','.md','.txt') or p.is_symlink() or p.stat().st_size>1024*1024:continue
  scanned+=1;data=p.read_bytes()
  if needle in data:matches.append({'path':str(p),'sha256':sha(data)})
out['mission_url_existing_receipts']={'scanned_files':scanned,'matches':matches,'scope':'Mission text/json only, excluding frozen/preimage/candidate'}
reg=read(R/'14_ledgers/canonical_delivery_registry_state.json')
hashes=['96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469','ecb148b53eca9f655beaa9d4ad54618cd8f84ad046fe7943d40975cc994aaf24']
out['acceptance']=[{k:x.get(k) for k in ('delivery_identity','manifest_sha256','status','canonical_accepted','acceptance_evidence_path','acceptance_evidence_sha256')} for x in reg['content'].get('deliveries',[]) if x.get('manifest_sha256') in hashes]
out['services']=subprocess.run(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','--property=Id,ActiveState,SubState,MainPID,ActiveEnterTimestamp'],capture_output=True,text=True,timeout=10).stdout
out['latest_handoff']=read(D/'knowledge/latest_handoff.json') if (D/'knowledge/latest_handoff.json').exists() else {'path':str(D/'knowledge/latest_handoff.md'),'sha256':sha((D/'knowledge/latest_handoff.md').read_bytes()),'content':(D/'knowledge/latest_handoff.md').read_text()}
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':
 p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=REMOTE,text=True,capture_output=True,timeout=65)
 if p.returncode:raise RuntimeError(p.stderr[-4000:])
 data=json.loads(p.stdout)
 with (B/'fresh.json').open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
 print(json.dumps({k:v for k,v in data.items() if k not in ('latest_handoff','recent_tasks','discovery_returns','capacity')},ensure_ascii=False,indent=2))
