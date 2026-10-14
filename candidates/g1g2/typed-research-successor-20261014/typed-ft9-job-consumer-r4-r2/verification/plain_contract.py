"""Immutable-data tests only; no native/runtime/guard replacement or spawn."""
from copy import deepcopy
import ast
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
p=ROOT/'runtime/qf_ft9_verifier_model_r4.py'
spec=importlib.util.spec_from_file_location('ft9_plain_model_r4',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
cases=[]
def refusal(name,call,code):
 try:call()
 except ValueError as exc:assert str(exc)=='ft9_verifier_parent:'+code;cases.append(name)
 else:raise AssertionError(name)
task={'task_id':'synthetic-ft9','claim_id':'synthetic-claim','worker_generation':'synthetic-generation','params':{'freqtrade_version':'2026.9'}}
budget=dict(task_id=task['task_id'],claim_id=task['claim_id'],worker_generation=task['worker_generation'],params_sha256=m.digest(task['params']),grant={'synthetic':True})
c=m.context(task,budget,'a'*64,'b'*64);w=[1,2]
raw=m.encoded(dict(capsule_b64=base64.b64encode(b'SYNTHETIC_NOT_NATIVE_CAPSULE').decode(),params=task['params'],context=c,window=w))
identity=m.request(raw,task,c,w);cases.append('exact_request_context_and_capsule_identity')
for name,mutation,code in (
 ('wrong_context',lambda v:v['context'].update(claim_id='other'),'REQUEST_CONTEXT'),
 ('extra_field',lambda v:v.update(argv=['arbitrary']),'REQUEST_FIELDS'),
 ('different_params',lambda v:v['params'].update(unknown=True),'REQUEST_PARAMS'),
 ('bool_window',lambda v:v.update(window=[True,2]),'WINDOW'),
 ('bad_base64',lambda v:v.update(capsule_b64='!'),'CAPSULE')):
 value=json.loads(raw);mutation(value);refusal(name,lambda:m.request(m.encoded(value),task,c,w),code)
refusal('duplicate_JSON_key',lambda:m.decode(b'{"a":1,"a":2}',100),'JSON_DUPLICATE')
refusal('nonfinite_JSON',lambda:m.decode(b'{"a":NaN}',100),'JSON_NONFINITE')
refusal('oversized_input',lambda:m.decode(b' '*101,100),'JSON_BOUND')
boundary={'task_id':task['task_id'],'claim_id':task['claim_id'],'generation':task['worker_generation']}
state={'reservations':{task['task_id']:{'status':'STARTED','claim_id':task['claim_id'],'generation':task['worker_generation'],'request':{'input_sha256':'c'*64},'old_unknown_charge':123}}}
original=deepcopy(state);started,marker=m.intent(state,boundary,task,identity)
assert state==original and started['reservations'][task['task_id']]['old_unknown_charge']==123;cases.append('intent_immutable_copy_preserves_original_charge')
refusal('same_claim_duplicate_intent',lambda:m.intent(started,boundary,task,identity),'REPLAY_FORBIDDEN')
for terminal in ('CANDIDATE_RETURNED','REFUSED','UNKNOWN'):
 final=m.terminal(started,boundary,task,marker,{'state':terminal})
 assert final['reservations'][task['task_id']]['status']=='STARTED' and final['reservations'][task['task_id']]['old_unknown_charge']==123
 refusal('terminal_'+terminal+'_cannot_replay',lambda:m.intent(final,boundary,task,identity),'REPLAY_FORBIDDEN')
refusal('wrong_intent_cas',lambda:m.terminal(started,boundary,task,'0'*64,{'state':'UNKNOWN'}),'INTENT_CHANGED')
bad=deepcopy(boundary);bad['claim_id']='different';refusal('lease_claim_changed',lambda:m.intent(state,bad,task,identity),'CLAIM_CHANGED')
bad=deepcopy(state);bad['reservations'][task['task_id']]['status']='RESERVED';refusal('before_STARTED_no_job_permission',lambda:m.intent(bad,boundary,task,identity),'STARTED_REQUIRED')
value=dict(schema='typed_FT9_paired_native_candidate_v2',report={},capsule_sha256=identity['capsule_sha256'],context=c,scope='SUPPORTED_FIELD_ASSOCIATION_AND_V3_ARITHMETIC_ONLY',archive_or_audit_authentication=False,loaded_runtime_proven=False,resource_qualification=False,execution_eligible=False,economic_admission=False)
result=m.output(m.encoded(value)+b'\n',0,identity);assert result['state']=='CANDIDATE_RETURNED';cases.append('finite_candidate_never_auth_or_economic_pass')
bad=deepcopy(value);bad['economic_admission']=True;refusal('child_cannot_self_admit',lambda:m.output(m.encoded(bad)+b'\n',0,identity),'OUTPUT_FRAME')
bad=deepcopy(value);bad['capsule_sha256']='0'*64;refusal('output_wrong_capsule',lambda:m.output(m.encoded(bad)+b'\n',0,identity),'OUTPUT_ASSOCIATION')
refusal('missing_LF_or_partial_frame',lambda:m.output(m.encoded(value),0,identity),'OUTPUT_FRAME')
refusal('nonzero_not_success',lambda:m.output(m.encoded(value)+b'\n',1,identity),'OUTPUT_FRAME')
refusal('bool_returncode_not_zero',lambda:m.output(m.encoded(value)+b'\n',False,identity),'OUTPUT_FRAME')
failure=dict(schema='FT9_isolated_pure_verifier_failure_r2',status='REFUSED_NO_WRITE_NO_RETRY',stage='CONSUMER',predicate='UNMAPPED',exception_class='ValueError',first_failure_preserved=True,execution_eligible=False,resource_qualification=False,raw_error_exported=False)
assert m.output(m.encoded(failure)+b'\n',2,identity)['state']=='REFUSED';cases.append('original_child_refusal_preserved')
job=(ROOT/'runtime/qf_ft9_verifier_job_r4.py').read_bytes();tree=ast.parse(job);compile(tree,'fixed_job_r4','exec',dont_inherit=True)
run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
assert [a.arg for a in run.args.args]==['prepared','request_bytes','execution_window'] and not run.args.kwarg;cases.append('no_arbitrary_argv_env_timeout_callback_API')
text=job.decode();assert text.index('intent_sha=commit_marker')<text.index('scope=jobs.ProcessScope')<text.index('proc=scope.launch');cases.append('durable_intent_before_actual_Job_and_root')
assert 'before_launch=guard' in text and 'engine2_guard=guard' in text and 'phase.check()' in text and 'scope.finish(' in text;cases.append('original_guard_phase_and_whole_Job_cleanup_call_sites')
assert 'stdin=subprocess.PIPE' in text and 'stdout=subprocess.PIPE' in text and 'stderr=subprocess.PIPE' in text and 'shell=False' in text;cases.append('fixed_pipe_consumer_present')
assert 'terminal_marker_committed' in text and 'prepared.window.failure(failure)' in text and 'refund=False' in text;cases.append('failed_marker_and_no_refund_preserved')
result=dict(schema='FT9_verifier_parent_plain_author_r4',tests=len(cases),cases=cases,
 source_sha256=hashlib.sha256(job).hexdigest(),native_Job=False,Windows=False,guard_forged=False,application_imported=False,engine=False,production=False,grant=False,blocked_RuleR2_replayed=False)
(ROOT/'AUTHOR_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
