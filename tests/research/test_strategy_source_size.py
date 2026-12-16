import copy,sys,unittest
from unittest.mock import patch
from qf.research import runtime_context_v1 as R
from producer import fine_analysis_bridge as B
from core.producer import supply_core as S
import loop as L
import test_r53_local_n1 as N
import tests.test_isolated_analysis_original as I

class SourceSize(unittest.TestCase):
 def test_original_writer_large_source_restart_and_truncation(self):
  f=N.LocalN1('test_stable_predeclaration_never_becomes_an_executable_job');f.setUp();self.addCleanup(f.doCleanups)
  sample=R.LOCAL_SOURCE.format(name='QFThinD24'+'a'*16).encode();count=50828-len(sample)-3;self.assertGreater(count,0)
  with patch.object(R,'LOCAL_SOURCE',R.LOCAL_SOURCE+'\n#'+('x'*count)+'\n'):
   declared=R.preregister_local(f.root,f.version);state=S.state_locked(f.root);plan=R.local_plan(f.root,state)
   self.assertEqual(len(plan['strategy_source'].encode()),50828)
   first=L._local_reserve(f.root,R);self.assertEqual(L._local_reserve(f.root,R),first)
   self.assertEqual(R.preregister_local(f.root,f.version)['plan_id'],declared['plan_id'])
   path=f.root/state['local_development']['manifest'];raw=path.read_bytes();path.write_bytes(raw[:-1])
   with self.assertRaisesRegex(ValueError,'local_plan_original_changed'):R.local_plan(f.root,S.state_locked(f.root))
 def test_large_variant_is_not_truncated_and_replays_same_record(self):
  f=I.IsolatedOriginal('test_original_restart_idempotent_and_unqualified');f.setUp();self.addCleanup(f.doCleanups)
  raw=b'x'*50828;f.kw.update(variant_source=raw,expected_variant_sha256=I.sha(raw));a=f.invoke();self.assertEqual(f.invoke()['state'],'EXISTING');self.assertEqual(a['record']['variant_strategy_sha256'],I.sha(raw))
  f.kw['variant_source']=raw[:-1]
  with self.assertRaisesRegex(ValueError,'isolated_analysis_input_changed'):f.invoke()
if __name__=='__main__':unittest.main()
