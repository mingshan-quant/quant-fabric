"""Source-bound loaded callsite facts; no runtime whole-Worker AST/compile."""
import builtins
import hashlib
import json
from pathlib import Path
import sys
import types
from . import code_fingerprint as fp

MANIFEST_SHA256='2f3c43ae9a8c7b840d6971ba40dea41bbab08ffbb3de97f591eab24d4b545292'
MANIFEST_BYTES=1034

def verify(worker):
 from qf_typed_migration_r2 import loaded
 from qf_typed_engine_r1.source import read_source
 loaded.module(sys.modules[__name__]);loaded.module(fp)
 raw=read_source(str(Path(__file__).parent/'WORKER_BUILD_FACTS.json'),MANIFEST_SHA256)
 if len(raw)!=MANIFEST_BYTES or hashlib.sha256(raw).hexdigest()!=MANIFEST_SHA256:
  raise ValueError('r19_native_cli:WORKER_BUILD_MANIFEST_SOURCE_PIN')
 fact=json.loads(raw)
 if fact['compiler']!=fp.compiler_identity():
  raise ValueError('r19_native_cli:WORKER_BUILD_COMPILER_IDENTITY')
 module=sys.modules[type(worker).__module__];fn=worker._run_structured_backtest
 if not(type(module) is types.ModuleType and type(fn) is types.MethodType and fn.__self__ is worker
  and fn.__func__ is vars(type(worker)).get('_run_structured_backtest')
  and fn.__func__.__globals__ is vars(module) and fn.__func__.__builtins__ is vars(builtins)
  and fn.__func__.__closure__ is None and fn.__func__.__defaults__==(None,)*fact['none_defaults_count']
  and fn.__func__.__kwdefaults__ is None and not hasattr(fn.__func__,'__wrapped__')
  and module.__file__==fact['physical_filename'] and worker._runtime_source_hash==fact['source_sha256']):
  raise ValueError('r19_native_cli:ACTUAL_WORKER_METHOD_BINDING')
 raw=read_source(module.__file__,fact['source_sha256'])
 if len(raw)!=fact['source_bytes'] or fp.code_fingerprint(fn.__func__.__code__)!=fact['method_code_sha256']:
  raise ValueError('r19_native_cli:ACTUAL_WORKER_METHOD_CODE')
 return True

def client_facts(worker,source_raw,expected_abi):
 # Original custody already holds one physical hash-checked Source snapshot.
 # Keep that snapshot bound while using build-only ApiClient code facts.
 verify(worker)
 from qf_typed_engine_r1.source import read_source
 raw=read_source(str(Path(__file__).parent/'WORKER_BUILD_FACTS.json'),MANIFEST_SHA256)
 fact=json.loads(raw)
 if not(type(source_raw) is bytes and len(source_raw)==fact['source_bytes']
  and hashlib.sha256(source_raw).hexdigest()==fact['source_sha256']
  and fact['client_source_sha256']==expected_abi
  and set(fact['client_methods'])=={'open','_request','post','get'}):
  raise ValueError('r19_native_cli:ORIGINAL_CLIENT_BUILD_FACTS')
 return fact['client_methods'],fp.code_fingerprint
