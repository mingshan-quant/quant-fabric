"""Candidate-only tests: actual risk/Gate/Root/SQLite; synthetic Linux facts.

No production import path, credentials, subprocess, network, or Root execution.
"""
from pathlib import Path
import sys,os,json,copy,sqlite3,unittest,types
from datetime import timedelta
from contextlib import contextmanager
from unittest.mock import patch
TESTS=Path(__file__).resolve().parent
ROOT=TESTS.parent
# Isolated (-I) invocation resolves only this checkout and its existing fixtures.
sys.path[:0]=[str(ROOT),str(TESTS)]
import test_r41_incident_starting_view as F
from executor import keyless_test_incident_v1 as I,account_native_root as R
from executor.account_gate_v1 import stamp,encoded,digest
from executor.account_native_client import WorkerPermit,atomic
from executor.freqtrade_bootstrap import EntryGuard
from executor.freqtrade_supervisor import collect_native,risk_control
from producer.contract_v1 import ContractError

class FinalSample(unittest.TestCase):
    def setUp(self):
        self.t=F.Fixture();self.t.setUp();self.addCleanup(self.t.tearDown)
        self.zero=self.t.now;self.delay=16;self.tail=1;self.full_captures=0
        self.adapter=self.t.make_adapter();self.before=self.t.old_ledger()
        self.identity={'unit':'synthetic','pid':42,'birth':7,'bootstrap':43,'bootstrap_birth':8,'loaded_sha256':'b'*64}
        self.bad_runtime=False;self.bad_journal=False;self.bad_history=False;self.bad_source=False
        self.p=self.t.provider;original_capture=self.p.capture
        def capture(c,record,stage):
            self.full_captures+=1
            self.t.now+=timedelta(seconds=self.delay)
            if self.delay>20:raise ContractError('source_capture_age')
            if self.full_captures>1 and self.bad_source:raise ContractError('incident_batch_source_changed')
            if self.full_captures>1 and self.bad_history:raise ContractError('incident_batch_history_changed')
            f=original_capture(c,record,stage)
            f.update(target_runtime_identity=copy.deepcopy(self.identity),target_runtime_config_sha256=digest({'dry_run':True}))
            return f
        self.p.capture=capture
        def runtime(c,stage):
            result=copy.deepcopy(self.identity)
            if self.bad_runtime and self.full_captures:result['birth']+=1
            self.t.now+=timedelta(seconds=self.tail)
            return {'identity':result,'config':{'dry_run':True}}
        self.p.target_runtime=runtime
        def sources():
            self.t.now+=timedelta(seconds=self.tail)
            files={k:{'sha256':v}for k,v in self.t.doc['effective_code_hashes'].items()}
            if self.bad_source:files[next(iter(files))]['sha256']='0'*64
            return files
        self.p.verify_sources=sources
        self.p.verify_inactive=lambda c:None;self.p.verify_stopped098=lambda c:None
        self.p.old_quiet=lambda:None;self.p.root_projection=lambda c:None
        def facts():
            with sqlite3.connect(self.t.db)as c:return original_capture(c,self.t.record,'tail_read')
        def historical():
            h=facts()['history_tables']
            if self.bad_history:h[next(iter(h))]='f'*64
            return h
        self.p.historical=historical
        def journal():
            f=facts();j={k:f[k] for k in ('target_snapshot_sha256','local_phase','local_request_body','local_order_id','signal_consumed','native_dispatches')}
            if self.bad_journal:j['signal_consumed']=True
            return j
        self.p.target_journal=journal
        self.mono=patch.object(I.time,'monotonic',lambda:(self.t.now-self.zero).total_seconds())
        self.mono.start();self.addCleanup(self.mono.stop)
    def quotes(self,pairs):
        return {p:{'mark':'2320','observed_at':stamp(self.t.now),'collected_at':stamp(self.t.now),'raw_sha256':'d'*64,'source':'SYNTHETIC_NO_HTTP'}for p in pairs}
    def observe(self,quotes=None):
        snap=collect_native(self.t.state,self.t.record)
        q=self.quotes(self.t.record['pairs']);ctl=risk_control(snap,q,self.t.record,now=self.t.now)
        self.original_control=copy.deepcopy(ctl)
        return self.adapter.update(snap,ctl,quotes or self.quotes,collector=collect_native,quotes=q)
    def clear_request(self):
        with sqlite3.connect(self.t.state/'entry_attempts.sqlite3')as c:c.execute('DELETE FROM account_native_requests')
        (self.t.state/'account_request.json').unlink()
    def root_rows(self):
        with sqlite3.connect(self.t.db)as c:return c.execute('SELECT state FROM account_gate_intents WHERE intent_id=?',(self.t.intent['intent_id'],)).fetchall()
    def assert_preserved(self):self.assertEqual(self.t.old_ledger(),self.before)
    def test_offer_real_late_sample_then_original_worker_gate_accepts(self):
        self.clear_request();account=self.observe();control=self.adapter.final_incident_control()
        control['account_gate']=account
        control['new_entries_allowed'] &= account['incident_new_entries_allowed']
        self.assertGreaterEqual(self.t.now,F.datetime.fromisoformat(self.original_control['valid_until'].replace('Z','+00:00')))
        self.assertEqual(control['observed_at'],stamp(self.t.now))
        self.assertGreater(F.datetime.fromisoformat(control['valid_until'].replace('Z','+00:00')),self.t.now)
        atomic(self.t.control/'entry_gate.json',control,mode=0o444)
        guard=EntryGuard(self.t.record,self.t.control/'entry_gate.json',self.t.state)
        self.assertEqual(guard.allow(now=self.t.now),(True,'PASS'))
        self.assertEqual(self.full_captures,1);self.assertEqual(self.root_rows(),[]);self.assert_preserved()
    def test_request_two_captures_original_checkpoints_commit_then_worker_permit(self):
        state=self.observe()
        self.assertEqual(state['permit_state'],'AUTHORIZED');self.assertEqual(self.full_captures,2)
        self.assertEqual(self.root_rows(),[('SUBMITTING',)])
        permit=json.loads((self.t.control/'account_permit.json').read_bytes())
        self.assertEqual(permit['observed_at'],stamp(self.t.now))
        self.assertGreaterEqual((F.datetime.fromisoformat(permit['valid_until'].replace('Z','+00:00'))-self.t.now).total_seconds(),5)
        guard=types.SimpleNamespace(db=self.t.state/'entry_attempts.sqlite3',state=self.t.state,control=self.t.control/'entry_gate.json')
        worker=WorkerPermit(self.t.record,guard,control_owner=os.getuid(),clock=self.t.clock)
        self.assertEqual(worker._permit(self.t.intent)['state'],'AUTHORIZED')
        self.assertEqual(self.t.contract._batch,None);self.assert_preserved()
    def test_chain_64_seconds_final_real_sample_and_sdk_5_second_poll_succeed(self):
        # Start before the already frozen future signal; total chain age is not
        # its age. All three complete captures retain the original per-scan 20s.
        self.t.now=self.t.now.replace(minute=9,second=49);start=self.t.now
        self.clear_request();account=self.observe();control=self.adapter.final_incident_control()
        control['account_gate']=account
        control['new_entries_allowed'] &= account['incident_new_entries_allowed']
        atomic(self.t.control/'entry_gate.json',control,mode=0o444)
        guard=EntryGuard(self.t.record,self.t.control/'entry_gate.json',self.t.state)
        self.t.now+=timedelta(seconds=5)
        self.assertEqual(guard.allow(now=self.t.now),(True,'PASS'))
        worker=WorkerPermit(self.t.record,guard,control_owner=os.getuid(),clock=self.t.clock)
        args={'client_id':self.t.intent['client_order_id'],'slot':self.t.intent['signal_at'],'pair':self.t.intent['pair']}
        with sqlite3.connect(worker.db)as c:
            c.execute('BEGIN IMMEDIATE');self.assertFalse(worker.predispatch(c,**args))
        self.t.now+=timedelta(seconds=5)
        state=self.observe();self.assertEqual(state['permit_state'],'AUTHORIZED')
        final_control=self.adapter.final_incident_control();final_control['account_gate']=state
        final_control['new_entries_allowed'] &= state['incident_new_entries_allowed']
        atomic(self.t.control/'entry_gate.json',final_control,mode=0o444)
        permit=json.loads((self.t.control/'account_permit.json').read_bytes())
        self.assertEqual(permit['observed_at'],'2026-10-26T03:10:48Z')
        self.assertEqual(permit['valid_until'],'2026-10-26T03:11:00Z')
        self.t.now+=timedelta(seconds=5)
        self.assertEqual(guard.allow(now=self.t.now),(True,'PASS'))
        with sqlite3.connect(worker.db)as c:
            c.execute('BEGIN IMMEDIATE');self.assertTrue(worker.predispatch(c,**args))
            self.assertEqual(worker.row(c,args['client_id'])['phase'],'ARMED')
        self.assertEqual((self.t.now-start).total_seconds(),64)
        self.assertEqual((self.t.now-F.datetime.fromisoformat(self.t.intent['signal_at'].replace('Z','+00:00'))).total_seconds(),53)
        self.assertEqual(self.full_captures,3);self.assertEqual(self.root_rows(),[('SUBMITTING',)])
        self.assert_preserved()

    def test_capture_over_budget_rolls_back_without_permit(self):
        self.delay=21
        with self.assertRaisesRegex(ContractError,'source_capture_age'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assertFalse((self.t.control/'account_permit.json').exists());self.assertIsNone(self.t.contract.frame);self.assert_preserved()
    def test_tail_delay_rolls_back_new_reservation(self):
        self.tail=16
        with self.assertRaises(I.FinalSampleExpired):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assertIsNone(self.t.contract._batch);self.assertIsNone(self.t.contract.frame);self.assert_preserved()
    def test_short_capture_long_tail_does_not_outlive_target_control(self):
        self.delay=1;self.tail=16
        with self.assertRaises(I.FinalSampleExpired):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assertFalse((self.t.control/'account_permit.json').exists());self.assert_preserved()
    def test_original_old_quotes_not_restamped_or_accepted(self):
        old=stamp(self.t.now-timedelta(seconds=10))
        def stale(pairs):return {p:{**q,'observed_at':old}for p,q in self.quotes(pairs).items()}
        with self.assertRaisesRegex(ContractError,'independent_market_unavailable'):self.observe(stale)
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()
    def test_quote_future_refused(self):
        def future(pairs):return {p:{**q,'observed_at':stamp(self.t.now+timedelta(seconds=1))}for p,q in self.quotes(pairs).items()}
        with self.assertRaisesRegex(ContractError,'incident_final_quote_source'):self.observe(future)
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()
    def test_runtime_birth_change_rolls_back(self):
        self.bad_runtime=True
        with self.assertRaisesRegex(ContractError,'incident_batch_runtime_changed'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()
    def test_journal_change_rolls_back(self):
        self.bad_journal=True
        with self.assertRaisesRegex(ContractError,'incident_batch_journal_changed'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()
    def test_history_change_rolls_back(self):
        self.bad_history=True
        with self.assertRaisesRegex(ContractError,'incident_batch_history_changed'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()
    def test_source_change_rolls_back(self):
        self.bad_source=True
        with self.assertRaisesRegex(ContractError,'incident_batch_source_changed'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()
    def test_no_generic_unverified_recovery(self):
        with sqlite3.connect(self.t.db)as c:c.execute("UPDATE runs SET status='UNVERIFIED' WHERE run_id=?",(self.t.record['run_id'],))
        with self.assertRaisesRegex(ContractError,'incident_target_authoritative'):self.observe()
        with sqlite3.connect(self.t.db)as c:self.assertEqual(c.execute('SELECT status FROM runs WHERE run_id=?',(self.t.record['run_id'],)).fetchone()[0],'UNVERIFIED')
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()
    def test_expired_signal_not_replayed(self):
        self.t.now+=timedelta(seconds=61)
        state=self.observe();self.assertEqual(state['permit_state'],'REJECTED')
        self.assertFalse(state['incident_new_entries_allowed']);self.assertIsNone(state['incident_request_offer']);self.assert_preserved()
    def test_duplicate_unknown_root_not_reauthorized(self):
        self.observe()
        with sqlite3.connect(self.t.db)as c:c.execute("UPDATE account_gate_intents SET state='UNKNOWN' WHERE intent_id=?",(self.t.intent['intent_id'],))
        with self.assertRaisesRegex(ContractError,'incident_batch_unknown_query_only'):self.observe()
        self.assertEqual(self.root_rows(),[('UNKNOWN',)]);self.assert_preserved()
    def test_keyboard_interrupt_between_original_checkpoints_rolls_back(self):
        with patch.object(self.adapter.gate,'_begin_submit_in',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assertFalse((self.t.control/'account_permit.json').exists());self.assertIsNone(self.t.contract._batch);self.assert_preserved()
    def test_caught_rollback_inside_batch_poisoned(self):
        original=self.adapter.gate._begin_submit_in
        def attack(c,key):
            try:c.rollback()
            except sqlite3.DatabaseError:pass
            return original(c,key)
        with patch.object(self.adapter.gate,'_begin_submit_in',side_effect=attack):
            with self.assertRaisesRegex(ContractError,'incident_batch_finish_scope'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()
    def test_second_capture_caught_rollback_still_poisons_whole_transaction(self):
        original=self.p.capture
        def attack(c,record,stage):
            if self.full_captures==1:
                try:c.rollback()
                except sqlite3.DatabaseError:pass
            return original(c,record,stage)
        self.p.capture=attack
        with self.assertRaisesRegex(ContractError,'incident_batch_refresh_scope'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assertFalse((self.t.control/'account_permit.json').exists())
        self.assertIsNone(self.t.contract._batch);self.assertIsNone(self.t.contract.frame);self.assert_preserved()

    def test_commit_failure_never_publishes(self):
        original=self.adapter.gate.tx
        @contextmanager
        def failing():
            with original()as c:
                yield c
                raise sqlite3.OperationalError('synthetic commit failure')
        with patch.object(self.adapter.gate,'tx',failing):
            with self.assertRaises(sqlite3.OperationalError):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assertFalse((self.t.control/'account_permit.json').exists());self.assertIsNone(self.t.contract.frame);self.assertIsNone(self.t.contract._frame_mono);self.assert_preserved()
    def test_post_commit_expiry_retains_submitting_no_permit(self):
        original=self.adapter.gate.tx
        @contextmanager
        def delayed():
            with original()as c:yield c
            self.t.now+=timedelta(seconds=16)
        with patch.object(self.adapter.gate,'tx',delayed):
            with self.assertRaises(I.FinalSampleExpired):self.observe()
        self.assertEqual(self.root_rows(),[('SUBMITTING',)]);self.assertFalse((self.t.control/'account_permit.json').exists());self.assert_preserved()
    def test_slow_atomic_never_leaves_authorized_and_keeps_held(self):
        original=R.atomic;writes=[]
        def slow(path,value,**kw):
            writes.append(value['state']);original(path,value,**kw)
            if value['state']=='AUTHORIZED':self.t.now+=timedelta(seconds=16)
        with patch.object(R,'atomic',slow):
            with self.assertRaises(I.FinalSampleExpired):self.observe()
        self.assertEqual(writes,['AUTHORIZED','REJECTED']);self.assertEqual(self.root_rows(),[('SUBMITTING',)])
        self.assertEqual(json.loads((self.t.control/'account_permit.json').read_bytes())['state'],'REJECTED');self.assert_preserved()

    def test_original_capacity_closed_does_not_reserve_or_authorize(self):
        snap=collect_native(self.t.state,self.t.record);q=self.quotes(self.t.record['pairs'])
        control=risk_control(snap,q,self.t.record,now=self.t.now)
        control.update(new_entries_allowed=False,capacity_blocker='native_state_or_host_memory_reserve')
        state=self.adapter.update(snap,control,self.quotes,collector=collect_native,quotes=q)
        self.assertNotEqual(state['permit_state'],'AUTHORIZED');self.assertEqual(self.root_rows(),[])
        self.assertFalse(self.adapter.final_incident_control()['new_entries_allowed']);self.assert_preserved()

    def test_private_batch_rejects_original_explicit_closed_control(self):
        snap=collect_native(self.t.state,self.t.record);q=self.quotes(self.t.record['pairs'])
        control=risk_control(snap,q,self.t.record,now=self.t.now);control['new_entries_allowed']=False
        with self.assertRaisesRegex(ValueError,'incident_batch_original_control_closed'):
            self.adapter.gate.authorize_incident_request(self.t.intent,self.adapter,control,self.quotes,collect_native)
        self.assertEqual(self.full_captures,0);self.assertEqual(self.root_rows(),[]);self.assert_preserved()

    def test_original_utc_day_guard_stays_hard(self):
        self.t.now=self.t.now.replace(hour=23,minute=59,second=50)
        with self.assertRaisesRegex(ContractError,'incident_no_day_reset'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()

    def test_wall_clock_backwards_refused(self):
        def backwards(pairs):
            self.t.now-=timedelta(seconds=17)
            return self.quotes(pairs)
        with self.assertRaises(I.FinalSampleExpired):self.observe(backwards)
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()

    def test_checkpoint_skip_poisoned_rollback(self):
        def skip(c,key):self.t.contract._batch_facts(c,self.t.record,'revalidate')
        with patch.object(self.adapter.gate,'_begin_submit_in',side_effect=skip):
            with self.assertRaisesRegex(ContractError,'incident_batch_stage'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assertIsNone(self.t.contract.frame);self.assert_preserved()

    def test_other_connection_cannot_consume_batch(self):
        def foreign(c,key):
            with sqlite3.connect(self.t.db)as other:self.t.contract._batch_facts(other,self.t.record,'begin_submit')
        with patch.object(self.adapter.gate,'_begin_submit_in',side_effect=foreign):
            with self.assertRaisesRegex(ContractError,'incident_batch_scope'):self.observe()
        self.assertEqual(self.root_rows(),[]);self.assert_preserved()

    def test_repeat_poll_keeps_one_identity_and_original_signal_deadline(self):
        self.delay=1;first=self.observe();second=self.observe()
        self.assertEqual(first['last_intent_id'],second['last_intent_id'])
        self.assertEqual(self.root_rows(),[('SUBMITTING',)])
        permit=json.loads((self.t.control/'account_permit.json').read_bytes())
        self.assertEqual(permit['expires_at'],stamp(F.datetime.fromisoformat(self.t.intent['signal_at'].replace('Z','+00:00'))+timedelta(seconds=60)))
        self.assertLessEqual(permit['valid_until'],permit['expires_at']);self.assert_preserved()

class IntegratedNative(F.StartingView):
    def setUp(self):
        super().setUp()
        original=self.t.provider.capture
        def fresh():
            self.t.quotes={p:{'mark':'2320','observed_at':stamp(self.t.now),'collected_at':stamp(self.t.now),
              'raw_sha256':'d'*64,'source':'SYNTHETIC_NO_HTTP'} for p in self.t.record['pairs']}
        fresh()
        def delayed(c,record,stage):
            self.t.now+=timedelta(seconds=16);fresh()
            return original(c,record,stage)
        self.t.provider.capture=delayed
    def test_10_original_observe_and_serve_publish_final_sample(self):
        start=self.t.now;r=self.native_tick()
        self.assertEqual(r['control']['reconciliation'],'PASS')
        self.assertEqual(r['control']['observed_at'],stamp(start+timedelta(seconds=16)))
        self.assertGreater(F.datetime.fromisoformat(r['control']['valid_until'].replace('Z','+00:00')),self.t.now)
        self.assertTrue(r['control']['new_entries_allowed']);self.assertEqual(self.status(),'RUNNING')
    def test_final_sampling_timeout_does_not_erase_health_state(self):
        original=self.t.contract._fresh_frame
        def slow(*a,**kw):
            result=original(*a,**kw)
            self.t.now+=timedelta(seconds=16)
            return result
        with patch.object(self.t.contract,'_fresh_frame',side_effect=slow):r=self.native_tick()
        self.assertEqual(r['control']['reason'],'incident_final_sample_expired')
        self.assertFalse(r['control']['new_entries_allowed']);self.assertEqual(self.status(),'STARTING')

if __name__=='__main__':unittest.main(verbosity=2)
