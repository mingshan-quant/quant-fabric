"""Original source attestation in isolated fixtures; no host installation."""
import os,shutil,subprocess,sys,unittest
from pathlib import Path
from unittest.mock import patch
import tests.test_r53_local_readiness as Base
from qf.research import runtime_context_v1 as R
import supply_core as S

class BLoadedExecution(unittest.TestCase):
 def setUp(self):
  f=Base.LocalReadiness('test_loaded_module_bytes_path_function_and_tag_are_actually_checked');f.setUp();self.addCleanup(f.doCleanups);self.f=f
  repo=Path(__file__).resolve().parents[1]
  for relative in R.EXECUTION_MODULES:
   target=f.root/relative
   if not target.exists() and (repo/relative).is_file():
    target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(repo/relative,target)
  mapped=f.root/'producer/research_allocation.py'
  if not mapped.exists():shutil.copyfile(repo/'core/producer/research_allocation.py',mapped)
  shutil.copyfile(repo/'producer/node_runtime_v1.py',f.root/'producer/node_runtime_v1.py')
 def test_current_release_attests_real_loaded_modules(self):
  self.f.test_loaded_module_bytes_path_function_and_tag_are_actually_checked()
 def test_old_manifest_without_new_modules_still_reads(self):
  f=self.f;f.runtime();path=f.root/'NODE_SOURCE_MANIFEST.json';manifest=S.load(path)
  for name in ('producer/funding_source_lineage_v1.py','producer/expression_inputs_v1.py','producer/expression_snapshot_v1.py','producer/expression_reference_runner_v1.py','producer/expression_b_structural_v1.py'):
   manifest['files'].pop(name,None)
  S.atomic(path,manifest);os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']=S.file_hash(path)
  body='''import importlib.util,json,pathlib,sys
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r),str(r/'producer')]
from producer import runtime_context_v1 as R
s=importlib.util.spec_from_file_location('frozen_runner',r/'runner/research_item.py');m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
p=R.loaded_execution(r,m);assert 'producer/funding_source_lineage_v1.py' not in p['loaded_files'];print('LEGACY_MANIFEST_READ')
'''
  p=subprocess.run([sys.executable,'-I','-B','-c',body,str(f.root)],capture_output=True,text=True,timeout=20)
  self.assertEqual(p.returncode,0,p.stderr);self.assertIn('LEGACY_MANIFEST_READ',p.stdout)

class F8LoadedExecution(BLoadedExecution):
 def test_active_f8_loads_and_attests_both_new_modules(self):
  f=self.f;f.runtime();os.environ['QF_NATIVE_TEST_RESIDENT']='1'
  state=S.state_locked(f.root);state.setdefault('native_test',{})['active_plan']={'manifest':'freeze/f8-loaded-fixture.json'};S.save_state(f.root,state)
  S.atomic(f.root/'freeze/f8-loaded-fixture.json',{'research_configuration':{'value':{'research_expression_b':True,'research_expression_variant':'F8_DECISION_ONLY_V1'}}})
  body='''import importlib.util,pathlib,sys
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r/'producer'),str(r/'runner'),str(r)]
from producer import runtime_context_v1 as R
import research_item as Core
p=R.loaded_execution(r,Core)
need={'producer/expression_f8_recursive_child_v1.py','producer/expression_f8_recursive_proof_v1.py'}
assert need<=set(p['loaded_files'])
import os
from producer import expression_snapshot_v1 as Snap,expression_f8_recursive_child_v1 as Child
cls=Snap.BoundPeerProvider;old=vars(cls)['_check_signals']
def refused(expected):
 try:R.loaded_execution(r,Core)
 except ValueError as error:assert str(error)==expected,str(error)
 else:raise AssertionError('tampering accepted')
Snap.staticmethod=lambda f:f;refused('local_loaded_decorator_changed');del Snap.staticmethod
cls._check_signals=old.__func__;refused('local_loaded_decorator_changed');cls._check_signals=old
cls._check_signals=staticmethod(lambda frame,dates: None);refused('local_loaded_function_changed');cls._check_signals=old
old_install=Child.install;Child.install=lambda value: None;refused('local_loaded_function_changed');Child.install=old_install
source=r/'producer/expression_snapshot_v1.py';original=source.read_bytes();manifest_path=r/'NODE_SOURCE_MANIFEST.json';manifest=R.S.load(manifest_path)
for decorators in (b'@staticmethod\\n    @staticmethod',b'@contextmanager\\n    @staticmethod',b'@staticmethod\\n    @contextmanager'):
 changed=original.replace(b'@staticmethod',decorators,1);source.write_bytes(changed)
 manifest['files']['producer/expression_snapshot_v1.py'].update(bytes=len(changed),sha256=R.S.file_hash(source));R.S.atomic(manifest_path,manifest);os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']=R.S.file_hash(manifest_path)
 refused('local_loaded_decorator_changed')
source.write_bytes(original);manifest['files']['producer/expression_snapshot_v1.py'].update(bytes=len(original),sha256=R.S.file_hash(source));R.S.atomic(manifest_path,manifest);os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']=R.S.file_hash(manifest_path)
assert R.loaded_execution(r,Core)==p;print('F8_ACTUAL_LOADED_CLOSURE_PASS')
'''
  child=subprocess.run([sys.executable,'-B','-c',body,str(f.root)],capture_output=True,text=True,timeout=20)
  self.assertEqual(child.returncode,0,child.stderr);self.assertIn('F8_ACTUAL_LOADED_CLOSURE_PASS',child.stdout)

class FineAnalysisLoadedExecution(BLoadedExecution):
 def test_analysis_closure_with_synthetic_binding(self):
  f=self.f;f.runtime();os.environ['QF_NATIVE_TEST_RESIDENT']='1';repo=Path(__file__).resolve().parents[1]
  for src,dest in [('core/producer/analysis_gate_v1.py','producer/analysis_gate_v1.py'),('producer/node_runtime_v1.py','producer/node_runtime_v1.py')]:
   target=f.root/dest;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(repo/src,target)
  manifest_path=f.root/'NODE_SOURCE_MANIFEST.json';manifest=S.load(manifest_path)
  for name in ('producer/node_runtime_v1.py','producer/analysis_gate_v1.py'):
   path=f.root/name;manifest['files'][name]={'bytes':path.stat().st_size,'sha256':S.file_hash(path),'mode':'100644'}
  S.atomic(manifest_path,manifest);os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']=S.file_hash(manifest_path)
  state=S.state_locked(f.root);job={'candidate_hash':'a'*64,'item':'123','param_id':'NR123','attempt_id':'b'*64,'analysis_experiment_id':'synthetic','analysis_input_version':'c'*64,'analysis_pit_manifest_path':'/synthetic'};state['supply']['jobs'].append(job);S.save_state(f.root,state)
  body='''import pathlib,sys
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r/'producer'),str(r/'runner'),str(r)]
from producer import runtime_context_v1 as R
import research_item as Core,loop as L
job=R.S.state_locked(r)['supply']['jobs'][-1]
old1,old2,old3=L._local_job_binding,L._fine_analysis_fields,L._fine_analysis_native
def binding(*a,**k):L._local_job_binding=old1;return job
def fields(*a,**k):L._fine_analysis_fields=old2;return ({'plan_id':'synthetic'}, {})
def native(*a,**k):
 L._fine_analysis_native=old3
 return ({'identity':{'version':R.C.NODE_RESEARCH_VERSION},'research_configuration':{'value':{'research_expression_b':True,'research_expression_variant':'F8_DECISION_ONLY_V1'}}}, {})
L._local_job_binding,L._fine_analysis_fields,L._fine_analysis_native=binding,fields,native
p=R.loaded_execution(r,Core,analysis_job=job)
assert 'producer/fine_analysis_plan_v1.py' in p['loaded_files']
def refused():
 try:R.loaded_execution(r,Core,analysis_job=job)
 except ValueError:return
 raise AssertionError('tampered loop default accepted')
# Restore the narrow synthetic identity hooks before every call; they restore themselves before source attestation.
def rerun_hooks():
 L._local_job_binding,L._fine_analysis_fields,L._fine_analysis_native=binding,fields,native
old=L.PY;L.PY='/tampered/python';rerun_hooks();refused();L.PY=old
old=L.guardrails;L.guardrails=lambda *a:None;rerun_hooks();refused();L.guardrails=old
old=L.run_research;L.run_research=lambda *a:None;rerun_hooks();refused();L.run_research=old
old=L.native_iteration.__kwdefaults__['run'];L.native_iteration.__kwdefaults__['run']=lambda *a:None;rerun_hooks();refused();L.native_iteration.__kwdefaults__['run']=old
import producer.node_runtime_v1 as alias
old=alias._expression_stage_conclusion;alias._expression_stage_conclusion=lambda *a: 'PASS';rerun_hooks();refused();alias._expression_stage_conclusion=old
rerun_hooks();assert R.loaded_execution(r,Core,analysis_job=job)==p
print('SYNTHETIC_ANALYSIS_LOADED_CLOSURE')
'''
  child=subprocess.run([sys.executable,'-B','-c',body,str(f.root)],capture_output=True,text=True,timeout=30)
  self.assertEqual(child.returncode,0,child.stderr);self.assertIn('SYNTHETIC_ANALYSIS_LOADED_CLOSURE',child.stdout)

class V4PreflightLoadedExecution(BLoadedExecution):
 def test_preflight_uses_original_loaded_closure_before_plan(self):
  f=self.f;f.runtime();os.environ['QF_NATIVE_TEST_RESIDENT']='1'
  body='''import pathlib,sys
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r/'producer'),str(r/'runner'),str(r/'tools'),str(r)]
from producer import runtime_context_v1 as R
import research_item as Core
p=R.loaded_execution(r,Core,v4_research_preflight=True)
need={'producer/fine_analysis_plan_v4_research.py','producer/fine_analysis_plan_v1.py','producer/fine_analysis_bridge.py','producer/freqai_research.py','producer/expression_preheat_research_v1.py','producer/expression_startup_identity_research_v1.py','producer/expression_closed_comparison_research_v1.py','tools/alpha_factory.py','tools/vec_panel_screen.py'}
assert need<=set(p['loaded_files'])
state=R.S.state_locked(r)
state.setdefault('native_test',{})['active_plan']={'manifest':'freeze/v4-original-predecessor.json'}
R.S.save_state(r,state)
predecessor=r/'freeze/v4-original-predecessor.json'
R.S.atomic(predecessor,{'research_configuration':None})
assert R.loaded_execution(r,Core,v4_research_preflight=True)==p
R.S.atomic(predecessor,{'research_configuration':{'value':{}}})
assert R.loaded_execution(r,Core,v4_research_preflight=True)==p
for invalid in ([],{'value':None},{'value':{'research_expression_generic':False}}):
 R.S.atomic(predecessor,{'research_configuration':invalid})
 try:R.loaded_execution(r,Core,v4_research_preflight=True)
 except ValueError as error:assert str(error)=='local_active_research_configuration',str(error)
 else:raise AssertionError('malformed predecessor configuration accepted')
R.S.atomic(predecessor,{'research_configuration':None})
try:R.loaded_execution(r,Core,v4_research_preflight=True,analysis_job={})
except ValueError as error:assert str(error)=='v4_preflight_scope'
else:raise AssertionError('analysis circular preflight accepted')
from producer import freqai_research as F
old=F.request_for_terminal if hasattr(F,'request_for_terminal') else None
from producer import fine_analysis_bridge as B
old=B.request_for_terminal;B.request_for_terminal=lambda *a,**k:None
try:R.loaded_execution(r,Core,v4_research_preflight=True)
except ValueError:pass
else:raise AssertionError('indirect bridge replacement accepted')
B.request_for_terminal=old
assert R.loaded_execution(r,Core,v4_research_preflight=True)==p
print('V4_NONANALYSIS_PREFLIGHT_PASS')
'''
  child=subprocess.run([sys.executable,'-B','-c',body,str(f.root)],capture_output=True,text=True,timeout=30)
  self.assertEqual(child.returncode,0,child.stderr);self.assertIn('V4_NONANALYSIS_PREFLIGHT_PASS',child.stdout)
