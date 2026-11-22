import importlib.util
from pathlib import Path
import sys, unittest
from types import SimpleNamespace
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
 def test_caps_follow_frozen_child_cost_and_current_vm_capacity(self):
  import json
  resources=dict(memory_bytes=4*1024**3,nano_cpus=2_000_000_000)
  fixed=json.dumps(dict(maximum=5,**resources),sort_keys=True,separators=(',',':'))
  with patch.dict(throughput.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':fixed}):
   maximum,unit=throughput.history_policy()
  self.assertEqual((maximum,unit['memory_bytes']),(5,resources['memory_bytes']))
  sample=self.sample(cpu_capacity=.5,resource_sources=dict(cpu=dict(visible_cores=8),
      system_memory_available_bytes=8*1024**3,container=dict(state='OBSERVED',memory_max_bytes=1024**3)))
  def admitted(data):return throughput.decide(data,max_history_children=maximum,child_resources=unit)['safe_concurrency']
  self.assertEqual(admitted(sample),2)
  sample['resource_sources']['system_memory_available_bytes']=24*1024**3
  self.assertEqual(admitted(sample),3)
  for changes in (dict(cpu_pct=50),dict(resource_sources={}),dict(memory_available_fraction=.2)):
   self.assertEqual(admitted(dict(sample,**changes)),1)
  sample['resource_sources']['cpu']['visible_cores']=16
  self.assertEqual(admitted(sample),5)
  with patch.dict(throughput.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':'2'}):
   self.assertEqual(throughput.history_policy(),(2,None))
   self.assertEqual(throughput.decide(sample,max_history_children=2)['safe_concurrency'],1)
  with patch.dict(throughput.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':'0'}):
   with self.assertRaisesRegex(ValueError,'throughput_child_limit_invalid'):throughput.history_limit()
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
  with TemporaryDirectory() as root, patch.object(throughput.os,'cpu_count',return_value=14),\
       patch.object(throughput.os,'sched_getaffinity',return_value=set(range(14)),create=True),\
       patch.object(throughput,'_cgroup',return_value=Path(root)):
   for quota in ('200000 100000','150000 100000'):
    (Path(root)/'cpu.max').write_text(quota)
    with self.subTest(quota=quota):
     self.assertEqual(set(throughput.child_environment(root).values()),{'1'})
   (Path(root)/'cpu.max').write_text('max 100000')
   self.assertEqual(set(throughput.child_environment(root).values()),{'9'})
   with patch.object(throughput.os,'sched_getaffinity',return_value={2,3,8,9}):
    self.assertEqual(set(throughput.child_environment(root).values()),{'2'})
   with patch.object(throughput,'_cgroup',return_value=None):
    self.assertEqual(set(throughput.child_environment(root).values()),{'9'})
 def test_current_frame_controls_threads_but_old_projection_does_not(self):
  with TemporaryDirectory() as root,patch.object(throughput,'_cgroup',return_value=None),\
       patch.object(throughput.os,'sched_getaffinity',return_value=set(range(14)),create=True):
   throughput.S.atomic(Path(root)/'state/continuation.json',{'guardrails':{
    'requested_level':'中','effective_level':'低','checked_at':'2020-01-01T00:00:00Z'}})
   self.assertEqual(set(throughput.child_environment(root,14).values()),{'9'})
   frame=dict(ok=True,requested_level='中',effective_level='低',cpu_capacity=14)
   self.assertEqual(set(throughput.child_environment(root,14,admission=frame).values()),{'5'})
   frame['cpu_capacity']=2
   self.assertEqual(set(throughput.child_environment(root,14,admission=frame).values()),{'1'})
   frame['ok']=False
   with self.assertRaises(BlockingIOError):throughput.child_environment(root,14,admission=frame)
 def test_container_pressure_is_not_hidden_by_vm_headroom(self):
  import psutil
  with TemporaryDirectory() as folder:
   group=Path(folder)
   for name,value in {'cpu.max':'200000 100000','cpu.stat':'usage_usec 0\n',
                      'memory.max':'4000000000','memory.current':'3900000000','memory.stat':'inactive_file 0\n'}.items():
    (group/name).write_text(value)
   with patch.object(throughput,'_cgroup',return_value=group),patch.object(throughput.os,'cpu_count',return_value=14),\
        patch.object(throughput.os,'sched_getaffinity',return_value=set(range(14)),create=True),\
        patch.object(throughput.time,'monotonic',side_effect=[1,1.5]),\
        patch.object(psutil,'cpu_percent',return_value=5),patch.object(psutil,'cpu_freq',return_value=None),\
        patch.object(psutil,'virtual_memory',return_value=SimpleNamespace(available=8_000_000_000,total=10_000_000_000)),\
        patch.object(psutil,'disk_usage',return_value=SimpleNamespace(free=50*1024**3,total=100*1024**3)):
    sampled=throughput.sample(group);decision=throughput.decide(sampled)
   self.assertFalse(decision['ok']);self.assertEqual(decision['reason'],'RAM_HEADROOM_BELOW_25PCT')
   self.assertAlmostEqual(sampled['memory_available_fraction'],.025)
   self.assertEqual(sampled['resource_sources']['container']['memory_headroom_bytes'],100_000_000)
   self.assertEqual(sampled['cpu_capacity'],2);self.assertLessEqual(sampled['sample_started_epoch'],sampled['sample_ended_epoch'])
   (group/'memory.stat').write_text('inactive_file 3000000000\n')
   with patch.object(throughput,'_cgroup',return_value=group),patch.object(throughput.os,'cpu_count',return_value=14),\
        patch.object(throughput.os,'sched_getaffinity',return_value=set(range(14)),create=True),\
        patch.object(throughput.time,'monotonic',side_effect=[1,1.5]),\
        patch.object(psutil,'cpu_percent',return_value=5),patch.object(psutil,'cpu_freq',return_value=None),\
        patch.object(psutil,'virtual_memory',return_value=SimpleNamespace(available=8_000_000_000,total=10_000_000_000)),\
        patch.object(psutil,'disk_usage',return_value=SimpleNamespace(free=50*1024**3,total=100*1024**3)):
    cached=throughput.decide(throughput.sample(group))
   self.assertTrue(cached['ok']);self.assertAlmostEqual(cached['memory_available_fraction'],.775)
   self.assertEqual(cached['resource_sources']['container']['memory_working_set_estimate_bytes'],900_000_000)
 def test_container_cpu_usage_normalizes_to_its_quota(self):
  import psutil
  with TemporaryDirectory() as folder:
   group=Path(folder)
   for name,value in {'cpu.max':'200000 100000','cpu.stat':'usage_usec 0\n',
                      'memory.max':'max','memory.current':'1000000'}.items():
    (group/name).write_text(value)
   def sample_cpu(**kwargs):
    (group/'cpu.stat').write_text('usage_usec 800000\n');return 5
   with patch.object(throughput,'_cgroup',return_value=group),patch.object(throughput.os,'cpu_count',return_value=14),\
        patch.object(throughput.os,'sched_getaffinity',return_value=set(range(14)),create=True),\
        patch.object(throughput.time,'monotonic',side_effect=[1,1.5]),\
        patch.object(psutil,'cpu_percent',side_effect=sample_cpu),patch.object(psutil,'cpu_freq',return_value=None),\
        patch.object(psutil,'virtual_memory',return_value=SimpleNamespace(available=8_000_000_000,total=10_000_000_000)),\
        patch.object(psutil,'disk_usage',return_value=SimpleNamespace(free=50*1024**3,total=100*1024**3)):
    decision=throughput.decide(throughput.sample(group))
   self.assertFalse(decision['ok']);self.assertEqual(decision['cpu_pct'],80)
   self.assertEqual(decision['reason'],'CPU_TARGET_BUSY');self.assertEqual(decision['safe_concurrency'],1)
 def test_unreadable_known_container_is_unknown_not_vm_fallback(self):
  with TemporaryDirectory() as root,patch.object(throughput,'_cgroup',return_value=Path(root)):
   decision=throughput.guard(root)
   self.assertFalse(decision['ok']);self.assertEqual(decision['reason'],'RESOURCE_SOURCE_UNKNOWN')
   self.assertEqual(decision['error'],'FileNotFoundError')
if __name__=="__main__":unittest.main()

