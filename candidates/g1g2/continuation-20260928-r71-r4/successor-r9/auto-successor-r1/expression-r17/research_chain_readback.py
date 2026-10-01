"""Read exact request2 authenticated canonical events; never dispatch."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
TASK='economic-loop-c01-finite-governed-successor-10-idea-02'
request=ROOT/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-10/requests/002/request.json'
deadline=time.monotonic()+12
connection=sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
connection.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
try:
    connection.execute('PRAGMA query_only=ON');connection.execute('BEGIN')
    rows=connection.execute("SELECT ledger_path,payload_json,commit_seq FROM outbox NOT INDEXED WHERE ledger_path IN (?,?) AND CASE WHEN instr(payload_json,?)>0 THEN json_extract(payload_json,'$.task_id') ELSE NULL END=? ORDER BY commit_seq,ordinal LIMIT 101",
        (str(ROOT/'14_ledgers/tasks.jsonl'),str(ROOT/'14_ledgers/evidence_index.jsonl'),TASK,TASK)).fetchall()
    if len(rows)>100:raise ValueError('bounded_task_history')
finally:connection.close()
events=[]
for ledger,payload,seq in rows:
    value=json.loads(payload)
    events.append(dict(ledger=Path(ledger).name,commit_seq=seq,
        **{k:value.get(k)for k in ('event','event_type','status','task_id','claim_id','node_id','target_node','created_at','claimed_at','completed_at','recorded_at','timestamp','evidence_path','evidence_sha256','evidence_id','result')},
        canonical_payload_sha256=hashlib.sha256(payload.encode()).hexdigest()))
nodes=json.loads((ROOT/'14_ledgers/latest_node_state.json').read_bytes())
worker=nodes.get('workers',{}).get('local-01',{})
state=dict(at=datetime.now(timezone.utc).isoformat(),task_id=TASK,
    request_sha256=hashlib.sha256(request.read_bytes()).hexdigest()if request.exists()else None,
    request_created_at=json.loads(request.read_bytes()).get('created_at')if request.exists()else None,
    events=events,worker={k:worker.get(k)for k in ('last_seen','current_task','current_claim_id','worker_version','latest_observation_authoritative')},
    dispatch_called=False,model_called=False)
out=BASE/'research-chain';out.mkdir(exist_ok=True)
path=out/('readback-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
path.write_text(json.dumps(state,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),**state),ensure_ascii=False))
