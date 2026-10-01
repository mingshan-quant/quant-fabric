"""Read development metadata first; never fetch OOS or Forward result bodies."""
import json
from read_current import HERE, context

CODE = r'''
import datetime, hashlib, json, sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric')
o={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
paths=[
 '11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w118/program.json',
 '11_packages/research_programs/carry-cashflow-development-20260909-v10/program.json',
 '09_configs/schemas/research_mechanism_registry_v1.json',
 '10_scripts/development_economic_interpretation.py',
 '10_scripts/strategy_compatibility.py',
]
for name in paths:
 p=R/name;raw=p.read_bytes();assert len(raw)<400000
 o['files'][name]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
s=json.loads((R/'14_ledgers/research_opportunity_compiler_state.json').read_text())
o['opportunity_summary']={k:v for k,v in s.items() if not isinstance(v,(dict,list))}
o['opportunity_shapes']={k:(list(v)[:15] if isinstance(v,dict) else {'count':len(v),'first_keys':list(v[0]) if v and isinstance(v[0],dict) else None}) for k,v in s.items() if isinstance(v,(dict,list))}
p=R/'14_ledgers/research_program_state.json'
s=json.loads(p.read_text());o['program_state_keys']=list(s)
o['program_state_summary']={k:v for k,v in s.items() if not isinstance(v,(list,dict))}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON')
q="""SELECT commit_seq,json_extract(payload_json,'$.task_id'),json_extract(payload_json,'$.task_type'),json_extract(payload_json,'$.status'),json_extract(payload_json,'$.params.candidate_stage'),json_extract(payload_json,'$.params.candidate_id'),json_extract(payload_json,'$.params.timerange'),json_extract(payload_json,'$.result_summary'),json_extract(payload_json,'$.params.research_program_id') FROM outbox WHERE ledger_path=? AND (json_extract(payload_json,'$.params.pair')='BTC/USDT:USDT' OR json_extract(payload_json,'$.task_id') LIKE '%paired%' OR json_extract(payload_json,'$.task_id') LIKE '%r2%') ORDER BY commit_seq DESC,ordinal DESC LIMIT 160"""
o['task_metadata']=c.execute(q,(str(R/'14_ledgers/tasks.jsonl'),)).fetchall()
c.close()
print(json.dumps(o))
'''

if __name__ == '__main__':
    result=context.run(CODE)
    (HERE/'history-read.json').write_text(json.dumps(result,indent=2)+'\n')
    for name,item in result['files'].items():
        p=HERE/'snapshot'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(item['text'])
    print(json.dumps({k:v for k,v in result.items() if k!='files'},indent=2))
