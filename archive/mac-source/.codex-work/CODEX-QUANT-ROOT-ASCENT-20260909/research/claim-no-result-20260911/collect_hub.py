"""Bounded, sanitized Hub custody snapshot for the original and engineering probe."""
from pathlib import Path
from datetime import datetime,timezone
import json
import sqlite3
import subprocess
import sys
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/claim-no-result-20260911'
sys.path.insert(0,str(D.parent))
from deploy_api_pin_guard import host_identity,sha,services,health
from build_frozen_program import freeze
original='root-ascent-20260909-v10-calendar-control-001'
probe='root-ascent-20260909-v10-claim-transport-canary-001'
host=host_identity()
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
rows=c.execute("SELECT commit_seq,ordinal,ledger_path,payload_sha256,payload_json FROM outbox WHERE json_extract(payload_json,'$.task_id') IN (?,?) ORDER BY commit_seq,ordinal",(original,probe)).fetchall()
c.close()
events=[]
for seq,ordinal,path,pin,raw in rows:
    r=json.loads(raw)
    row={k:r[k] for k in ('task_id','task_type','status','timestamp','claim_id','worker_generation','lease_expires_at','summary','retry_after_stale_claim') if k in r}
    row.update(commit_seq=seq,ordinal=ordinal,ledger_path=path,payload_sha256=pin)
    events.append(row)
p=R/'14_ledgers/heartbeats.jsonl'
with p.open('rb') as f:
    f.seek(0,2); size=f.tell();start=max(0,size-2097152);f.seek(start)
    if start:f.readline()
    lines=f.read(2097152).splitlines()
beats=[]
for line in lines:
    try:r=json.loads(line)
    except ValueError:continue
    if r.get('node_id')=='local-01':
        beat={k:r.get(k) for k in ('timestamp','node_id','hostname','current_task','current_claim_id','runtime_instance_id','worker_version','runtime_source_hash','hub_http_health')}
        beat['source_record_sha256']=sha(line);beats.append(beat)
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
logs=subprocess.run(['journalctl','-u','cloud-hub-api-tls.service','--since','2026-09-10 16:14:00 UTC','--no-pager','-o','short-iso','-n','800'],capture_output=True,text=True,timeout=15)
safe_logs=[line for line in logs.stdout.splitlines() if '"POST /api/task/claim HTTP' in line or '"POST /api/task/result HTTP' in line or '"POST /api/evidence/upload HTTP' in line]
result={'at':datetime.now(timezone.utc).isoformat(),'host':host,'events':events,'heartbeats_tail':beats[-8:],
  'worker_snapshot':{k:node.get(k) for k in ('timestamp','hostname','worker_version','current_task','current_claim_id','runtime_instance_id','runtime_source_hash')},
  'api_access_log_excerpt':safe_logs,'access_log_scope':'bounded last 800 journal entries since original claim; HTTP response status is not Windows receipt proof',
  'heartbeats_scope':'last <=2MiB; hashes bind selected raw JSON lines; producer diagnostic not independent observation',
  'services':services(),'health':health(),
  'original_settlement_sha256':sha((D.parent/'calendar-control-20260911/settlement.json').read_bytes()),
  'live_api_sha256':sha((R/'06_services/cloud-hub-api/main.py').read_bytes()),
  'worker_manifest_sha256':sha((R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes()),
  'original_result_recovered':False,'actual_original_engine_execution':'UNKNOWN','economic_reexecution':False,
  'native_approval_not_restarted':True}
target=D/('hub-custody-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
freeze(target,result)
print(json.dumps({'path':str(target),'sha256':sha(target.read_bytes()),'events':events[-3:],'latest_worker_http':beats[-1].get('hub_http_health') if beats else None}))
