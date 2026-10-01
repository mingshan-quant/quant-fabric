"""Local-only regression of the exact Worker method and helper candidate."""
import ast
import copy
import difflib
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import types
from unittest.mock import patch
import uuid

B=Path(__file__).resolve().parent
RUN=B/'behavior-local-candidate-r2';RUN.mkdir(exist_ok=False)
TEMP=RUN/'temp';TEMP.mkdir();tempfile.tempdir=str(TEMP)
sys.dont_write_bytecode=True

def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

contract=load(B/'snapshot/10_scripts/blind_hypothesis_admission.py','test_contract')
worker=B/'snapshot/11_packages/local-worker-client_windows_v1/local_worker_client.py'
method=next(n for n in ast.walk(ast.parse(worker.read_text())) if isinstance(n,ast.FunctionDef) and n.name=='_execute_deepseek_harness_blind_hypothesis')
ns={'json':json,'hashlib':hashlib,'uuid':uuid}
exec(compile(ast.Module(body=[method],type_ignores=[]),str(worker),'exec'),ns)
invoke=ns[method.name]
task=json.loads((B/'behavior-current/serialized-task.json').read_bytes())['task']
CALLS=[]
def save(name,data):
    p=RUN/name;p.write_text(json.dumps(data,indent=2,ensure_ascii=False,sort_keys=True))
    return {'path':str(p.relative_to(B)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}

consume_ast=next(n for n in ast.parse((B/'challenge.py').read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='consume')
exec(compile(ast.Module(body=[consume_ast],type_ignores=[]),str(B/'challenge.py'),'exec'),globals())
cases=[('positive_flow_4h',None,True),
 ('positive_abstain',lambda r:r.update(abstain=True,operator_id='',response='',horizon_hours=0,direction=0,minimum_events=0),True),
 ('nonnumeric_minimum',lambda r:r.update(minimum_events='sixty'),False),
 ('boolean_horizon',lambda r:r.update(horizon_hours=True),False),
 ('scalar_requirements',lambda r:r.update(independent_test_requirements='not-a-list'),False),
 ('boolean_minimum',lambda r:r.update(minimum_events=True),False),
 ('negative_minimum',lambda r:r.update(minimum_events=-1),False),
 ('fractional_horizon',lambda r:r.update(horizon_hours=4.0),False),
 ('string_abstain',lambda r:r.update(abstain='false'),False),
 ('boolean_direction',lambda r:r.update(direction=True),False),
 ('object_list_member',lambda r:r.update(falsifiers=[{}]),False),
 ('null_hypothesis',lambda r:r.update(hypothesis=None),False)]
results=[]
with patch.object(socket.socket,'connect',side_effect=RuntimeError('network_forbidden')), \
     patch.object(subprocess,'Popen',side_effect=RuntimeError('process_forbidden')):
    for mode in ('preimage','candidate'):
        helper=load(B/mode/'deepseek_harness_canary.py','helper_'+mode)
        for name,change,expected in cases:
            evidence,ref=consume(mode+'-'+name,change)
            results.append({'mode':mode,'case':name,'expected_status_ok':expected,
                            'actual_status_ok':evidence['status_ok'],'pass':evidence['status_ok']==expected,'raw':ref})
assert all(r['pass'] for r in results if r['mode']=='candidate')
pre=B/'preimage/deepseek_harness_canary.py';candidate=B/'candidate/deepseek_harness_canary.py'
assert pre.read_bytes()==(B/'snapshot/11_packages/local-worker-client_windows_v1/deepseek_harness_canary.py').read_bytes()
diff=''.join(difflib.unified_diff(pre.read_text().splitlines(True),candidate.read_text().splitlines(True),
    fromfile='a/11_packages/local-worker-client_windows_v1/deepseek_harness_canary.py',
    tofile='b/11_packages/local-worker-client_windows_v1/deepseek_harness_canary.py'))
(B/'candidate/response-schema.patch').write_text(diff)
summary={'kind':'LOCAL_CANDIDATE_NOT_DEPLOYED_BUILDER_TEST','cases':results,'actual_model_calls':0,
         'economic_dispatches':0,'formal_acceptance':False,
         'preimage_sha256':hashlib.sha256(pre.read_bytes()).hexdigest(),
         'candidate_sha256':hashlib.sha256(candidate.read_bytes()).hexdigest(),
         'diff_sha256':hashlib.sha256(diff.encode()).hexdigest(),
         'candidate_passed':sum(r['pass'] for r in results if r['mode']=='candidate'),
         'candidate_total':len(cases)}
save('RESULTS.json',summary)
print(json.dumps({k:v for k,v in summary.items() if k!='cases'},indent=2))

if __name__=='__main__':pass
