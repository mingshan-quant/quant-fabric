"""Read-only full governance validation of the current persisted request.

The one-line fix is applied only inside this short-lived verifier if Main has
not yet deployed it. No production file, frozen request or accounting is changed.
"""
import json
from pathlib import Path
import sys
H=Path(__file__).resolve().parent;C=H.parents[3]
sys.path.insert(0,str(C))
from context import run,save
CODE=r'''
import copy,datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'));sys.dont_write_bytecode=True
import research_development_supply as s
import research_development_governance as g
import research_development_feedback as f
registry=s.load(R/s.REGISTRY);policy=s.load(s.checked(R,registry['development_supply']))
path=s.round_root(R,policy)/'001/request.json';raw=path.read_bytes();request=json.loads(raw)
if policy.get('delegated_allocation',{}).get('child_index')!=1:
 raise ValueError('not_reported_child_01_no_other_request_examined')
before=copy.deepcopy(request);disk_before=hashlib.sha256(raw).hexdigest()
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'request_path':str(path),
 'task_id':request['task']['task_id'],'request_sha256':disk_before,'policy_id':policy['policy_id'],
 'context_hash_bound':s.digest(request['context'])==request['context_sha256'],
 'source_hashes':{str(p):hashlib.sha256(p.read_bytes()).hexdigest()for p in [Path(s.__file__),Path(g.__file__),Path(f.__file__)]}}
try:
 g.validate_context(R,policy,request,registry,for_admission=True)
 out['before']='PASS'
except Exception as exc:out['before']={'error_type':type(exc).__name__,'message':str(exc)}
text=Path(f.__file__).read_text()
old='result_keys=list(results)';new='result_keys=[list(key) for key in results]'
if old in text:
 assert text.count(old)==1
 exec(compile(text.replace(old,new),str(f.__file__)+'<IN_MEMORY_ONLY>', 'exec'),f.__dict__)
 out['fix']='IN_MEMORY_ONLY'
else:
 out['fix']='LIVE_MODULE_ALREADY_JSON_NATIVE_VERIFY_BEHAVIOR'
g.validate_context(R,policy,request,registry,for_admission=True)
inherited=g.inherited_feedback(R,policy)
assert inherited==json.loads(json.dumps(inherited))
assert request['context']['previous_proposals'][:len(inherited)]==inherited
template=s.load(s.checked(R,policy['template']))
reconstructed=s.model_request(policy,request['sequence'],request['context'],template['model_observations'])
assert reconstructed==request['task']
assert before==request
assert path.read_bytes()==raw
out.update(after='PASS_FULL_G_VALIDATE_CONTEXT_FOR_ADMISSION',
 task_reconstructed_identically=True,context_not_mutated=True,request_file_unchanged=True,
 inherited_json_roundtrip=True,inherited_result_keys=len(inherited[0]['decision_reference']['result_keys']),
 new_attempts=0,model_calls=0,dispatch=False,budget_mutations=False,production_writes=False)
print(json.dumps(out))
'''
if __name__=='__main__':
    result=run(CODE,90)
    save(str(H.relative_to(C))+'/native-persisted-proof.json',result)
    print(json.dumps(result,indent=2))
