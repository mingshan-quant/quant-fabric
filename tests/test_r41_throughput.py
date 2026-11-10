import importlib.util
from pathlib import Path
import sys, unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
P=(Path(__file__).resolve().parents[1] / ("core" if (Path(__file__).resolve().parents[1] / "core").is_dir() else "producer/windows_runtime")) / 'producer'
sys.path.insert(0,str(P))
import throughput
class Throughput(unittest.TestCase):
 def sample(self, **kw):
  return dict(cpu_pct=20,memory_available_fraction=.6,disk_free_bytes=50*1024**3,disk_total_bytes=100*1024**3,**kw)
 def test_presets_single_instance_and_default(self):
  self.assertEqual(throughput.DEFAULT,"中")
  for level in throughput.LEVELS:
   x=throughput.decide(self.sample(),level=level)
   self.assertEqual(x["safe_concurrency"],1);self.assertLessEqual(x["cpu_target_pct"],70)
 def test_pressure_and_hysteresis(self):
  x=self.sample();x["memory_available_fraction"]=.24
  previous=throughput.decide(x);self.assertFalse(previous["ok"])
  self.assertEqual(previous["effective_level"],"低")
  for _ in range(2):
   previous=throughput.decide(self.sample(),previous);self.assertEqual(previous["effective_level"],"低")
  self.assertEqual(throughput.decide(self.sample(),previous)["effective_level"],"中")
 def test_unknown_is_not_healthy(self):
  x=self.sample();x["memory_available_fraction"]="UNKNOWN"
  self.assertFalse(throughput.decide(x)["ok"])
 def test_frequency_is_proxy_and_paging_reduces(self):
  x=self.sample(frequency_mhz=1000,frequency_max_mhz=3000);x["cpu_pct"]=60
  self.assertIn("FREQUENCY_PROXY",throughput.decide(x)["reason"])
  x=self.sample(paging_bytes_per_second=40*1024**2)
  self.assertIn("PAGING_PRESSURE",throughput.decide(x)["reason"])
 def test_child_budget_respects_container_quota_without_changing_concurrency(self):
  with TemporaryDirectory() as root, patch.object(throughput.os,'cpu_count',return_value=14):
   for quota in ('200000 100000','150000 100000'):
    with self.subTest(quota=quota), patch.object(throughput.Path,'read_text',return_value=quota):
     self.assertEqual(set(throughput.child_environment(root).values()),{'1'})
   with patch.object(throughput.Path,'read_text',return_value='max 100000'):
    self.assertEqual(set(throughput.child_environment(root).values()),{'9'})
   with patch.object(throughput.Path,'read_text',side_effect=FileNotFoundError):
    self.assertEqual(set(throughput.child_environment(root).values()),{'9'})
if __name__=="__main__":unittest.main()

