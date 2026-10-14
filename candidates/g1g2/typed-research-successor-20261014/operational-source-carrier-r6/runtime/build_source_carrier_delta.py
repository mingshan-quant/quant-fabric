"""Two-method forward delta over fixed actual188, never a runtime executor.

Old fixed selector stays source-only; its pin changes. Only its original claim
branch gains a bounded in-memory producer. No status/owner/fence task fields are
filled, no API/path/command selector, adoption or native page call is added.
"""
import ast
import hashlib
import json
from pathlib import Path

MODULE='qf_d_operational_source_carrier_v1'
ACTUAL188='afe14b5ff7225906de0e1c28bac50ce2282c268dc89091aef19eb32f95684dbd'
OLD_CARRIER='3a5dd6ba58b24181cf66834c08d5a468a607134d031d258f62468e850745f4a2'

def splice(raw):
 tree=ast.parse(raw)
 classes=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker']
 if len(classes)!=1:raise ValueError('source_carrier:WORKER_CLASS_ABSENT')
 cls=classes[0];methods={n.name:n for n in cls.body if isinstance(n,ast.FunctionDef)}
 if not {'claim_task','execute_task'}<=set(methods):raise ValueError('source_carrier:METHODS_REQUIRED')
 if b'.capture_claim(' in raw:raise ValueError('source_carrier:ALREADY_CAPTURED')
 # Exact original response handling, not an inferred field whitelist.
 claim=methods['claim_task'];branches=[n for n in ast.walk(claim) if isinstance(n,ast.If)
  and ast.unparse(n.test)=="resp.get('status') == 'claimed'"]
 if len(branches)!=1:raise ValueError('source_carrier:ORIGINAL_CLAIM_BRANCH')
 branch=branches[0];writes=[n for n in branch.body if isinstance(n,ast.Expr)
  and ast.unparse(n.value)=="self._write_active_task_state(task, 'CLAIMED')"]
 returns=[n for n in branch.body if isinstance(n,ast.Return) and ast.unparse(n.value)=='task']
 if len(writes)!=1 or len(returns)!=1 or writes[0].end_lineno+1!=returns[0].lineno:
  raise ValueError('source_carrier:EXACT_RETURN_ANCHOR')
 # Existing R4 pins must occur twice and only inside execute_task.
 execute=ast.get_source_segment(raw.decode(),methods['execute_task']).encode()
 if raw.count(OLD_CARRIER.encode())!=2 or execute.count(OLD_CARRIER.encode())!=2:
  raise ValueError('source_carrier:ORIGINAL_SELECTOR_PINS')
 literals=[n for n in ast.walk(methods['execute_task']) if isinstance(n,ast.Call)
  and ast.unparse(n.func)=='_d_source_only.run']
 if len(literals)!=1 or ast.unparse(literals[0].args[0])!='self' or ast.unparse(literals[0].args[1])!='task':
  raise ValueError('source_carrier:FIXED_DISPATCH_REQUIRED')
 carrier=(Path(__file__).resolve().parent/(MODULE+'.py')).read_bytes();pin=hashlib.sha256(carrier).hexdigest()
 lines=raw.splitlines(keepends=True);anchor=writes[0].end_lineno
 line=lines[anchor-1];indent=line[:len(line)-len(line.lstrip())];nl=b'\r\n' if line.endswith(b'\r\n') else b'\n'
 insertion=nl.join(indent+x for x in (
  b'if (str(task.get("task_type", "")).lower().replace("-", "_") in {"system_observability", "worker_system_observability"}',
  b'        and isinstance(task.get("params"), dict)',
  b'        and "D_operational_source_diagnostic" in task["params"]):',
  b'    with self._research_d_state_lock:',
  b'        if getattr(self, "_research_d_io", None) is not None:',
  b'            return task',
  b'        self._write_active_task_state(task, "CLAIMED")',
  b'        import qf_d_operational_source_carrier_v1 as _d_source_claim_only',
  b'        _d_source_claim_only.capture_claim(self, task, resp, "'+pin.encode()+b'")',
  b'        return task'))+nl
 writer_line=writes[0].lineno-1
 early_old=b'{"failure_reason": "D_SOURCE_DIAGNOSTIC_CUSTODY", "engine_started": False, "admission_issued": False, "automatic_retry": False, "raw_error_exported": False}'
 early_new=b'{"schema": "bounded_operational_source_carrier_v1", "stage": "CUSTODY", "predicate": "CUSTODY", "failure_reason": "D_SOURCE_DIAGNOSTIC_CUSTODY", "first_failure_preserved": True, "source_probe": None, "D_initialization_effect_attempted": False, "engine_started": False, "admission_issued": False, "automatic_retry": False, "raw_error_exported": False}'
 if execute.count(early_old)!=1 or raw.count(early_old)!=1:
  raise ValueError('source_carrier:ORIGINAL_COLD_PARENT_RESULT')
 result=(b''.join(lines[:writer_line])+insertion+b''.join(lines[writer_line:])).replace(OLD_CARRIER.encode(),pin.encode()).replace(early_old,early_new,1)
 if result.replace(insertion,b'',1).replace(pin.encode(),OLD_CARRIER.encode()).replace(early_new,early_old,1)!=raw:
  raise ValueError('source_carrier:UNRELATED_BYTES_CHANGED')
 compile(result,'<unexecuted-forward-worker>','exec',dont_inherit=True)
 return result

def assemble(raw,expected_sha256):
 if expected_sha256!=ACTUAL188 or hashlib.sha256(raw).hexdigest()!=ACTUAL188:
  raise ValueError('source_carrier:ACTUAL188_PREIMAGE_REQUIRED')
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
