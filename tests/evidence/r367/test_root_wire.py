"""Root and Worker fixtures plus WireJournal/FakeApi; no real trade or venue."""
from contextlib import closing
from datetime import datetime,timedelta,timezone
import os,sqlite3
from producer.contract_v1 import canonical
from executor.account_native_client import WorkerPermit
from executor.freqtrade_bootstrap import EntryGuard
from executor.live_account_v1 import LiveAccountRoot
from executor.live_orders_v1 import WireJournal,WireRejected
from test_r187_exact_helper_integration import ExactHelperIntegration
from test_live_execution import FakeApi

class TestRootWire(ExactHelperIntegration):
 def exercise(self,action):
  self.consumer.prepare(self.digest,native_profile=self.release/'live-profile.json',execution_mode='LIVE')
  with self.consumer.connect() as db:db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.old,))
  now=datetime.now(timezone.utc);root=LiveAccountRoot(self.consumer,self.oldrec,clock=lambda:now)
  controls=root.base/'control';controls.mkdir()
  start=now.isoformat().replace('+00:00','Z');end=(now+timedelta(seconds=15)).isoformat().replace('+00:00','Z')
  gate=dict(run_id=self.oldrec['run_id'],package_sha256=self.old,observed_at=start,valid_until=end,
            reconciliation='PASS',new_entries_allowed=False,live_rule_execution='SIGNED_NET_TARGET_V1')
  first=root.stage_rule_revision([self.old],expected_previous=None);old=root.publish_rule_inputs(gate,first)
  guard=EntryGuard(self.oldrec,controls/'entry_gate.json',root.base/'state');guard.control.write_bytes(canonical(old))
  worker=WorkerPermit(self.oldrec,guard,control_owner=os.geteuid(),clock=lambda:now)
  with closing(sqlite3.connect(guard.db)) as db,db:
   db.execute('BEGIN IMMEDIATE');self.assertEqual(worker.live_rule_inputs(db)[0]['revision'],1)
  second=root.stage_rule_revision([self.digest,self.old],expected_previous=first['revision_sha256'])
  root.publish_rule_inputs(gate,second)
  self.assertEqual(root.published_rule_control(gate)['live_rule_revision_sha256'],second['revision_sha256'])
  pair=self.oldrec['pairs'][0];api=FakeApi();wire=WireJournal(guard.db,self.oldrec,api,control_path=guard.control);wire.install()
  trade=dict(id=7,pair=pair,is_short=False,open_date=start,entry_order_id='123',strategy='Synthetic',exchange='binance',leverage='1')
  qty='0.01' if action=='REDUCE' else '0.02';desired='0.01' if action=='REDUCE' else '0'
  plan=dict(run_id=self.oldrec['run_id'],writer_package_sha256=self.old,revision_sha256=first['revision_sha256'],
   decision_sha256='e'*64,targets_sha256='f'*64,client_order_id='qf-old-'+action.lower(),pair=pair,side='sell',amount=qty,
   order_type='limit',limit_price='2000',rate='2000',leverage='1',reduce_only=True,position_quantity='0.02',
   target_quantity=desired,in_flight_quantity='0',action=action,trade_id=7,target_trade=trade,signal_at=start,valid_until=end)
  old=dict(old,live_target_order=plan);guard.control.write_bytes(canonical(old))
  seed=dict(kind='EXIT',pair=pair,trade_id=7,rate='2000',signal_at=start,live_target_order=plan,target_trade=trade)
  with wire.operation(plan['client_order_id'],seed):api.create_order(pair,'limit','sell',float(qty),2000,{'reduceOnly':True})
  self.assertEqual(api.calls,1)
  with wire.tx() as db:db.execute("UPDATE live_wire_v1 SET state='ADOPTED' WHERE client_id=?",(plan['client_order_id'],))
  refreshed=root.published_rule_control(gate);self.assertEqual(refreshed['live_rule_revision_sha256'],second['revision_sha256'])
  refreshed=dict(refreshed,live_rule_execution='SIGNED_NET_TARGET_V1');refreshed.pop('live_target_order',None)
  guard.control.write_bytes(canonical(refreshed))
  plan2=dict(plan,client_order_id='qf-new-'+action.lower());seed2=dict(seed,live_target_order=plan2)
  with self.assertRaises(WireRejected):
   with wire.operation(plan2['client_order_id'],seed2):api.create_order(pair,'limit','sell',float(qty),2000,{'reduceOnly':True})
  self.assertEqual(api.calls,1)
  print('R367',action,'root_publication=2 stale_gate_cursor=1 fake_before=1 after_refresh_additional=0')
 def test_reduce(self):self.exercise('REDUCE')
 def test_close(self):self.exercise('CLOSE')
