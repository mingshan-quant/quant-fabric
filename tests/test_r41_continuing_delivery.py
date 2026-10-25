"""Release provenance/CAS guard tests; no field adoption or execution."""
import hashlib, importlib.util, io, json
from pathlib import Path
import subprocess, tempfile, unittest, zipfile
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("r41_delivery",ROOT/"tools/build_engineering_delivery.py")
B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
class Build(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.repo=Path(self.tmp.name)
  self.git("init","-q");self.git("config","user.name","Synthetic");self.git("config","user.email","test@example.invalid");self.git("config","gc.auto","0")
  self.legacy=[p for p in B.CONTINUING_RUNTIME_TARGETS if not p.endswith(("continuing_plan.py","throughput.py"))]
  for p in self.legacy+["producer/feedback_state.py"]: self.put(p,b"# OLD SYNTHETIC\n")
  self.git("add",".");self.git("commit","-qm","old");self.old=self.git("rev-parse","HEAD").strip()
  for p in B.CONTINUING_RUNTIME_TARGETS: self.put(p,("# NEW SYNTHETIC "+p+"\n").encode())
  self.git("add",".");self.git("commit","-qm","new");self.new=self.git("rev-parse","HEAD").strip()
 def git(self,*a):return subprocess.check_output(["git",*a],cwd=self.repo,text=True,stderr=subprocess.PIPE)
 def put(self,p,b):
  f=self.repo/"producer/windows_runtime"/p;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b)
 def build(self):
  with patch.object(B,"CONTINUING_RUNTIME_BASE",self.old):return B.continuing_runtime_component(self.repo,self.new)
 def test_reproducible_fixed_commit_all_cas_and_pins(self):
  a=self.build();self.put("producer/loop.py",b"DIRTY NOT RELEASED")
  self.assertEqual(a,self.build());self.assertLessEqual(len(a),50000)
  with zipfile.ZipFile(io.BytesIO(a))as z:
   self.assertEqual(set(z.namelist()),set(B.CONTINUING_RUNTIME_TARGETS)|{"COMPONENT_MANIFEST.json"})
   m=json.loads(z.read("COMPONENT_MANIFEST.json"));self.assertEqual(m["source_commit"],self.new)
   for p,pin in m["files"].items():
    self.assertEqual(pin["sha256"],hashlib.sha256(z.read(p)).hexdigest())
    self.assertEqual(pin["operation"],"replace_cas"if p in self.legacy else"create_if_absent")
   self.assertEqual(m["unchanged_dependencies"]["producer/feedback_state.py"]["sha256"],hashlib.sha256(b"# OLD SYNTHETIC\n").hexdigest())
 def test_unknown_floating_ref_and_directory_refuse(self):
  for bad in ("main","a"*40):
   with self.assertRaises((ValueError,subprocess.CalledProcessError)):
    with patch.object(B,"CONTINUING_RUNTIME_BASE",self.old):B.continuing_runtime_component(self.repo,bad)
 def test_hidden_dependency_change_rejected(self):
  self.put("producer/feedback_state.py",b"# CHANGED")
  self.git("add",".");self.git("commit","-qm","bad helper");self.new=self.git("rev-parse","HEAD").strip()
  with self.assertRaisesRegex(ValueError,"dependency_changed"):self.build()
 def test_oversize_and_symlink_rejected(self):
  self.put("producer/throughput.py",b"X"*50001)
  self.git("add",".");self.git("commit","-qm","bad size");self.new=self.git("rev-parse","HEAD").strip()
  with self.assertRaisesRegex(ValueError,"source_bound"):self.build()
  f=self.repo/"producer/windows_runtime/producer/throughput.py";f.unlink();f.symlink_to("loop.py")
  self.git("add",".");self.git("commit","-qm","bad link");self.new=self.git("rev-parse","HEAD").strip()
  with self.assertRaisesRegex(ValueError,"regular_blob"):self.build()
if __name__=="__main__":unittest.main()

