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
  for level in ('低', '中'):
   x=throughput.decide(self.sample(),level=level)
   self.assertEqual(x["safe_concurrency"],1);self.assertLessEqual(x["cpu_target_pct"],70)
 def test_caps_follow_frozen_child_cost_and_current_vm_capacity(self):
  import json
  resources=dict(memory_bytes=4*1024**3,nano_cpus=2_000_000_000)
  fixed=json.dumps(dict(maximum=5,**resources),sort_keys=True,separators=(',',':'))
  with patch.dict(throughput.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':fixed}):
   maximum,unit=throughput.history_policy()
  self.assertEqual((maximum,unit['memory_bytes']),(5,resources['memory_bytes']))
  sample=self.sample(cpu_capacity=.5,resource_sources=dict(cpu=dict(visible_cores=8),system_cpu_pct=20,
      system_memory_available_bytes=9*1024**3,container=dict(state='OBSERVED',cpu_pct=20,memory_headroom_bytes=1024**3)))
  def admitted(data):return throughput.decide(data,max_history_children=maximum,child_resources=unit)['safe_concurrency']
  self.assertEqual(admitted(sample),2)
  sample['resource_sources']['system_memory_available_bytes']=24*1024**3
  self.assertEqual(admitted(sample),3)
  self.assertEqual(admitted(dict(sample,resource_sources={})),0)
  for changes in (dict(resource_sources=dict(sample['resource_sources'],system_cpu_pct=50)),dict(memory_available_fraction=.2)):
   self.assertEqual(admitted(dict(sample,**changes)),1)
  sample['resource_sources']['cpu']['visible_cores']=16
  self.assertEqual(admitted(sample),5)
  with patch.dict(throughput.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':'2'}):
   self.assertEqual(throughput.history_policy(),(2,None))
   self.assertEqual(throughput.decide(sample,max_history_children=2)['safe_concurrency'],1)
  with patch.dict(throughput.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':'0'}):
   with self.assertRaisesRegex(ValueError,'throughput_child_limit_invalid'):throughput.history_limit()
 def test_vm_half_load_keeps_children_whose_frozen_limits_fit(self):
  gib=1024**3
  unit=dict(maximum=8,memory_bytes=gib,nano_cpus=1_000_000_000)
  sources=dict(cpu=dict(visible_cores=18),system_cpu_pct=49,system_memory_available_bytes=20*gib,
               container=dict(state='OBSERVED',cpu_pct=10,memory_headroom_bytes=gib))
  frame=dict(self.sample(cpu_capacity=2,resource_sources=sources),cpu_pct=10)
  def admitted(level='满',previous=None):
   return throughput.decide(frame,previous,level,max_history_children=8,child_resources=unit)
  for cpu,expected in ((49,7),(50,7),(60,5),(80,1),(90,0)):
   sources['system_cpu_pct']=cpu
   with self.subTest(cpu=cpu):
    decision=admitted();self.assertTrue(decision['ok'])
    self.assertEqual(decision['safe_concurrency'],expected)
  sources['system_cpu_pct']=50
  self.assertEqual(admitted('中')['safe_concurrency'],7)
  self.assertEqual(admitted(previous=dict(effective_level='低',safe_samples=0))['safe_concurrency'],1)
  frame['memory_available_fraction']=.2
  decision=admitted();self.assertFalse(decision['ok'])
  self.assertEqual(decision['safe_concurrency'],1)
  frame['memory_available_fraction']=.6
  sources['system_memory_available_bytes']=2*gib
  self.assertEqual(admitted()['safe_concurrency'],1)
  sources['system_memory_available_bytes']=20*gib
  sources['system_cpu_pct']=70
  decision=admitted('中');self.assertEqual(decision['reason'],'CPU_TARGET_BUSY')
  self.assertEqual(decision['safe_concurrency'],1)
 def test_busy_parent_and_idle_vm_admit_separate_children_at_their_frozen_cost(self):
  unit=dict(maximum=3,memory_bytes=4*1024**3,nano_cpus=2_000_000_000)
  sources=dict(cpu=dict(visible_cores=8),system_cpu_pct=22,system_memory_available_bytes=32*1024**3,
               container=dict(state='OBSERVED',cpu_pct=70,memory_headroom_bytes=3*1024**3))
  frame=self.sample(resource_sources=sources)
  frame.update(cpu_pct=70,cpu_capacity=.5)
  decision=throughput.decide(frame,level='中',max_history_children=3,child_resources=unit)
  self.assertTrue(decision['ok']);self.assertEqual(decision['safe_concurrency'],3)
  self.assertEqual(decision['history_child_nano_cpus'],unit['nano_cpus'])
  sources['system_cpu_pct']=70
  self.assertEqual(throughput.decide(frame,max_history_children=3,child_resources=unit)['reason'],'CPU_TARGET_BUSY')
  del sources['system_cpu_pct']
  self.assertEqual(throughput.decide(frame,max_history_children=3,child_resources=unit)['safe_concurrency'],0)
 def test_parent_can_still_reach_its_own_frozen_cpu_and_memory_limits(self):
  gib=1024**3
  unit=dict(maximum=3,memory_bytes=4*gib,nano_cpus=2_000_000_000)
  group=dict(state='OBSERVED',cpu_pct=20,memory_headroom_bytes=3*gib)
  sources=dict(container=group,cpu=dict(visible_cores=12),system_cpu_pct=20,
               system_memory_available_bytes=14*gib)
  sample=self.sample(cpu_capacity=2,resource_sources=sources)
  def capacity():return throughput.decide(sample,level='满',max_history_children=3,child_resources=unit)['safe_concurrency']
  self.assertEqual(capacity(),2)
  sources['system_memory_available_bytes']=15*gib
  self.assertEqual(capacity(),3)
  sources['cpu']['visible_cores']=8
  self.assertEqual(capacity(),2)
  sources['system_memory_available_bytes']=6*gib
  self.assertEqual(capacity(),0)
 def test_child_threads_use_its_cgroup_and_bound_descriptor_instead_of_parent(self):
  with TemporaryDirectory() as root, patch.object(throughput,'_cgroup',return_value=Path(root)),\
       patch.object(throughput.os,'sched_getaffinity',return_value=set(range(8)),create=True):
   throughput.S.atomic(Path(root)/'state/throughput_level.json',{'schema_version':1,'throughput_level':'满'})
   (Path(root)/'cpu.max').write_text('400000 100000')
   admission=dict(ok=True,requested_level='满',effective_level='满',cpu_capacity=.5,history_child_nano_cpus=3_000_000_000)
   def threads(child):
    return set(throughput.child_environment(root,8,admission=admission,history_container=child).values())
   self.assertEqual(threads(True),{'3'});self.assertEqual(threads(False),{'1'})
   (Path(root)/'cpu.max').write_text('150000 100000')
   self.assertEqual(threads(True),{'2'})
   del admission['history_child_nano_cpus']
   self.assertEqual(threads(True),{'2'})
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
  self.assertIn("FREQUENCY_PROXY",throughput.decide(x,level='满')["reason"])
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
 def test_full_uses_quota_and_recovers_at_sustained_cpu_load(self):
  x = self.sample()
  x['cpu_pct'] = 100
  previous = throughput.decide(dict(x, memory_available_fraction=.20), level='满')
  self.assertFalse(previous['ok'])
  for level in ('低','低','满'):
   previous = throughput.decide(x, previous, '满')
   self.assertTrue(previous['ok']);self.assertEqual(previous['effective_level'], level)
  self.assertEqual(previous['safe_concurrency'],1)
  self.assertEqual(throughput.decide(x,level='中')['reason'],'CPU_TARGET_BUSY')
  with TemporaryDirectory() as root, patch.object(throughput,'_cgroup',return_value=Path(root)),\
       patch.object(throughput.os,'sched_getaffinity',return_value={0,1},create=True):
   throughput.S.atomic(Path(root)/'state/throughput_level.json',{'schema_version':1,'throughput_level':'满'})
   previous['cpu_capacity'] = 2
   for quota, threads in ((50000,1),(150000,2),(200000,2)):
    (Path(root)/'cpu.max').write_text(f'{quota} 100000')
    with self.subTest(quota=quota):
     self.assertEqual(set(throughput.child_environment(root,2,admission=previous).values()),{str(threads)})
   with patch.object(throughput.os,'sched_getaffinity',return_value={0}):
    self.assertEqual(set(throughput.child_environment(root,2,admission=previous).values()),{'1'})
 def test_ordinary_launch_uses_current_recovery_frame(self):
  import loop
  job = dict(candidate_hash='test',item='1',param_id='P1',stage='IS',timerange='test',status='RESERVED')
  sample = dict(self.sample(),cpu_pct=100,cpu_capacity=2)
  pressure = throughput.decide(dict(sample,memory_available_fraction=.20),level='满')
  recovery = throughput.decide(sample,pressure,'满')
  with TemporaryDirectory() as root, patch.object(throughput,'_cgroup',return_value=None),\
       patch.object(throughput.os,'sched_getaffinity',return_value={0,1},create=True),\
       patch.object(loop,'cost_source_present',return_value=False),patch.object(loop.S,'jobs',return_value=[job]),\
       patch.object(loop.S,'observe'),patch.object(loop.S,'update_job'),\
       patch.object(loop.subprocess,'Popen',side_effect=InterruptedError) as launch:
   throughput.S.atomic(Path(root)/'state/throughput_level.json',{'schema_version':1,'throughput_level':'满'})
   with self.assertRaises(InterruptedError):
    loop.iteration(root,guard=lambda _:recovery,package_fn=lambda *_:None)
   env = launch.call_args.kwargs['env']
   self.assertEqual({env[k] for k in throughput.child_environment(root)}, {'1'})
if __name__=="__main__":unittest.main()

