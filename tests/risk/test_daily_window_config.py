"""Frozen TEST dates, legacy identity and no implicit LIVE activation."""
from pathlib import Path
import hashlib,json,sys,tempfile,unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from executor.daily_probe_ctl import Controller,Blocked,validate_config,utc
from executor.daily_probe_ctl import encoded
from executor.freqtrade_bootstrap import EntryGuard
from executor.daily_native_ctl import command,publish
from executor.daily_native_bridge import validate_command
from executor.daily_native_intents import DailyNativeIntents

class DailyWindow(unittest.TestCase):
 def config(self,new=True):
  c=json.loads((Path(__file__).parent/'fixtures/r40_native_daily.TEST.json').read_text())
  if new:c['window'].update(first_date_jst='2026-11-10',last_date_jst='2026-11-16',
    valid_from='2026-11-10T00:00:00Z',valid_until='2026-11-17T00:00:00Z')
  return c
 def controller(self,c):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
  p=Path(t.name).resolve()
  guard=EntryGuard({},p/'entry_gate.json',p)
  return Controller(guard.db,c,execution_path='FREQTRADE_NATIVE')
 def enable(self,ctl,now,path='freqtrade_native'):
  return ctl.enable(owner_confirm=True,now=utc(now),readiness=dict(mode=ctl.cfg['mode'],
   execution_path=path,config_sha256=ctl.fingerprint,
   native_run_id=ctl.cfg['native_run_id'],receipt_id='synthetic-only',
   valid_until=ctl.cfg['window']['valid_until']))
 def test_new_window_schedules_waits_and_expires_without_dispatch(self):
  c=self.config();ctl=self.controller(c);writer=Mock()
  self.assertEqual(self.enable(ctl,'2026-11-09T23:59:00Z')['next_slot'],'2026-11-10T00:00:00Z')
  self.assertEqual(ctl.tick(writer,now=utc('2026-11-09T23:59:59Z'))['status'],'WAIT_NEXT_SLOT')
  self.assertEqual(ctl.tick(writer,now=utc('2026-11-17T00:00:00Z'))['status'],'WINDOW_EXPIRED_NO_ENTRY')
  self.assertFalse(ctl.status()['state']['enabled']);self.assertEqual(writer.mock_calls,[])
 def test_legacy_window_is_accepted_and_remains_expired(self):
  c=self.config(False);ctl=self.controller(c)
  self.assertEqual(ctl.status()['window'],c['window'])
  with self.assertRaisesRegex(Blocked,'window_expired'):self.enable(ctl,'2026-11-09T23:59:00Z')
 def test_metadata_must_describe_the_same_frozen_interval(self):
  for k,v in [('first_date_jst','2026-11-20'),('last_date_jst','2026-11-09'),
              ('valid_until','2026-11-18T00:00:00Z'),('slot_utc','01:00'),('timezone','UTC')]:
   c=self.config();c['window'][k]=v
   with self.subTest(field=k),self.assertRaises(Blocked):validate_config(c)
 def test_controller_and_command_use_same_nondefault_slot_and_enable_is_idempotent(self):
  c=self.config();c['slot_jst']='13:15';c['window'].update(slot_jst='13:15',slot_utc='04:15',
   valid_from='2026-11-10T04:15:00Z',valid_until='2026-11-17T04:15:00Z')
  ctl=self.controller(c);now=utc('2026-11-10T04:00:00Z')
  self.assertEqual(self.enable(ctl,now)['next_slot'],'2026-11-10T04:15:00Z')
  v=command(c,True,now);self.assertEqual(validate_command(v,c,now)['next_slot'],ctl.status()['state']['next_slot'])
  p=ctl.db.parent/'enable.json';first=publish(c,p,enabled=True,owner_confirm=True,now=now)
  again=publish(c,p,enabled=True,owner_confirm=True,now=utc('2026-11-10T04:10:00Z'))
  self.assertEqual(first['command_id'],again['command_id']);self.assertEqual(first['next_slot'],again['next_slot'])
 def test_configuring_future_dates_does_not_claim_live_binding(self):
  c=self.config();c['mode']='LIVE'
  value=command(c,True,utc('2026-11-10T00:00:00Z'))
  self.assertEqual(validate_command(value,c,utc('2026-11-10T00:00:00Z'))['mode'],'LIVE')
  ctl=self.controller(c)
  with self.assertRaises(TypeError):Controller(ctl.db,c)
  with self.assertRaisesRegex(Blocked,'unknown_execution_path'):
   Controller(ctl.db,c,execution_path='USER_RUN')
  with self.assertRaisesRegex(Blocked,'identity_required'):
   self.enable(ctl,'2026-11-10T00:00:00Z',path='paper_bot')
  self.assertFalse(ctl.status()['state']['enabled'])
 def test_final_native_intent_gate_uses_same_future_window_and_dispatches_only_once(self):
  c=self.config();c['slot_jst']='02:00';c['window'].update(slot_jst='02:00',slot_utc='17:00',
   valid_from='2026-11-09T17:00:00Z',valid_until='2026-11-16T17:00:00Z')
  p=self.controller(c).db
  binding=dict(mode='DRYRUN',run_id=c['native_run_id'],package_sha256='a'*64,pairs=[c['pair']],
   daily_config_sha256=hashlib.sha256(encoded(c).encode()).hexdigest())
  journal=DailyNativeIntents(p,c,binding,clock=lambda:utc('2026-11-09T17:00:00Z'));calls=[]
  def checked_callback():
   journal.before_create(dict(pair=c['pair'],side='buy',ordertype='market',leverage=1,
    initial_order=True,reduceOnly=False,amount='.01',rate='2000'))
   calls.append(journal.context.get())  # No exchange client or order is called.
  args=dict(request_id='qf-dp-future',cycle_id='TEST:'+c['account_id']+':2026-11-09:1',
   kind='ENTRY',pair=c['pair'],params={'amount':'.01','max_notional':'20'},
   call_native=checked_callback,entry_authorized=True)
  journal.dispatch_once(**args);journal.dispatch_once(**args)
  self.assertEqual(calls,['qf-dp-future'])

if __name__=='__main__':unittest.main()
