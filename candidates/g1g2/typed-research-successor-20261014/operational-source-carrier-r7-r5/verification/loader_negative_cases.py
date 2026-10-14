"""Finite loader/audit seams, synthetic bytes; no source qualification claim."""
import hashlib, importlib, json, os, sys, tempfile
from pathlib import Path
from types import ModuleType
HERE=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'runtime'))
import qf_d_operational_source_carrier_v1 as c
cases=[]
def ok(name):cases.append(name)
def main():
 c.install_audit()
 name='qf_d_finite_positive_operational_config_v6'
 original=dict(c.SOURCE_IMPORT_PINS)
 originalmeta=tuple(sys.meta_path)
 with tempfile.TemporaryDirectory() as tmp:
  package=Path(tmp).resolve();path=package/(name+'.py')
  # Keep the exact carrier source in this fixture's permitted package root.
  # Runtime qualification now reads its class declarations under the audit.
  original_carrier_source=Path(c.__file__);copy=package/original_carrier_source.name
  copy.write_bytes(original_carrier_source.read_bytes());c.__file__=str(copy)
  def attempt(raw,pin=None):
   c._audit.state=None;sys.modules.pop(name,None);path.write_bytes(raw)
   c.SOURCE_IMPORT_PINS={name:pin or hashlib.sha256(raw).hexdigest()}
   c._audit.state={'roots':(package,Path(sys.base_prefix).resolve()),'files':set(),'bytes':0}
   try:return c.import_fixed_sources(package)
   finally:c._audit.state=None;assert tuple(sys.meta_path)==originalmeta
  try:attempt(b'VALUE=1\n','0'*64)
  except c.Refused as e:assert e.code=='SOURCE_FILE'
  else:raise AssertionError('wrong pin accepted')
  ok('wrong_source_pin_refused_before_body')
  raw=b'VALUE=2\n';m=attempt(raw);assert m.VALUE==2 and m.__cached__ is None
  ok('exact_source_original_module_namespace_no_cache')
  try:attempt(b'import qf_unlisted_module\n')
  except c.Refused as e:assert e.code=='IMPORT_GRAPH'
  else:raise AssertionError('unlisted graph accepted')
  ok('unlisted_package_import_refused')
  try:attempt(b'open(__file__+".effect", "w").write("x")\n')
  except c.Refused as e:assert e.code=='EFFECT_FORBIDDEN' and e.context['event']=='OPEN_WRITE' and e.context['path_class']=='PACKAGE_OTHER'
  else:raise AssertionError('package body effect accepted')
  assert not path.with_suffix('.py.effect').exists()
  ok('pinned_body_still_subject_to_no_write_audit')
  c._audit.state=None;sys.modules.pop(name,None);path.unlink();target=package/'same.py';target.write_bytes(raw);path.symlink_to(target)
  c.SOURCE_IMPORT_PINS={name:hashlib.sha256(raw).hexdigest()}
  c._audit.state={'roots':(package,Path(sys.base_prefix).resolve()),'files':set(),'bytes':0}
  try:c.import_fixed_sources(package)
  except c.Refused as e:assert e.code in ('SOURCE_FILE','SOURCE_BOUND')
  else:raise AssertionError('alias source accepted')
  finally:c._audit.state=None;path.unlink();assert tuple(sys.meta_path)==originalmeta
  ok('source_alias_refused')
  state={'roots':(package,Path(sys.base_prefix).resolve()),'files':set(),'bytes':0}
  events=[('socket.connect',('PRIVATE_PLACEHOLDER',),'NETWORK'),('subprocess.Popen',('PRIVATE_PLACEHOLDER',),'PROCESS'),
   ('sqlite3.connect',('PRIVATE_PLACEHOLDER',),'DATABASE'),('ctypes.dlopen',('PRIVATE_PLACEHOLDER',),'NATIVE_LOAD'),
   ('ctypes.call_function',(1,()),'NATIVE_CALL'),('os.rename',(str(package/'PRIVATE_PLACEHOLDER'),str(package/'other')),'NAMESPACE_MUTATION')]
  for event,args,expected in events:
   c._audit.state=state
   try:c.audit(event,args)
   except c.Refused as e:
    assert e.code=='EFFECT_FORBIDDEN' and e.context['event']==expected
    assert 'PRIVATE_PLACEHOLDER' not in json.dumps(e.context) and e.context['raw_arguments_exported'] is False
   else:raise AssertionError(event)
   finally:c._audit.state=None
   ok('guard_retained_'+expected)
  assert c.safe_audit_context(c.Refused('EFFECT_FORBIDDEN',{'error':'secret'})) is None
  ok('arbitrary_refusal_context_not_exported')
  assert c.safe_audit_context(c.Refused('EFFECT_FORBIDDEN',{'schema':'bounded_source_audit_refusal_v1','event':'UNLISTED','path_class':'OTHER','raw_arguments_exported':False})) is None
  ok('unknown_event_not_guessed_or_exported')
  # qualifiy carrier itself refuses tampered fixed graph, including warm loads.
  c.SOURCE_IMPORT_PINS={};pin=hashlib.sha256(Path(c.__file__).read_bytes()).hexdigest()
  try:c.qualify(c,pin)
  except c.Refused as e:assert e.code=='IMPORT_IDENTITY'
  else:raise AssertionError('mutable graph accepted')
  ok('fixed_graph_mutation_refused')
 c.SOURCE_IMPORT_PINS=original;sys.modules.pop(name,None)
 assert tuple(sys.meta_path)==originalmeta
 print(json.dumps({'schema':'fixed_source_loader_negative_cases_r7','tests':len(cases),'cases':cases,'fixture':'synthetic module sources and loader-only graph seam; full graph elsewhere','Windows':False,'production':False},indent=2))
if __name__=='__main__':main()
