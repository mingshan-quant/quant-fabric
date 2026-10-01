"""Bounded canonical readback of this exact engineering task only."""
import json
from context import B,REMOTE,run,save,stage_files

CODE='BASE='+repr(REMOTE)+r'''
import sys;sys.dont_write_bytecode=True
from pathlib import Path
import datetime,hashlib,json,sqlite3,time
R=Path('/opt/quant-fabric');B=Path(BASE)
task=json.loads((B/'runtime-proof/task.json').read_bytes());tid=task['task_id']
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
c.execute('PRAGMA query_only=ON');deadline=time.monotonic()+8
c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000);c.execute('BEGIN')
head=c.execute('SELECT max(commit_seq) FROM commits').fetchone()[0]
rows=[]
for seq,ledger,raw in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>=3337 AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 41",(tid,)):
 r=json.loads(raw)
 assert 'lease_token' not in r,'raw secret boundary'
 rows.append({'commit':seq,'ledger':ledger,'source_sha256':hashlib.sha256(raw.encode()).hexdigest(),'record':r})
c.close();assert len(rows)<=40,'task history bound'
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'head':head,'task_id':tid,'records':rows,
 'node':{k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','runtime_instance_id','current_task','current_claim_id')},
 'economic_attempts_created_by_builder':0,'independent_acceptance':False}
indexes=[r['record'] for r in rows if r['ledger'].endswith('/evidence_index.jsonl') and r['record'].get('event')=='evidence_upload']
artifacts=[]
for i in indexes:
 p=R/'03_evidence/inbox'/i['stored_as']
 assert p.resolve().is_relative_to(R/'03_evidence/inbox') and not p.is_symlink()
 assert p.stat().st_size<=2*1024*1024
 raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==i['content_sha256'] and len(raw)==i['size_bytes']
 e=json.loads(raw);assert e.get('schema') in ('qf_paired_live_preflight_evidence_v1','qf_paired_pre_execution_diagnostic_v1'),e.get('schema')
 artifacts.append({'path':str(p),'sha256':i['content_sha256'],'bytes':len(raw),'evidence':e,'raw_utf8':raw.decode()})
result['artifacts']=artifacts
print(json.dumps(result))
'''

out=run(CODE,60);stamp=out['at'].replace(':','').replace('.','')
p=save('runtime-proof/canonical-'+stamp+'.json',out);stage_files([p,B/'capture_live_probe.py'])
results=[r for r in out['records'] if r['ledger'].endswith('/results.jsonl')]
print(json.dumps({'receipt':str(p),'head':out['head'],'node':out['node'],
 'records':[{'commit':r['commit'],'ledger':r['ledger'].split('/')[-1],'status':r['record'].get('status')} for r in out['records']],
 'last_result':results[-1]['record'] if results else None,'artifacts':[{k:v for k,v in x.items() if k!='raw_utf8'} for x in out['artifacts']]}))
