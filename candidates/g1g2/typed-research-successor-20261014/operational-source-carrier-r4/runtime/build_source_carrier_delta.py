"""Insert a single fixed selector after the original normalized_type assignment.

No other Worker bytes change; no arbitrary module/command API is introduced.
Main applies to its actual187/188 preparation bytes with exact preimage SHA.
"""
import ast
import hashlib
from pathlib import Path

MODULE='qf_d_operational_source_carrier_v1'
def assemble(raw,expected_sha256):
 if hashlib.sha256(raw).hexdigest()!=expected_sha256:raise ValueError('source_carrier:PREIMAGE_CHANGED')
 if MODULE.encode() in raw:raise ValueError('source_carrier:ALREADY_INSERTED')
 tree=ast.parse(raw)
 cls=next((n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='LocalWorker'),None)
 if cls is None:raise ValueError('source_carrier:WORKER_CLASS_ABSENT')
 fns=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='execute_task']
 if len(fns)!=1:raise ValueError('source_carrier:EXACT_DISPATCH_REQUIRED')
 anchors=[n for n in ast.walk(fns[0]) if isinstance(n,ast.Assign)
  and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='normalized_type'
  and ast.unparse(n.value)=="str(task_type).lower().replace('-', '_')"]
 if len(anchors)!=1 or anchors[0].lineno!=anchors[0].end_lineno:raise ValueError('source_carrier:EXACT_ANCHOR_REQUIRED')
 before=[n for n in fns[0].body if isinstance(n,ast.Assign) and len(n.targets)==1
  and ast.unparse(n.targets[0])=="self.config['current_task']" and ast.unparse(n.value)=='task_id']
 if len(before)!=1 or before[0].lineno!=before[0].end_lineno or before[0].lineno>=anchors[0].lineno:
  raise ValueError('source_carrier:PRE_PARENT_ANCHOR_REQUIRED')
 lines=raw.splitlines(keepends=True);offset=anchors[0].lineno
 line=lines[offset-1];indent=line[:len(line)-len(line.lstrip())];nl=b'\r\n' if line.endswith(b'\r\n') else b'\n'
 carrier=(Path(__file__).resolve().parent/(MODULE+'.py')).read_bytes()
 pin=hashlib.sha256(carrier).hexdigest()
 insertion=nl.join(indent+x for x in (
  b'if (normalized_type in {"worker_system_observability", "system_observability"}',
  b'        and "D_operational_source_diagnostic" in params):',
  b'    import qf_d_operational_source_carrier_v1 as _d_source_only',
  b'    with open(_d_source_only.__file__, "rb") as _d_source_file:',
  b'        _d_source_raw = _d_source_file.read(262145)',
  b'    _d_source_codes = compile(_d_source_raw, str(Path(_d_source_only.__file__)), "exec", dont_inherit=True)',
  b'    if (len(_d_source_raw) > 262144 or __import__("hashlib").sha256(_d_source_raw).hexdigest() != "'+pin.encode()+b'"',
  b'            or _d_source_only.run.__globals__ is not vars(_d_source_only)',
  b'            or _d_source_only.run.__code__ != next((c for c in _d_source_codes.co_consts if getattr(c, "co_name", None) == "run"), None)):',
  b'        return {"status": "failed", "summary": "D_source_carrier_loaded_source_held", "details": {"failure_reason": "D_SOURCE_DIAGNOSTIC_LOADED_SOURCE", "engine_started": False, "admission_issued": False, "automatic_retry": False, "raw_error_exported": False}, "evidence_count": 0}',
  b'    return _d_source_only.run(self, task, "'+pin.encode()+b'")'))+nl
 parent_offset=before[0].lineno-1
 parent_line=lines[parent_offset];parent_indent=parent_line[:len(parent_line)-len(parent_line.lstrip())]
 parent_guard=nl.join(parent_indent+x for x in (
  b'if (str(task_type).lower().replace("-", "_") in {"worker_system_observability", "system_observability"}',
  b'        and isinstance(params, dict) and "D_operational_source_diagnostic" in params',
  b'        and getattr(self, "_research_d_io", None) is not None):',
  b'    return {"status": "failed", "summary": "D_source_carrier_unadopted_parent_required", "details": {"failure_reason": "D_SOURCE_DIAGNOSTIC_CUSTODY", "engine_started": False, "admission_issued": False, "automatic_retry": False, "raw_error_exported": False}, "evidence_count": 0}'))+nl
 result=b''.join(lines[:parent_offset])+parent_guard+b''.join(lines[parent_offset:offset])+insertion+b''.join(lines[offset:])
 if result.replace(insertion,b'',1).replace(parent_guard,b'',1)!=raw:raise ValueError('source_carrier:UNRELATED_BYTES_CHANGED')
 compile(result,'<unexecuted-fixed-worker>','exec',dont_inherit=True)
 return result
