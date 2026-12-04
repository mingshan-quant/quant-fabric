"""Local protected-file fixture only. before_create does not call a venue."""
from datetime import timedelta
from executor.daily_probe_ctl import Blocked
from test_live_target_worker_permit import LiveTargetWorkerPermit,NOW
class TestCases(LiveTargetWorkerPermit):
 def test_a_old_matching_control_and_test_permit(self):
  target=self.offer();self.arm(target)
  self.worker.before_create(target['client_order_id'],self.native(target),target_trade=self.trade(target))
  self.assertEqual(self.row()['phase'],'CREATE_ATTEMPTED')
  print('R364 A matching_old_control_and_synthetic_permit=CREATE_ATTEMPTED venue_calls=0')
 def test_b_new_revision_control_after_permit(self):
  target=self.offer();self.arm(target)
  self.publish(target,live_rule_revision_sha256='e'*64)
  with self.assertRaises(Blocked) as caught:
   self.worker.before_create(target['client_order_id'],self.native(target),target_trade=self.trade(target))
  self.assertEqual(self.row()['phase'],'ARMED')
  print('R364 B new_revision=BLOCKED:'+str(caught.exception)+' phase=ARMED venue_calls=0')
 def test_c_expired_control_after_permit(self):
  target=self.offer();self.arm(target);self.now=NOW+timedelta(seconds=16)
  with self.assertRaises(Blocked) as caught:
   self.worker.before_create(target['client_order_id'],self.native(target),target_trade=self.trade(target))
  self.assertEqual(self.row()['phase'],'ARMED')
  print('R364 C expired=BLOCKED:'+str(caught.exception)+' phase=ARMED venue_calls=0')
