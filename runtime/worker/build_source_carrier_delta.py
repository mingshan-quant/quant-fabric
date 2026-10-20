"""Two-method forward delta over fixed actual189, never a runtime executor.

Old fixed selector stays source-only; its pin changes. Only its original claim
branch gains a bounded in-memory producer. No status/owner/fence task fields are
filled, no API/path/command selector, adoption or native page call is added.
"""
import ast
import hashlib
import json
from pathlib import Path

MODULE='qf_d_operational_source_carrier_v1'
ACTUAL189='6144cd6bb9dc38bff8e38b1e48e5862b149451a82b7192bde0d9b776bf26e8b3'
OLD_CARRIER='40b2c7082b44b709416386487cb8733ffc5dc03c3991622432d87f2b43aa8a56'

def splice(raw):
 tree=ast.parse(raw)
 classes=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker']
 if len(classes)!=1:raise ValueError('source_carrier:WORKER_CLASS_ABSENT')
 cls=classes[0];methods={n.name:n for n in cls.body if isinstance(n,ast.FunctionDef)}
 if not {'claim_task','execute_task'}<=set(methods):raise ValueError('source_carrier:METHODS_REQUIRED')
 if raw.count(OLD_CARRIER.encode())!=3 or raw.count(b'.capture_claim(')!=1:
  raise ValueError('source_carrier:ACTUAL_R6_SELECTOR_REQUIRED')
 for name,count in (('claim_task',1),('execute_task',2)):
  segment=ast.get_source_segment(raw.decode(),methods[name]).encode()
  if segment.count(OLD_CARRIER.encode())!=count:raise ValueError('source_carrier:PIN_CALLSITE')
 carrier=(Path(__file__).resolve().parent/(MODULE+'.py')).read_bytes();pin=hashlib.sha256(carrier).hexdigest()
 result=raw.replace(OLD_CARRIER.encode(),pin.encode())
 if result.replace(pin.encode(),OLD_CARRIER.encode())!=raw:raise ValueError('source_carrier:UNRELATED_BYTES_CHANGED')
 compile(result,'<unexecuted-forward-worker>','exec',dont_inherit=True)
 return result

def assemble(raw,expected_sha256):
 if expected_sha256!=ACTUAL189 or hashlib.sha256(raw).hexdigest()!=ACTUAL189:
  raise ValueError('source_carrier:ACTUAL189_PREIMAGE_REQUIRED')
 return splice(raw)

def caller(raw,expected_sha256,task_id):
 """Pure late binding to Main's actual newly composed source, not a future ID."""
 if hashlib.sha256(raw).hexdigest()!=expected_sha256:
  raise ValueError('source_carrier:CALLER_SOURCE_IDENTITY')
 carrier=(Path(__file__).resolve().parent/(MODULE+'.py')).read_bytes();pin=hashlib.sha256(carrier).hexdigest()
 if raw.count(pin.encode())!=3 or raw.count(b'.capture_claim(')!=1:
  raise ValueError('source_carrier:CALLER_FORWARD_COMPOSITION')
 tree=ast.parse(raw)
 versions=[n.value.value for n in tree.body if isinstance(n,ast.Assign)
  and isinstance(n.value,ast.Constant) and type(n.value.value) is str
  and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in n.targets)]
 if len(versions)!=1 or not versions[0].startswith('1.1.23.'):
  raise ValueError('source_carrier:CALLER_VERSION')
 if type(task_id) is not str or not task_id.startswith('qf-r10r2-D-source-diagnostic') or not 1<len(task_id)<=128 or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-' for c in task_id):
  raise ValueError('source_carrier:CALLER_TASK_ID')
 return {'task_id':task_id,'task_type':'system_observability','target_node':'local-01',
  'require_worker_version':versions[0],'priority':30,'params':{
   'D_operational_source_diagnostic':'original_finite_positive_config_v6_source_only_v1',
   'D_source_diagnostic_schema':'bounded_operational_source_carrier_v1',
   'worker_source_sha256':expected_sha256,'read_only':True,'no_model_call':True,
   'deploy_forbidden':True,'live_forbidden':True}}
