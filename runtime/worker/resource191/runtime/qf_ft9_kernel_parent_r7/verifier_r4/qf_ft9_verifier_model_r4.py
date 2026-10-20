"""Finite data contract and original-CP marker transitions. No OS/application calls."""
import base64
from copy import deepcopy
import hashlib
import json
import re

MAX_INPUT=12*1024*1024
MAX_OUTPUT=2*1024*1024
MARKER='ft9_pure_verifier_r4'
CONTEXT_KEYS={'schema','task_id','claim_id','worker_generation','params_sha256','grant_sha256','runtime_ready_sha256','parent_window_sha256'}
CODES=frozenset(('JSON_BOUND','JSON_DUPLICATE','JSON_NONFINITE','JSON_OBJECT','CONTEXT','REQUEST_FIELDS','REQUEST_PARAMS','REQUEST_CONTEXT','WINDOW','CAPSULE','STARTED_REQUIRED','CLAIM_CHANGED','REPLAY_FORBIDDEN','INTENT_CHANGED','TERMINAL_STATE','OUTPUT_FRAME','OUTPUT_ASSOCIATION','CHILD_REFUSED'))

def need(ok,code):
 if not ok:raise ValueError('ft9_verifier_parent:'+code)

def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
def digest(value):return hashlib.sha256(encoded(value)).hexdigest()
def sha(raw):return hashlib.sha256(raw).hexdigest()

def strict(pairs):
 out={}
 for key,value in pairs:
  need(key not in out,'JSON_DUPLICATE');out[key]=value
 return out

def decode(raw,limit):
 need(type(raw) is bytes and 0<len(raw)<=limit,'JSON_BOUND')
 value=json.loads(raw,object_pairs_hook=strict,parse_constant=lambda _:need(False,'JSON_NONFINITE'))
 need(type(value) is dict,'JSON_OBJECT');return value

def context(task,budget,ready_sha256,window_sha256):
 value=dict(schema='typed_FT9_original_parent_context_v1',task_id=task['task_id'],claim_id=task['claim_id'],
   worker_generation=task['worker_generation'],params_sha256=digest(task['params']),
   grant_sha256=digest(budget['grant']),runtime_ready_sha256=ready_sha256,parent_window_sha256=window_sha256)
 need(all(type(value[k]) is str and re.fullmatch('[A-Za-z0-9_.:-]{1,200}',value[k]) for k in ('task_id','claim_id','worker_generation')) and
      all(type(value[k]) is str and re.fullmatch('[0-9a-f]{64}',value[k]) for k in CONTEXT_KEYS-{'schema','task_id','claim_id','worker_generation'}),'CONTEXT')
 need(all(budget[k]==task[k] for k in ('task_id','claim_id','worker_generation')) and budget['params_sha256']==value['params_sha256'],'CLAIM_CHANGED')
 return value

def request(raw,task,expected,execution_window):
 value=decode(raw,MAX_INPUT)
 need(set(value)=={'capsule_b64','params','context','window'},'REQUEST_FIELDS')
 need(type(value['params']) is dict and encoded(value['params'])==encoded(task['params']),'REQUEST_PARAMS')
 need(type(value['context']) is dict and value['context']==expected,'REQUEST_CONTEXT')
 need(type(execution_window) in (tuple,list) and len(execution_window)==2 and
      all(type(v) is int and v>0 for v in execution_window) and execution_window[0]<=execution_window[1] and
      value['window']==list(execution_window) and all(type(v) is int for v in value['window']),'WINDOW')
 need(type(value['capsule_b64']) is str and len(value['capsule_b64'])<=8*1024*1024,'CAPSULE')
 try:capsule=base64.b64decode(value['capsule_b64'],validate=True)
 except (ValueError,TypeError):raise ValueError('ft9_verifier_parent:CAPSULE') from None
 need(0<len(capsule)<=6*1024*1024,'CAPSULE')
 return dict(request_sha256=sha(raw),request_bytes=len(raw),capsule_sha256=sha(capsule),context=deepcopy(expected),execution_window_seconds=list(execution_window))

def started(state,boundary,task):
 record=state.get('reservations',{}).get(task['task_id'])
 need(type(record) is dict and record.get('status')=='STARTED','STARTED_REQUIRED')
 need(boundary.get('task_id')==task['task_id'] and boundary.get('claim_id')==record.get('claim_id')==task['claim_id'] and
      boundary.get('generation')==record.get('generation')==task['worker_generation'],'CLAIM_CHANGED')
 return record

def intent(state,boundary,task,identity):
 next_state=deepcopy(state);record=started(next_state,boundary,task)
 need(MARKER not in record,'REPLAY_FORBIDDEN')
 marker=dict(schema='typed_FT9_verifier_attempt_r4',state='INTENT_OCCUPIED',identity=deepcopy(identity),
             automatic_retry=False,refund=False,old_charge_released=False)
 need(len(encoded(marker))<=4096,'JSON_BOUND');record[MARKER]=marker
 return next_state,digest(marker)

def terminal(state,boundary,task,intent_sha256,outcome):
 next_state=deepcopy(state);record=started(next_state,boundary,task);prior=record.get(MARKER)
 need(type(prior) is dict and prior.get('state')=='INTENT_OCCUPIED' and digest(prior)==intent_sha256,'INTENT_CHANGED')
 need(type(outcome) is dict and outcome.get('state') in ('CANDIDATE_RETURNED','REFUSED','UNKNOWN') and len(encoded(outcome))<=4096,'TERMINAL_STATE')
 record[MARKER]=dict(prior,state=outcome['state'],outcome=deepcopy(outcome))
 return next_state

def output(raw,returncode,identity):
 need(type(returncode) is int and type(raw) is bytes and raw.endswith(b'\n') and len(raw)<=MAX_OUTPUT+1,'OUTPUT_FRAME')
 value=decode(raw[:-1],MAX_OUTPUT)
 if returncode==2:
  need(set(value)=={'schema','status','stage','predicate','exception_class','first_failure_preserved','raw_error_exported','execution_eligible','resource_qualification'} and
       value.get('stage') in ('SOURCE','INPUT','CONSUMER','OUTPUT') and
       type(value.get('predicate')) is str and re.fullmatch('[A-Za-z0-9_]{1,120}',value['predicate']) and
       value.get('exception_class') in ('ValueError','TypeError','UnicodeDecodeError','JSONDecodeError','FileNotFoundError','OSError','RuntimeError','OTHER') and
       value.get('first_failure_preserved') is True and
       value.get('schema')=='FT9_isolated_pure_verifier_failure_r2' and
       value.get('status')=='REFUSED_NO_WRITE_NO_RETRY' and value.get('execution_eligible') is False and
       value.get('resource_qualification') is False and value.get('raw_error_exported') is False,'OUTPUT_FRAME')
  return dict(state='REFUSED',child_failure=value,output_sha256=sha(raw),output_bytes=len(raw))
 base_keys={'schema','report','capsule_sha256','context','scope','archive_or_audit_authentication','loaded_runtime_proven','resource_qualification','execution_eligible','economic_admission'}
 exact_candidate=(set(value)==base_keys|{'exact_R4_projection'} and value.get('schema')=='typed_FT9_paired_native_candidate_exact_R4_v1')
 if exact_candidate:
  from .. import qf_ft9_exact_r4_adapter_r2 as exact_r4
  projection=value['exact_R4_projection'];exact_r4.validate_projection_record(projection)
  need(type(projection) is dict and projection.get('schema')=='exact_R4_explicit_cost_projection_v2' and
       projection.get('adapter_id')==exact_r4.ADAPTER_ID and projection.get('original_params_sha256')==exact_r4.digest(exact_r4.BASELINE) and
       projection.get('original_params_mutated') is False and projection.get('native_profile_observed') is False and
       projection.get('authority_or_resource_granted') is False,'OUTPUT_FRAME')
 need(returncode==0 and (set(value)==base_keys and value['schema']=='typed_FT9_paired_native_candidate_v2' or exact_candidate) and type(value['report']) is dict and
      value['scope']=='SUPPORTED_FIELD_ASSOCIATION_AND_V3_ARITHMETIC_ONLY' and
      all(value[k] is False for k in ('archive_or_audit_authentication','loaded_runtime_proven','resource_qualification','execution_eligible','economic_admission')),'OUTPUT_FRAME')
 need(value['context']==identity['context'] and value['capsule_sha256']==identity['capsule_sha256'],'OUTPUT_ASSOCIATION')
 return dict(state='CANDIDATE_RETURNED',candidate=value,output_sha256=sha(raw),output_bytes=len(raw))
