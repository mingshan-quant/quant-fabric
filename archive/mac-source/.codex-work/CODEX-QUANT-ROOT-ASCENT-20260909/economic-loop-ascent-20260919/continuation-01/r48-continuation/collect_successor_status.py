"""Collect observed runtime and scoped acceptance, without scheduling anything."""
import datetime
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent;sys.path.insert(0,str(W.parent))
from context import run,save,SSH,REMOTE
SSH.insert(1,'-C')
value=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,hashlib,json,os,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'successor-independent-review'
if (B/'successor-independent-completion').exists():D=B/'successor-independent-completion'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'review_directory':str(D)}
for k,p in [('supply',R/'14_ledgers/research_development_supply_state.json'),('program',R/'14_ledgers/research_program_state.json'),('identity',B/'successor-frozen/identity.json')]:
 if p.exists():out[k]=json.loads(p.read_bytes())
out['review_files']=[{'name':p.name,'bytes':p.stat().st_size,'sha256':sha(p.read_bytes())} for p in D.glob('*') if p.is_file() and 'private' not in p.name]
out['review']={}
for p in D.glob('*.json'):
 if p.stat().st_size<350000:out['review'][p.name]=json.loads(p.read_bytes())
state=R/'14_ledgers/canonical_delivery_registry_state.json'
identity=(out.get('identity') or {}).get('delivery_identity')
if identity:
 out['registry']=[d for d in json.loads(state.read_bytes()).get('deliveries',[]) if identity in json.dumps(d)]
 out['signed_acceptance']={str(p):{'sha256':sha(p.read_bytes()),'value':json.loads(p.read_bytes())} for p in (R/'15_hub_acceptance').glob(identity+'.*.json')}
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','current_task','worker_generation')}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['events']=[{'commit':seq,'ledger':path,'record':json.loads(raw)} for seq,path,raw in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>4533 AND payload_json LIKE '%economic-loop-c01-governed-r10%' ORDER BY commit_seq,ordinal LIMIT 200")];c.close()
fs=os.statvfs(R);out['disk']={'used':(fs.f_blocks-fs.f_bfree)*fs.f_frsize,'available':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail}
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','NRestarts'],text=True)
out['root_pointer_sha256']=sha((R/'00_root_seed/current_root_package.json').read_bytes())
print(json.dumps(out))
''',90)
name='r48-continuation/observations/successor-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json'
save(name,value)
print(json.dumps({'path':name,'at':value['at'],'supply':value.get('supply'),
 'review_files':value['review_files'],'exit':value['review'].get('exit.json'),
 'verdict':value['review'].get('verdict.json'),'registry':value.get('registry'),
 'worker':value['worker'],'disk':value['disk'],
 'events':[{'commit':r['commit'],'ledger':Path(r['ledger']).name,
  **{k:r['record'].get(k) for k in ('task_id','status','timestamp','summary')}} for r in value['events']]}))
