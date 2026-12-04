"""Isolated original Root publication gate, synthetic ephemeral signatures."""
from datetime import datetime,timedelta,timezone
from executor import freqtrade_consumer as C
from executor.live_account_v1 import LiveAccountRoot
from producer.contract_v1 import ContractError,sha256
from test_r187_exact_helper_integration import ExactHelperIntegration
class TestRoot(ExactHelperIntegration):
 def test_current_old_and_wrong_account_basis(self):
  self.consumer.prepare(self.digest,native_profile=self.release/'live-profile.json',execution_mode='LIVE')
  with self.consumer.connect() as db:db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.old,))
  now=datetime.now(timezone.utc);root=LiveAccountRoot(self.consumer,self.oldrec,clock=lambda:now)
  (root.base/'control').mkdir()
  start=now.isoformat().replace('+00:00','Z');end=(now+timedelta(seconds=15)).isoformat().replace('+00:00','Z')
  snapshot={'trades':[],'orders':[]};snapshot['snapshot_sha256']=sha256(C._json(snapshot))
  venue={'observed_at':start};root.venue=venue;root.venue_source_sha256='c'*64
  gate=dict(run_id=self.oldrec['run_id'],package_sha256=self.old,observed_at=start,valid_until=end,
   reconciliation='PASS',new_entries_allowed=True,snapshot_sha256=snapshot['snapshot_sha256'],
   live_venue=dict(source_sha256='c'*64,observed_at=start,reconciliation=dict(reconciled=True)))
  first=root.stage_rule_revision([self.old],expected_previous=None);old=root.publish_rule_inputs(gate,first)
  second=root.stage_rule_revision([self.digest,self.old],expected_previous=first['revision_sha256']);current=root.publish_rule_inputs(gate,second)
  with self.assertRaisesRegex(ContractError,'live_net_rule_revision_unavailable'):
   root.prepare_rule_net_targets(snapshot,old,loaded={})
  changed=dict(current,live_venue=dict(current['live_venue'],source_sha256='d'*64))
  with self.assertRaisesRegex(ContractError,'live_net_original_account_basis_changed'):
   root.prepare_rule_net_targets(snapshot,changed,loaded={})
  with self.assertRaises(FileNotFoundError):root.prepare_rule_net_targets(snapshot,current,loaded={})
  with self.consumer.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM order_events').fetchone()[0],0)
  print('R366 old=REVISION_REJECTED wrong_source=BASIS_REJECTED current=PASSED_REVISION_THEN_MISSING_HEARTBEAT order_events=0')
