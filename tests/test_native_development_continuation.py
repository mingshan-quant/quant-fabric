"""Synthetic original-queue recovery checks; real engine evidence is separate."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
import sys
import unittest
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

    def test_preregistration_crash_reuses_same_immutable_plan(self):
        save=S.save_state
        with patch.object(S,'save_state',side_effect=OSError('after immutable declaration before pointer')):
            with self.assertRaises(OSError):R.preregister_fresh(self.root,self.version)
        declared={p.name:p.read_bytes()for p in (self.root/'freeze/native_plans').glob('*.json')}
        registered=R.preregister_fresh(self.root,self.version)
        self.assertEqual({p.name:p.read_bytes()for p in (self.root/'freeze/native_plans').glob('*.json')},declared)
        one=L._local_reserve(self.root,R);self.assertEqual(L._local_reserve(self.root,R),one)
        self.assertEqual(R.preregister_fresh(self.root,self.version)['plan_id'],registered['plan_id'])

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


class FrozenSelectionComparison(unittest.TestCase):
    def setUp(self):
        self.config = {'family_priority':['trend','mean_reversion','breakout']}
        self.members = [{'family':f,'member_id':f+str(i)} for f in self.config['family_priority'] for i in range(16)]
        self.counts = {f:{'attempted':50,'positive':5 if f=='mean_reversion' else 0}
                       for f in self.config['family_priority']}

    def test_default_resident_order_and_member_identities_are_unchanged(self):
        before = deepcopy(self.members)
        ordered = C.research_order(self.members,{'parent_family':'trend'},self.config)
        self.assertEqual([m['family'] for m in ordered[:16]],['mean_reversion']*16)
        self.assertEqual(self.members,before)
        self.assertEqual({m['member_id']for m in ordered},{m['member_id']for m in before})

    def test_failed_trials_in_denominator_change_the_preference(self):
        counts=deepcopy(self.counts);counts['trend']={'attempted':2,'positive':1}
        self.assertEqual(C.research_order(self.members,{},self.config,
            family_counts=counts,selection_step=0)[0]['family'],'trend')
        counts['trend']['attempted']+=50  # Fifty failed/zero outcomes remain trials.
        self.assertEqual(C.research_order(self.members,{},self.config,
            family_counts=counts,selection_step=0)[0]['family'],'mean_reversion')

    def test_independent_exploration_retains_all_families_without_repeating_members(self):
        remaining=list(self.members);chosen=[]
        for step in range(12):
            member=C.research_order(remaining,{},self.config,
                family_counts=self.counts,selection_step=step)[0]
            chosen.append(member);remaining.remove(member)
        self.assertEqual([chosen[i]['family']for i in (2,5,8,11)],
                         ['trend','mean_reversion','breakout','trend'])
        self.assertEqual(len({m['member_id']for m in chosen}),12)
        self.assertEqual({f:sum(m['family']==f for m in chosen)for f in self.config['family_priority']},
                         {'trend':2,'mean_reversion':9,'breakout':1})

    def test_incomplete_or_invalid_frozen_counts_cannot_be_silently_zero(self):
        for counts,step in [(None,0),({},0),(self.counts,True),(self.counts,-1),
                            ({**self.counts,'trend':{'attempted':0,'positive':0}},0),
                            ({**self.counts,'trend':{'attempted':1,'positive':2}},0)]:
            with self.subTest(counts=counts,step=step),self.assertRaises(ValueError):
                C.research_order(self.members,{},self.config,family_counts=counts,selection_step=step)


if __name__=='__main__':unittest.main()
