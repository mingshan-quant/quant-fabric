"""Fresh same-Mission custody and bounded P0, without research or model calls."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent;D=B.parent
sys.path.insert(0,str(D/'integrated-20260912'))
from context import SSH,PY
REMOTE_BASE='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260913'
SOURCE=Path('/Users/dengmingshan/Downloads/CODEX_原任务接续_经济执行与轻中枢收口.txt')

def main():
    raw=SOURCE.read_bytes();digest=hashlib.sha256(raw).hexdigest()
    src=B/'owner-continuation.txt'
    if src.exists():assert src.read_bytes()==raw
    else:src.write_bytes(raw)
    code=r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3,subprocess,urllib.request,os,socket
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';B=D/'continuation-20260913'
identity={'hostname':socket.gethostname()}
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 actual=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip();assert actual==v;identity[k]=actual
B.mkdir(exist_ok=True,mode=0o700)
raw=SOURCE_TEXT.encode();p=B/'owner-continuation.txt'
if p.exists():assert p.read_bytes()==raw
else:
 with p.open('xb') as f:f.write(raw)
receipt={'mission':D.name,'continuation':'QF-20260913-INTEGRATED-R1-VERIFICATION-CAPACITY-CONTINUATION','received_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_sha256':hashlib.sha256(raw).hexdigest(),'source_bytes':len(raw),'identity':identity,'new_research_budget_granted':False}
if not (B/'receipt.json').exists():
 with (B/'receipt.json').open('x') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
paths=[D/'integrated-20260912/frozen'/n for n in ('ACCEPTANCE.md','DELIVERY.md','delivery.json','budget-candidate.json','delivery-manifest.json')]
paths += [D/'integrated-20260912/frozen-receipt.json',R/'04_reports/integrated_ascent_accept_capacity_20260912_R1.json',R/'14_ledgers/research_program_state.json',R/'14_ledgers/worker_upgrade_intervention_state.json',R/'00_root_seed/current_root_package.json']
files={str(p):{'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'text':p.read_text()} for p in paths if p.is_file()}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'receipt':receipt,'files':files}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['recent_tasks']=[{'commit':r[0],'data':json.loads(r[1])} for r in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 15',(str(R/'14_ledgers/tasks.jsonl'),))]
out['recent_budget_commands']=[{'commit':r[0],'ledger':r[1],'data':json.loads(r[2])} for r in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE (ledger_path LIKE '%budget%' OR ledger_path LIKE '%allocation%') ORDER BY commit_seq DESC LIMIT 15")]
c.close()
nodes=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes());node=nodes.get('workers',{}).get('local-01',{})
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','worker_generation','current_task','startup_owner','runtime_instance_id')}
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','MainPID','-p','ActiveState','-p','NRestarts'],text=True)
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs'];out['jobs']=[{k:j.get(k) for k in ('id','name','enabled','no_agent','script','last_run_at','last_status','last_error')} for j in jobs if any(s in str(j.get('name')) for s in ('manifest','delivery','pool','daily','watchdog','knowledge'))]
out['disk']={'df':subprocess.check_output(['df','-B1','/opt/quant-fabric'],text=True),'memory':subprocess.check_output(['free','-b'],text=True),'load':Path('/proc/loadavg').read_text()}
reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes());out['integrated_registry']=[d for d in reg['deliveries'] if d.get('delivery_id')=='QF-20260912-INTEGRATED-ASCENT-R1']
with (B/'initial-p0.json').open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps(out,ensure_ascii=False))
'''.replace('SOURCE_TEXT',repr(raw.decode()))
    q=subprocess.run(SSH+[PY+' -B -'],input=code,text=True,capture_output=True,check=True,timeout=75)
    data=json.loads(q.stdout)
    with (B/'initial-p0.json').open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
    for key in ('receipt','at','worker','services','jobs','disk','integrated_registry','recent_budget_commands'):
        print(key,json.dumps(data[key],ensure_ascii=False))

if __name__=='__main__':main()
