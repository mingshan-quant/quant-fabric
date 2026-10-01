"""Actual Hub read-only predecessor matrix; no dispatch/model/signature calls."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REMOTE = r'''
import copy,hashlib,inspect,json,pathlib,sqlite3,sys,types
payload=json.loads(sys.stdin.read())
root=pathlib.Path('/opt/quant-fabric')
here=root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
sys.path[:0]=[str(here/'candidate/10_scripts'),str(root/'10_scripts')]
import research_development_supply as S
source=pathlib.Path(S.__file__).read_bytes()
assert hashlib.sha256(source).hexdigest()==payload['original_sha256']
base=root/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-10'
policy_raw=(base/'policy.json').read_bytes();request_raw=(base/'requests/001/request.json').read_bytes()
decision_raw=(base/'requests/001/decision.json').read_bytes()
policy=json.loads(policy_raw);request=json.loads(request_raw);decision=json.loads(decision_raw)
lookup_disclosure={'authentication_and_received_proposal_mocked':False}
try:
 history=S.canonical_request(root,request['task']['task_id'],policy['canonical_floor'])
 lookup_disclosure['capture_reader']='unchanged_native_canonical_request'
except sqlite3.OperationalError as exc:
 if str(exc)!='interrupted':raise
 lookup_disclosure['native_reader_error']=str(exc)
 # Identical RO predicate/order/101-row bound, longer capture-only deadline.
 reader_source=inspect.getsource(S.canonical_request)
 assert reader_source.count('time.monotonic()+10')==1
 namespace=dict(S.__dict__)
 exec(compile(reader_source.replace('time.monotonic()+10','time.monotonic()+45'),
  'CAPTURE_ONLY_LONGER_RO_QUERY_DEADLINE','exec'),namespace)
 history=namespace['canonical_request'](root,request['task']['task_id'],policy['canonical_floor'])
 lookup_disclosure['capture_reader']='same_native_query_capture_deadline_45s'
def captured_lookup(root_arg,task_id,floor):
 assert root_arg==root and task_id==request['task']['task_id'] and floor==policy['canonical_floor']
 return copy.deepcopy(history)
S.canonical_request=captured_lookup
lookup_disclosure['direct_helper_lookup']='immutable_exact_task_actual_capture_adapter'
proof={'prior_request':request,'prior_decision':decision,
 'descriptor':{'schema_version':'research_supply_material_reopen_v5_expression_capability',
 'prior_decision':{'sha256':S.sha(decision_raw)}}}
def result(f,*args):
 try:f(*args)
 except Exception as exc:return dict(accepted=False,error=type(exc).__name__+':'+str(exc))
 return dict(accepted=True)
def mutate(field):
 bad=copy.deepcopy(request)
 if field=='context':
  bad['context']['independent_positive_claim']=True
  bad['context_sha256']=S.digest(bad['context'])
 elif field=='nonce':bad['task']['params']['challenge_nonce']='0'*32
 elif field=='input':bad['task']['params']['input_artifact']={}
 elif field=='cost':bad['task']['params']['fabricated_cost_override']=0
 elif field=='envelope':bad['task']['target_node']='local-02'
 else:raise ValueError(field)
 return bad
modules={'current':S}
if payload.get('patched_source'):
 P=types.ModuleType('supplement_v5_supply');P.__file__='READ_ONLY_IN_MEMORY_SUPPLEMENT_NOT_DEPLOYED'
 exec(compile(payload['patched_source'],P.__file__,'exec',dont_inherit=True),P.__dict__)
 P.canonical_request=captured_lookup
 modules['patched']=P
matrix={}
for name,module in modules.items():
 rows=[]
 for field in ('unchanged','context','nonce','input','cost','envelope'):
  bad=request if field=='unchanged' else mutate(field)
  altered={**proof,'prior_request':bad}
  rows.append(dict(mutation=field,
   direct_helper=result(module.verify_material_predecessor,root,policy,altered),
   full_archival=result(module.authenticate_archival_request,policy,bad,history)))
 matrix[name]=rows
evidence_names={x['stored_as'] for x in history['evidence_index']
 if x.get('evidence_type')=='deepseek_harness_real_research'}
assert len(evidence_names)==1
name=next(iter(evidence_names));assert pathlib.Path(name).name==name
evidence_raw=(root/'03_evidence/inbox'/name).read_bytes();assert len(evidence_raw)<=2097152
assert source==pathlib.Path(S.__file__).read_bytes()
assert policy_raw==(base/'policy.json').read_bytes()
assert request_raw==(base/'requests/001/request.json').read_bytes()
assert decision_raw==(base/'requests/001/decision.json').read_bytes()
print(json.dumps(dict(matrix=matrix,original_source_sha256=S.sha(source),
 patched_source_sha256=S.sha(payload['patched_source'].encode()) if payload.get('patched_source') else None,
 task_id=request['task']['task_id'],prior_status=decision['status'],
 raw_identity={'policy':S.sha(policy_raw),'request':S.sha(request_raw),'decision':S.sha(decision_raw),
 'evidence':S.sha(evidence_raw)},inputs_unchanged=True,
 lookup_disclosure=lookup_disclosure,
 fixture={'policy_raw':policy_raw.decode(),'request_raw':request_raw.decode(),
 'decision_raw':decision_raw.decode(),'history':history,'evidence_name':name,
 'evidence_raw':evidence_raw.decode()},
 execution={'native_or_paid_calls':0,'signatures':0,'dispatches':0,'production_writes':0,
 'canonical_db_mode':'ro','numerical_tests_rerun':False})))
'''

def main():
    original=ROOT/'candidate/10_scripts/research_development_supply.py'
    patched=HERE/'candidate/research_development_supply.py'
    payload={'original_sha256':hashlib.sha256(original.read_bytes()).hexdigest(),
        'patched_source':patched.read_text() if patched.exists() else None}
    command='/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)
    proc=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','cloud-hub-01',command],
        input=json.dumps(payload).encode(),capture_output=True,timeout=60)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    (HERE/('probe-'+stamp+'.stdout.txt')).write_bytes(proc.stdout)
    (HERE/('probe-'+stamp+'.stderr.txt')).write_bytes(proc.stderr)
    if proc.returncode:raise RuntimeError(proc.stderr.decode()[:2000])
    value=json.loads(proc.stdout)
    value['captured_at_utc']=datetime.now(timezone.utc).isoformat()
    target=HERE/('actual-predecessor-'+stamp+'.json')
    target.write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({'evidence':str(target),'matrix':value['matrix'],
        'source_sha256':value['original_source_sha256'],'inputs_unchanged':value['inputs_unchanged']}))

if __name__=='__main__':main()
