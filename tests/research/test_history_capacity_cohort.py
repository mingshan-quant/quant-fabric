"""Synthetic resource integration using the original claim lock and journal.

Resource/Host execution and immutable plan validation are explicit fixtures.
The real batch runner, RUNNING append, cohort reader, guard, claim_slot and
continuation storage are exercised. No actual Docker or field adoption claim.
"""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
import sys,time,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'core/producer'),str(ROOT)]
import throughput as T
import supply_core as S
from producer import freqai_historical_run as N,freqai_research as F
G=1024**3
POLICY=dict(maximum=2,memory_bytes=8*G,nano_cpus=4_000_000_000)
def sample(cpu=0,free=40*G,**kw):
 now=time.time()
 value=dict(cpu_pct=max(cpu,50),memory_available_fraction=.6,disk_free_bytes=50*G,disk_total_bytes=100*G,
  cpu_capacity=2,sample_started_epoch=now-.5,sample_ended_epoch=now,
  resource_sources=dict(os_domain='linux_psutil',system_boot_id='12345678-1234-1234-1234-123456789abc',cpu=dict(visible_cores=18),
   system_cpu_pct=cpu,system_memory_available_bytes=free,system_memory_total_bytes=64*G,
   container=dict(state='OBSERVED',cpu_pct=50,memory_max_bytes=4*G,memory_headroom_bytes=2*G)))
 value.update(kw);return value
class OriginalClaim(unittest.TestCase):
 def setUp(self):
  self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  (self.root/'state').mkdir();S.atomic(self.root/'state/continuation.json',{})
  S.atomic(self.root/'state/throughput_level.json',dict(schema_version=1,throughput_level='满'))
  self.addCleanup(patch.stopall)
  patch.dict(T.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':json.dumps(POLICY)}).start()
  patch.object(N,'_host_mode',return_value=True).start()
  patch.object(N,'_source_manifest',return_value='a'*64).start()
  patch.object(N,'recipe_key',side_effect=lambda spec:F.digest(spec)).start()
  patch.object(F,'_native_history_claim_wait',return_value=None).start()
  self.resources=sample()
  patch.object(T,'sample',side_effect=lambda root:dict(copy.deepcopy(self.resources),sample_ended_epoch=time.time())).start()
  runtime=ModuleType('producer.runtime_context_v1');runtime.execution_guard=T.guard
  patch.dict(sys.modules,{'producer.runtime_context_v1':runtime}).start()
  patch.object(F,'_offline_evaluate',side_effect=self.dispatch).start()
  def exact(root,pointer,**kw):
   original=S.load(self.root/'state/continuation.json')[kw.get('expected_slot',N._slot_key(1))]
   if pointer != original:raise ValueError('fixture_request_changed')
   return {}
  patch.object(N,'_request',side_effect=exact).start()
 def register(self,name):
  spec=dict(backend='NATIVE_RULE_BACKTEST',ready_at='2020-01-01T00:00:00Z',
   source_sha256=F.digest(Path(F.__file__).read_bytes()),fixture=name)
  return F.append_trial(self.root,name,dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=spec))
 def dispatch(self,spec,*,root,experiment_id):
  rows,_=F._offline_records(root,[experiment_id]);r=rows[experiment_id]['latest'];b=r['result']
  pointer=dict(schema=N.HOST_SCHEMA,experiment_id=experiment_id,
   registration_record_id=b['registration_record_id'],running_record_id=r['record_id'],recipe_key=b['recipe_key'],
   source_manifest_sha256='a'*64,request=dict(path=str(root/'records'/experiment_id/'REQUEST.json'),bytes=1,sha256=F.digest(experiment_id)),
   phase='REQUESTED',host_exit=None)
  with S.snapshot_writes(root),S.lock(root/'state/.core-write.lock'):
   state=S.state_locked(root);state[b['host_slot']['key']]=pointer;S.save_state(root,state)
  raise N.HostDispatched('fixture_host_request_published')
 def launch(self,name):
  self.register(name);return F.run_registered_batch(self.root,[name])['experiments'][0]
 def terminal(self,name):
  rows,_=F._offline_records(self.root,[name]);r=rows[name]['latest'];b=r['result']
  F.append_trial(self.root,name,dict(kind=F.OFFLINE_BATCH_KIND,state='FAILED',
   registration_record_id=b['registration_record_id'],recipe_key=b['recipe_key']),correction_of=r['record_id'])
 def test_original_runner_freezes_and_consumes_second_slot_while_parent_busy(self):
  self.assertEqual(self.launch('one')['state'],'HOST_REQUESTED')
  self.resources=sample(cpu=70)
  d=T.guard(self.root);self.assertEqual((d['history_active_children'],d['history_additional_children'],d['safe_concurrency']),(1,1,2))
  self.assertEqual(self.launch('two')['state'],'HOST_REQUESTED')
  rows,_=F._offline_records(self.root,['one','two'])
  budgets=[v['latest']['result']['resource_admission']['history_cohort_budget'] for v in rows.values()]
  self.assertEqual(budgets[0],budgets[1]);self.assertEqual(T.guard(self.root)['history_additional_children'],0)
 def test_external_ram_consumes_headroom_denies_new_preserves_original(self):
  self.launch('one');before=S.load(self.root/'state/continuation.json')
  self.resources=sample(cpu=30,free=18*G)
  self.assertEqual(T.guard(self.root)['history_additional_children'],0)
  self.assertEqual(self.launch('two')['state'],'WAIT_PRIOR_NATIVE_RUNNING')
  self.assertEqual(S.load(self.root/'state/continuation.json'),before)
  self.resources=sample(cpu=30);self.assertEqual(T.guard(self.root)['history_additional_children'],1)
 def test_lowered_maximum_and_restoration(self):
  self.launch('one')
  with patch.dict(T.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':json.dumps(dict(POLICY,maximum=1))}):
   self.assertEqual(T.guard(self.root)['history_additional_children'],0)
  self.assertEqual(T.guard(self.root)['history_additional_children'],1)
 def test_boot_or_budget_change_stops_only_new_claim(self):
  self.launch('one');before=S.load(self.root/'state/continuation.json')
  self.resources['resource_sources']['system_boot_id']='22345678-1234-1234-1234-123456789abc'
  self.assertFalse(T.guard(self.root)['ok']);self.assertEqual(S.load(self.root/'state/continuation.json'),before)
  self.resources=sample();self.assertTrue(T.guard(self.root)['ok'])
  with patch.dict(T.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':json.dumps(dict(POLICY,memory_bytes=6*G))}):
   self.assertFalse(T.guard(self.root)['ok'])
 def test_unpublished_running_keeps_budget(self):
  self.launch('one');S.atomic(self.root/'state/continuation.json',{})
  self.assertEqual(N.cohort_commitments(self.root)['active'],1)
  self.assertEqual(T.guard(self.root)['history_additional_children'],1)
  self.assertEqual(self.launch('two')['state'],'WAIT_PRIOR_NATIVE_RUNNING')
 def test_all_terminal_new_cohort_reobserves(self):
  self.launch('one');first=T.guard(self.root)['history_cohort_budget'];self.terminal('one')
  self.resources=sample(cpu=70)
  now=T.guard(self.root);self.assertEqual(now['history_active_children'],0)
  self.assertEqual(now['history_cohort_budget']['slots'],1)
  self.assertNotEqual(now['history_cohort_budget']['sha256'],first['sha256'])
 def test_old_running_no_envelope_does_not_invent_reservation(self):
  origin=self.register('old');spec=origin['result']['spec']
  F.append_trial(self.root,'old',dict(kind=F.OFFLINE_BATCH_KIND,state='RUNNING',registration_record_id=origin['record_id'],
   recipe_key=N.recipe_key(spec),resource_admission={'safe_concurrency':2}),correction_of=origin['record_id'])
  d=T.guard(self.root);self.assertFalse(d['ok']);self.assertEqual(d['safe_concurrency'],1)
 def test_initial_budget_reserves_full_parent_ram(self):
  p=dict(maximum=2,memory_bytes=6*G,nano_cpus=4_000_000_000)
  f=sample(free=15*G);f['resource_sources']['container'].update(memory_max_bytes=6*G,memory_headroom_bytes=3*G)
  d=T.decide(f,level='满',max_history_children=2,child_resources=p,
   peer_commitments=dict(state='BOUND',active=0,source_manifest_sha256='a'*64))
  self.assertEqual(d['safe_concurrency'],1)
 def test_stale_child_usage_is_ignored(self):
  p=dict(maximum=3,memory_bytes=6*G,nano_cpus=6_000_000_000)
  f=sample();f['cpu_capacity']=6;f['resource_sources']['container'].update(cpu_pct=0,memory_max_bytes=6*G,memory_headroom_bytes=6*G)
  first=T.decide(f,level='满',max_history_children=3,child_resources=p,peer_commitments=dict(state='BOUND',active=0,source_manifest_sha256='a'*64))
  f['resource_sources']['system_memory_available_bytes']=18*G
  f['resource_sources']['system_memory_total_bytes']=64*G
  d=T.decide(f,level='满',max_history_children=3,child_resources=p,
   peer_commitments=dict(state='BOUND',active=1,source_manifest_sha256='a'*64,envelope=first['history_cohort_budget'],old_cpu_used=6,old_memory_used=6*G))
  self.assertEqual(d['history_additional_children'],1);self.assertLessEqual(6+6*d['safe_concurrency'],18)
if __name__=='__main__':unittest.main()
