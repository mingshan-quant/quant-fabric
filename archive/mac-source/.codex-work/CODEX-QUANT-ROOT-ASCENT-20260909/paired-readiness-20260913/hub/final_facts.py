"""Compact fresh governance and code-identity readback, no runtime invocation."""
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from context import run

result=run(r'''
import ast,datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON')
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['actual_paired_economic_task_rows']=c.execute("SELECT count(*) FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_type')='research_paired_calibration'",(str(R/'14_ledgers/tasks.jsonl'),)).fetchone()[0]
out['frozen_semantic_task_rows']=c.execute("SELECT count(*) FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.params.research_semantic_sha256')='620b42b9e73a15f4e20c6219da2e7c3e59b9a58c3e3e87b55a58b8adc1c7cbab'",(str(R/'14_ledgers/tasks.jsonl'),)).fetchone()[0]
rows=c.execute("SELECT commit_seq,json_extract(payload_json,'$.task_id'),json_extract(payload_json,'$.task_type'),json_extract(payload_json,'$.status'),json_extract(payload_json,'$.timestamp'),json_extract(payload_json,'$.claim_id'),json_extract(payload_json,'$.params.research_semantic_sha256') FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id') LIKE 'root-ascent-%' AND json_extract(payload_json,'$.task_type')='freqtrade_min_backtest' ORDER BY commit_seq,ordinal",(str(R/'14_ledgers/tasks.jsonl'),))
latest={};claimed=set()
for seq,tid,typ,status,at,claim,semantic in rows:
 latest[tid]={'commit':seq,'task_id':tid,'task_type':typ,'status':status,'at':at,'semantic':semantic}
 if claim:claimed.add(tid)
out['historical_mission_research_tasks']=list(latest.values());out['historical_claimed_task_count']=len(claimed)
c.close()
out['program_registry']=json.loads((R/'09_configs/research_programs_v1.json').read_bytes())
out['governance_source_hashes']={}
for name in ['00_root_seed/distributed_quant_self_operating_root_v9.txt',
 '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/calendar-control-20260911/OWNER_GRANT.txt',
 '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/calendar-control-20260911/allocation.json']:
 out['governance_source_hashes'][name]=hashlib.sha256((R/name).read_bytes()).hexdigest()
out['current_source_hashes']={}
for n in ['paired_research_contract.py','paired_program_runtime.py','research_program_controller.py','qf_paired_calibration.py']:
 out['current_source_hashes']['10_scripts/'+n]=hashlib.sha256((R/'10_scripts'/n).read_bytes()).hexdigest()
p=R/'06_services/cloud-hub-api/main.py';s=p.read_text();lines=s.splitlines(True)
n=next(n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name=='claim_task_atomically')
out['api_claim_function']={'file_sha256':hashlib.sha256(s.encode()).hexdigest(),'start':n.lineno,'end':n.end_lineno,
 'sha256':hashlib.sha256(''.join(lines[n.lineno-1:n.end_lineno]).encode()).hexdigest()}
print(json.dumps(out))
''')
with (HERE/'final-live-facts.json').open('x') as f:json.dump(result,f,indent=2)
print(json.dumps(result,indent=2))
