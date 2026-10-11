from pathlib import Path
import ast,hashlib,json,sys,unittest,types,shutil
B=Path(__file__).resolve().parents[2];HERE=Path(__file__).resolve().parent
closure=json.loads((B/'metadata/d-claimed-shared-preserving-r2/INSTALL_CLOSURE.json').read_bytes())
LIB=HERE/'install'
LIB.mkdir(exist_ok=True)
for row in closure['members']:
 if row['source'] is None:continue
 raw=(B/row['source']).read_bytes();assert len(raw)==row['size_bytes'] and hashlib.sha256(raw).hexdigest()==row['sha256']
 p=LIB/row['install_path'];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
sys.dont_write_bytecode=True
sys.path[:0]=[str(LIB),str(B/'candidate/tests'),str(B/'verification/d-ft2026-8-source-window-fixture-supplement-r1/candidate/tests'),str(B/'candidate/worker'),str(B/'candidate/runtime')]
import qf_d_ft2026_8_unadopted_preflight_v3 as pre
from unittest.mock import patch
from types import SimpleNamespace
import test_engine_consumer_pin_composition as engine
# Actual old cost/core bodies and hashes; outer qualification remains explicit doubles.
class Consumers(engine.EngineConsumerPinComposition):
 def setUp(self):
  super().setUp()
  for name in ('qf_process_scope.py','qf_freqtrade_candidate_health.py'):
   self.write(name,(LIB/name).read_bytes())
  self.process=engine.load('qf_process_scope',self.package/'qf_process_scope.py')
  self.health=engine.load('qf_freqtrade_candidate_health',self.package/'qf_freqtrade_candidate_health.py')
  self.old_consumer('cost_consumer');self.old_consumer('core_maintenance')
 def test_original_cost_prepare_keeps_original_helpers(self):
  plan=self.prepare();self.assertEqual(self.cost.TREE_PINS,engine.OLD)
  for name,pin in engine.OLD.items():self.assertEqual(plan['route']['launch_checks'][str(self.package/name)],pin)
 def test_original_core_recheck_keeps_original_helpers(self):
  self.assertIsNone(self.core._recheck(self.core_plan(),self.worker))
 def test_rejected_minimal_health_still_refused_by_cost(self):
  row=next(r for r in json.loads((B/'metadata/d-ft2026-8-absence-preflight-r1/INSTALL_CLOSURE.json').read_bytes())['members'] if r['install_path']=='qf_freqtrade_candidate_health.py')
  self.write(row['install_path'],(B/row['source']).read_bytes());self.refresh_manifest()
  with self.assertRaisesRegex(self.cost.CostSourceError,'producer_provider_pin'):self.prepare()
 def test_rejected_minimal_process_still_refused_by_core(self):
  row=next(r for r in json.loads((B/'metadata/d-ft2026-8-absence-preflight-r1/INSTALL_CLOSURE.json').read_bytes())['members'] if r['install_path']=='qf_process_scope.py')
  self.write(row['install_path'],(B/row['source']).read_bytes());self.refresh_manifest()
  with self.assertRaisesRegex(self.core.CoreMaintenanceError,'tree_provider_changed'):self.core._recheck(self.core_plan(),self.worker)

class Shared(unittest.TestCase):
 def binding(self):return {'package':{'release_dir':str(LIB)},'pins':dict(pre.SHARED_PINS)}
 def test_real_shared_sources_and_no_replacement(self):
  pre.shared_sources(self.binding())
  rows={r['install_path']:r for r in closure['members']}
  for name,pin in pre.SHARED_PINS.items():self.assertEqual(rows[name]['sha256'],pin);self.assertEqual(rows[name]['action'],'PRESERVE_EXACT_MAIN180_SHARED_MEMBER')
  self.assertNotIn('qf_d_current_relevant_compute.py',rows)
 def test_original_no_registry_is_unknown_not_zero(self):
  worker=SimpleNamespace(_runtime_instance_id='gen',_runtime_source_hash='1'*64)
  value=pre.compute.collect(worker);self.assertEqual(value['status'],'UNKNOWN');self.assertIsNone(value['active_compute_processes']);self.assertFalse(value['relevant_PID_interval_complete'])
 def test_source_module_alias_rejects(self):
  with patch.dict(sys.modules,{'qf_process_scope':types.ModuleType('qf_process_scope')}):
   with self.assertRaisesRegex(ValueError,'source_module_required'):pre.shared_sources(self.binding())
 def test_actual_process_class_replacement_rejects(self):
  with patch.object(pre.original_health,'ProcessScope',object):
   with self.assertRaisesRegex(ValueError,'process_class_alias'):pre.shared_sources(self.binding())
 def test_actual_process_method_replacement_rejects(self):
  with patch.object(pre.original_process.ProcessScope,'launch',lambda *a,**k:None):
   with self.assertRaisesRegex(ValueError,'process_class_body'):pre.shared_sources(self.binding())
 def test_wrong_shared_manifest_pin_rejects(self):
  b=self.binding();b['pins']['qf_process_scope.py']='f'*64
  with self.assertRaisesRegex(ValueError,'shared_path_or_pin'):pre.shared_sources(b)
 def test_native_page_uses_original_bounded_interface(self):
  import qf_d_project_native_pages_absence as pages
  sha=hashlib.sha256(Path(pages.__file__).read_bytes()).hexdigest();seen=[]
  def boundary(argv,**kw):
   seen.append((argv,kw));return {'returncode':0,'tree_exit_confirmed':True,'timeout':False,'_stdout_full':json.dumps({'producer_source_sha256':sha,'page':{'readonly':True}})}
  with patch.object(pre.original_health,'bounded_process',boundary),patch.dict(__import__('os').environ,{'SystemRoot':r'C:\Windows'}):
   value=pages.NativePages(r'D:\plain-temp').call('head')
  self.assertTrue(value['readonly']);self.assertEqual(len(seen),1)
  argv,kw=seen[0];self.assertEqual(argv[1:3],['-I','-B']);self.assertEqual(kw['timeout'],8);self.assertTrue(kw['require_tree_exit']);self.assertNotIn('before_launch',kw)
 def test_native_unknown_tree_exit_still_refused(self):
  import qf_d_project_native_pages_absence as pages
  with patch.object(pre.original_health,'bounded_process',return_value={'returncode':0,'tree_exit_confirmed':False,'timeout':False}),patch.dict(__import__('os').environ,{'SystemRoot':r'C:\Windows'}):
   with self.assertRaisesRegex(ValueError,'native_page_child_unproven'):pages.NativePages(r'D:\plain-temp').call('head')

import test_D_ft2026_8_absence_preflight as oldpretest
oldpretest.pre=pre
class Full(oldpretest.PreflightV2):
 def setUp(self):
  super().setUp()
  manifest=pre.boot.strict_json((self.release/'worker_release_manifest.json').read_bytes())
  for module in (pre.original_health,pre.original_process):
   name=Path(module.__file__).name;raw=Path(module.__file__).read_bytes()
   (self.release/name).write_bytes(raw)
   manifest['files']=[r for r in manifest['files'] if r['path']!=name]
   manifest['files'].append({'path':name,'size_bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
   self.binding['pins'][name]=hashlib.sha256(raw).hexdigest()
   bindingpatch=patch.object(module,'__file__',str(self.release/name));bindingpatch.start();self.extra.append(bindingpatch)
  (self.release/'worker_release_manifest.json').write_bytes(pre.c.encoded(manifest))
  self.binding['package']['manifest_identity_hash']=pre.boot.manifest_identity(manifest)
  self.execute=lambda worker,task:pre.run(worker,task)
 def test_real_preflight_v3_completes_pages_with_unknown_registry(self):
  before={p.name:p.read_bytes() for p in self.cp.path.iterdir()};value=self.advance()
  self.assertEqual(value['status'],'success');details=value['details']
  self.assertEqual(details['all11_page_observation']['status'],'COMPLETE')
  self.assertEqual(details['current_relevant_compute']['value']['status'],'UNKNOWN')
  self.assertIsNone(details['current_relevant_compute']['value']['active_compute_processes'])
  self.assertFalse(details['execution_eligible']);self.assertFalse(details['admission_issued'])
  self.assertEqual(before,{p.name:p.read_bytes() for p in self.cp.path.iterdir()})
  self.assertIsNone(self.worker._research_d_io)
 def test_actual_final_custody_drift_does_not_commit_cache(self):
  prior=self.native.directory
  def changed(path):
   self.task['params']['injected_change']=True;self.write_active();return prior(path)
  self.native.directory=changed
  with self.assertRaisesRegex(ValueError,'custody_CHANGED'):self.advance()
  self.assertFalse(hasattr(self.worker,pre.CACHE));self.assertIsNone(self.worker._research_d_io)

suite=unittest.TestSuite()
for name in ('test_original_cost_prepare_keeps_original_helpers','test_original_core_recheck_keeps_original_helpers','test_rejected_minimal_health_still_refused_by_cost','test_rejected_minimal_process_still_refused_by_core'):suite.addTest(Consumers(name))
suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(Shared))
for name in ('test_real_preflight_v3_completes_pages_with_unknown_registry','test_actual_final_custody_drift_does_not_commit_cache'):suite.addTest(Full(name))
with (HERE/'unittest.txt').open('w') as output:result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
value=dict(schema='shared180_preserving_claimed_preflight_source_tests_v2',tests_run=result.testsRun,failures=len(result.failures),errors=len(result.errors),shared_pins=pre.SHARED_PINS,actual_original_consumer_functions=['prepare_producer','_recheck'],outer_qualification_fixtures=True,Windows_executed=False,engine_started=False,production_writes=0,model_calls_scope='test_program_only',network_calls=0,provider_calls=0,old_main_CE_retained=True)
(HERE/'RESULTS.json').write_text(json.dumps(value,indent=2)+'\n');print(json.dumps(value));sys.exit(not result.wasSuccessful())
