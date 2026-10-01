"""Bounded read-only custody and exact research-lineage observation."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time

ROOT = Path('/opt/quant-fabric')
BASE = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
PROGRAM = 'economic-loop-c01-finite-governed-successor-10'
ROUND = ROOT/'11_packages/research_supply'/PROGRAM/'requests/002'

def ref(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('bounded_physical_file')
    data = path.read_bytes()
    return {'path':str(path.relative_to(ROOT)), 'sha256':hashlib.sha256(data).hexdigest(), 'bytes':len(data)}

def load(path):
    ref(path)
    return json.loads(path.read_bytes())

activation = BASE/'layout-resume-r24/activation/receipt.json'
a = load(activation)
proxy = ROUND/'corrections/layout-v1'/a['plan']['sha256']
files = []
contents = {}
tasks = {PROGRAM+'-idea-02'}
for name in ('derivation.json','request.json','decision.json','allocation.json','publication-intent.json','publication.json','prepublication-validation.json'):
    path = proxy/name
    if path.exists():
        files.append(ref(path))
        value = load(path)
        if name in ('decision.json','publication.json','prepublication-validation.json'):
            contents[name] = value
        if name == 'prepublication-validation.json' and value.get('first_task_id'):
            tasks.add(value['first_task_id'])
for path in sorted((proxy/'materialized').glob('**/*.json')):
    if len(files)>120:
        raise ValueError('bounded_materialized_inventory')
    value = load(path)
    files.append(ref(path))
    if isinstance(value,dict) and isinstance(value.get('task_id'),str):
        tasks.add(value['task_id'])

deadline = time.monotonic()+12
connection = sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
connection.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
try:
    connection.execute('PRAGMA query_only=ON')
    connection.execute('BEGIN')
    placeholders = ','.join('?'for _ in tasks)
    rows = connection.execute(
        "SELECT ledger_path,payload_json,commit_seq FROM outbox NOT INDEXED "
        "WHERE ledger_path IN (?,?) AND CASE WHEN json_valid(payload_json) "
        "THEN json_extract(payload_json,'$.task_id') ELSE NULL END IN ("+placeholders+") "
        "ORDER BY commit_seq,ordinal LIMIT 201",
        (str(ROOT/'14_ledgers/tasks.jsonl'),str(ROOT/'14_ledgers/evidence_index.jsonl'),*sorted(tasks))).fetchall()
    if len(rows)>200:
        raise ValueError('bounded_task_event_inventory')
finally:
    connection.close()
events = []
for ledger,payload,seq in rows:
    value = json.loads(payload)
    events.append({'ledger':Path(ledger).name,'commit_seq':seq,
        **{key:value.get(key)for key in ('event','status','task_id','claim_id','target_node','node_id','timestamp','created_at','claimed_at','completed_at','evidence_id')},
        'payload_sha256':hashlib.sha256(payload.encode()).hexdigest(),
        'raw_payload':value})
nodes = load(ROOT/'14_ledgers/latest_node_state.json')
worker = nodes.get('workers',{}).get('local-01',{})
v = __import__('os').statvfs(ROOT)
state = {'schema_version':'layout_resume_production_observation_v1','at':datetime.now(timezone.utc).isoformat(),
    'business_timezone':'Asia/Shanghai','activation':ref(activation),'proxy':str(proxy.relative_to(ROOT)),
    'proxy_files':files,'publication_contents':contents,'tasks':sorted(tasks),'events':events,
    'worker':{key:worker.get(key)for key in ('last_seen','current_task','current_claim_id','worker_version','latest_observation_authoritative')},
    'capacity':{'total_bytes':v.f_blocks*v.f_frsize,'free_bytes':v.f_bfree*v.f_frsize,
        'available_bytes':v.f_bavail*v.f_frsize,'used_bytes':(v.f_blocks-v.f_bfree)*v.f_frsize,
        'inode_total':v.f_files,'inode_free':v.f_ffree},
    'manual_dispatch':False,'model_called_by_this_readback':False,'economic_promotion':False,
    'economic_result_from_events_requires_separate_raw_validation':True}
out = BASE/'production-observations'
out.mkdir(exist_ok=True)
path = out/('observation-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
with path.open('x')as stream:
    stream.write(json.dumps(state,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'observation':ref(path),'tasks':state['tasks'],'worker':state['worker'],
    'decisions':{key:value for key,value in contents.items()if key in ('decision.json','prepublication-validation.json')},
    'event_count':len(events),'last_events':[{key:value.get(key)for key in ('commit_seq','task_id','status','event','timestamp')}for value in events[-8:]],
    'capacity':state['capacity']},ensure_ascii=False))
