"""Read only the already-known W118 task identity/status, never private results."""
from read_authority import c, save
import json

CODE=r'''
import datetime,hashlib,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
con=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
con.execute('pragma query_only=on');stop=time.monotonic()+6;con.set_progress_handler(lambda:int(time.monotonic()>stop),10000)
task='root-ascent-paired-basis-sign-calibration-620b42b9e73a15f4-118-001'
query="""select commit_seq,ordinal,json_extract(payload_json,'$.status'),json_extract(payload_json,'$.timestamp'),json_extract(payload_json,'$.claim_id'),json_extract(payload_json,'$.result_id'),json_extract(payload_json,'$.params.paired_execution_contract.allocation_id') from outbox where ledger_path=? and json_extract(payload_json,'$.task_id')=? order by commit_seq,ordinal limit 101"""
rows=list(con.execute(query,(str(R/'14_ledgers/tasks.jsonl'),task)));assert len(rows)<=100;con.close()
out['task_id']=task;out['task_history']=[dict(zip(['commit','ordinal','status','timestamp','claim_id','result_id','allocation_id'],r)) for r in rows]
out['current_identities']=[]
for rel in ['09_configs/research_programs_v1.json','10_scripts/research_program_controller.py','10_scripts/paired_research_contract.py']:
 p=R/rel;raw=p.read_bytes();out['current_identities'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest()})
out['private_results_read']=False;out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();print(json.dumps(out))
'''
if __name__=='__main__':
    out=c.run(CODE,30);save('current-slot.raw.json',(json.dumps(out,ensure_ascii=False,indent=2)+'\n').encode())
    print(json.dumps(out))
