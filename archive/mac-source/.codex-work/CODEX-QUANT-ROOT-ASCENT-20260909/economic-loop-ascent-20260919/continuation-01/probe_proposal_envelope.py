"""Read one historical research transport envelope, never a protected outcome."""
import json
from context import run,save
result=run(r'''
import json,sqlite3,hashlib,time
from pathlib import Path
R=Path('/opt/quant-fabric');c=sqlite3.connect('file:'+str(R/'14_ledgers/v8_canonical_core.sqlite3')+'?mode=ro',uri=True)
deadline=time.monotonic()+12;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
q=c.execute("SELECT payload_json,commit_seq FROM outbox NOT INDEXED WHERE ledger_path=? AND json_extract(payload_json,'$.evidence_type')='deepseek_harness_real_research' ORDER BY commit_seq DESC,ordinal DESC LIMIT 1",(str(R/'14_ledgers/evidence_index.jsonl'),)).fetchone()
if not q:print(json.dumps({'evidence':'NONE'}))
else:
 row=json.loads(q[0]);p=R/'03_evidence/inbox'/row['stored_as'];raw=p.read_bytes();v=json.loads(raw);e=v.get('evidence',v)
 out={'index':row,'commit_seq':q[1],'raw_sha256':hashlib.sha256(raw).hexdigest(),'raw_top_keys':list(v),'evidence_keys':list(e),
 'shape':{k:type(val).__name__ for k,val in e.items()},'task_id':e.get('task_id'),'status_ok':e.get('status_ok'),'node_id':e.get('node_id')}
 print(json.dumps(out))
''',30)
save('proposal-envelope-p0.json',result)
print(json.dumps(result,ensure_ascii=False))
