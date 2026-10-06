"""Actual fixed stdlib eight-role imports only. Never run receiver/Git/services.
Explicit synthetic namespace; four child and parent use one physical source.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
sys.path.insert(0,str(Path(__file__).parent/'candidate'))
import trusted_parent as p
R3=Path(os.environ.get('QF_STATE_R3_SOURCE','/workspace/runtime-state-consumer-r3-20261006/candidate'))
R4=Path(os.environ.get('QF_STATE_R4_SOURCE','/workspace/runtime-state-feedback-r4-20261006/candidate'))
SOURCES={name: (R4/name if name in ('state_feedback.py','readonly_sources.py') else
               Path(os.environ.get('QF_VISIBILITY_R2_SOURCE','/workspace/runtime-visibility-r2-20261006/candidate'))/name if name=='runtime_visibility.py' else R3/name)
         for name in p.ORDER}
PINS={'runtime_visibility.py':'11d9cabc392909213571e64093936c7b1c9d1060fb364a02960577678d2be99a',
 'canonical_headers.py':'d2e1d26eff84c1bb24250011acf7db8f1105778c1fae4e6f3b1619e9536f21b2',
 'readonly_sources.py':'4b8c203b503cc82d4d6f215459f65313512d260f5c995125849b4ff3a6f4abe4',
 'state_consumer.py':'a75149b95110dc2315d48d15691ac60f1f406b346f62089ee1b2d9bd2921b4a1',
 'reader_process.py':'c5c9248699e563b5ef85abe1e2599b33968545c286d41736b1d6aae6690bd967',
 'state_feedback.py':'a629637b14112fd2e95189a8cb13d8655014a88394773a857a72b85b0784824b',
 'state_gateway.py':'6c8418cdbf2cfeb2312786466f3d67846218b222e6f273ae4ba5824abb4e8ad8',
 'hub_github_delivery.py':'4f61277e2ae61a7b3744c878d951824c1dc88021937595a1d8af04a55d192149'}
class ParentTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.roles=set(p.ORDER)
  for name,source in SOURCES.items():
   body=source.read_bytes();self.assertEqual(p.sha(body),PINS[name]);target=self.root/p.PATHS[name]
   target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(body)
  doc={'schema':'quant-fabric/state-parent-release/1','root':str(self.root),
       'parent_modules':{n:{'path':p.PATHS[n],'sha256':PINS[n]} for n in p.ORDER},
       'child_modules':{n:PINS[n] for n in p.CHILD},'launch_contract':{'status':'HELD_MISSING_ACTUAL_OS_SOURCE_PARENT_PIN'}}
  self.release=self.root/p.PREFIX/'release.json';raw=json.dumps(doc).encode();self.release.write_bytes(raw);self.pin=p.sha(raw)
  self.bound=p.BoundParent(self.root,self.release,self.pin);self.addCleanup(self.bound.close)
 def test_actual_eight_imports_bound_shared_child_identity(self):
  receiver=self.bound.load();witness=self.bound.assert_intact()
  self.assertIs(receiver,sys.modules['hub_github_delivery']);self.assertEqual(set(witness['modules']),set(p.ORDER))
  self.assertIs(self.bound.modules['state_gateway.py'].reader_process,self.bound.modules['reader_process.py'])
  self.assertIs(self.bound.modules['state_feedback.py'].consumer,self.bound.modules['state_consumer.py'])
 def test_last_role_drift_fails_before_any_role_exec(self):
  (self.root/p.PATHS['hub_github_delivery.py']).write_bytes(b'raise AssertionError("must not execute")')
  with self.assertRaisesRegex(ValueError,'PARENT_DISK_PIN_DRIFT'):self.bound.load()
  self.assertFalse(any(n[:-3] in sys.modules for n in p.ORDER))
 def test_cached_foreign_same_path_same_bytes_not_used(self):
  name='state_gateway';foreign=types.ModuleType(name);foreign.__file__=str(self.root/p.PATHS[name+'.py']);sys.modules[name]=foreign
  try:
   with self.assertRaisesRegex(ValueError,'FOREIGN_CACHED'):self.bound.load()
   self.assertIs(sys.modules[name],foreign)
  finally:sys.modules.pop(name,None)
 def test_loaded_function_code_replacement_rejected(self):
  self.bound.load();fn=self.bound.modules['state_gateway.py'].handle;old=fn.__code__
  try:
   # Same co_filename/module/export object; actual code object still must bind.
   fn.__code__=old.replace(co_consts=old.co_consts+(None,))
   with self.assertRaisesRegex(ValueError,'PARENT_CODE_OBJECT_REPLACED'):self.bound.assert_intact()
  finally:fn.__code__=old
 def test_loaded_module_path_swap_rejected(self):
  self.bound.load();self.bound.modules['state_gateway.py'].__file__='/synthetic/shadow/state_gateway.py'
  with self.assertRaisesRegex(ValueError,'ACTUAL_PARENT_PATH'):self.bound.assert_intact()
 def test_extra_reader_source_not_imported(self):
  (self.root/p.PREFIX/'reader/unowned.py').write_bytes(b'raise AssertionError')
  with self.assertRaisesRegex(ValueError,'CHILD_DIRECTORY_NOT_CLOSED'):p.BoundParent(self.root,self.release,self.pin)
 def test_actual_disk_drift_after_import_held(self):
  self.bound.load();(self.root/p.PATHS['state_gateway.py']).write_bytes(b'# changed')
  with self.assertRaisesRegex(ValueError,'PARENT_SOURCE_CHANGED'):self.bound.assert_intact()
class AliasTests(ParentTests):
 def test_transitive_module_rebinding_held(self):
  self.bound.load();self.bound.modules['state_gateway.py'].reader_process=types.ModuleType('synthetic_shadow')
  with self.assertRaisesRegex(ValueError,'TRANSITIVE_IMPORT_OBJECT_REPLACED'):self.bound.assert_intact()

if __name__=='__main__':unittest.main()
