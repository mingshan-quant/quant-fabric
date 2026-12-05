"""Actual WireJournal with fake in-memory vendor only, no network."""
from datetime import datetime,timedelta,timezone
import unittest
from executor.account_native_client import atomic
from executor.live_orders_v1 import WireRejected
from test_live_execution import Wire,BIND,PAIR

class TestExitWire(unittest.TestCase):
 def test_exit_revision_controls(self):
  for action in ('REDUCE','CLOSE'):
   for scenario in ('matching','control_changed','cursor_changed'):
    with self.subTest(action=action,scenario=scenario):
     f=Wire('runTest');f.setUp()
     try:
      now=datetime.now(timezone.utc);start=(now-timedelta(seconds=1)).isoformat().replace('+00:00','Z');end=(now+timedelta(seconds=15)).isoformat().replace('+00:00','Z')
      old='c'*64;new='f'*64;client='qf-'+action.lower()+'-'+scenario.replace('_','-')
      f.j.binding=dict(BIND,package_sha256='a'*64,account_gate_scope=dict(BIND['account_gate_scope'],source_commit='b'*40))
      f.j.control_path=f.root/'entry_gate.json'
      trade=dict(id=7,pair=PAIR,is_short=False)
      qty='0.01' if action=='REDUCE' else '0.02';desired='0.01' if action=='REDUCE' else '0'
      plan=dict(revision_sha256=old,decision_sha256='e'*64,client_order_id=client,pair=PAIR,side='sell',
       amount=qty,order_type='market',limit_price='2000',reduce_only=True,position_quantity='0.02',
       target_quantity=desired,in_flight_quantity='0',action=action,trade_id=7,target_trade=trade,signal_at=start,valid_until=end)
      control=dict(run_id=f.j.binding['run_id'],package_sha256=f.j.binding['package_sha256'],observed_at=start,valid_until=end,
       reconciliation='PASS',new_entries_allowed=False,live_rule_execution='SIGNED_NET_TARGET_V1',
       live_rule_revision_sha256=(new if scenario=='control_changed' else old),live_target_order=plan)
      atomic(f.j.control_path,control)
      with f.j.tx() as db:
       db.execute('CREATE TABLE live_rule_cursor(run_id TEXT PRIMARY KEY,revision INTEGER,revision_sha256 TEXT)')
       db.execute('INSERT INTO live_rule_cursor VALUES (?,?,?)',(f.j.binding['run_id'],1,new if scenario=='cursor_changed' else old))
      seed=dict(kind='EXIT',pair=PAIR,trade_id=7,rate='2000',signal_at=start,live_target_order=plan,target_trade=trade)
      try:
       with f.j.operation(client,seed):f.api.create_order(PAIR,'market','sell',float(qty),2000,{'reduceOnly':True})
       result='FAKE_CREATE'
      except WireRejected as e:result='BLOCKED:'+str(e)
      expected='FAKE_CREATE' if scenario=='matching' else 'BLOCKED:live_wire_target_authority_changed_no_order'
      self.assertEqual(result,expected);self.assertEqual(f.api.calls,1 if scenario=='matching' else 0)
      print('R365',action,scenario,result,'fake_vendor_calls='+str(f.api.calls))
     finally:f.tearDown()
