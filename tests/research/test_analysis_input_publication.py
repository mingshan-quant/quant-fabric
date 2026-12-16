"""Original publisher's explicit non-adopting mode; synthetic isolated data."""
import copy,os,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core/producer'))
import input_versions as I, continuing_plan as C, supply_core as S
from tests.research.test_native_fresh_catalogue import FreshCatalogue
from tests.test_r55_node_research_config import configuration

class AnalysisInputPublication(unittest.TestCase):
 def setUp(self):
  self.fixture=FreshCatalogue('test_fresh_reserves_original_queue_once_and_keeps_old_D24');self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
  self.root=self.fixture.root;cfg=configuration();S.atomic(self.root/C.NODE_RESEARCH_PATH,cfg);self.plan=I.make_native_plan(self.root,self.fixture.at)
  folder=I.stage_path(self.root,self.plan)/'futures';folder.mkdir(parents=True)
  left,right=[int(I.day(v).timestamp()*1000) for v in self.plan['download_timerange'].split('-')]
  for name in I.input_names(self.plan):
   step=8*3600000 if 'funding_rate' in name else 3600000
   rows=[[t,.0001] if 'funding_rate' in name else [t,100.,101.,99.,100.,1.] for t in range(left,right,step)]
   (folder/name).write_bytes(S.canonical(rows)+b'\n')
  self.receipt={'status':'EXITED','exit_code':0,'resource_stop':None,'engine_version':'2026.10','plan_id':self.plan['plan_id'],'execution_id':self.plan['execution_id'],'attempt':1,'closed_snapshot':I.freeze_closed_snapshot(self.root,self.plan)}
  self.original=copy.deepcopy(S.state_locked(self.root))
 def test_publish_is_readable_and_never_moves_current(self):
  version=I.publish(self.root,self.plan,self.receipt,adopt=False)
  self.assertEqual(I.publish(self.root,self.plan,self.receipt,adopt=False),version)
  self.assertEqual(S.state_locked(self.root),self.original)
  self.assertEqual(I.resolve(self.root,{'input_version':version})['input_version'],version)
  with self.assertRaisesRegex(ValueError,'input_publication_mode_changed'):I.publish(self.root,self.plan,self.receipt)
  self.assertEqual(S.state_locked(self.root),self.original)
 def test_after_rename_unknown_recovers_same_version(self):
  rename=os.rename
  def interrupted(src,dst):
   rename(src,dst);raise OSError('synthetic_after_rename')
  with patch.object(I.os,'rename',side_effect=interrupted):
   with self.assertRaisesRegex(OSError,'synthetic_after_rename'):I.publish(self.root,self.plan,self.receipt,adopt=False)
  version=I.publish(self.root,self.plan,self.receipt,adopt=False)
  self.assertEqual(I.publish(self.root,self.plan,self.receipt,adopt=False),version)
  self.assertEqual(S.state_locked(self.root),self.original)
 def test_before_rename_recovers_existing_intent_without_redownload(self):
  with patch.object(I.os,'rename',side_effect=OSError('synthetic_before_rename')):
   with self.assertRaisesRegex(OSError,'synthetic_before_rename'):I.publish(self.root,self.plan,self.receipt,adopt=False)
  version=I.publish(self.root,self.plan,self.receipt,adopt=False)
  self.assertEqual(I.resolve(self.root,{'input_version':version})['input_version'],version)
  self.assertEqual(S.state_locked(self.root),self.original)
 def test_changed_staged_manifest_is_not_recovered(self):
  with patch.object(I.os,'rename',side_effect=OSError('synthetic_before_rename')):
   with self.assertRaises(OSError):I.publish(self.root,self.plan,self.receipt,adopt=False)
  path=I.stage_path(self.root,self.plan)/'MANIFEST.json';path.write_bytes(path.read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'input_publish_staged_conflict'):I.publish(self.root,self.plan,self.receipt,adopt=False)
  self.assertEqual(S.state_locked(self.root),self.original)
 def test_conflicting_manifest_is_rejected_on_recovery(self):
  version=I.publish(self.root,self.plan,self.receipt,adopt=False);path=I.version_path(self.root,version,native=True)/'MANIFEST.json';path.write_bytes(path.read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'input_publish_conflict'):I.publish(self.root,self.plan,self.receipt,adopt=False)
  self.assertEqual(S.state_locked(self.root),self.original)
 def test_original_input_lock_blocks_parallel_publication(self):
  with S.lock(self.root/'state/.core-input.lock'):
   with self.assertRaises(BlockingIOError):I.publish(self.root,self.plan,self.receipt,adopt=False)
  self.assertEqual(S.state_locked(self.root),self.original)
 def test_analysis_only_cannot_be_adopted_even_through_internal_entry(self):
  self.plan['identity']['analysis_only']=True
  with self.assertRaisesRegex(ValueError,'analysis_input_adoption_forbidden'):
   I._adopt(self.root,self.plan,'0'*64)
  with self.assertRaisesRegex(ValueError,'analysis_input_adoption_forbidden'):
   I.publish(self.root,self.plan,self.receipt,adopt=True)
  self.assertEqual(S.state_locked(self.root),self.original)

 def test_resident_recovers_analysis_publication_with_original_receipt(self):
  self.plan['identity']['analysis_only'] = True
  execution_id = self.plan['execution_id']
  download = self.root / 'state/input_download'
  S.exclusive(download / (execution_id + '.receipt.json'), S.canonical(self.receipt) + b'\n')
  S.exclusive(download / (execution_id + '.plan.json'), S.canonical(self.plan) + b'\n')
  S.observe(self.root, input_update={'state': 'DOWNLOAD_STARTING', 'execution_id': execution_id})
  original_cursor = self.original['input_version_current']
  rename = os.rename

  def interrupted(source, destination):
   rename(source, destination)
   raise OSError('synthetic_after_rename')

  with patch.dict(os.environ, {'QF_NATIVE_TEST_RESIDENT': '1'}), \
       patch.object(I, 'make_native_plan', return_value=self.plan), \
       patch.object(I, '_child_exit_evidence') as child:
   with patch.object(I.os, 'rename', side_effect=interrupted):
    with self.assertRaisesRegex(OSError, 'synthetic_after_rename'):
     I.advance(self.root, sys.executable, at=self.fixture.at)
   first = I.advance(self.root, sys.executable, at=self.fixture.at)
   self.assertEqual(first['state'], 'WAIT_FINE_ANALYSIS')
   self.assertEqual(first['execution_id'], execution_id)
   self.assertEqual(S.state_locked(self.root)['input_update'], first)
   self.assertEqual(I.advance(self.root, sys.executable, at=self.fixture.at), first)
   child.assert_not_called()
  published = I.resolve(self.root, {'input_version': first['input_version']})
  self.assertTrue(published['manifest']['identity']['analysis_only'])
  self.assertEqual(published['manifest']['download_receipt'], self.receipt)
  self.assertEqual(S.state_locked(self.root)['input_version_current'], original_cursor)
