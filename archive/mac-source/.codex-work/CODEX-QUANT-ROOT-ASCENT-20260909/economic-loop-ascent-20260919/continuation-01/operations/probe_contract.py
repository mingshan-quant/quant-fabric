import json
import sys
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
from context import run
CODE=r'''
from pathlib import Path
import datetime,json,sqlite3,time,hashlib
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for folder in [R/'10_scripts/tests',R/'tests']:
 if folder.is_dir():
  for p in folder.glob('test*.py'):
   if any(t in p.name for t in ('report','daily')) and p.stat().st_size<300000:
    raw=p.read_bytes();out['files'][str(p.relative_to(R))]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
for name in ['canonical_state_kernel.py','cloud_hub_api.py']:
 p=R/'10_scripts'/name
 if p.exists():
  lines=p.read_text().splitlines();hits=[i for i,l in enumerate(lines) if 'task_result:' in l or "task_result_acceptance" in l]
  out[name]=[{'line':i+1,'snippet':'\n'.join(lines[max(0,i-8):i+14])} for i in hits]
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=1);c.execute('PRAGMA query_only=ON')
deadline=time.monotonic()+12;c.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
out['declarations']=[]
for row in c.execute("SELECT json_extract(payload_json,'$.task_id','$.params.parent_mission','$.params.owner_contract','$.params.candidate_stage','$.params.evidence_authority_class','$.task_type','$.params.research_only','$.params.research_program_id','$.params.research_program_sha256'),commit_seq FROM outbox WHERE ledger_path=? AND commit_seq>3960 ORDER BY commit_seq",(str(R/'14_ledgers/tasks.jsonl'),)):
 out['declarations'].append([json.loads(row[0]),row[1]])
out['index_plan']=[list(x) for x in c.execute("EXPLAIN QUERY PLAN SELECT o.payload_json FROM outbox o WHERE commit_seq=? AND ledger_path=?",(3981,str(R/'14_ledgers/results.jsonl')))]
out['recent_result_metadata']=[list(x) for x in c.execute("SELECT o.commit_seq,c.command_id,cmd.command_type,o.ordinal FROM outbox o JOIN commits c USING(commit_seq) JOIN commands cmd USING(command_id) WHERE o.ledger_path=? ORDER BY o.commit_seq DESC LIMIT 10",(str(R/'14_ledgers/results.jsonl'),))]
c.close()
print(json.dumps(out))
'''
out=run(CODE,limit=45)
for rel,item in out['files'].items():
 p=BASE/'preimage'/rel;p.parent.mkdir(parents=True,exist_ok=True)
 if not p.exists():p.write_text(item['text'])
with (BASE/'contract-probe.json').open('x') as f:json.dump({**out,'files':{k:{a:b for a,b in v.items() if a!='text'} for k,v in out['files'].items()}},f,indent=2)
print(json.dumps({k:v for k,v in out.items() if k!='files'},indent=2))
