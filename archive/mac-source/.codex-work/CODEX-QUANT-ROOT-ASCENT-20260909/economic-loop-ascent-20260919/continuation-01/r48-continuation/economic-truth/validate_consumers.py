"""Read-only existing-consumer validation with staged report inputs. Never publish."""
import json
import sys
from pathlib import Path

H=Path(__file__).resolve().parent;C=H.parents[1]
sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE

CODE=r'''
import copy, datetime, hashlib, importlib.util, json, sys
from pathlib import Path
sys.dont_write_bytecode=True
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
H=Path(HERE);sys.path.insert(0,str(R/'10_scripts'))
import mission_live_facts as facts
import research_development_supply as supply
import research_material_projection as material
def read(path,limit):
 if path == D/'knowledge/delivery-checkpoint.json':
  raw=(H/'proposed-delivery-checkpoint.json').read_bytes()
 elif path.parent == D/'knowledge-closure-20260920-r48-economic-truth':
  raw=(H/path.name).read_bytes()
 else:raw=path.read_bytes()
 if len(raw)>limit:raise ValueError('reader_size')
 return raw
observed={};coord={};now=datetime.datetime.now(datetime.timezone.utc)
k=facts.knowledge_records(R,read,observed,coord,now)
if k['status']!='EXPLICIT_REFERENCES' or coord['status']!='HASH_BOUND_ATTRIBUTED_CLAIMS':raise ValueError('knowledge_candidate_contract')
if not all(x['status']=='HASH_BOUND_RECORD_NOT_LIVE_PROBE'for x in k['records']):raise ValueError('knowledge_record_hash')
s=importlib.util.spec_from_file_location('bounded_candidate',H/'candidate_compact_context.py');c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
c.load=supply.load;c.checked=supply.checked;c.FEEDBACK_PROJECTION=supply.FEEDBACK_PROJECTION
policy_dir=R/'11_packages/research_supply/economic-loop-c01-governed-r9-child-03'
old=json.loads((policy_dir/'requests/001/request.json').read_bytes());policy=json.loads((policy_dir/'policy.json').read_bytes())
program=json.loads((R/'11_packages/research_programs/economic-loop-c01-governed-r9-child-02-run-01/program.json').read_bytes())
raw=json.loads((R/'03_evidence/inbox/2026-09-20T07-46-41_local-01_95ead2bad9bc_freqtrade_min_backtest_local-01_20260920T074640Z.json').read_bytes())
cash=raw['structured_backtest_result']['trade_cashflow_evidence']
e={'trial':{'sha256':old['context']['development_results'][0]['evidence_sha256'],
 'development_interpretation':{'classification':'DEVELOPMENT_VALID_CASHFLOW','cashflow':dict(cash,count=cash['count']['observed'])}}}
new=c.compact_context(program,{'status':'BUDGET_COMPLETE'},e,[],R)
context=copy.deepcopy(old['context']);context['development_results']=new['development_results']
params=old['task']['params'];prefix=params['research_request'].split('Full research feedback follows;',1)[0]
observations=[x for x in params['input_artifact']['observations'] if x.get('kind')!='frozen_material_projection']
task=material.build_governed_material_request(policy,1,context,observations,prefix)
again=material.build_governed_material_request(policy,1,context,observations,prefix)
if task!=again:raise ValueError('transport_replay')
out={'at':now.isoformat(),'knowledge_contract':k,'coordination_contract':coord,
 'feedback_transport':material.request_transport_proof(task),'task_replay_identical':True,
 'context_bytes':len(json.dumps(context).encode()),'dispatch':False,'model_calls':0,
 'shared_index_writes':False,'production_code_writes':False,'future_only_candidate':True,
 'source_hashes':{str(p):hashlib.sha256(p.read_bytes()).hexdigest()for p in [Path(supply.__file__),Path(facts.__file__),Path(material.__file__)]}}
print(json.dumps(out))
'''

if __name__=='__main__':
    paths=[H/n for n in ['candidate_compact_context.py','validate_consumers.py']]
    receipt=stage_files(paths)
    save('r48-continuation/economic-truth/candidate-stage-receipt.json',receipt)
    result=run('HERE='+repr(REMOTE+'/r48-continuation/economic-truth')+'\n'+CODE,120)
    save('r48-continuation/economic-truth/consumer-validation.json',result)
    print(json.dumps(result))
