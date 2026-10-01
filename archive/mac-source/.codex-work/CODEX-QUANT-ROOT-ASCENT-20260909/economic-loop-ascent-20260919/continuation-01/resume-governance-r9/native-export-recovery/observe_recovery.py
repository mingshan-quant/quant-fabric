import base64,datetime,hashlib,json,sys
from pathlib import Path
X=Path(__file__).resolve().parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save
v=run(r'''
import base64,datetime,hashlib,json,sqlite3,time,sys
from pathlib import Path
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
o={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'worker':{k:n.get(k) for k in ('timestamp','worker_version','current_task','package_hash','runtime_source_hash','manifest_identity_hash','runtime_instance_id')},'tasks':[],'evidence':[],'results':[]}
db=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3);end=time.monotonic()+8;db.set_progress_handler(lambda:int(time.monotonic()>end),10000)
for path,raw,seq in db.execute('SELECT ledger_path,payload_json,commit_seq FROM outbox NOT INDEXED WHERE commit_seq>=4374 AND ledger_path IN (?,?,?) ORDER BY commit_seq,ordinal LIMIT 200',tuple(str(R/'14_ledgers'/p) for p in ('tasks.jsonl','results.jsonl','evidence_index.jsonl'))):
 row=json.loads(raw)
 if path.endswith('/tasks.jsonl'):
  o['tasks'].append({k:row.get(k) for k in ('task_id','task_type','status','timestamp','claim_id')})
 elif str(row.get('task_id','')).startswith('normal-source-recovery-'):
  if path.endswith('/results.jsonl'):
   o['results'].append({k:row.get(k) for k in ('task_id','status','summary','result_id','timestamp')})
  else:
   name=row['stored_as']
   if Path(name).name!=name:raise ValueError('inbox_path')
   p=R/'03_evidence/inbox'/name;raw=p.read_bytes()
   if hashlib.sha256(raw).hexdigest()!=row['content_sha256']:raise ValueError('received_hash')
   o['evidence'].append({'index':row,'path':str(p),'raw_base64':base64.b64encode(raw).decode()})
db.close();print(json.dumps(o))
''',35)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S');received=[]
for e in v['evidence']:
 raw=base64.b64decode(e.pop('raw_base64'));dest=X/'received'/e['index']['stored_as'];dest.parent.mkdir(exist_ok=True)
 if dest.exists() and dest.read_bytes()!=raw:raise ValueError('local_custody_conflict')
 if not dest.exists():dest.write_bytes(raw)
 e['local_path']=str(dest);e['sha256']=hashlib.sha256(raw).hexdigest()
 if e['index'].get('evidence_type')=='freqtrade_original_export_recovery':e['body']=json.loads(raw)
save('resume-governance-r9/native-export-recovery/observation-'+stamp+'.json',v)
print(json.dumps(v,indent=2))
