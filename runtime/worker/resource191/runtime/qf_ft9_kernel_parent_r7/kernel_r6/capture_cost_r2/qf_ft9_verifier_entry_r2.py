"""Dedicated isolated pure verifier entry; no application or signing imports.

Only fixed local source modules enter this fresh interpreter. Old parent
qf_native_execution_contract765ea remains untouched; no pyc or file overlay.
Actual source/Job/cwd/Python ownership must be qualified by the original parent.
"""
import base64,hashlib,importlib.abc,importlib.util,json,os,stat,sys
from pathlib import Path
PINS={'qf_research_cashflow': 'bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b', 'qf_native_cashflow_v2': 'bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603', 'qf_native_execution_contract': 'bb584ea7505a29cb6429768f7f41c285b841c94c9f97cc49beeee5d16cbd558b', 'qf_ft9_memory_export_r1': 'f70d98a5cf4bb6a6b3e932af1949a62235ee9034155f6de1ab73c9cd77d80ec0', 'qf_ft9_capsule_forward_r2': '906633aabf57594692ad9ef462c8a91831afb48139408312d0e912bf7723e72a', 'qf_ft9_exact_r4_adapter_r2': '9326b14beef8e6f6899646b4c76aa407130fbb36d4e3de4885841b16629a7dec'}
MAX_INPUT=12*1024*1024
MAX_OUTPUT=2*1024*1024
_STAGE="SOURCE"
PREDICATES=frozenset(['JSON_byte_bound', 'JSON_object', 'audit_execution_window', 'audit_time_required', 'base64_bound', 'capsule_byte_bound', 'capsule_file_identity', 'capsule_file_index', 'capsule_member_shape', 'capsule_member_size', 'capsule_source_schema', 'context_fields', 'cost_JSON_byte_bound', 'cost_JSON_object', 'duplicate_JSON_key', 'duplicate_capsule_member', 'exact_capsule_members', 'execution_window', 'expanded_capsule_bound', 'explicit_v3_contract', 'external_context_or_window_mismatch', 'finite_complete_trade_count', 'finite_trade_count', 'fresh_cost_namespace_required', 'input_byte_bound', 'isolated_no_site_no_bytecode_required', 'load_source_changed', 'no_arbitrary_arguments', 'nonfinite_JSON', 'nonfinite_input', 'offline_audit_shape', 'one_complete_strategy', 'original_offline_contract_binding', 'params_context_mismatch', 'request_fields', 'runtime_identity_fields', 'runtime_identity_mismatch', 'same_strategy_source', 'short_output_write', 'source_identity', 'source_open_changed', 'source_physical', 'source_read_changed', 'source_reparse', 'source_shape', 'stats_raw_byte_bound', 'terminal_source_changed'])

PREDICATES=PREDICATES|frozenset(['BASELINE', 'CONTROL', 'STRATEGY', 'DSL', 'NATIVE_PROFILE', 'EVIDENCE_REF', 'COST', 'DURATION', 'exact_R4_projection'])

def need(ok,code):
 if not ok:raise ValueError('ft9_verifier_entry:'+code)

def raw_source(name):
 path=Path(__file__).absolute().parent/(name+'.py')
 for part in (path,*path.parents):
  s=part.lstat();need(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'source_reparse')
 need(path.resolve(strict=True)==path,'source_physical')
 before=path.lstat();shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
 need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=128*1024,'source_shape')
 fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
 with os.fdopen(fd,'rb') as f:
  need(shape(os.fstat(f.fileno()))==shape(before),'source_open_changed');raw=f.read(128*1024+1)
  need(shape(os.fstat(f.fileno()))==shape(before),'source_read_changed')
 need(len(raw)==before.st_size and shape(path.lstat())==shape(before) and hashlib.sha256(raw).hexdigest()==PINS[name],'source_identity')
 return path,raw

class FixedSourceLoader(importlib.abc.Loader):
 def __init__(self,name,path,raw):self.name,self.path,self.raw=name,path,raw
 def create_module(self,spec):return None
 def exec_module(self,module):
  path,raw=raw_source(self.name);need(path==self.path and raw==self.raw,'load_source_changed')
  module.__file__=str(path)
  exec(compile(raw,str(path),'exec',dont_inherit=True),vars(module))

class FixedSourceFinder(importlib.abc.MetaPathFinder):
 def __init__(self,sources):self.sources=sources
 def find_spec(self,fullname,path=None,target=None):
  if fullname not in self.sources:return None
  file,raw=self.sources[fullname]
  return importlib.util.spec_from_loader(fullname,FixedSourceLoader(fullname,file,raw),origin=str(file))

def main():
 global _STAGE
 need(sys.flags.isolated==1 and sys.flags.no_site==1 and sys.dont_write_bytecode,'isolated_no_site_no_bytecode_required')
 need(len(sys.argv)==1,'no_arbitrary_arguments')
 need(not any(n in sys.modules for n in PINS),'fresh_cost_namespace_required')
 sources={name:raw_source(name) for name in PINS}
 sys.meta_path.insert(0,FixedSourceFinder(sources))
 import qf_ft9_capsule_forward_r2 as codec
 _STAGE='INPUT'
 request=sys.stdin.buffer.read(MAX_INPUT+1);need(0<len(request)<=MAX_INPUT,'input_byte_bound')
 value=json.loads(request,object_pairs_hook=codec.strict_object,parse_constant=lambda _:need(False,'nonfinite_input'))
 need(type(value) is dict and set(value)=={'capsule_b64','params','context','window'},'request_fields')
 need(type(value['capsule_b64']) is str and len(value['capsule_b64'])<=8*1024*1024,'base64_bound')
 raw=base64.b64decode(value['capsule_b64'],validate=True)
 _STAGE='CONSUMER'
 report=codec.recompute_paired(raw,value['params'],value['context'],value['window'])
 _STAGE='OUTPUT'
 output=codec.bounded_json(report,MAX_OUTPUT)
 for name,(path,before) in sources.items():need(raw_source(name)==(path,before),'terminal_source_changed')
 need(sys.stdout.buffer.write(output+b'\n')==len(output)+1,'short_output_write');sys.stdout.buffer.flush()

if __name__=='__main__':
 try:main()
 except Exception as exc:
  predicate='UNMAPPED'
  if isinstance(exc,ValueError) and len(exc.args)==1 and type(exc.args[0]) is str:
   for prefix in ('ft9_verifier_entry:','ft9_capsule_r2:','exact_R4:'):
    if exc.args[0].startswith(prefix) and exc.args[0][len(prefix):] in PREDICATES:
     predicate=exc.args[0][len(prefix):]
  kind=type(exc).__name__
  if kind not in ('ValueError','TypeError','UnicodeDecodeError','JSONDecodeError','FileNotFoundError','OSError','RuntimeError'):kind='OTHER'
  payload=dict(schema='FT9_isolated_pure_verifier_failure_r2',status='REFUSED_NO_WRITE_NO_RETRY',stage=_STAGE,predicate=predicate,exception_class=kind,first_failure_preserved=True,raw_error_exported=False,execution_eligible=False,resource_qualification=False)
  sys.stdout.write(json.dumps(payload,sort_keys=True,separators=(',',':'))+'\n')
  raise SystemExit(2)

