"""Bounded canonical read of the single allocated task, never a retry producer."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT=Path('/opt/quant-fabric')
D=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
TASK='root-ascent-20260909-v10-calendar-control-001'
db=sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
db.execute('PRAGMA query_only=ON')
rows=db.execute("SELECT commit_seq,ordinal,ledger_path,payload_json,payload_sha256 FROM outbox WHERE json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 100",(TASK,)).fetchall()
db.close()
events=[]
for seq,ordinal,path,raw,pin in rows:
    value=json.loads(raw)
    item={'commit_seq':seq,'ordinal':ordinal,'ledger_path':path,'payload_sha256':pin}
    for k in ('task_id','status','timestamp','created_at','claimed_at','completed_at','claim_id','worker_generation',
              'evidence_path','evidence_id','result_id','evidence_type','source_node','result_path','sha256'):
        if k in value:item[k]=value[k]
    if path.endswith('/results.jsonl'):
        item['result_keys']=sorted(value)
        output=value.get('result') or value.get('structured_result') or {}
        if isinstance(output,dict):item['result_summary']={k:output.get(k) for k in ('status','status_ok','evidence_path','error')}
    events.append(item)
state=json.loads((ROOT/'14_ledgers/research_program_state.json').read_text())
summary={'at':datetime.now(timezone.utc).isoformat(),'task_id':TASK,'events':events,
         'programs':[{'program_id':p['program_id'],'status':p['status']} for p in state['programs']],
         'state_generated_at':state['generated_at']}
if '--save' in sys.argv:
    data=(json.dumps(summary,indent=2,sort_keys=True)+'\n').encode()
    name='observation-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json'
    path=D/'research/calendar-control-20260911'/name
    with path.open('xb') as handle:handle.write(data)
    summary['observation_path']=str(path)
    summary['observation_sha256']=hashlib.sha256(data).hexdigest()
print(json.dumps(summary))
