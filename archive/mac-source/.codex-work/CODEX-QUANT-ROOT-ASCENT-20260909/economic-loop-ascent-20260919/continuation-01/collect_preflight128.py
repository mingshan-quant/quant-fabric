"""Read exact received native preflight bytes; never dispatch or infer success."""
import json
from context import run, save

out = run(r'''
import datetime,hashlib,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');tid='economic-loop-supply-c01-preflight-v128-001'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
deadline=time.monotonic()+10;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
rows=[]
for seq,raw in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>=? AND ledger_path=? ORDER BY commit_seq,ordinal',(4219,str(R/'14_ledgers/evidence_index.jsonl'))):
    row=json.loads(raw)
    if row.get('task_id')!=tid or row.get('evidence_type')!='deepseek_harness_attestation':continue
    name=row['stored_as']
    if Path(name).name!=name:raise ValueError('invalid_path')
    content=(R/'03_evidence/inbox'/name).read_bytes()
    if hashlib.sha256(content).hexdigest()!=row['content_sha256']:raise ValueError('raw_hash_mismatch')
    rows.append({'seq':seq,'index':row,'raw':json.loads(content)})
c.close()
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'rows':rows}))
''',40)
if out['rows']:
    save('preflight128-raw-inspection.json', out)
print(json.dumps({'at':out['at'],'rows':[{'seq':x['seq'],'sha256':x['index']['content_sha256'],
    'proof':x['raw'].get('attestation',{})} for x in out['rows']]}))
