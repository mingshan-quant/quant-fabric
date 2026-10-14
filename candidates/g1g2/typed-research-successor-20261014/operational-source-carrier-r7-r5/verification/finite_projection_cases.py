import hashlib,json,sys,types
from pathlib import Path
HERE=Path(__file__).resolve().parents[1];sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'runtime'))
import qf_d_operational_source_carrier_v1 as c
cases=[]
def main():
 pin=hashlib.sha256(Path(c.__file__).read_bytes()).hexdigest();cls=c.Refused
 def foreign(self,name):
  if name=='code':return 'INERT_UNLISTED_CODE_MARKER'
  if name=='context':return {'schema':'bounded_source_audit_refusal_v1','raw_arguments_exported':False,'event':'INERT_PRIVATE_EVENT'}
  return object.__getattribute__(self,name)
 cls.__getattribute__=foreign
 try:
  try:c.qualify(c,pin)
  except c.Refused:pass
  else:raise AssertionError('Refused class added dispatch accepted')
  result=c.run(types.SimpleNamespace(),{},pin)
  assert result['details']['predicate']=='SELECTOR' and result['details']['audit_refusal'] is None
  assert 'INERT_' not in json.dumps(result)
 finally:del cls.__getattribute__
 cases.extend(['Refused_extra_dispatch_refused_by_source_qualification','outlet_reads_original_fields_without_added_getattribute','arbitrary_context_not_exported'])
 original=cls.__init__;codes=c.CODES
 def fake_init(self,code,context=None):
  self.code='INERT_UNLISTED_CODE_MARKER';self.context=None;ValueError.__init__(self,'inert')
 cls.__init__=fake_init;c.CODES=codes|{'INERT_UNLISTED_CODE_MARKER'}
 try:
  result=c.run(types.SimpleNamespace(),{},pin)
  assert result['details']['predicate']=='UNMAPPED' and result['details']['failure_reason']=='D_SOURCE_DIAGNOSTIC_UNMAPPED'
  assert 'INERT_' not in json.dumps(result)
 finally:cls.__init__=original;c.CODES=codes
 cases.append('immutable_outlet_enumeration_clamps_even_mutated_module_codes')
 old_events=c.AUDIT_EVENTS;old_paths=c.PATH_CLASSES;old_graph=c.SOURCE_IMPORT_PINS
 def fake_context_init(self,code,context=None):
  self.code=code;self.context={'schema':'bounded_source_audit_refusal_v1','event':'INERT_PRIVATE_EVENT',
   'path_class':'INERT_PRIVATE_CLASS','source_member_ordinal':None,'source_sha256':None,'raw_arguments_exported':False}
  ValueError.__init__(self,code)
 cls.__init__=fake_context_init;c.AUDIT_EVENTS=old_events|{'INERT_PRIVATE_EVENT'};c.PATH_CLASSES=old_paths|{'INERT_PRIVATE_CLASS'}
 try:
  result=c.run(types.SimpleNamespace(),{},pin)
  assert result['details']['audit_refusal'] is None and 'INERT_PRIVATE' not in json.dumps(result)
 finally:cls.__init__=original;c.AUDIT_EVENTS=old_events;c.PATH_CLASSES=old_paths
 cases.append('immutable_event_and_path_enumerations_reject_mutated_globals')
 c.qualify(c,pin)
 print(json.dumps({'schema':'source_carrier_finite_projection_cases_r7_r4','tests':len(cases),'cases':cases,'raw_error_exported':False,'native':False,'production':False},indent=2))
if __name__=='__main__':main()
