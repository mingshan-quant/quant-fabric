"""Read existing observer/Worker/native-review records; never schedule work."""
import datetime
import json
import sys
from pathlib import Path
B=Path(__file__).resolve().parent;C=B.parent;sys.path.insert(0,str(C))
from context import run,save,REMOTE
out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,hashlib,json,os,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
for name,p in [('registry',R/'09_configs/research_programs_v1.json'),('supply',R/'14_ledgers/research_development_supply_state.json'),('program',R/'14_ledgers/research_program_state.json')]:
 if p.exists():out[name]=json.loads(p.read_bytes())
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','current_task','worker_generation','runtime_source_hash','package_hash')}
out['children']=[]
for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*')):
 row={'path':str(p)}
 for n in ('request.json','decision.json'):
  q=p/n
  if q.exists():
   v=json.loads(q.read_bytes());row[n]={'sha256':hashlib.sha256(q.read_bytes()).hexdigest(),'data':v if n=='decision.json' else {'created_at':v.get('created_at'),'task_id':v.get('task',{}).get('task_id'),'context_sha256':v.get('context_sha256'),'parent_trial':v.get('context',{}).get('parent_trial')}}
 out['children'].append(row)
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
c.execute('PRAGMA query_only=ON')
out['events']=[{'commit':s,'ledger':l,'record':json.loads(raw)} for s,l,raw in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>4467 AND payload_json LIKE '%economic-loop-c01-governed-r10%' ORDER BY commit_seq,ordinal")];c.close()
out['review']={}
for n in ('launch.json','process.json','exit.json','verdict.json','scope-verdict.json','decision.json','acceptance.json','receipt.json'):
 p=B/'independent-review'/n
 if p.exists():out['review'][n]=json.loads(p.read_bytes())
out['review_files']=[{'name':p.name,'bytes':p.stat().st_size} for p in (B/'independent-review').glob('*') if p.is_file() and 'private' not in p.name]
fs=os.statvfs(R);out['disk']={'used':(fs.f_blocks-fs.f_bfree)*fs.f_frsize,'available':fs.f_bavail*fs.f_frsize}
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','NRestarts'],text=True)
print(json.dumps(out))
''',90)
name='r48-continuation/observations/'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json'
save(name,out)
brief={k:out[k] for k in ('at','supply','worker','children','review','review_files','disk') if k in out}
brief['events']=[{'commit':v['commit'],'ledger':Path(v['ledger']).name,
    'record':{k:v['record'][k] for k in ('task_id','status','timestamp','event','result_id','summary') if k in v['record']}}
    for v in out['events']]
print(json.dumps(brief,ensure_ascii=False))
