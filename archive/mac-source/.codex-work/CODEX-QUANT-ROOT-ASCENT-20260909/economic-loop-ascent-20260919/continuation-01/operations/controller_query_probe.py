"""Bounded read-only equality/plan probe; separate optional integration patch."""
import difflib
import hashlib
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent))
from context import run

CODE = r'''
import datetime,hashlib,json,sqlite3,sys,time
from pathlib import Path
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
from research_program_controller import digest,load,resolve,file_sha
raw=(R/'10_scripts/research_program_controller.py').read_bytes()
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'scope':'READ_ONLY_SAME_TRANSACTION_ORDERED_PAYLOAD_HASH_COMMIT_EQUALITY',
 'cache':'OS_CACHE_UNCONTROLLED_NO_DROP_CACHES','source_text':raw.decode(),
 'source_sha256':hashlib.sha256(raw).hexdigest(),'comparisons':[]}
registry=load(R/'09_configs/research_programs_v1.json')
programs=[]
for ref in registry['programs']:
 p=resolve(ref['path'],R)
 if file_sha(p)!=ref['sha256']:raise ValueError('program_hash')
 program=load(p)
 if ref.get('enabled'):programs.append(program)
paired=[]
for ref in registry['programs']:
 program=load(resolve(ref['path'],R))
 if program.get('execution_task_type')=='research_paired_calibration':paired.append(program)
if paired and all(p['program_id']!=paired[-1]['program_id'] for p in programs):programs.append(paired[-1])
if not 1<=len(programs)<=2:raise ValueError('bounded_program_count')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=1)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
deadline=time.monotonic()+45
c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
def compare(label,sql,args):
 alt=sql.replace('FROM outbox o LEFT','FROM outbox o NOT INDEXED LEFT').replace('FROM outbox WHERE','FROM outbox NOT INDEXED WHERE')
 assert sql!=alt
 entries=[];rows=[]
 for variant,q in [('default',sql),('not_indexed',alt)]:
  plan=[list(r) for r in c.execute('EXPLAIN QUERY PLAN '+q,args)]
  start=time.monotonic();data=c.execute(q,args).fetchall();elapsed=(time.monotonic()-start)*1000
  encoded=json.dumps(data,ensure_ascii=True,separators=(',',':')).encode()
  entries.append({'variant':variant,'plan':plan,'rows':len(data),'elapsed_ms':round(elapsed,3),
                  'ordered_rows_sha256':hashlib.sha256(encoded).hexdigest(),
                  'payload_bytes':sum(len(r[0].encode()) for r in data)})
  rows.append(data)
 assert rows[0]==rows[1],label
 # Added witness columns are not part of the proposed code change.
 for q,data in [(sql,rows[0]),(alt,rows[1])]:
  witness=q.replace('SELECT payload_json,commit_seq','SELECT payload_json,commit_seq,payload_sha256,ordinal').replace(
    'SELECT o.payload_json,o.commit_seq,c.created_at','SELECT o.payload_json,o.commit_seq,c.created_at,o.payload_sha256,o.ordinal')
  values=c.execute(witness,args).fetchall()
  assert [r[:len(data[0])] for r in values]==data if data else not values
  if q==sql:first=values
  else:assert first==values
 witness_sha=hashlib.sha256(json.dumps(first,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
 out['comparisons'].append({'label':label,'variants':entries,'exact_ordered_rows_equal':True,
   'stored_payload_sha_and_commit_equal':True,'ordered_witness_sha256':witness_sha})
 return rows[0]
for p in programs:
 semantics=[digest(t['research_identity']) for t in p['trials']]
 marks=','.join('?' for _ in semantics);allocation_sql='';allocation_values=()
 if p.get('execution_task_type')=='research_paired_calibration':
  trial=p['trials'][0];payload=resolve(trial['task_payload_path'],R)
  if file_sha(payload)!=trial['task_payload_sha256']:raise ValueError('payload_hash')
  from paired_research_contract import contract
  _,execution=contract(load(payload))
  allocation_sql=" OR json_extract(payload_json,'$.params.paired_execution_contract.allocation_id')=? OR json_extract(payload_json,'$.params.paired_recovery_program_id')=?"
  allocation_values=(execution['allocation_id'],p['program_id'])
 sql="SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? AND (json_extract(payload_json,'$.params.research_program_id')=? OR "+f"json_extract(payload_json,'$.params.research_semantic_sha256') IN ({marks}){allocation_sql}) ORDER BY commit_seq, ordinal LIMIT 1001"
 rows=compare(p['program_id']+':tasks',sql,(str(R/'14_ledgers/tasks.jsonl'),p['program_id'],*semantics,*allocation_values))
 ids=sorted({json.loads(r[0])['task_id'] for r in rows if 'paired_live_preflight' not in (json.loads(r[0]).get('params') or {})})
 if ids:
  marks=','.join('?' for _ in ids)
  sql="SELECT o.payload_json,o.commit_seq,c.created_at FROM outbox o LEFT JOIN commits c ON c.commit_seq=o.commit_seq WHERE o.ledger_path=? AND "+f"json_extract(payload_json,'$.task_id') IN ({marks}) ORDER BY o.commit_seq,o.ordinal LIMIT 1001"
  compare(p['program_id']+':evidence',sql,(str(R/'14_ledgers/evidence_index.jsonl'),*ids))
for name in ('tasks','evidence_index'):
 compare('supply_floor3991:'+name,"SELECT payload_json,commit_seq FROM outbox WHERE commit_seq>=? AND ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 101",
  (3991,str(R/'14_ledgers'/f'{name}.jsonl'),'probe-do-not-enqueue'))
c.close()
out['production_source_unchanged']=hashlib.sha256((R/'10_scripts/research_program_controller.py').read_bytes()).hexdigest()==out['source_sha256']
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = run(CODE, limit=65)
    source = result.pop('source_text')
    before = BASE/'preimage/10_scripts/research_program_controller.py'
    before.write_text(source)
    after = source.replace('"SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? AND "',
        '"SELECT payload_json,commit_seq FROM outbox NOT INDEXED WHERE ledger_path=? AND "').replace(
        '"SELECT o.payload_json,o.commit_seq,c.created_at FROM outbox o LEFT JOIN commits',
        '"SELECT o.payload_json,o.commit_seq,c.created_at FROM outbox o NOT INDEXED LEFT JOIN commits')
    assert after.count('NOT INDEXED')-source.count('NOT INDEXED') == 2
    patch = ''.join(difflib.unified_diff(source.splitlines(True), after.splitlines(True),
        fromfile='a/10_scripts/research_program_controller.py', tofile='b/10_scripts/research_program_controller.py'))
    (BASE/'programcontroller-perf.patch').write_text(patch)
    result['candidate_source_sha256'] = hashlib.sha256(after.encode()).hexdigest()
    result['patch_sha256'] = hashlib.sha256(patch.encode()).hexdigest()
    result['recommendation'] = {'program_history':'TWO_NOT_INDEXED_HINTS_ONLY',
        'supply_canonical_floor':'KEEP_COMMIT_RANGE_INDEX_NO_PATCH',
        'semantics':'No predicate, order, row budget, deadline, payload or canonical identity change'}
    with (BASE/'controller-query-probe.json').open('x') as f:
        json.dump(result,f,indent=2)
    print(json.dumps(result,indent=2))
