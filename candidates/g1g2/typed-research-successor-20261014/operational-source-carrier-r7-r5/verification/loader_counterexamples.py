"""Isolated source Loader cases; synthetic names/bytes never onsite189 facts."""
import hashlib, importlib, json, os, subprocess, sys, tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
CHILD=r'''
import hashlib,importlib,json,os,sys,tempfile
from pathlib import Path
from types import ModuleType
case=sys.argv[1]
# Import the exact carrier before entering its claimed-thread audit, as Worker
# does. Original parent/module cache effects are not certified by this test.
sys.path.insert(0,sys.argv[2]);import qf_d_operational_source_carrier_v1 as carrier
sys.dont_write_bytecode=False
with tempfile.TemporaryDirectory() as tmp:
 package=Path(tmp).resolve();sys.path.insert(0,str(package))
 source_carrier=Path(carrier.__file__);copy=package/source_carrier.name
 copy.write_bytes(source_carrier.read_bytes());carrier.__file__=str(copy)
 raw=b'VALUE = 17\n'
 name='qf_loader_cache_fixture';source=package/(name+'.py');source.write_bytes(raw)
 if case=='fixed':carrier.SOURCE_IMPORT_PINS={name:hashlib.sha256(raw).hexdigest()}
 carrier.install_audit();state={'roots':(package,Path(sys.base_prefix).resolve()),'files':set(),'bytes':0}
 carrier._audit.state=state
 finder=None
 before=tuple(sys.meta_path)
 try:
  if case=='fixed':finder=carrier.FixedSourceFinder(package);sys.meta_path.insert(0,finder)
  if case=='native':
   # Separate no-cache setting isolates native initialization from stdlib cache
   # writes. It is a fixture isolation knob, never the proposed runtime repair.
   sys.dont_write_bytecode=True
   assert 'ctypes' not in sys.modules
   importlib.import_module('ctypes')
   raise AssertionError('cold native library load was allowed')
  module=importlib.import_module(name)
  result={'case':case,'status':'LOADED','value':module.VALUE,'cached':module.__cached__,
   'same_CodeType':compile(raw,str(source),'exec').co_consts==compile(raw,module.__file__,'exec').co_consts}
 except carrier.Refused as error:
  result={'case':case,'status':'REFUSED','predicate':error.code,'audit_refusal':error.context}
 finally:
  carrier._audit.state=None
  if finder is not None:sys.meta_path.remove(finder)
  assert tuple(sys.meta_path)==before
 result.update(cache_created=(package/'__pycache__').exists(),bytecode_setting_unchanged=(sys.dont_write_bytecode is (case=='native')))
 print(json.dumps(result,sort_keys=True))
'''
def main():
 results=[]
 for case in ('original','fixed','native'):
  r=subprocess.run([sys.executable,'-B','-c',CHILD,case,str(HERE/'runtime')],text=True,capture_output=True,timeout=15)
  if r.returncode:raise AssertionError((case,r.returncode,r.stderr))
  results.append(json.loads(r.stdout))
 original,fixed,native=results
 assert original['status']=='REFUSED' and original['audit_refusal']['event']=='MKDIR' and original['audit_refusal']['path_class']=='PACKAGE_CACHE' and not original['cache_created']
 assert fixed['status']=='LOADED' and fixed['value']==17 and fixed['cached'] is None and not fixed['cache_created'] and fixed['same_CodeType']
 assert native['status']=='REFUSED' and native['audit_refusal']['event']=='NATIVE_LOAD'
 assert all(x['bytecode_setting_unchanged'] for x in results)
 print(json.dumps({'schema':'isolated_fixed_source_loader_cases_r7','cases':results,'actual189_cause_proven':False,'Windows_executed':False,'Provider_calls':0},indent=2))
if __name__=='__main__':main()
