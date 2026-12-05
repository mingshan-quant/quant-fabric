"""Original writer on synthetic fixture; no live reservation or signed report."""
import copy,unittest
from unittest.mock import patch
from tests.test_r55_native_fresh_catalogue import FreshCatalogue
from producer import fine_analysis_plan_v1 as A, runtime_context_v1 as R
import loop as L, supply_core as S

class FineWriter(FreshCatalogue):
 def setUp(self):
  super().setUp();self.analysis={'experiment_id':'fixture','input_version':'i'*64,'pit_manifest_path':'/synthetic/manifest'}
  self.plan={'plan_id':'a'*64,'strategy_source':'class Synthetic: pass\n','identity':{'request_id':'b'*64,'terminal_record_id':'c'*64,'strategy_sha256':S.digest(b'class Synthetic: pass\n'),'timerange':'100-200'}}
  self.native={'plan_id':'e'*64};self.fields={'param_id':'NR123','strategy_sha256':self.plan['identity']['strategy_sha256'],'timerange':'20260115-20260228','local_plan_id':'e'*64,'continuing_plan_id':'e'*64,'candidate_hash':'native'}
  patcher=patch.object(L,'_fine_analysis_native',return_value=(self.native,self.fields.copy()));patcher.start();self.addCleanup(patcher.stop)
  for name,ret in [('prepare',self.plan),('verify_pit',{'plan_id':'a'*64,'pit_projection':'VERIFIED'})]:
   p=patch.object(A,name,return_value=ret);p.start();self.addCleanup(p.stop)
 def test_reserve_once_keeps_original_active_pointer(self):
  before=copy.deepcopy(S.state_locked(self.root)['native_test']['active_plan'])
  job=L._local_reserve(self.root,R,analysis=self.analysis);self.assertEqual(job['status'],'FINE_ANALYSIS_RESERVED');self.assertEqual(job['item'],'10035')
  self.assertEqual(job,L._local_reserve(self.root,R,analysis=self.analysis));self.assertEqual(S.state_locked(self.root)['native_test']['active_plan'],before)
 def test_original_binding_rejects_changed_attempt(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis);self.assertEqual(L._local_job_binding(self.root,job),job)
  changed=copy.deepcopy(job);changed['attempt_id']='f'*64
  with self.assertRaisesRegex(ValueError,'fine_analysis_job_binding'):L._local_job_binding(self.root,changed)
 def test_failed_commit_recovers_original_intent(self):
  save=S.save_state;calls=[]
  def fail(root,state):
   calls.append(True)
   if len(calls)==2:raise OSError('SYNTHETIC_CRASH')
   return save(root,state)
  with patch.object(S,'save_state',side_effect=fail):
   with self.assertRaises(OSError):L._local_reserve(self.root,R,analysis=self.analysis)
  state=S.state_locked(self.root);intent=copy.deepcopy(state['native_test']['fine_analysis']['reservation_intent'])
  with self.assertRaises(BlockingIOError):L._local_reserve(self.root,R)
  job=L._local_reserve(self.root,R,analysis=self.analysis);self.assertEqual(job,intent['job']);self.assertEqual(len(S.jobs(self.root)),98)
 def test_unknown_analysis_operation_blocks_another(self):
  job=L._local_reserve(self.root,R,analysis=self.analysis);S.update_job(self.root,job['candidate_hash'],status='FINE_ANALYSIS_RECONCILE_REQUIRED')
  other=copy.deepcopy(self.plan);other['plan_id']='d'*64
  with patch.object(A,'prepare',return_value=other),patch.object(A,'verify_pit',return_value={'plan_id':'d'*64,'pit_projection':'VERIFIED'}):
   with self.assertRaisesRegex(BlockingIOError,'local_existing_child'):L._local_reserve(self.root,R,analysis=self.analysis)
