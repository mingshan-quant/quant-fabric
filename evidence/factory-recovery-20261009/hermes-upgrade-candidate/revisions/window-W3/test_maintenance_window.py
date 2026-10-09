import importlib.util,tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
B=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('window',B/'maintenance_window.py');w=importlib.util.module_from_spec(s);s.loader.exec_module(w)
class WindowTests(unittest.TestCase):
 def test_exit_zero_not_phase_evidence(self):
  with self.assertRaisesRegex(RuntimeError,'DURABLE_PHASE'):w.confirm_driver_phase('restore',{'phase':'COMMITTED_SERVICE_STILL_STOPPED'})
  w.confirm_driver_phase('restore',{'phase':'RESTORED_SERVICE_STILL_STOPPED'})
 def test_durable_distinct_events(self):
  with tempfile.TemporaryDirectory(dir=B) as tmp:
   p=Path(tmp)/'journal.json';out={'whole_upgrade_accepted':False}
   for event in ['PREPARED','ACTUAL_FENCE_VERIFIED','SNAPSHOT_CONFIRMED_SERVICE_STILL_STOPPED','RESTORE_CONFIRMED_SERVICE_STILL_STOPPED','SERVICE_STARTED_OBSERVED_NOT_BUSINESS_ACCEPTANCE']:w.durable_receipt(p,out,event)
   actual=json.loads(p.read_text());self.assertEqual(len(actual['events']),5);self.assertFalse(actual['whole_upgrade_accepted']);self.assertEqual(len(list(Path(tmp).iterdir())),1)
 def test_cron_comments_not_execution(self):
  self.assertFalse(w.cron_active('# * * * * * python qq_soul_healthcheck.py','qq_soul_healthcheck.py'))
  self.assertTrue(w.cron_active('*/5 * * * * python qq_soul_healthcheck.py','qq_soul_healthcheck.py'))
 def state(self):return {'active_health_cron':False,'active_daily_cron':False,'holders':[],'inflight_consumers':[],'services':{u:{'MainPID':'0','ActiveState':'inactive','ControlGroup':''} for u in w.UNITS}}
 def test_daily_reader_cron_refused(self):
  a=self.state();a['active_daily_cron']=True
  with self.assertRaisesRegex(RuntimeError,'DAILY_CRON'):w.require_quiet(a)
 def test_health_restart_refused(self):
  a=self.state();a['active_health_cron']=True
  with self.assertRaisesRegex(RuntimeError,'HEALTH_CRON'):w.require_quiet(a)
 def test_active_service_refused(self):
  a=self.state();a['services'][w.UNITS[0]]['MainPID']='6384'
  with self.assertRaisesRegex(RuntimeError,'SERVICE_NOT_STOPPED'):w.require_quiet(a)
 def test_home_holder_refused(self):
  a=self.state();a['holders']=[{'pid':1}]
  with self.assertRaisesRegex(RuntimeError,'INFLIGHT'):w.require_quiet(a)
 def test_inflight_consumer_refused(self):
  a=self.state();a['inflight_consumers']=[{'pid':1}]
  with self.assertRaisesRegex(RuntimeError,'INFLIGHT'):w.require_quiet(a)
 def test_cold_services_accepted(self):
  with patch.object(w.Path,'exists',return_value=False):w.require_quiet(self.state())
 def test_remaining_cgroup_process_refused(self):
  with patch.object(w.Path,'exists',return_value=True),patch.object(w.Path,'read_text',return_value='42\n'):
   with self.assertRaisesRegex(RuntimeError,'SURVIVING_CGROUP'):w.require_quiet(self.state())
 def test_hash_drift_and_symlink_refused(self):
  with tempfile.TemporaryDirectory(dir=B) as tmp:
   p=Path(tmp)/'file';p.write_text('one');rows={str(p):w.digest(p)};w.verify_files(rows);p.write_text('two')
   with self.assertRaisesRegex(RuntimeError,'IDENTITY_DRIFT'):w.verify_files(rows)
   q=Path(tmp)/'link';q.symlink_to(p)
   with self.assertRaisesRegex(RuntimeError,'IDENTITY_DRIFT'):w.verify_files({str(q):w.digest(p)})
if __name__=='__main__':unittest.main(verbosity=2)
