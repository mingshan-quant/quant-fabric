import pathlib
import sys
import types
import unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).parent/'candidate'))
from shared_budget import SharedBudget
import state_transaction as t
class BudgetTests(unittest.TestCase):
 def test_cumulative_services_and_child_retain_deadline_and_group(self):
  now=[0.0];git=types.SimpleNamespace(deadline=45.0);b=SharedBudget(git,clock=lambda:now[0]);calls=[]
  def runner(cmd,env,timeout,limit,**kw):
   calls.append((timeout,kw));now[0]+=timeout;return 0,b''
  for _ in range(4):b.run(runner,['synthetic-is-active'],{},2,128)
  b.run(runner,['synthetic-protected-child'],{},15,65536,data=b'{}')
  self.assertEqual([c[0] for c in calls],[2,2,2,2,15]);self.assertTrue(all(c[1]['private_group'] is False for c in calls))
  self.assertIs(b.before_publication(),git);self.assertEqual(git.deadline,45)
 def test_late_poll_cannot_start_service_or_child(self):
  git=types.SimpleNamespace(deadline=45.0);b=SharedBudget(git,clock=lambda:39.0);calls=[]
  with self.assertRaisesRegex(ValueError,'INSUFFICIENT_ORIGINAL_BUDGET'):b.run(lambda *a,**k:calls.append(a),['synthetic'],{},2,128)
  self.assertFalse(calls)
 def test_child_gets_remaining_allowance_not_fresh_15_seconds(self):
  git=types.SimpleNamespace(deadline=45.0);now=[33.0];b=SharedBudget(git,clock=lambda:now[0]);seen=[]
  b.run(lambda *a,**k:(seen.append(a[2]) or (0,b'')),['synthetic'],{},15,65536)
  self.assertEqual(seen,[5]);self.assertEqual(git.deadline,45)
 def test_deadline_extension_rejected(self):
  git=types.SimpleNamespace(deadline=45.0);b=SharedBudget(git,clock=lambda:0.0);git.deadline=90
  with self.assertRaisesRegex(ValueError,'DEADLINE_CHANGED'):b.before_publication()
 def test_overrun_not_called_success(self):
  now=[0.0];b=SharedBudget(types.SimpleNamespace(deadline=45.0),clock=lambda:now[0])
  def runner(*a,**k):now[0]=43.0;return 0,b'{}'
  with self.assertRaisesRegex(ValueError,'RESERVE_EXHAUSTED'):b.run(runner,['synthetic'],{},15,65536)
 def test_production_stage_explicitly_held_before_locks_or_reads(self):
  # Only Path resolution is synthetic; no actual /opt path is touched.
  with patch.object(pathlib.Path,'resolve',lambda self,strict=False:self):
   with self.assertRaisesRegex(ValueError,'NOT_QUALIFIED_FIXED_LAUNCH'):t.install(pathlib.Path('/opt/quant-fabric'),{}, {},None,None,outer=None)
if __name__=='__main__':unittest.main()
