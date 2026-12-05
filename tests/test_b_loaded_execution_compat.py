"""Original source attestation in isolated fixtures; no host installation."""
import os,shutil,subprocess,sys,unittest
from pathlib import Path
from unittest.mock import patch
import tests.test_r53_local_readiness as Base
from producer import runtime_context_v1 as R
import supply_core as S

class BLoadedExecution(unittest.TestCase):
 def setUp(self):
  f=Base.LocalReadiness('test_loaded_module_bytes_path_function_and_tag_are_actually_checked');f.setUp();self.addCleanup(f.doCleanups);self.f=f
  repo=Path(__file__).resolve().parents[1]
  for relative in R.EXECUTION_MODULES:
   target=f.root/relative
   if not target.exists() and (repo/relative).is_file():
    target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(repo/relative,target)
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
