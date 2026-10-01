import json
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE/'stage'))
import offline_reconcile as o
import mac_handoff_pull as m
from publication_contract import MISSION, SCHEMA, digest, ContractError, write_json


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.now = datetime.now(timezone.utc)
        self.base = '04_reports/'+MISSION+'/'
        self.put('14_ledgers/autonomy_sleep_wake_state.json', {
            'generated_at': self.now.isoformat(), 'mode':'LOW_COST_WAIT',
            'worker_dispatch': {'local-01': {'decision':'ALLOW', 'evaluated_at':self.now.isoformat()}},
            'task_state': {'tasks':[]}, 'root': {'version':'V9','revision':'V9-R1','sha256':'a'*64}})
        self.put('14_ledgers/latest_node_state.json', {'workers': {'local-01': {
            'timestamp':self.now.isoformat(),'worker_version':'1.1.23.111','worker_generation':'GEN'}}})
        self.put(self.base+'approval-20260910-055218/launch_end.json', {'status':'STOPPED_ON_NATIVE_BLOCK_NO_RETRY'})
        self.put(self.base+'knowledge/delivery-checkpoint.json',{'mission':MISSION,'entries':[{
            'role':'native_approval','path':'approval-20260910-055218/launch_end.json',
            'sha256':digest((self.root/(self.base+'approval-20260910-055218/launch_end.json')).read_bytes())}]})
        self.events([])
        self.put('14_ledgers/owner_attention_delivery_state.json',{'observations':{}})

    def tearDown(self): self.tmp.cleanup()

    def put(self, path, data):
        p=self.root/path; p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps(data))

    def event(self, family='ERROR', when=None, **kwargs):
        return dict(timestamp=(when or self.now-timedelta(hours=1)).isoformat(),
                    event_class=family, category='autonomy',job_id='worker-sleep-sentinel',
                    receiver='owner_attention_gate:worker-sleep-sentinel', **kwargs)

    def events(self, rows):
        (self.root/'14_ledgers/owner_attention_delivery.jsonl').write_text(
            ''.join(json.dumps(r)+'\n' for r in rows))

    def snapshot(self, since=None):
        return o.remote_snapshot(self.root,since,self.now)

    def test_ten_days_cross_date_duplicates(self):
        rows=[self.event(when=self.now-timedelta(days=i,hours=1)) for i in range(10)]
        self.events(rows+rows)
        s=self.snapshot()
        self.assertEqual(s['counts']['duplicate_rows'],10)
        self.assertEqual(len(s['issues']),1)
        self.assertEqual(s['issues'][0]['count'],10)

    def test_normal_counters_timestamps_not_obligations(self):
        self.events([self.event('NORMAL_WAIT',when=self.now-timedelta(minutes=i),observation_count=i) for i in range(20)])
        self.assertEqual(self.snapshot()['issues'],[])

    def test_explicit_recovery_then_error_reopens_same_problem(self):
        self.events([self.event(when=self.now-timedelta(hours=3)),
                     self.event('RECOVERED',when=self.now-timedelta(hours=2)), self.event()])
        s=self.snapshot();self.assertEqual(len(s['issues']),1)
        self.assertEqual(s['issues'][0]['status'],'UNRESOLVED')

    def test_explicit_recovery_closes_without_deleting_failure(self):
        self.events([self.event(),self.event('RECOVERED',when=self.now)])
        s=self.snapshot();self.assertEqual(s['issues'][0]['status'],'RECOVERED_BY_EXPLICIT_EVENT')
        self.assertEqual(s['issues'][0]['count'],1)

    def test_worker_allow_does_not_close_unrelated_error(self):
        self.events([self.event()]); self.assertEqual(self.snapshot()['issues'][0]['status'],'UNRESOLVED')

    def test_fresh_worker_can_close_offline_only(self):
        self.events([self.event('OFFLINE')])
        self.assertEqual(self.snapshot()['issues'][0]['status'],'RECOVERED_BY_FRESH_WORKER_AND_DISPATCH')

    def test_stale_worker_not_falsely_recovered(self):
        self.put('14_ledgers/latest_node_state.json',{'workers':{'local-01':{'timestamp':(self.now-timedelta(days=1)).isoformat()}}})
        self.events([self.event('OFFLINE')]);self.assertEqual(self.snapshot()['issues'][0]['status'],'UNRESOLVED')

    def test_approval_stays_stopped_on_reconnection(self):
        self.assertEqual(self.snapshot()['current']['approval']['status'],'STOPPED_OWNER_PRESENCE_NOT_CONFIRMED')
        self.assertFalse(self.snapshot()['current']['approval']['auto_start_permitted'])

    def test_corrupt_journal_is_gap_not_no_problems(self):
        (self.root/'14_ledgers/owner_attention_delivery.jsonl').write_text('{broken\n')
        self.assertEqual(self.snapshot()['coverage'],'PARTIAL')

    def test_future_and_old_events_excluded(self):
        self.events([self.event(when=self.now+timedelta(seconds=1)),self.event(when=self.now-timedelta(days=11))])
        self.assertEqual(self.snapshot()['counts']['unique_observations'],0)

    def test_future_checkpoint_rejected(self):
        with self.assertRaises(ContractError):self.snapshot((self.now+timedelta(seconds=1)).isoformat())

    def test_longer_absence_not_claimed_fully_covered(self):
        self.assertEqual(self.snapshot((self.now-timedelta(days=12)).isoformat())['window_status'],'PARTIAL_ABSENCE_EXCEEDS_TEN_DAYS')

    def test_symlink_fails_closed(self):
        p=self.root/'14_ledgers/latest_node_state.json'
        q=self.root/'other.json';p.rename(q);p.symlink_to(q)
        self.assertFalse(self.snapshot()['current']['worker']['fresh'])

    def test_raw_message_not_exported(self):
        self.events([self.event(message='DO_NOT_EXPORT_PRIVATE_BODY')])
        self.assertNotIn('DO_NOT_EXPORT',json.dumps(self.snapshot()))

    def setup_mirror(self):
        directory=self.root/'runtime';directory.mkdir()
        entry=self.root/'entry.md'
        header={'schema':SCHEMA,'mission':MISSION,'classification':'sanitized-publication',
                'canonical':False,'designated_by':'main','revision':1}
        content=('<!-- quant-handoff '+json.dumps(header)+' -->\nBody\n').encode()
        rendered=m.render(content,'TEST',self.now.isoformat());entry.write_bytes(rendered)
        write_json(directory/'pull-state.json',{'mission':MISSION,'entry_sha256':digest(rendered),
                   'remote_sha256':digest(content),'remote_revision':1})
        response={'host_identity_verified':True,'status':'UNCHANGED','sha256':digest(content),
                  'revision':1,'content_transferred':False,'reconciliation':self.snapshot()}
        return directory,entry,response

    def test_actual_mirror_reconcile_and_replay_no_dispatch(self):
        directory,entry,response=self.setup_mirror()
        for _ in range(2):
            result=m.pull_once(entry,directory,transport=lambda _:response)
            self.assertEqual(result['reconciliation'],'RECEIVED_RECONCILED_READ_BACK')
            self.assertEqual(result['task_dispatches'],0);self.assertEqual(result['model_calls'],0)
        self.assertEqual(entry.read_text().count('## Offline Return Reconciliation'),1)

    def test_stop_persists_no_transport_even_after_restart(self):
        directory,entry,response=self.setup_mirror()
        write_json(directory/'receiver-control.json',{'mission':MISSION,'state':'STOPPED'})
        def fail(_):raise AssertionError('TRANSPORT_MUST_NOT_START')
        for _ in range(2):self.assertEqual(m.pull_once(entry,directory,transport=fail)['status'],'OWNER_STOP_PERSISTED')

    def test_hash_conflict_no_summary_or_side_effect(self):
        directory,entry,response=self.setup_mirror();before=entry.read_bytes()
        response['sha256']='f'*64
        result=m.pull_once(entry,directory,transport=lambda _:response)
        self.assertEqual(result['status'],'UNCHANGED_CHECKPOINT_MISMATCH');self.assertEqual(before,entry.read_bytes())

    def test_interrupted_replace_recovers_from_journal(self):
        directory,entry,response=self.setup_mirror()
        original=m.atomic_write
        def interrupt(path,content):
            original(path,content)
            if path==entry:raise RuntimeError('SIMULATED_CRASH_AFTER_REPLACE')
        with patch.object(m,'atomic_write',interrupt):
            self.assertEqual(m.pull_once(entry,directory,transport=lambda _:response)['status'],'PULL_FAILURE_REDACTED')
        result=m.pull_once(entry,directory,transport=lambda _:response)
        self.assertTrue(result['recovered_interrupted_commit'])
        self.assertEqual(result['reconciliation'],'RECEIVED_RECONCILED_READ_BACK')

    def test_cancelled_expired_tasks_cannot_be_replayed(self):
        self.put('14_ledgers/autonomy_sleep_wake_state.json',{
            'task_state':{'tasks':[{'task_id':'old','status':'EXPIRED'},{'task_id':'cancelled','status':'CANCELLED'}]}})
        s=self.snapshot();self.assertEqual(s['task_dispatches'],0)
        self.assertFalse(s['current']['new_execution_authorized_by_this_reader'])
        self.assertIn('No new economic attempt',o.render(s).decode())

    def test_mission_mismatch(self):
        s=self.snapshot();s['mission']='OTHER'
        with self.assertRaises(ContractError):o.validate(s)

    def test_unknown_authentication_not_invented(self):
        s=self.snapshot();self.assertEqual(s['model_calls'],0)
        self.assertNotIn('account_verified',s)

    def test_outstanding_error_before_window_not_forgotten(self):
        self.put('14_ledgers/owner_attention_delivery_state.json',{'observations':{
            'autonomy:old-incident':{'severity':'ERROR','observed_at':(self.now-timedelta(days=12)).isoformat()}}})
        self.assertEqual(self.snapshot()['issues'][0]['status'],'CURRENT_UNRESOLVED_REQUIRES_RECONCILIATION')

    def test_semantic_duplicate_json_order(self):
        e=self.event();raw=json.dumps(e)+'\n'+json.dumps(e,sort_keys=True)+'\n'
        (self.root/'14_ledgers/owner_attention_delivery.jsonl').write_text(raw)
        self.assertEqual(self.snapshot()['counts']['duplicate_rows'],1)

    def test_ssh_preserves_empty_reconciliation_arguments(self):
        from types import SimpleNamespace
        proc=SimpleNamespace(returncode=0,stdout='{}',stderr='')
        with patch.object(m.subprocess,'run',return_value=proc) as run:
            m.ssh_read(None)
        self.assertEqual(run.call_args.args[0][-2:],["''","''"])

    def test_native_gate_recovery_reason_closes_historical_attention(self):
        self.events([self.event('ATTENTION'),self.event('NORMAL_WAIT',when=self.now,reason='recovery_to_normal')])
        self.assertEqual(self.snapshot()['issues'][0]['status'],'RECOVERED_BY_EXPLICIT_GATE_TRANSITION')

    def test_legacy_positive_and_normal_internal_not_unresolved_work(self):
        self.events([self.event('NORMAL_INTERNAL'),self.event('RECOVERY_OR_POSITIVE')])
        self.assertEqual(self.snapshot()['issues'],[])
        self.assertEqual(self.snapshot()['counts']['legacy_recovery_or_positive_not_economic_evidence'],1)

    def test_approval_successor_reference_not_pinned_to_old_receipt(self):
        self.put(self.base+'approval-new/record.json',{'status':'SOME_NEW_STATE'})
        self.put(self.base+'knowledge/delivery-checkpoint.json',{'mission':MISSION,'entries':[{
            'role':'native_approval','path':'approval-new/record.json',
            'sha256':digest((self.root/(self.base+'approval-new/record.json')).read_bytes())}]})
        s=self.snapshot()['current']['approval']
        self.assertEqual(s['status'],'UNKNOWN_REQUIRES_FRESH_RECONCILIATION')
        self.assertFalse(s['auto_start_permitted'])

    def test_mutated_approval_reference_no_revival(self):
        self.put(self.base+'approval-20260910-055218/launch_end.json',{'status':'APPROVED'})
        self.assertIn('CURRENT_APPROVAL_REFERENCE_HASH_MISMATCH',self.snapshot()['gaps'])

if __name__=='__main__':unittest.main(verbosity=2)
