"""Follow only freshly discovered governance and native receipt references."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from context import run, save

CODE=r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3,time
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'gaps':[]}
def capture(p):
 p=Path(p);p.relative_to(R)
 if not p.is_file() or p.is_symlink():out['gaps'].append(str(p));return
 assert p.stat().st_size<1500000
 raw=p.read_bytes()
 out['files'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()})
reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
for row in reg['deliveries']:
 if row.get('delivery_id')=='QF-20260913-PAIRED-ENGINE-READINESS-CLOSURE-R1':
  ap=Path(row['acceptance_evidence_path']);assert ap.is_relative_to(R/'15_hub_acceptance');capture(ap)
for name in ['paired_ready_independent_accept_20260913_R1.json','paired_execution_dispatch_20260913.json']:
 capture(R/'04_reports'/name)
for name in ['hub_canonical_accept.py','canonical_delivery_registry.py']:
 capture(R/'10_scripts'/name)
for name in ['verify_acceptance_contract_20260907.sh','generate_signed_acceptance_20260907.py']:
 capture(R/'09_configs/hermes/scripts'/name)
P=R/'11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w116'
out['program_directory']=[{'path':str(p),'bytes':p.stat().st_size} for p in P.iterdir() if p.is_file()]
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN');until=time.monotonic()+20
c.set_progress_handler(lambda:int(time.monotonic()>until),10000)
out['canonical_head']=c.execute('select max(commit_seq) from outbox').fetchone()[0]
task_ids=['root-ascent-paired-basis-sign-calibration-620b42b9e73a15f4-001','paired-custody-9da072fd5216c05dde41085e22a524d4b0466c68']
out['all_history_scoped_tasks']=[]
for raw,seq,ordinal in c.execute("select payload_json,commit_seq,ordinal from outbox where ledger_path=? and (json_extract(payload_json,'$.params.paired_execution_contract.allocation_id')=? or json_extract(payload_json,'$.params.research_program_id')=? or json_extract(payload_json,'$.params.paired_recovery_program_id')=?) order by commit_seq,ordinal LIMIT 1001",(str(R/'14_ledgers/tasks.jsonl'),'owner-alloc-paired-620b42b9e73a15f4-1','root-ascent-paired-620b42b9e73a15f4-w116-proposal','root-ascent-paired-620b42b9e73a15f4-w116-proposal')):
 out['all_history_scoped_tasks'].append({'commit_seq':seq,'ordinal':ordinal,'payload_sha256':hashlib.sha256(raw.encode()).hexdigest(),'record':json.loads(raw)})
assert len(out['all_history_scoped_tasks'])<1001
out['exact_results_evidence']=[]
for ledger in ['results.jsonl','evidence_index.jsonl']:
 for raw,seq,ordinal in c.execute("select payload_json,commit_seq,ordinal from outbox where ledger_path=? and json_extract(payload_json,'$.task_id') IN (?,?) order by commit_seq,ordinal LIMIT 101",(str(R/'14_ledgers'/ledger),*task_ids)):
  out['exact_results_evidence'].append({'ledger':ledger,'commit_seq':seq,'ordinal':ordinal,'payload_sha256':hashlib.sha256(raw.encode()).hexdigest(),'record':json.loads(raw)})
assert len(out['exact_results_evidence'])<101
c.close()
lp=R/'14_ledgers/canonical_delivery_registry.jsonl'
if lp.is_file():
 out['registry_ledger']={'path':str(lp),'bytes':lp.stat().st_size,'matching_rows':[]}
 for line in lp.open():
  if 'QF-20260913-PAIRED-ENGINE-READINESS-CLOSURE-R1' in line:
   out['registry_ledger']['matching_rows'].append({'raw_line_sha256':hashlib.sha256(line.encode()).hexdigest(),'record':json.loads(line)})
 assert len(out['registry_ledger']['matching_rows'])<200
home=R/'09_configs/hermes'
db=home/'state.db'
if db.is_file():
 s=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=5);s.execute('pragma query_only=on')
 out['native_schema']={t:s.execute('pragma table_info('+t+')').fetchall() for t in ['sessions','messages']}
 s.close()
out['native_session_index']=[{'path':str(p),'bytes':p.stat().st_size} for p in (home/'sessions').iterdir() if p.is_file() and p.name=='sessions.json']
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
print(json.dumps(out))
'''
if __name__=='__main__':
    result=run(CODE,60)
    path=save('governance/followed-receipts.json',result)
    print(json.dumps({'path':str(path),'cutoff':result['ended_at'],'files':[(r['path'],r['sha256']) for r in result['files']],
                     'tasks':len(result['all_history_scoped_tasks']),'results_evidence':[(r['ledger'],r['commit_seq']) for r in result['exact_results_evidence']],
                     'native_schema':result.get('native_schema'),'program_directory':result['program_directory']}))
