"""Temporary signed fixtures; no financial network or production state."""
from contextlib import closing
from datetime import datetime,timedelta,timezone
import os,sqlite3
from producer.contract_v1 import canonical
from executor.account_native_client import WorkerPermit
from executor.daily_probe_ctl import Blocked
from executor.freqtrade_bootstrap import EntryGuard
from executor.live_account_v1 import LiveAccountRoot
from test_r187_exact_helper_integration import ExactHelperIntegration

class TestRefresh(ExactHelperIntegration):
 def test_rollback_expiry_and_root_refresh(self):
  self.consumer.prepare(self.digest,native_profile=self.release/'live-profile.json',execution_mode='LIVE')
  with self.consumer.connect() as db:db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.old,))
  now=[datetime.now(timezone.utc)];root=LiveAccountRoot(self.consumer,self.oldrec,clock=lambda:now[0])
  controls=root.base/'control';controls.mkdir()
  first=root.stage_rule_revision([self.old],expected_previous=None)
  def gate():return dict(run_id=self.oldrec['run_id'],package_sha256=self.old,
    observed_at=now[0].isoformat().replace('+00:00','Z'),valid_until=(now[0]+timedelta(seconds=15)).isoformat().replace('+00:00','Z'))
  control1=root.publish_rule_inputs(gate(),first)
  guard=EntryGuard(self.oldrec,controls/'entry_gate.json',root.base/'state')
  worker=WorkerPermit(self.oldrec,guard,control_owner=os.geteuid(),clock=lambda:now[0])
  def read():
   with closing(sqlite3.connect(guard.db)) as db,db:
    db.execute('BEGIN IMMEDIATE');return worker.live_rule_inputs(db)[0]['revision']
  guard.control.write_bytes(canonical(control1));self.assertEqual(read(),1)
  backup=guard.db.with_name('fixture-old.sqlite3')
  with closing(sqlite3.connect(guard.db)) as src,closing(sqlite3.connect(backup)) as dst:src.backup(dst)
  second=root.stage_rule_revision([self.digest,self.old],expected_previous=first['revision_sha256'])
  control2=root.publish_rule_inputs(gate(),second);guard.control.write_bytes(canonical(control2));self.assertEqual(read(),2)
  with closing(sqlite3.connect(backup)) as src,closing(sqlite3.connect(guard.db)) as dst:src.backup(dst)
  guard.control.write_bytes(canonical(control1));self.assertEqual(read(),1)
  now[0]+=timedelta(seconds=16)
  with self.assertRaises(Blocked) as caught:read()
  refreshed=root.published_rule_control(gate());guard.control.write_bytes(canonical(refreshed))
  self.assertEqual(read(),2)
  with sqlite3.connect(guard.db) as db:self.assertEqual(db.execute('SELECT revision FROM live_rule_cursor').fetchone(),(2,))
  with self.consumer.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM order_events').fetchone()[0],0)
  print('R363 old_control_fresh=ACCEPT_1 expired=BLOCKED:'+str(caught.exception)+' root_refresh=ACCEPT_2 cursor=2 order_events=0')
