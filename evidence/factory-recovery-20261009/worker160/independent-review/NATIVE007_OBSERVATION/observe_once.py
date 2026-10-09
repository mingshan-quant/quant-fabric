"""One bounded readonly observation; never import/call collector, runner or provider."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
remote = r'''
from datetime import datetime, timezone
import hashlib, json, sqlite3, stat, time
from pathlib import Path
root = Path('/opt/quant-fabric')
base = root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/worker160-candidate'
task = 'qf-ft-upgrade-capacity-20261007-windows-private-preflight-007'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
def read(p, limit):
 s = p.lstat()
 assert stat.S_ISREG(s.st_mode) and not p.is_symlink() and s.st_size <= limit
 with p.open('rb') as f: raw = f.read(limit + 1)
 assert len(raw) <= limit
 return raw
receipts = []
for mode in ('dryrun', 'ingest'):
 i = read(base/(mode+'-007.intent.json'), 131072)
 r = read(base/(mode+'-007.result.json'), 262144)
 intent, result = json.loads(i), json.loads(r)
 assert intent['task_id'] == result['task_id'] == task
 assert result['intent_sha256'] == sha(i) and intent['bindings'] == result['bindings']
 bind = intent['bindings']
 assert bind['package_sha256'] == '29d1e5c57fd2b21b046ea4f88d1c4a723ed45fede270c8964830848838b1a872'
 assert bind['source_sha256'] == '8b1b5f38abbbc0fe08bb10bc625413a1c2ccbd40cb3e959ce6299636d3316180'
 assert bind['review_sha256'] == '9985ad8976e3981213805cb6a066ab9e5a7b403a175466946722801c1711ec1c'
 assert bind['package_review_sha256'] == '0bd6abcf6759c2bf7e35e8191d9e08257e45b2e9757138a29d3495566bb956bb'
 receipts.append({'mode':mode,'intent_sha256':sha(i),'result_sha256':sha(r),'state':result['state'],'complete':result['complete'],'qualified':result['qualified'],'canonical_commit':result['canonical_commit'],'worker':intent['worker'],'bindings':bind,'started_utc':intent['started_utc'],'finished_utc':result.get('finished_utc')})
assert receipts[-1]['canonical_commit'] == 6644
db = sqlite3.connect('file:'+str(root/'14_ledgers/v8_canonical_core.sqlite3')+'?mode=ro', uri=True, timeout=3)
db.row_factory = sqlite3.Row
db.execute('PRAGMA query_only=ON')
deadline = time.monotonic()+5
db.set_progress_handler(lambda: int(time.monotonic()>deadline), 10000)
rows=[]; total=0
try:
 db.execute('BEGIN')
 ceiling = db.execute('SELECT COALESCE(MAX(commit_seq),0) FROM commits').fetchone()[0]
 end = min(ceiling, 6644+1000)
 commit = dict(db.execute('SELECT commit_seq,command_id,commit_sha256,created_at FROM commits WHERE commit_seq=6644').fetchone())
 assert commit['command_id'].startswith('task_ingestion:')
 for row in db.execute('SELECT commit_seq,ordinal,ledger_path,payload_sha256,payload_json FROM outbox WHERE commit_seq BETWEEN ? AND ? AND payload_json LIKE ? ORDER BY commit_seq,ordinal',(6644,end,'%'+task+'%')):
  raw=row['payload_json']; assert len(raw.encode())<=2097152
  payload=json.loads(raw)
  if payload.get('task_id') != task: continue
  total+=len(raw.encode()); assert total<=8388608 and len(rows)<256
  value=dict(row);value['projection_sha256']=sha(raw.encode());value['payload']=payload
  rows.append(value)
finally: db.close()
node=json.loads(read(root/'14_ledgers/latest_node_state.json',2097152)).get('workers',{}).get('local-01',{})
worker={k:node.get(k) for k in ('timestamp','last_seen','worker_version','package_hash','runtime_source_hash','runtime_instance_id','worker_generation','current_task','current_claim_id','startup_owner','runtime_pid')}
out={'schema':'fixed007_readonly_observation_v1','observed_utc':datetime.now(timezone.utc).isoformat(),'task_id':task,'receipts':receipts,'actual_ingest_commit':commit,'requested_floor':6644,'read_ceiling':end,'actual_ceiling':ceiling,'range_truncated':end<ceiling,'rows':rows,'worker':worker,'method':'stdlib readonly SQL and targeted receipt/worker reads; no collector imports or calls','collector_executed':False,'report_bodies_read':False,'remote_output_files':0,'redispatch':False,'provider_calls':0,'native_verdict':'DEFERRED_UNTIL_MAIN_COLLECTOR_ORIGINAL'}
print(json.dumps(out,ensure_ascii=True))
'''
result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o', 'ConnectionAttempts=1', 'cloud-hub-01', '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'], input=remote.encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=35)
if result.returncode:
    raise RuntimeError(result.stderr.decode()[:2000])
data = json.loads(result.stdout)
stamp = data['observed_utc'].replace(':', '').replace('+', '_')
target = HERE/('OBSERVATION_'+stamp+'.json')
with target.open('xb') as f: f.write(result.stdout)
print(json.dumps({'path':str(target),'sha256':hashlib.sha256(result.stdout).hexdigest(),'observed_utc':data['observed_utc'],'worker':data['worker'],'commit':data['actual_ingest_commit'],'range':[data['requested_floor'],data['read_ceiling']],'rows':[(r['commit_seq'],Path(r['ledger_path']).name,r['payload'].get('status')) for r in data['rows']],'receipts':[{k:r[k] for k in ('mode','state','complete','qualified','canonical_commit')} for r in data['receipts']],'native_verdict':data['native_verdict']},ensure_ascii=False))
