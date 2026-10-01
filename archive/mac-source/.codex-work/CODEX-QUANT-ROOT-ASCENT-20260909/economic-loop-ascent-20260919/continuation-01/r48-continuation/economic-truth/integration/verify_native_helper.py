"""Read-only integration proof on nine actual frozen rounds; no admission."""
import json
import sys
from pathlib import Path
H=Path(__file__).resolve().parent;C=H.parents[2]
sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE
CODE=r'''
import datetime,hashlib,importlib.util,json,sys,types
from pathlib import Path
R=Path('/opt/quant-fabric');H=Path(HERE);sys.path[:0]=[str(H),str(R/'10_scripts')]
sys.dont_write_bytecode=True
import research_development_supply as supply
import research_development_governance as actual_governance
import governance_feedback_v2_candidate as helper
current_path=R/'11_packages/research_supply/economic-loop-c01-governed-r9-child-03/policy.json'
current=supply.load(current_path)
refs=current['delegated_allocation']['prior_policies']+[{'path':str(current_path.relative_to(R)),'sha256':supply.sha(current_path.read_bytes())}]
test_policy={'delegated_allocation':{'prior_policies':refs}}
# Only the authority selector is isolated; all old files, hashes and readers are real.
# Main's parent-authority tests own real v2 validation. This issues no authority.
selector=types.SimpleNamespace(verify_child=lambda *args:({'schema_version':helper.PARENT_SCHEMA},{}),
 read=actual_governance.read,ref_at=actual_governance.ref_at)
result=helper.inherited_feedback_v2(R,test_policy,selector)
assert len(result[0]['rounds'])==9
assert sum(r[1]=='PROGRAM_PUBLISHED' for r in result[0]['rounds'])==3
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'scope':'REAL_SOURCE_READ_AND_HASH_VERIFICATION_WITH_ISOLATED_V2_SELECTOR_NOT_AUTHORITY_ACCEPTANCE',
 'authority_mutations':False,'dispatch':False,'model_calls':0,'production_writes':False,
 'candidate_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [H/'research_development_supply.py',H/'governance_feedback_v2_candidate.py']},
 'projection':result}))
'''
if __name__=='__main__':
    receipt=stage_files([H/'research_development_supply.py',H/'governance_feedback_v2_candidate.py',H/'verify_native_helper.py'])
    save(str(H.relative_to(C))+'/candidate-transfer.json',receipt)
    result=run('HERE='+repr(REMOTE+'/'+str(H.relative_to(C)))+'\n'+CODE,90)
    save(str(H.relative_to(C))+'/native-helper-proof.json',result)
    print(json.dumps({k:v for k,v in result.items() if k!='projection'}))
