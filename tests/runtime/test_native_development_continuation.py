"""Synthetic original-queue recovery checks; real engine evidence is separate."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
import sys
import unittest
import zipfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE/'tests'), str(HERE), str(HERE/'core/producer'), str(HERE/'producer')]
import test_r55_node_research_config as Fixtures
import continuing_plan as C
import input_versions as I
import loop as L
import supply_core as S
import result_delivery as D
from producer import runtime_context_v1 as R
from producer import freqai_research as F, node_runtime_v1 as Node


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        value = datetime(2026, 11, 6, 15, tzinfo=timezone.utc)
        return value if tz else value.replace(tzinfo=None)


def current_configuration():
    value = Fixtures.configuration()
    value.update(schema_version=2, training_interval='20251101-20261106',
        reserved_intervals=['20261107-20261121'], training_clock='EXPANDING_CLOSED_UTC_DAY',
        pairs=['ETH/USDT:USDT','BNB/USDT:USDT'], fee_per_side=.0007,
        coordinates=[v for v in value['coordinates'] if v[1] in ['P1','MR1','BO1']])
    return value


class CurrentDevelopment(unittest.TestCase):
    def setUp(self):
        self.clock = patch.object(C, 'datetime', Clock)
        self.clock.start(); self.addCleanup(self.clock.stop)
        self.base = Fixtures.ConfiguredQueue('test_single_queue_pair_binding_five_folds_and_unknown_attempt_recovery')
        self.base.setUp(); self.addCleanup(self.base.doCleanups)
        self.root = self.base.root
        # Complete the existing inert D24 parent with an identity-bound result.
        parent = S.jobs(self.root)[-1]
        self.finish(self.root, parent, sys.executable)
        self.old_jobs = deepcopy(S.jobs(self.root))
        self.old_journal = (self.root/'records/qfthin_research.jsonl').read_bytes()
        self.old_input = I.current(self.root)['input_version']
        self.configuration = current_configuration()
        S.atomic(self.root/C.NODE_RESEARCH_PATH, self.configuration)
        self.plan = I.make_native_plan(self.root, Clock.now(timezone.utc))
        folder = I.stage_path(self.root,self.plan)/'futures';folder.mkdir(parents=True)
        left,right=[int(I.day(v).timestamp()*1000) for v in self.plan['download_timerange'].split('-')]
        for name in I.input_names(self.plan):
            step=8*3600000 if 'funding_rate' in name else 3600000
            rows=[[t,.0001] if 'funding_rate' in name else [t,100.,101.,99.,100.,1.]
                  for t in range(left,right,step)]
            (folder/name).write_bytes(S.canonical(rows)+b'\n')
        receipt=dict(status='EXITED',exit_code=0,resource_stop=None,engine_version='2026.10',
            plan_id=self.plan['plan_id'],execution_id=self.plan['execution_id'],attempt=1,
            closed_snapshot=I.freeze_closed_snapshot(self.root,self.plan))
        self.version=I.publish(self.root,self.plan,receipt)
        for job in S.jobs(self.root):
            S.atomic(self.root/'outbox'/('fixture-'+job['item']+'.result-queued'),{'item':job['item']})

    def finish(self,root,job,python):
        result=dict(item=job['item'],candidate_hash=job['candidate_hash'],attempt_id=job['attempt_id'],
            param_id=job['param_id'],research_status='LOCAL_UNSIGNED_COMPLETE',
            runs=[{'metrics':{'trades':40,'Absolute profit':-1.0}} for _ in range(7)])
        path=root/'items'/job['item']/'result.json';S.atomic(path,result)
        S.update_job(root,job['candidate_hash'],status='LOCAL_RESULT_READY',result_sha256=S.file_hash(path))
        if not any(row.get('attempt_id')==job['attempt_id'] for row in S.journal_rows(root/'records/qfthin_research.jsonl')):
            S.append_once(root/'records/qfthin_research.jsonl',dict(classification='RESEARCH_ITEM',
                item=job['item'],attempt_id=job['attempt_id'],candidate_hash=job['candidate_hash']),
                'attempt_id',job['attempt_id'])
        S.atomic(root/'outbox'/('fixture-'+job['item']+'.result-queued'),{'item':job['item']})
        return 0

    def test_current_data_binding_and_frozen_future_holdout_preserve_old_input(self):
        old=I.resolve(self.root,{'input_version':self.old_input})
        current=I.resolve(self.root,{'input_version':self.version})
        self.assertEqual(old['rules']['ranges']['out_of_sample_reserved'],C.H.OLD_OOS)
        manifest = I.version_path(self.root, self.version, native=True) / 'MANIFEST.json'
        self.assertEqual(I.committed_native_inputs(self.root)[-1],
            (dict(path=str(manifest), bytes=manifest.stat().st_size, sha256=S.file_hash(manifest)),
             '20251101-20261106'))
        self.assertEqual(current['rules']['ranges']['out_of_sample_reserved'],'20261107-20261121')
        self.assertEqual(current['manifest']['identity']['timerange'],'20251101-20261106')
        self.assertEqual(current['research_configuration']['schema_version'],2)
        self.assertEqual(len(current['data_sha256']),6)
        for bad in (dict(self.configuration,reserved_intervals=[]),
                    dict(self.configuration,training_interval='20251101-20261107'),
                    dict(self.configuration,training_clock='PROFIT_SELECTED_END'),
                    dict(self.configuration,purpose='LIVE')):
            with self.subTest(bad=bad),self.assertRaises(ValueError):C.research_configuration(bad)
        legacy=Fixtures.configuration();legacy.update(training_interval='20251101-20261106')
        with self.assertRaisesRegex(ValueError,'holdout_overlap'):C.research_configuration(legacy)

    def test_clock_advancement_depends_on_closed_day_never_on_profit(self):
        wait=I.make_native_plan(self.root,Clock.now(timezone.utc))
        self.assertEqual(wait['reason'],'WAIT_NEXT_PREREGISTERED_CLOSED_UTC_DAY')
        self.assertEqual(wait['next_check_utc'],'2026-11-07T00:00:00+00:00')
        original=self.root/('freeze/research_configs/'+self.plan['identity']['research_configuration']['sha256']+'.json')
        pin=original.read_bytes()
        class Tomorrow(Clock):
            @classmethod
            def now(cls,tz=None):return datetime(2026,11,7,0,tzinfo=timezone.utc)
        with patch.object(C,'datetime',Tomorrow):
            nextplan=I.make_native_plan(self.root,Tomorrow.now(timezone.utc))
            self.assertEqual(nextplan['identity']['timerange'],'20251101-20261107')
            self.assertEqual(nextplan['identity']['research_configuration']['value']['reserved_intervals'],['20261108-20261122'])
        self.assertEqual(original.read_bytes(),pin)

    def test_batch_keeps_every_file_check_and_identical_input_metadata(self):
        context=I.current(self.root);plan=context['manifest']
        directory=Path(context['config']['datadir'])/'futures'
        expected={name:I.validate_data(directory/name,name,plan) for name in I.input_names(plan)}
        self.assertEqual(I.validate_data_batch(directory,plan),expected)
        last=directory/sorted(expected)[-1]
        rows=json.loads(last.read_bytes());rows.append(rows[-1])
        last.write_bytes(S.canonical(rows)+b'\n')
        with self.assertRaisesRegex(ValueError,'missing_duplicate_or_unordered'):
            I.validate_data_batch(directory,plan)

    def test_batch_rejects_changed_configuration_before_using_its_geometry(self):
        context=I.current(self.root);plan=deepcopy(context['manifest'])
        plan['identity']['research_configuration']['value']['criteria']['minimum_trades']=29
        with self.assertRaises(ValueError):
            I.validate_data_batch(Path(context['config']['datadir'])/'futures',plan)

    def test_negative_results_continue_through_three_distinct_families(self):
        done=[]
        def execute(root,job,python):
            plan=R.frozen_job_plan(root,S.state_locked(root),job)
            decision=plan['research_decision'];C.validate_research_followup(root,S.state_locked(root),decision)
            member=next(m for m in S.load(root/plan['catalogue_ref']['path'])['identity']['members'] if m['member_id']==plan['member_id'])
            done.append((job,member['family'],decision));return self.finish(root,job,python)
        with patch.object(L,'_local_runtime'),patch.object(D,'_capacity',return_value={}),patch.object(D,'_budget'):
            for _ in range(3):self.assertEqual(L.native_iteration(self.root,run=execute),'PROGRESS')
        self.assertEqual(len({j['attempt_id']for j,_,_ in done}),3)
        self.assertEqual(len({family for _,family,_ in done}),3)
        for index,(job,family,decision)in enumerate(done):
            if index:
                self.assertEqual(decision['parent_attempt_id'],done[index-1][0]['attempt_id'])
                self.assertEqual(decision['reason'],'NET_LOSS')
                self.assertFalse(decision['family_elimination'])
        self.assertEqual(S.jobs(self.root)[:len(self.old_jobs)],self.old_jobs)
        self.assertTrue((self.root/'records/qfthin_research.jsonl').read_bytes().startswith(self.old_journal))

    def test_unsigned_resident_consumes_result_and_reserves_its_successor(self):
        """Synthetic runner, real native selection, original trial, and local delivery."""
        from threading import Event
        root = self.root
        S.atomic(root/'handoff/HANDOFF.json', {'producer_id': 'fixture-mini'})
        S.atomic(root/'freeze/result_delivery.json', {
            'schema_version': 1, 'enabled': True, 'path': '/api/research/result',
            'compatible_reader_commit': 'a'*40, 'authority_ref': 'SYNTHETIC_TEST',
            'capacity': {'schema_version': 1, 'results': 8192, 'transports': 16384,
                         'logical_bytes': 16000000, 'full_retained_bytes': 256000000,
                         'physical_bytes': 1024000000, 'write_reserve_bytes': 64000000, 'backup_paths': []}})
        journal = root/'records/qfthin_research.jsonl'
        ran, queued, ticks = [], [], []
        stop = Event()
        original_iteration = L.native_iteration

        def synthetic_runner(root, job, python):
            self.assertLess(len(ran), 2)
            decision = R.frozen_job_plan(root, S.state_locked(root), job)['research_decision']
            C.validate_research_followup(root, S.state_locked(root), decision)
            if ran:
                self.assertEqual(decision['parent_attempt_id'], ran[0]['attempt_id'])
                self.assertEqual(decision['parent_result_sha256'], queued[0]['result']['result_file_sha256'])
                self.assertEqual(decision['reason'], 'NET_LOSS')
            result = {k: job[k] for k in ('item','candidate_hash','attempt_id','param_id','stage','timerange')}
            result.update(input_binding={k: job[k] for k in (
                'input_version','config_sha256','evaluation_sha256','strategy_sha256','data_sha256')},
                research_status='LOCAL_UNSIGNED_COMPLETE', completed_at='2026-11-06T15:00:00Z',
                runs=[{'metrics': {'trades': 40,'Absolute profit': -1.0}} for _ in range(7)])
            path = root/'items'/job['item']/'result.json'
            S.atomic(path, result)
            pin = S.file_hash(path)
            S.update_job(root, job['candidate_hash'], status='LOCAL_RESULT_READY', result_sha256=pin)
            S.append_once(journal, dict(classification='RESEARCH_ITEM', item=job['item'],
                attempt_id=job['attempt_id'], candidate_hash=job['candidate_hash'],
                research_status=result['research_status'], result_sha256=pin), 'attempt_id', job['attempt_id'])
            ran.append(job)
            if len(ran) == 2:
                S.atomic(root/'state/research_control.json',dict(schema_version=1,pause_new=True,pause_upload=True))
            return 0

        def tick(root, *, python, research_only):
            self.assertTrue(research_only)
            state = original_iteration(root, python=python, run=synthetic_runner,
                                       research_only=research_only)
            ticks.append(state)
            self.assertEqual(state, 'WAIT_PAUSE' if len(ticks) == 5 else 'PROGRESS')
            if len(ticks) in (2, 4):
                job = ran[-1]
                rows = [S.load(p) for p in (root/'outbox').glob('result-*.result-queued')]
                row, = [r for r in rows if r['item'] == job['item']]
                source = root/'items'/job['item']/'result.json'
                self.assertEqual(row['result']['result_file_sha256'], S.file_hash(source))
                self.assertEqual(row['status'], 'QUEUED')
                self.assertEqual(row['attempts'], 0)
                self.assertEqual(D.queue(root, job['item'], job['param_id'], S.load(source), 'TEST'), row)
                queued.append(row)
            if len(ticks) == 5:
                stop.set()
            return state

        def no_retry_wait(seconds):
            self.assertTrue(stop.is_set(), S.state_locked(root).get('observation'))

        with patch.object(stop, 'wait', side_effect=no_retry_wait), \
             patch.object(L, '_local_runtime'), patch.object(L, 'native_iteration', side_effect=tick), \
             patch.object(L, 'SideWork', side_effect=AssertionError('unexpected transport')):
            L.native_resident(root, research_only=True, python=sys.executable, stop=stop)
        self.assertEqual(len({job['attempt_id'] for job in ran}), 2)
        self.assertEqual(len({row['result_sha256'] for row in queued}), 2)
        self.assertEqual(len(list((root/'outbox').glob('result-*.result-queued'))), 2)
        self.assertFalse(list((root/'outbox/result_receipts').glob('*.json')))
        self.assertEqual(S.jobs(root)[:len(self.old_jobs)], self.old_jobs)
        self.assertTrue(journal.read_bytes().startswith(self.old_journal))
        for job in ran:
            self.assertEqual(sum(row.get('attempt_id') == job['attempt_id'] for row in S.journal_rows(journal)), 1)

    def test_preregistration_crash_reuses_same_immutable_plan(self):
        save=S.save_state
        with patch.object(S,'save_state',side_effect=OSError('after immutable declaration before pointer')):
            with self.assertRaises(OSError):R.preregister_fresh(self.root,self.version)
        declared={p.name:p.read_bytes()for p in (self.root/'freeze/native_plans').glob('*.json')}
        registered=R.preregister_fresh(self.root,self.version)
        self.assertEqual({p.name:p.read_bytes()for p in (self.root/'freeze/native_plans').glob('*.json')},declared)
        one=L._local_reserve(self.root,R);self.assertEqual(L._local_reserve(self.root,R),one)
        self.assertEqual(R.preregister_fresh(self.root,self.version)['plan_id'],registered['plan_id'])

    def test_terminal_decision_survives_resume_and_remains_in_the_original_child_plan(self):
        ran=[]
        def execute(root,job,python):
            ran.append(job);return self.finish(root,job,python)
        with patch.object(L,'_local_runtime'),patch.object(D,'_capacity',return_value={}),patch.object(D,'_budget'):
            for _ in range(2):self.assertEqual(L.native_iteration(self.root,run=execute),'PROGRESS')
        state=S.state_locked(self.root);before=state['native_test']['terminal_research_decision']
        self.assertEqual(before['parent_attempt_id'],ran[0]['attempt_id'])
        path=self.root/state['native_test']['active_plan']['manifest'];original=path.read_bytes()
        self.assertEqual(S.load(path)['research_decision'],before)
        jobs=deepcopy(S.jobs(self.root));journal=(self.root/'records/qfthin_research.jsonl').read_bytes()
        S.atomic(self.root/'state/research_control.json',dict(schema_version=1,pause_new=True,pause_upload=False))
        state['native_test']['terminal_research_decision']=dict(before,reason='UNTRACED_DECISION')
        S.save_state(self.root,state)
        with self.assertRaisesRegex(ValueError,'terminal_decision_unconsumed'):
            L.native_iteration(self.root,run=lambda *a:self.fail('paused child'))
        self.assertEqual(S.state_locked(self.root)['native_test']['terminal_research_decision']['reason'],'UNTRACED_DECISION')
        state=S.state_locked(self.root);state['native_test']['terminal_research_decision']=before;S.save_state(self.root,state)
        self.assertEqual(L.native_iteration(self.root,run=lambda *a:self.fail('paused child')),'WAIT_PAUSE')
        decision=S.state_locked(self.root)['native_test']['terminal_research_decision']
        self.assertEqual(decision,C.research_followup(self.root,S.state_locked(self.root),ran[1]['local_plan_id']))
        with patch.object(S,'save_state',wraps=S.save_state)as save:
            for _ in range(2):self.assertEqual(L.native_iteration(self.root),'WAIT_PAUSE')
            save.assert_not_called()
        self.assertEqual(S.jobs(self.root),jobs);self.assertEqual(path.read_bytes(),original)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),journal)

    def test_unknown_or_changed_parent_cannot_publish_a_terminal_decision(self):
        R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        waiting=S.update_job(self.root,job['candidate_hash'],status='RECONCILE_REQUIRED')
        with patch.object(L,'recover',return_value=waiting):
            self.assertEqual(L.native_iteration(self.root),'WAIT_RECOVERY')
        self.assertNotIn('terminal_research_decision',S.state_locked(self.root)['native_test'])
        self.finish(self.root,job,sys.executable)
        (self.root/'items'/job['item']/'result.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'research_parent_result_changed'):L.native_iteration(self.root)
        self.assertNotIn('terminal_research_decision',S.state_locked(self.root)['native_test'])

    def test_existing_feedback_replay_precedes_bad_or_unconsumed_parent_decision(self):
        R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        self.finish(self.root,job,sys.executable)
        path=self.root/'items'/job['item']/'result.json';original=path.read_bytes()
        journal=(self.root/'records/qfthin_research.jsonl').read_bytes()
        for cause in ('changed_result','unconsumed_decision'):
            with self.subTest(cause=cause):
                state=S.state_locked(self.root);state['native_test'].pop('terminal_research_decision',None)
                if cause=='changed_result':path.write_bytes(b'{}')
                else:
                    path.write_bytes(original);state['native_test']['terminal_research_decision']={'original':'unconsumed'}
                S.save_state(self.root,state);before=deepcopy(S.state_locked(self.root)['native_test'])
                with patch('consume_feedback.advance_bar_replay',return_value='PROGRESS')as replay:
                    self.assertEqual(L.native_iteration(self.root,run=lambda *a:self.fail('replay owns this turn')),'PROGRESS')
                    replay.assert_called_once_with(self.root,python=L.PY)
                self.assertEqual(S.state_locked(self.root)['native_test'],before)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),journal)

    def test_reservation_intent_crash_recovers_one_attempt(self):
        R.preregister_fresh(self.root,self.version);save=S.save_state;seen=[]
        def crash(root,state):
            save(root,state);seen.append(deepcopy(R.local_pointer(state)))
            raise OSError('after durable reservation intent')
        with patch.object(S,'save_state',side_effect=crash):
            with self.assertRaises(OSError):L._local_reserve(self.root,R)
        intent=seen[0]['reservation_intent'];job=L._local_reserve(self.root,R)
        self.assertEqual(job,intent['job']);self.assertEqual(L._local_reserve(self.root,R),job)
        self.assertEqual(sum(j.get('attempt_id')==job['attempt_id']for j in S.jobs(self.root)),1)

    def test_same_mechanism_alias_is_not_a_new_economic_trial(self):
        context=R.local_context(self.root,self.version);catalogue=R._fresh_catalogue(self.root,context)
        member=next(m for m in catalogue['identity']['members']if m['legacy_param_id']=='BO1')
        a=R._fresh_candidate(self.root,context,catalogue,member,S.state_locked(self.root),{})
        alias=deepcopy(member);alias['row']['param_id']='BO999';alias['legacy_param_id']='BO999';alias['member_id']='a'*64
        b=R._fresh_candidate(self.root,context,catalogue,alias,S.state_locked(self.root),{})
        self.assertEqual(a['plan_id'],b['plan_id'])
        self.assertFalse(a['first_discovery_countable'])


class ReservationHighWater(unittest.TestCase):
    def setUp(self):
        self.fixture = CurrentDevelopment('test_reservation_intent_crash_recovers_one_attempt')
        self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        R.preregister_fresh(self.root,self.fixture.version)

    def history(self):
        for number in range(1,4098):
            path = self.root/'freeze'/('batch%d.json' % number)
            if not path.exists():
                S.atomic(path,{'batch_id':'B%d' % number,'candidates':[]})
        (self.root/'items'/'250000').mkdir(exist_ok=True)

    def assert_unreserved(self):
        self.assertEqual(S.jobs(self.root),self.fixture.old_jobs)
        self.assertIsNone(R.local_pointer(S.state_locked(self.root)).get('reservation_intent'))

    def test_4097_batches_allocate_once_above_every_highwater(self):
        self.history()
        job = L._local_reserve(self.root,R)
        self.assertEqual((job['batch_id'],job['item']),('B4098','250001'))
        self.assertEqual(L._local_reserve(self.root,R),job)
        self.assertEqual(sum(j.get('attempt_id')==job['attempt_id'] for j in S.jobs(self.root)),1)

    def test_large_history_crash_reuses_durable_reservation(self):
        self.history(); save = S.save_state; captured = []
        def crash(root,state):
            save(root,state)
            intent = R.local_pointer(state).get('reservation_intent')
            if intent is not None:
                captured.append(deepcopy(intent)); raise OSError('after durable reservation')
        with patch.object(S,'save_state',side_effect=crash):
            with self.assertRaisesRegex(OSError,'after durable reservation'):
                L._local_reserve(self.root,R)
        job = L._local_reserve(self.root,R)
        self.assertEqual(job,captured[0]['job'])
        self.assertEqual(L._local_reserve(self.root,R),job)
        self.assertEqual(sum(j.get('attempt_id')==job['attempt_id'] for j in S.jobs(self.root)),1)

    def test_100001_item_directories_do_not_limit_history(self):
        directory = self.root/'items'
        existing = list(directory.iterdir())
        for number in range(300000,300000+100001-len(existing)):
            (directory/str(number)).mkdir()
        self.assertEqual(sum(1 for _ in directory.iterdir()),100001)
        highwater = max(int(p.name) for p in directory.iterdir() if p.name.isdigit())
        job = L._local_reserve(self.root,R)
        self.assertEqual(int(job['item']),highwater+1)
        self.assertEqual(L._local_reserve(self.root,R),job)

    def test_ledger_only_item_and_frozen_batch_keep_highwater(self):
        S.append_once(self.root/'records/qfthin_research.jsonl',
            {'classification':'RESEARCH_ITEM','item':'710000','attempt_id':'ledger-only'},
            'attempt_id','ledger-only')
        S.atomic(self.root/'freeze/batch810000.json',{'batch_id':'B820000','candidates':[]})
        job = L._local_reserve(self.root,R)
        self.assertEqual((job['item'],job['batch_id']),('710001','B820001'))

    def test_last_nine_digit_allocation_and_retry_are_valid(self):
        S.append_once(self.root/'records/qfthin_research.jsonl',
            {'classification':'RESEARCH_ITEM','item':'999999998','attempt_id':'last-valid'},
            'attempt_id','last-valid')
        S.atomic(self.root/'freeze/batch999999998.json',{'batch_id':'B999999998','candidates':[]})
        job = L._local_reserve(self.root,R)
        self.assertEqual((job['item'],job['batch_id']),('999999999','B999999999'))
        self.assertEqual(L._local_reserve(self.root,R),job)

    def test_item_overflow_rejects_before_reservation(self):
        S.append_once(self.root/'records/qfthin_research.jsonl',
            {'classification':'RESEARCH_ITEM','item':'999999999','attempt_id':'item-overflow'},
            'attempt_id','item-overflow')
        with self.assertRaisesRegex(ValueError,'local_allocation_bound'):
            L._local_reserve(self.root,R)
        self.assert_unreserved()

    def test_batch_overflow_rejects_before_reservation(self):
        S.atomic(self.root/'freeze/batch999999999.json',{'batch_id':'B999999999','candidates':[]})
        with self.assertRaisesRegex(ValueError,'local_allocation_bound'):
            L._local_reserve(self.root,R)
        self.assert_unreserved()

    def test_bad_batch_names_are_not_silently_skipped(self):
        for name in ('batch0.json','batch1000000000.json','batchbroken.json'):
            path = self.root/'freeze'/name
            S.atomic(path,{'candidates':[]})
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,'local_batch_filename'):
                L._local_reserve(self.root,R)
            self.assert_unreserved(); path.unlink()

    def test_orphan_frozen_candidate_is_not_reserved_twice(self):
        self.history(); _,fields = R._local_fields(self.root,S.state_locked(self.root))
        S.atomic(self.root/'freeze/batch4000.json',{'batch_id':'B4000',
            'candidates':[{'candidate_hash':fields['candidate_hash']}]})
        with self.assertRaisesRegex(ValueError,'local_orphan_batch_no_new_reservation'):
            L._local_reserve(self.root,R)
        self.assert_unreserved()

    def test_bad_ledger_item_is_not_ignored(self):
        S.append_once(self.root/'records/qfthin_research.jsonl',
            {'classification':'RESEARCH_ITEM','item':'bad','attempt_id':'bad-item'},
            'attempt_id','bad-item')
        with self.assertRaisesRegex(ValueError,'local_ledger_item'):
            L._local_reserve(self.root,R)
        self.assert_unreserved()


class CompletedMainJoint(unittest.TestCase):
    """Synthetic EXITED/ZIP originals exercise the real completion reader."""
    def setUp(self):
        base=CurrentDevelopment('test_negative_results_continue_through_three_distinct_families')
        base.setUp();self.addCleanup(base.doCleanups);self.root=base.root
        self.cfg=dict(base.configuration,execution_pairs=base.configuration['pairs'],
            coordinates=[['mean_reversion','MR1',30,55,'0.015','-0.030']])
        current=I.current(self.root);S.atomic(self.root/C.NODE_RESEARCH_PATH,self.cfg)
        planned=I.make_native_plan(self.root,Clock.now(timezone.utc))
        folder=I.stage_path(self.root,planned)/'futures';folder.mkdir(parents=True)
        for name in I.input_names(planned):
            (folder/name).write_bytes((Path(current['config']['datadir'])/'futures'/name).read_bytes())
        receipt=dict(status='EXITED',exit_code=0,resource_stop=None,engine_version='2026.10',
            plan_id=planned['plan_id'],execution_id=planned['execution_id'],attempt=1,
            closed_snapshot=I.freeze_closed_snapshot(self.root,planned))
        self.version=I.publish(self.root,planned,receipt)
        self.context=R.local_context(self.root,self.version)
        catalogue=R._fresh_catalogue(self.root,self.context)
        self.plan=R._fresh_candidate(self.root,self.context,catalogue,catalogue['identity']['members'][0],
            S.state_locked(self.root),R._fresh_history(self.root))
        self.jobs=deepcopy(S.jobs(self.root))

    def test_fixed_catalogue_exhaustion_persists_its_own_decision_without_another_trial(self):
        cfg=dict(self.cfg,training_clock='FIXED_CLOSED_UTC_WINDOW');S.atomic(self.root/C.NODE_RESEARCH_PATH,cfg)
        planned=I.make_native_plan(self.root,Clock.now(timezone.utc));folder=I.stage_path(self.root,planned)/'futures'
        folder.mkdir(parents=True);current=I.current(self.root)
        for name in I.input_names(planned):
            (folder/name).write_bytes((Path(current['config']['datadir'])/'futures'/name).read_bytes())
        receipt=dict(status='EXITED',exit_code=0,resource_stop=None,engine_version='2026.10',
            plan_id=planned['plan_id'],execution_id=planned['execution_id'],attempt=1,
            closed_snapshot=I.freeze_closed_snapshot(self.root,planned))
        version=I.publish(self.root,planned,receipt)
        with patch.object(L,'_local_runtime'),patch.object(D,'_capacity',return_value={}),patch.object(D,'_budget'):
            self.assertEqual(L.native_iteration(self.root,run=lambda *args:CurrentDevelopment.finish(self,*args)),'PROGRESS')
            job=S.jobs(self.root)[-1];jobs=deepcopy(S.jobs(self.root))
            journal=(self.root/'records/qfthin_research.jsonl').read_bytes()
            self.assertEqual(L.native_iteration(self.root,run=lambda *a:self.fail('exhausted child')),
                'WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED')
        state=S.state_locked(self.root);decision=state['native_test']['terminal_research_decision']
        self.assertEqual(decision,C.research_followup(self.root,state,job['local_plan_id']))
        self.assertEqual((decision['parent_attempt_id'],decision['parent_result_sha256']),
            (job['attempt_id'],job['result_sha256']))
        self.assertEqual(decision['reason'],'NET_LOSS');self.assertEqual(state['input_version_current'],version)
        self.assertEqual(S.jobs(self.root),jobs)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),journal)

    def main_result(self,state='DECIDED',different=None,name='MAIN_JOINT_ALIAS_FIXTURE'):
        root=self.root;folder=root/'records'/name
        bp=lambda raw:dict(bytes=len(raw),sha256=S.digest(raw))
        context=C.research_pair(self.context,self.cfg['execution_pairs'][0]);cfg=deepcopy(self.cfg)
        economic={k:self.plan['identity'][k]for k in ('execution_config','timerange','data_sha256',
            'engine','engine_manifest_digest','public_market_metadata_sha256')if k in self.plan['identity']}
        if different=='cost':economic=deepcopy(economic);economic['execution_config']['fee']*=2
        if different=='data':
            economic=deepcopy(economic);economic['data_sha256'][next(iter(economic['data_sha256']))]='b'*64
        if different=='evaluation':cfg['criteria']=dict(cfg['criteria'],minimum_trades=31)
        row=dict(param_id='MR1',ema_fast=30,ema_slow=55,minimal_roi='0.015',stoploss='-0.030')
        source=C.research_strategy(row,'MainAlias',cfg).encode();strategy='QFThinMainAlias'
        S.exclusive(folder/'frozen/STRATEGY.py',source)
        S.exclusive(folder/'frozen/recipe.py',b'Synthetic fixture, not an executable experiment.\n')
        folds=C.research_folds(cfg)
        readback=dict(config=context['config'],candidate_configuration=cfg,research_folds=folds,
            input_version=self.version,data_root=context['config']['datadir'])
        S.atomic(folder/'frozen/INPUT_READBACK.json',readback)
        protocol=dict(economic=economic,research_configuration=cfg,strategy_class=strategy,
            source_commit='c'*40,
            mechanism_semantic_sha256=C.H.mechanism_semantic_hash(source.decode()),
            engine={'freqtrade':'2026.10','executable':Node.LOCAL_ENGINE['executable']},
            input_readback=bp((folder/'frozen/INPUT_READBACK.json').read_bytes()),
            base_config_pin=bp(S.canonical(readback['config'])+b'\n'),
            recipe_files={name:bp((folder/'frozen'/name).read_bytes())for name in ('STRATEGY.py','recipe.py')})
        if different=='short_coordinate':
            protocol['research_configuration']=dict(cfg,coordinates=[[]])
        S.atomic(folder/'frozen/PREREGISTER.json',protocol)
        origin=F.append_trial(root,folder.name,dict(state='READY',question_key=self.plan['research_question_sha256'],
            preregister=bp((folder/'frozen/PREREGISTER.json').read_bytes()),input_version=self.version,
            data_sha256=economic['data_sha256']))
        if state=='READY':return folder
        attempt='a'*64
        latest=F.append_trial(root,folder.name,dict(state='RUNNING',attempt_id=attempt,
            phase='WAIT_RESOURCE'if state=='REFUSED'else'INSPECT_UNKNOWN'),correction_of=origin['record_id'])
        if state in ('RUNNING','REFUSED'):return folder
        runs=[]
        for tag,interval in [('main',economic['timerange']),('cost2x',economic['timerange'])]+[
                ('wf'+str(i),f['validation_interval'])for i,f in enumerate(folds,1)]:
            stage=folder/'stages'/tag;output=stage/'user_data/backtest_results';output.mkdir(parents=True)
            config=Node.local_backtest_config(context,cost2x=tag=='cost2x')
            S.atomic(stage/'config.json',config)
            binding=dict(registration_record_id=origin['record_id'],attempt_id=attempt,stage_tag=tag,
                input_version=self.version,data_sha256=economic['data_sha256'],strategy_sha256=S.digest(source),
                recipe_sha256=protocol['recipe_files']['recipe.py']['sha256'],source_commit=protocol['source_commit'],
                config_sha256=S.file_hash(stage/'config.json'),
                evaluation_sha256=S.digest(dict(configuration=cfg,folds=folds)))
            args=['-m','freqtrade','backtesting','--config',str(stage/'config.json'),
                '--datadir',config['datadir'],'--strategy',strategy,'--timerange',interval,
                '--timeframe','1h','--cache','none','--backtest-directory',str(output)]
            request=dict(stage=str(stage),tag=tag,binding=binding,argv=args,strategy_class=strategy,
                execution_config_sha256=S.file_hash(stage/'config.json'))
            S.atomic(stage/'REQUEST.json',request)
            report=dict(strategy_name=strategy,timerange=interval,timeframe='1h',pairlist=self.cfg['pairs'],
                total_trades=2,trades=[{},{}],profit_total_abs=-1.,profit_factor=0.,max_drawdown_abs=1.,
                profit_total=-.002,starting_balance=500.,final_balance=499.)
            archive=output/'synthetic.zip'
            with zipfile.ZipFile(archive,'w')as zipped:
                zipped.writestr('result.json',S.canonical({'strategy':{strategy:report}}))
                zipped.writestr('result_config.json',S.canonical(config))
                zipped.writestr('result_'+strategy+'.py',source)
            artifact=dict(path=str(archive),bytes=archive.stat().st_size,sha256=S.file_hash(archive))
            invocation=dict(argv=args,input_binding=binding,execution_config_sha256=request['execution_config_sha256'])
            metrics,evidence=Node.exact_backtest_metrics([artifact],invocation)
            runner=dict(argv=' '.join(args),exit_code=0,timed_out=False,resource_stop=None,artifacts=[artifact])
            S.atomic(stage/(tag+'.execution.json'),dict(status='EXITED',binding=S.digest(dict(
                argv=args,python=protocol['engine']['executable'],input_binding=binding)),result=runner))
            summary=dict(engine_success=True,runner=runner,metrics=metrics,evidence=evidence)
            S.atomic(stage/'SUMMARY.json',summary)
            runs.append(dict(tag=tag,interval=interval,summary=bp((stage/'SUMMARY.json').read_bytes()),**summary))
        output=dict(state='RESULT',backtests=7,engine=protocol['engine'],runs=runs)
        result=F.append_trial(root,folder.name,dict(output,attempt_id=attempt,registration_id=origin['record_id']),
            correction_of=latest['record_id'])
        S.atomic(folder/'RESULT.json',dict(output,record_id=result['record_id']))
        decision=F.append_trial(root,folder.name,dict(state='DECIDED',parent_result=result['record_id']),
            correction_of=result['record_id'])
        S.atomic(folder/'DECISION.json',decision)
        return folder

    def test_completed_negative_low_sample_originals_prevent_native_reexecution(self):
        folder=self.main_result();before=(self.root/'records/qfthin_research.jsonl').read_bytes()
        proof=F.completed_joint_main_trial(self.root,self.plan)
        self.assertEqual(proof['state'],'COMPLETED')
        self.assertEqual(proof['decision_id'],S.load(folder/'DECISION.json')['record_id'])
        registered=R.preregister_fresh(self.root,self.version)
        self.assertEqual(registered['known_retests'],1)
        self.assertEqual(registered['state'],'WAIT_NATIVE_FRESH_EXHAUSTED')
        refs=S.state_locked(self.root)['native_test']['fresh_known_retests']
        receipt=S.load(self.root/refs[0]);self.assertEqual(receipt['completed_main_experiment'],proof)
        self.assertFalse(receipt['counts_as_executed_research'])
        self.assertEqual(S.jobs(self.root),self.jobs)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),before)

    def test_ready_resource_refusal_and_unknown_are_inspect_not_completed(self):
        self.main_result(state='READY')
        for phase in ('READY','WAIT_RESOURCE','INSPECT_UNKNOWN'):
            if phase!='READY':
                latest=list(S.journal_rows(self.root/'records/qfthin_research.jsonl'))[-1]
                F.append_trial(self.root,latest['experiment_id'],dict(state='RUNNING',phase=phase),
                    correction_of=latest['record_id'])
            with self.subTest(phase=phase):
                self.assertEqual(F.completed_joint_main_trial(self.root,self.plan)['state'],'INSPECT')
                registered=R.preregister_fresh(self.root,self.version)
                self.assertEqual(registered['known_retests'],0)
                self.assertFalse(registered['global_factory_exhausted'])
                self.assertEqual(registered['waiting'][0]['reason'],'WAIT_MAIN_JOINT_RESULT_INSPECT')
                self.assertEqual(S.jobs(self.root),self.jobs)

    def test_same_alias_with_different_cost_is_not_a_completed_match(self):
        self.main_result(state='READY',different='cost')
        self.assertIsNone(F.completed_joint_main_trial(self.root,self.plan))
        self.assertEqual(R.preregister_fresh(self.root,self.version)['state'],'FRESH_NATIVE_PLAN_PREDECLARED')

    def test_same_question_with_different_evaluation_is_not_reused(self):
        self.main_result(state='READY',different='evaluation')
        self.assertIsNone(F.completed_joint_main_trial(self.root,self.plan))

    def test_same_alias_with_different_data_is_not_reused(self):
        self.main_result(state='READY',different='data')
        self.assertIsNone(F.completed_joint_main_trial(self.root,self.plan))

    def test_ninth_matching_chain_is_not_hidden_by_a_count_or_name_filter(self):
        for i in range(8):self.main_result(state='READY',different='cost',name='OLDER_ALIAS_'+str(i))
        self.main_result(name='SYNTHETIC_ALIAS_R336_NOT_MARKET_DATA')
        self.assertEqual(F.completed_joint_main_trial(self.root,self.plan)['state'],'COMPLETED')

    def test_fake_completion_without_zip_is_not_green(self):
        folder=self.main_result();next((folder/'stages/main/user_data/backtest_results').glob('*.zip')).unlink()
        self.assertEqual(F.completed_joint_main_trial(self.root,self.plan)['state'],'INSPECT')
        registered=R.preregister_fresh(self.root,self.version)
        self.assertEqual(registered['known_retests'],0)
        self.assertEqual(S.jobs(self.root),self.jobs)

    def test_missing_argument_values_inspect_candidate_and_continue_to_valid_chain(self):
        folder=self.main_result();path=folder/'stages/main/REQUEST.json'
        original=S.load(path);before=(self.root/'records/qfthin_research.jsonl').read_bytes()
        for option in ('--config','--datadir','--backtest-directory'):
            with self.subTest(option=option):
                broken=deepcopy(original)
                broken['argv']=original['argv'][:original['argv'].index(option)+1]
                S.atomic(path,broken)
                self.assertEqual(F.completed_joint_main_trial(self.root,self.plan)['state'],'INSPECT')
                self.assertEqual(R.preregister_fresh(self.root,self.version)['known_retests'],0)
                self.assertEqual(S.jobs(self.root),self.jobs)
                self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),before)
        valid=self.main_result(name='SYNTHETIC_VALID_AFTER_BAD_ARGUMENTS')
        proof=F.completed_joint_main_trial(self.root,self.plan)
        self.assertEqual(proof['state'],'COMPLETED')
        self.assertEqual(proof['decision_id'],S.load(valid/'DECISION.json')['record_id'])

    def test_short_coordinate_inspects_only_bad_candidate(self):
        self.main_result(different='short_coordinate')
        before=(self.root/'records/qfthin_research.jsonl').read_bytes()
        self.assertEqual(F.completed_joint_main_trial(self.root,self.plan)['state'],'INSPECT')
        self.assertEqual(R.preregister_fresh(self.root,self.version)['known_retests'],0)
        self.assertEqual(S.jobs(self.root),self.jobs)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),before)
        valid=self.main_result(name='SYNTHETIC_VALID_AFTER_SHORT_COORDINATE')
        proof=F.completed_joint_main_trial(self.root,self.plan)
        self.assertEqual(proof['state'],'COMPLETED')
        self.assertEqual(proof['decision_id'],S.load(valid/'DECISION.json')['record_id'])


if __name__=='__main__':unittest.main()
