"""Read only the original v1 chain's frozen records; no governance decisions."""
import json
import sys
from pathlib import Path
H=Path(__file__).resolve().parent;C=H.parents[2]
sys.path.insert(0,str(C))
from context import run,save
CODE=r'''
import datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
import research_development_supply as s
p=R/'11_packages/research_supply/economic-loop-c01-governed-r9-child-03/policy.json'
current=s.load(p);refs=current['delegated_allocation']['prior_policies']+[{'path':str(p.relative_to(R)),'sha256':s.sha(p.read_bytes())}]
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'rows':[],'files':{}}
for ref in refs:
 policy=s.load(s.checked(R,ref))
 for row in s.rounds_at(R,policy):
  assert row.get('decision')
  d=row['directory'];request=row['request'];context=request['context']
  program=s.load(s.checked(R,request['predecessor_program']))
  results=[]
  for result in context.get('development_results',[]):
   trial=next(t for t in program['trials'] if t['trial_id']==result['trial'])
   refs2=[{'path':trial['strategy_contract_path'],'sha256':trial['strategy_contract_sha256']},
          {'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']}]
   for r in refs2:
    pp=s.checked(R,r);raw=pp.read_bytes();out['files'][str(pp)]={'sha256':s.sha(raw),'text':raw.decode()}
   results.append({'summary':result,'contract_path':str(s.checked(R,refs2[0])),'task_path':str(s.checked(R,refs2[1]))})
  raw=(d/'request.json').read_bytes();decision=(d/'decision.json').read_bytes()
  out['rows'].append({'policy_directory':str(d.parent.parent.relative_to(R)),'policy_sha256':ref['sha256'],
   'sequence':row['sequence'],'request_sha256':s.sha(raw),'decision_sha256':s.sha(decision),
   'task_id':request['task']['task_id'],'decision':row['decision'],'results':results,
   'raw_request':raw.decode(),'raw_decision':decision.decode()})
assert len(out['rows'])==9,len(out['rows'])
print(json.dumps(out))
'''
if __name__=='__main__':
    result=run(CODE,90)
    save(str(H.relative_to(C))+'/raw-history-nine.json',result)
    print(json.dumps({'at':result['at'],'rows':len(result['rows']),'statuses':[x['decision']['status'] for x in result['rows']]}))
