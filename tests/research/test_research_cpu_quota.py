"""Original runner charges a capacity bound, not invisible host cores."""
import tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core/runner'))
import research_item as R

class CpuQuota(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.base=Path(self.tmp.name);self.root=self.base/'cg';self.root.mkdir();self.file=self.base/'cgroup'
  self.leaf=self.root/'parent'/'child';self.leaf.mkdir(parents=True);self.file.write_text('0::/parent/child\n')
  for d in (self.root,self.root/'parent',self.leaf):(d/'cpu.max').write_text('max 100000\n')
 def bound(self):return R._cpu_budget_bound(logical=14,cgroup_root=self.root,cgroup_file=self.file)
 def test_one_core_and_multicore(self):
  (self.leaf/'cpu.max').write_text('100000 100000\n');self.assertEqual(self.bound(),{'cores':1.,'edge_seconds':1.4,'source':'CGROUP_V2_QUOTA'})
  (self.leaf/'cpu.max').write_text('250000 100000\n');self.assertEqual(self.bound()['cores'],2.5)
 def test_parent_tighter_and_burst(self):
  (self.leaf/'cpu.max').write_text('400000 100000\n');p=self.root/'parent';(p/'cpu.max').write_text('200000 100000\n');(p/'cpu.max.burst').write_text('200000\n')
  result=self.bound();self.assertEqual(result['cores'],2.);self.assertAlmostEqual(result['edge_seconds'],1.6)
 def test_unlimited_and_unknown(self):
  self.assertEqual(self.bound()['source'],'CGROUP_V2_UNLIMITED');self.assertEqual(self.bound()['cores'],14.)
  (self.leaf/'cpu.max').write_text('invalid 100000\n');self.assertEqual(self.bound()['source'],'UNKNOWN_LOGICAL_CORES')
  (self.leaf/'cpu.max').unlink();self.assertEqual(self.bound()['cores'],14.)
  self.file.write_text('0::/../bad\n');self.assertEqual(self.bound()['source'],'UNKNOWN_LOGICAL_CORES')
