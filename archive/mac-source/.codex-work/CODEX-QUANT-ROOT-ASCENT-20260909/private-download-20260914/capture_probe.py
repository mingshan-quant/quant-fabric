"""Read only the exact native diagnostic task and its hash-verified evidence."""
import json
import sys
from context import B, REMOTE, run, save, stage_files

scope = sys.argv[1] if len(sys.argv) > 1 else 'probe117'
assert scope in ('probe117', 'probe118', 'probe118-final')
CODE = 'BASE=' + repr(REMOTE) + '\nSCOPE=' + repr(scope) + r'''
import datetime,hashlib,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE)
t=json.loads((B/SCOPE/'task.json').read_bytes());tid=t['task_id']
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
c.execute('PRAGMA query_only=ON');deadline=time.monotonic()+8
c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000);c.execute('BEGIN')
head=c.execute('SELECT max(commit_seq) FROM commits').fetchone()[0]
rows=[]
for seq,ledger,raw in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>=3370 AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 61",(tid,)):
 r=json.loads(raw);assert 'lease_token' not in r
 rows.append({'commit':seq,'ledger':ledger,'source_sha256':hashlib.sha256(raw.encode()).hexdigest(),'record':r})
c.close();assert len(rows)<=60
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
artifacts=[]
for x in rows:
 i=x['record']
 if x['ledger'].endswith('/evidence_index.jsonl') and i.get('event')=='evidence_upload':
  p=R/'03_evidence/inbox'/i['stored_as']
  assert p.resolve().is_relative_to(R/'03_evidence/inbox') and not p.is_symlink()
  assert p.stat().st_size<=2*1024*1024
  raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==i['content_sha256'] and len(raw)==i['size_bytes']
  e=json.loads(raw);assert e.get('schema') in ('qf_paired_live_preflight_evidence_v1','qf_paired_pre_execution_diagnostic_v1')
  artifacts.append({'path':str(p),'sha256':i['content_sha256'],'bytes':len(raw),'evidence':e,'raw_utf8':raw.decode()})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'head':head,'task_id':tid,'records':rows,'artifacts':artifacts,'node':{k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','runtime_instance_id','current_task','current_claim_id')},'economic_attempts_created_by_builder':0}))
'''
out = run(CODE, 45)
stamp = out['at'].replace(':', '').replace('.', '')
p = save(scope + '/canonical-' + stamp + '.json', out)
stage_files([p, B / 'capture_probe.py'])
print(json.dumps({'path': str(p), 'node': out['node'],
 'records': [{'commit': x['commit'], 'ledger': x['ledger'].split('/')[-1],
              'status': x['record'].get('status')} for x in out['records']],
 'evidence': [{k: v for k, v in x.items() if k != 'raw_utf8'} for x in out['artifacts']]}))
