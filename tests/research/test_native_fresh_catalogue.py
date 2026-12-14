"""Inert original-queue/catalogue transitions only; no FT, Docker or business claim."""
from pathlib import Path
import copy,json,os,sys,unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HERE/'tests'),str(HERE),str(HERE/'core/producer'),str(HERE/'producer')]
import test_r55_native_resident as Native
from producer import runtime_context_v1 as R
import supply_core as S
import loop as L
import input_versions as I


class FreshCatalogue(Native.NativeFixture):
    def setUp(self):
        super().setUp()
        # The fixture models a host with no readable cgroup v2 CPU limit. Without
        # this, children read the runner's own /sys/fs/cgroup and a hybrid (v1)
        # host fails inside child_environment before any input is touched.
        import throughput
        cgroup=patch.object(throughput,'_cgroup',return_value=None);cgroup.start();self.addCleanup(cgroup.stop)
        _,self.version=self.publish()
        # Real existing16 numeric coordinates, inert source envelopes/pins only.
        rows=[]
        for family,param,fast,slow,roi,stop in R.FRESH_COORDINATES:
            rows.append({'param_id':param,'ema_fast':fast,'ema_slow':slow,'minimal_roi':roi,'stoploss':stop})
        S.atomic(self.root/'freeze/freeze_manifest.json',{'variants':rows})
        for n in range(2,10):S.atomic(self.root/('freeze/batch%d.json'%n),{'candidates':[]})
        pins={rel:{'bytes':(self.root/rel).stat().st_size,'sha256':S.file_hash(self.root/rel)}for rel in R.FRESH_SOURCE_PINS}
        self.sourcepins=patch.dict(R.FRESH_SOURCE_PINS,pins,clear=True);self.sourcepins.start();self.addCleanup(self.sourcepins.stop)
        self.historypins=patch.dict(R.FRESH_HISTORY_PINS,{},clear=True);self.historypins.start();self.addCleanup(self.historypins.stop)
        self.install_history([])
        # Preserve a completed same-input D24 item10034, before fresh admission.
        R.preregister_native(self.root,self.version);job=L._local_reserve(self.root,R)
        result={'item':job['item'],'attempt_id':job['attempt_id'],'research_status':'LOCAL_UNSIGNED_COMPLETE'}
        S.atomic(self.root/'items/10034/result.json',result)
        S.append_once(self.root/'records/qfthin_research.jsonl',{'classification':'RESEARCH_ITEM','item':'10034','attempt_id':job['attempt_id']},'attempt_id',job['attempt_id'])
        S.update_job(self.root,job['candidate_hash'],status='LOCAL_RESULT_READY',result_sha256=S.file_hash(self.root/'items/10034/result.json'))
        self.original97=copy.deepcopy(S.jobs(self.root));self.trial2=(self.root/'records/qfthin_research.jsonl').read_bytes()
        self.old_input={str(p.relative_to(self.fixture.base)):p.read_bytes()for p in self.fixture.base.rglob('*')if p.is_file()}
        self.new_input=Path(R.local_context(self.root,self.version)['config']['datadir'])
        self.new_input_bytes={str(p.relative_to(self.new_input)):p.read_bytes()for p in self.new_input.rglob('*')if p.is_file()}

    def install_history(self,entries):
        folder=self.root/'freeze/incomplete_history/R282';folder.mkdir(parents=True,exist_ok=True)
        raw=b'INERT_ORIGINAL_PUBLIC_HISTORY_NOT_PRODUCTION'
        (folder/'ORIGINAL_HISTORY.json').write_bytes(raw)
        (folder/'OLD_PUBLIC_KEYS.json').write_bytes(b'{"inert":true}')
        (folder/'VERIFICATION_RECEIPT.json').write_bytes(b'{"fixture":"NOT_A_GO"}')
        seed={'schema':'qf.r53.incomplete-history-seed.v1','source_sha256':S.digest(raw),
              'old_total_trial_base':'UNKNOWN_NOT_RESET','old_failure_base':'UNKNOWN_NOT_RESET','entries':entries}
        S.atomic(folder/'HISTORY_SEED.json',seed)
        capsule={'schema':'qf.r53.verified-incomplete-hub-history-capsule.v1','scope':'HUB_RESULT_HISTORY_ONLY',
                 'old_total_trial_base':'UNKNOWN_NOT_RESET','old_failure_base':'UNKNOWN_NOT_RESET',
                 'known_verified_result_documents':len(entries)}
        S.atomic(folder/'CAPSULE.json',capsule)
        R.FRESH_HISTORY_PINS.clear();R.FRESH_HISTORY_PINS.update({p.name:{'bytes':p.stat().st_size,'sha256':S.file_hash(p)}for p in folder.iterdir()})

    def preserved(self):
        self.assertEqual(S.jobs(self.root)[:97],self.original97)
        self.assertEqual(S.state_locked(self.root)['local_development'],self.old_pointer)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),self.trial2)
        self.assertEqual({str(p.relative_to(self.fixture.base)):p.read_bytes()for p in self.fixture.base.rglob('*')if p.is_file()},self.old_input)
        self.assertEqual({str(p.relative_to(self.new_input)):p.read_bytes()for p in self.new_input.rglob('*')if p.is_file()},self.new_input_bytes)

    def test_complete16_frozen_once_with_one_preheat_wait(self):
        registered=R.preregister_fresh(self.root,self.version)
        state=S.state_locked(self.root);book=state['native_test'];catalogue=S.load(self.root/book['fresh_catalogue']['path'])
        members=catalogue['identity']['members']
        self.assertEqual(len(members),16)
        self.assertEqual({m['legacy_param_id']for m in members},{'P'+str(i)for i in range(1,12)}|{'MR1','MR2','MR3','BO1','BO2'})
        blocked=[m for m in members if not m['eligible']]
        self.assertEqual([(m['legacy_param_id'],m['missing_hours'])for m in blocked],[('BO2',7)])
        self.assertEqual(sum(m['eligible']for m in members),15)
        context=R.local_context(self.root,self.version)
        for family in ('trend','mean_reversion','breakout'):
            keys=[]
            for member in members:
                if member['family']!=family:continue
                plan=R._fresh_candidate(self.root,context,catalogue,member,S.state_locked(self.root),{})
                keys.append(plan['history_queries'][1][0])
            self.assertEqual(keys,sorted(keys))
        self.assertEqual(registered['state'],'FRESH_NATIVE_PLAN_PREDECLARED')
        self.assertEqual(len(S.jobs(self.root)),97)
        self.assertFalse((self.root/'strategies'/('qfthin_'+registered['param_id'].lower()+'.py')).exists())
        self.preserved()

    def test_bad_parent_pause_check_does_not_drop_other_parent_requests(self):
        import consume_feedback as F
        context=R.local_context(self.root,self.version);catalogue=R._fresh_catalogue(self.root,context)
        member=next(m for m in catalogue['identity']['members']if m['eligible'])
        bad={'feedback_key':'signed-cursor-'+'a'*64,'family':member['family'],'pair':member.get('pair')}
        good=dict(bad,feedback_key='signed-cursor-'+'b'*64)
        def allowed(root,parent):
            if parent==bad:raise ValueError('replay_decision_parent_changed')
            return True
        with patch.object(F,'native_followup_requests',return_value=[bad,good]),\
                patch.object(F,'followup_allowed',side_effect=allowed),\
                patch.object(F,'validate_native_parent',side_effect=lambda root,parent,*a:parent):
            registered=R.preregister_fresh(self.root,self.version)
            plan=R.native_active_plan(self.root,S.state_locked(self.root))
        self.assertEqual(registered['state'],'FRESH_NATIVE_PLAN_PREDECLARED')
        self.assertEqual(plan['parent_feedback'],good)
        wait=S.state_locked(self.root)['native_test']['feedback_followup_wait']
        self.assertEqual(wait['records'][0]['feedback_key'],bad['feedback_key'])
        self.preserved()

    def test_feedback_reserve_survives_independent_exhaustion_until_parent_arrives(self):
        import consume_feedback as F
        context=R.local_context(self.root,self.version);catalogue=R._fresh_catalogue(self.root,context)
        for member in catalogue['identity']['members']:member['feedback_only']=True
        catalogue['catalogue_id']=S.digest(catalogue['identity'])
        with patch.object(R,'_fresh_catalogue',return_value=catalogue),\
                patch.object(F,'native_followup_requests',return_value=[]):
            waiting=R.preregister_fresh(self.root,self.version)
            self.assertEqual(waiting['state'],'WAIT_NATIVE_FRESH_EXHAUSTED')
            self.assertEqual(len(S.jobs(self.root)),97)
        member=next(m for m in catalogue['identity']['members']if m['eligible'])
        parent={'feedback_key':'signed-cursor-'+'b'*64,'family':member['family'],'pair':member.get('pair')}
        with patch.object(R,'_fresh_catalogue',return_value=catalogue),\
                patch.object(F,'native_followup_requests',return_value=[parent]),\
                patch.object(F,'followup_allowed',return_value=True),\
                patch.object(F,'validate_native_parent',side_effect=lambda root,parent,*a:parent):
            selected=R.preregister_fresh(self.root,self.version)
            original=R.native_active_plan(self.root,S.state_locked(self.root))
            repeated=R.preregister_fresh(self.root,self.version)
        self.assertEqual(selected['state'],'FRESH_NATIVE_PLAN_PREDECLARED')
        self.assertEqual(original['parent_feedback'],parent)
        self.assertEqual(repeated['plan_id'],selected['plan_id'])
        self.assertEqual(len(S.jobs(self.root)),97)
        self.preserved()

    def test_public_market_metadata_is_bound_in_catalogue_identity(self):
        context=R.local_context(self.root,self.version);plain=R._fresh_catalogue(self.root,context)
        changed=dict(context,public_market_metadata_sha256='b'*64)
        pinned=R._fresh_catalogue(self.root,changed)
        self.assertNotEqual(plain['catalogue_id'],pinned['catalogue_id'])
        self.assertEqual(pinned['identity']['economic_input']['public_market_metadata_sha256'],'b'*64)
        self.preserved()

    def test_fresh_reserves_original_queue_once_and_keeps_old_D24(self):
        one=R.preregister_fresh(self.root,self.version);plan=R.native_active_plan(self.root,S.state_locked(self.root))
        self.assertTrue(plan['param_id'].startswith('N16'))
        self.assertFalse(plan['first_discovery_countable']);self.assertEqual(plan['historical_dedup'],'UNKNOWN')
        job=L._local_reserve(self.root,R);self.assertEqual(job['item'],'10035')
        self.assertEqual(job['param_id'],one['param_id']);self.assertEqual(L._local_reserve(self.root,R),job)
        self.assertEqual(R.preregister_fresh(self.root,self.version)['plan_id'],one['plan_id'])
        self.assertEqual(len(S.jobs(self.root)),98);self.preserved()

    def test_unknown_attempt_and_reservation_intent_do_not_change_plan(self):
        first=R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        S.update_job(self.root,job['candidate_hash'],status='RECONCILE_REQUIRED')
        before=len(S.jobs(self.root));again=R.preregister_fresh(self.root,self.version)
        self.assertEqual(again['state'],'EXISTING_NATIVE_PLAN');self.assertEqual(again['plan_id'],first['plan_id'])
        self.assertEqual(len(S.jobs(self.root)),before);self.preserved()

    def test_lost_or_wrong_active_pointer_cannot_mint_parallel_reservation(self):
        old_pointer=copy.deepcopy(S.state_locked(self.root)['native_test']['active_plan'])
        R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        state=S.state_locked(self.root);state['native_test']['active_plan']=old_pointer;S.save_state(self.root,state)
        with self.assertRaisesRegex(BlockingIOError,'fresh_unbound_inflight_plan_inspect'):
            R.preregister_fresh(self.root,self.version)
        state=S.state_locked(self.root);state['native_test']['active_plan']=None;S.save_state(self.root,state)
        with self.assertRaisesRegex(ValueError,'fresh_active_plan_lost_inspect'):
            R.preregister_fresh(self.root,self.version)
        self.assertEqual(len(S.jobs(self.root)),98);self.preserved()

    def test_lost_later_job_with_retained_trial_is_not_new_namespace(self):
        state=copy.deepcopy(S.state_locked(self.root));state['supply']['jobs']=state['supply']['jobs'][:96]
        state['native_test']['active_plan']=None
        # The real writer already refuses removal. Inject a torn read view only
        # to verify this adapter also refuses it; never weaken the real writer.
        with patch.object(S,'state_locked',return_value=state):
            with self.assertRaisesRegex(ValueError,'fresh_trial_job_binding_lost_inspect'):
                R.preregister_fresh(self.root,self.version)
        self.assertEqual(len(S.jobs(self.root)),97);self.preserved()

    def test_negative_terminal_is_not_retried_or_deleted(self):
        first=R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        S.update_job(self.root,job['candidate_hash'],status='FAILED',economic_evidence='INSUFFICIENT')
        second=R.preregister_fresh(self.root,self.version)
        self.assertNotEqual(first['plan_id'],second['plan_id']);self.assertEqual(len(S.jobs(self.root)),98)
        self.assertEqual(S.jobs(self.root)[-1]['status'],'FAILED');self.preserved()

    def test_isolated_dead_child_lets_the_queue_register_the_next_candidate(self):
        # Old code: preregister_fresh answered EXISTING_NATIVE_PLAN for ever, because
        # the dead child's job stays RECONCILE_REQUIRED and research_followup refused it.
        first=R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        S.update_job(self.root,job['candidate_hash'],status='RECONCILE_REQUIRED',pid=4242,born=1.5)
        with patch.object(S,'process_alive',return_value=False):
            state=S.state_locked(self.root)
            self.assertTrue(S.record_isolation(state,S.jobs(self.root)[-1]));S.save_state(self.root,state)
            second=R.preregister_fresh(self.root,self.version)
            self.assertEqual(second['state'],'FRESH_NATIVE_PLAN_PREDECLARED')
            self.assertNotEqual(first['plan_id'],second['plan_id'])
            plan=R.native_active_plan(self.root,S.state_locked(self.root))
            if 'research_decision' in plan:
                self.assertEqual(plan['research_decision']['reason'],'ISOLATED_UNKNOWN_EXIT_NO_ECONOMIC_INFERENCE')
            nxt=L._local_reserve(self.root,R)
        self.assertNotEqual(nxt['candidate_hash'],job['candidate_hash']);self.assertEqual(len(S.jobs(self.root)),99)
        self.assertEqual(S.jobs(self.root)[-2]['status'],'RECONCILE_REQUIRED');self.preserved()

    def test_alive_or_unknown_child_keeps_the_existing_plan(self):
        first=R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        S.update_job(self.root,job['candidate_hash'],status='RECONCILE_REQUIRED',pid=4242,born=1.5)
        for answer in (True,None):
            with patch.object(S,'process_alive',return_value=answer):
                state=S.state_locked(self.root);self.assertFalse(S.record_isolation(state,S.jobs(self.root)[-1]))
                again=R.preregister_fresh(self.root,self.version)
            self.assertEqual((again['state'],again['plan_id']),('EXISTING_NATIVE_PLAN',first['plan_id']))

    # Main on 1b9482b6: the formal iteration, not preregister_fresh alone.
    def _dead_unknown_parent(self):
        R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        S.update_job(self.root,job['candidate_hash'],status='RECONCILE_REQUIRED',pid=4242,born=1.5)
        (self.root/'outbox').mkdir(exist_ok=True)
        for j in S.jobs(self.root):
            if j['status']in{'LOCAL_RESULT_READY','FAILED'}and j.get('result_sha256'):
                S.atomic(self.root/'outbox'/(j['item']+'.result-queued'),{'item':j['item']})
        return next(j for j in S.jobs(self.root)if j['candidate_hash']==job['candidate_hash'])

    def _iterate(self,dispatched,validated=None):
        import result_delivery as D,node_runtime_v1 as N
        def run(root,job,python):dispatched.append(job['item']);return 0
        def valid(root,job):
            validated.append(job['attempt_id'])
            return {'research_status':'LOCAL_UNSIGNED_COMPLETE','completed_at':'2026-12-10T00:00:00Z','economic_evidence':'UNKNOWN'}
        with patch.object(S,'process_alive',return_value=False),patch.object(D,'_capacity',return_value=10),\
                patch.object(D,'_budget'),patch.object(L,'_local_runtime',return_value=(R,object())),\
                patch.object(N,'validate_local_result',side_effect=valid),patch.object(N,'local_worker_refusal',return_value=None),\
                patch.object(D,'queue',return_value={'queued':True}):
            return L.native_iteration(self.root,python=sys.executable,run=run)

    def _late_result(self,job):
        S.atomic(self.root/'items'/job['item']/'result.json',{'item':job['item'],'attempt_id':job['attempt_id'],
            'candidate_hash':job['candidate_hash'],'research_status':'LOCAL_UNSIGNED_COMPLETE'})

    def test_one_formal_iteration_moves_past_a_dead_unknown_parent(self):
        # 1b9482b6: one isolation written, WAIT_NATIVE_NEW_FROZEN_INPUT, no dispatch.
        job=self._dead_unknown_parent();dispatched=[]
        self.assertEqual(self._iterate(dispatched),'PROGRESS')
        self.assertEqual(len(dispatched),1);self.assertEqual(len(S.jobs(self.root)),99)
        self.assertNotEqual(dispatched[0],job['item'])
        old=next(j for j in S.jobs(self.root)if j['candidate_hash']==job['candidate_hash'])
        self.assertEqual((old['status'],old['attempt_id']),('RECONCILE_REQUIRED',job['attempt_id']))
        self.preserved()

    def test_a_late_result_of_the_same_attempt_is_validated_not_isolated(self):
        # 1b9482b6: the file sat unread, validator never called, job stuck RECONCILE_REQUIRED.
        job=self._dead_unknown_parent();self._late_result(job);validated=[]
        self._iterate([],validated)
        self.assertEqual(validated,[job['attempt_id']])
        now=next(j for j in S.jobs(self.root)if j['candidate_hash']==job['candidate_hash'])
        self.assertEqual(now['status'],'LOCAL_RESULT_READY')
        self.assertEqual(S.state_locked(self.root).get('research_isolations',[]),[])
        rows=[json.loads(x)for x in (self.root/'records/qfthin_research.jsonl').read_text().splitlines()]
        self.assertEqual([r['attempt_id']for r in rows].count(job['attempt_id']),1)

    def test_a_late_result_after_isolation_keeps_the_frozen_successor_attribution(self):
        # 1b9482b6: the successor's frozen decision was recomputed from the new
        # terminal status and refused (research_frozen_decision_changed).
        job=self._dead_unknown_parent()
        self.assertEqual(self._iterate([]),'PROGRESS')
        # What a schema-2 plan freezes as its research_decision for this parent.
        frozen=R.C.research_followup(self.root,S.state_locked(self.root),job['local_plan_id'])
        self.assertEqual(frozen['reason'],'ISOLATED_UNKNOWN_EXIT_NO_ECONOMIC_INFERENCE')
        self.assertEqual((frozen['parent_item'],frozen['parent_attempt_id'],frozen['parent_pid'],frozen['parent_born']),
                         (job['item'],job['attempt_id'],4242,1.5))
        self._late_result(job)
        self._iterate([],[])   # the existing recovery entry validates and appends it
        old=next(j for j in S.jobs(self.root)if j['candidate_hash']==job['candidate_hash'])
        self.assertEqual(old['status'],'LOCAL_RESULT_READY')   # appended to the original ledger
        state=S.state_locked(self.root)
        R.C.validate_research_followup(self.root,state,frozen)
        for forged in (dict(frozen,parent_attempt_id='forged'),dict(frozen,parent_pid=1),dict(frozen,parent_item='10999')):
            with self.assertRaisesRegex(ValueError,'research_frozen_decision_changed'):
                R.C.validate_research_followup(self.root,state,forged)

    def _iterate_real_reader(self,dispatched,error=None):
        """Like _iterate, but the validator first reads result.json the way the real one does."""
        import result_delivery as D,node_runtime_v1 as N
        def run(root,job,python):dispatched.append(job['item']);return 0
        def valid(root,job):
            if error is not None:raise error
            record=S.load(Path(root)/'items'/job['item']/'result.json')
            if record.get('attempt_id')!=job['attempt_id']:raise ValueError('local_result_attempt_changed')
            return {'research_status':'LOCAL_UNSIGNED_COMPLETE','completed_at':'2026-12-10T00:00:00Z','economic_evidence':'UNKNOWN'}
        with patch.object(S,'process_alive',return_value=False),patch.object(D,'_capacity',return_value=10),\
                patch.object(D,'_budget'),patch.object(L,'_local_runtime',return_value=(R,object())),\
                patch.object(N,'validate_local_result',side_effect=valid),patch.object(N,'local_worker_refusal',return_value=None),\
                patch.object(D,'queue',return_value={'queued':True}):
            return L.native_iteration(self.root,python=sys.executable,run=run)

    def _rejections(self):
        book=self.root/"records/research_late_receipt_rejections.jsonl"
        return [json.loads(x)for x in book.read_text().splitlines()] if book.is_file() else []

    def test_undecodable_late_result_of_an_isolated_attempt_is_refused_once_and_the_queue_moves(self):
        # 2e238d72 fourth case: two rounds WAIT_NATIVE_REPAIR, successor dispatched 0 times.
        job=self._dead_unknown_parent();self.assertEqual(self._iterate([]),'PROGRESS')
        late=self.root/'items'/job['item']/'result.json';late.parent.mkdir(parents=True,exist_ok=True)
        late.write_bytes(b'{"attempt_id":')
        dispatched=[]
        self.assertEqual(self._iterate_real_reader(dispatched),'PROGRESS')
        self.assertEqual(len(dispatched),1);self.assertNotEqual(dispatched[0],job['item'])
        self.assertEqual(late.read_bytes(),b'{"attempt_id":')
        old=next(j for j in S.jobs(self.root)if j['candidate_hash']==job['candidate_hash'])
        self.assertEqual((old['status'],old['attempt_id']),('RECONCILE_REQUIRED',job['attempt_id']))
        rows=self._rejections();self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]['attempt_id'],rows[0]['economic_evidence'],rows[0]['result_bytes']),(job['attempt_id'],'UNKNOWN',14))
        self._iterate_real_reader([])
        self.assertEqual(len(self._rejections()),1)
        self.assertFalse(any(r['attempt_id']==job['attempt_id']for r in
                             (json.loads(x)for x in (self.root/'records/qfthin_research.jsonl').read_text().splitlines())))
        frozen=R.C.research_followup(self.root,S.state_locked(self.root),job['local_plan_id'])
        self.assertEqual(frozen['reason'],'ISOLATED_UNKNOWN_EXIT_NO_ECONOMIC_INFERENCE')

    def test_a_dangling_link_at_the_late_result_of_an_isolated_attempt_still_blocks(self):
        # 5a48084c (Main review 6284842186): is_file() came first, the dangling link read as
        # "no receipt" and the successor was dispatched once.
        job=self._dead_unknown_parent();self.assertEqual(self._iterate([]),'PROGRESS')
        late=self.root/'items'/job['item']/'result.json';late.parent.mkdir(parents=True,exist_ok=True)
        late.symlink_to(self.root/'items'/job['item']/'missing-target.json')
        dispatched=[]
        try:self._iterate_real_reader(dispatched)
        except (ValueError,OSError):pass
        self.assertEqual(dispatched,[])
        self.assertTrue(late.is_symlink());self.assertFalse(late.exists())
        old=next(j for j in S.jobs(self.root)if j['candidate_hash']==job['candidate_hash'])
        self.assertEqual((old['status'],old['attempt_id']),('RECONCILE_REQUIRED',job['attempt_id']))
        self.assertEqual(self._rejections(),[])

    def test_a_late_result_of_an_isolated_attempt_with_another_identity_still_blocks(self):
        job=self._dead_unknown_parent();self.assertEqual(self._iterate([]),'PROGRESS')
        S.atomic(self.root/'items'/job['item']/'result.json',{'item':job['item'],'attempt_id':'other',
            'candidate_hash':job['candidate_hash'],'research_status':'LOCAL_UNSIGNED_COMPLETE'})
        with self.assertRaisesRegex(ValueError,'local_result_attempt_changed'):self._iterate_real_reader([])
        self.assertEqual(self._rejections(),[])

    def test_unknown_io_on_a_late_result_of_an_isolated_attempt_still_blocks(self):
        job=self._dead_unknown_parent();self.assertEqual(self._iterate([]),'PROGRESS');self._late_result(job)
        with self.assertRaises(OSError):self._iterate_real_reader([],error=OSError(5,'io'))
        self.assertEqual(self._rejections(),[])

    def test_an_undecodable_result_before_any_isolation_still_blocks(self):
        job=self._dead_unknown_parent()
        late=self.root/'items'/job['item']/'result.json';late.parent.mkdir(parents=True,exist_ok=True)
        late.write_bytes(b'{"attempt_id":')
        with self.assertRaises(ValueError):self._iterate_real_reader([])
        self.assertEqual(self._rejections(),[]);self.assertEqual(S.state_locked(self.root).get('research_isolations',[]),[])

    def test_known_legacy_question_is_reference_not_new_execution(self):
        context=R.local_context(self.root,self.version);catalogue=R._fresh_catalogue(self.root,context)
        member=next(m for m in catalogue['identity']['members']if m['eligible'])
        plan=R._fresh_candidate(self.root,context,catalogue,member,S.state_locked(self.root),{})
        row={'identity':plan['history_queries'][1],'receipt':'research-result-inert-original','producer':'local-01-qfthin',
             'digest':'a'*64,'original_decision':'REJECT','first_received_at':'2026-10-20T00:00:00Z'}
        self.install_history([row]);next_plan=R.preregister_fresh(self.root,self.version)
        self.assertNotEqual(next_plan['plan_id'],plan['plan_id'])
        ref=S.load(self.root/'records/native-history-retests'/ (plan['plan_id']+'.json'))
        self.assertEqual(ref['classification'],'RETEST');self.assertFalse(ref['counts_as_executed_research'])
        self.assertEqual(ref['original_references'],[row]);self.assertEqual(len(S.jobs(self.root)),97);self.preserved()

    def test_existing_local_core_question_is_not_relabelled_as_native_new(self):
        context=R.local_context(self.root,self.version);catalogue=R._fresh_catalogue(self.root,context)
        member=next(m for m in catalogue['identity']['members']if m['eligible'])
        plan=R._fresh_candidate(self.root,context,catalogue,member,S.state_locked(self.root),{})
        state=S.state_locked(self.root);prior=dict(state['supply']['jobs'][-1],item='10035',status='FAILED',
            candidate_hash=plan['history_queries'][1][0],data_sha256=context['data_sha256'],
            evaluation_sha256=plan['history_queries'][1][2],param_id='INERT_LEGACY_ALIAS')
        prior.pop('local_plan_id');prior.pop('continuing_plan_id');state['supply']['jobs'].append(prior);S.save_state(self.root,state)
        selected=R.preregister_fresh(self.root,self.version)
        self.assertNotEqual(selected['plan_id'],plan['plan_id']);self.assertEqual(len(S.jobs(self.root)),98)
        record=S.load(self.root/'records/native-history-retests'/(plan['plan_id']+'.json'))
        self.assertEqual(record['local_original_jobs'][0]['item'],'10035');self.assertFalse(record['counts_as_executed_research'])
        self.preserved()

    def test_catalogue_source_or_member_tampering_refuses(self):
        first=R.preregister_fresh(self.root,self.version);state=S.state_locked(self.root);pointer=state['native_test']['active_plan'];p=self.root/pointer['manifest'];original=p.read_bytes()
        for change in ('source','param','member'):
            value=json.loads(original)
            if change=='source':value['strategy_source']+='\n# mutable'
            elif change=='param':value['param_id']='N16'+'0'*16
            else:value['member_id']='f'*64
            S.atomic(p,value);state['native_test']['active_plan']['manifest_sha256']=S.file_hash(p)
            with self.assertRaises(ValueError):R.native_active_plan(self.root,state)
        p.write_bytes(original)
        source=self.root/'freeze/batch9.json';source.write_bytes(source.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'fresh_original_catalogue_source_changed'):R.preregister_fresh(self.root,self.version)
        self.preserved()

    def test_all_known_questions_are_references_and_BO2_is_wait(self):
        context=R.local_context(self.root,self.version);catalogue=R._fresh_catalogue(self.root,context)
        rows=[]
        for member in catalogue['identity']['members']:
            if not member['eligible']:continue
            plan=R._fresh_candidate(self.root,context,catalogue,member,S.state_locked(self.root),{})
            rows.append({'identity':plan['history_queries'][0],'receipt':'inert-original-'+plan['plan_id']})
        self.install_history(rows)
        one=R.preregister_fresh(self.root,self.version);two=R.preregister_fresh(self.root,self.version)
        self.assertEqual(one,two);self.assertEqual(one['state'],'WAIT_NATIVE_FRESH_EXHAUSTED')
        self.assertEqual(one['known_retests'],15);self.assertFalse(one['global_factory_exhausted'])
        self.assertEqual(one['waiting'],[{'legacy_param_id':'BO2','reason':'WAIT_FROZEN_PREHEAT','missing_hours':7}])
        self.assertEqual(len(S.jobs(self.root)),97);self.preserved()

    def test_input_alias_cannot_reopen_same_economic_catalogue(self):
        import shutil
        R.preregister_fresh(self.root,self.version);job=L._local_reserve(self.root,R)
        S.update_job(self.root,job['candidate_hash'],status='FAILED')
        original=S.load(self.new_input/'MANIFEST.json');identity=dict(original['identity'],engineering_alias='INERT_ONLY')
        version=S.digest(identity);base=self.new_input.parent/version;shutil.copytree(self.new_input,base)
        cfg=S.load(base/'config.json');cfg['datadir']=str(base);S.atomic(base/'config.json',cfg)
        changed=dict(original,version=version,identity=identity,config_sha256=S.file_hash(base/'config.json'))
        S.atomic(base/'MANIFEST.json',changed)
        before=len(S.jobs(self.root))
        with self.assertRaisesRegex(ValueError,'fresh_input_alias_or_catalogue_conflict'):
            R.preregister_fresh(self.root,version)
        self.assertEqual(len(S.jobs(self.root)),before);self.preserved()

    def test_missing_history_cannot_appear_unseen(self):
        p=self.root/'freeze/incomplete_history/R282/HISTORY_SEED.json';p.unlink()
        with self.assertRaisesRegex(ValueError,'fresh_history_custody'):R.preregister_fresh(self.root,self.version)
        self.assertEqual(len(S.jobs(self.root)),97);self.preserved()

    def test_fresh_reservation_commit_failure_recovers_same_intent(self):
        R.preregister_fresh(self.root,self.version);save=S.save_state;calls=[]
        def fail(root,state):
            calls.append(True)
            if len(calls)==2:raise OSError('INERT_CRASH_BEFORE_COMMIT')
            return save(root,state)
        with patch.object(S,'save_state',side_effect=fail):
            with self.assertRaises(OSError):L._local_reserve(self.root,R)
        state=S.state_locked(self.root);intent=copy.deepcopy(state['native_test']['active_plan']['reservation_intent'])
        again=R.preregister_fresh(self.root,self.version)
        self.assertEqual(again['state'],'EXISTING_NATIVE_PLAN')
        recovered=L._local_reserve(self.root,R);self.assertEqual(recovered,intent['job']);self.assertEqual(recovered['item'],'10035')
        self.assertEqual(len(S.jobs(self.root)),98);self.preserved()

    def bo2_stage(self):
        """Synthetic 24h prepend only; production uses the existing FT downloader."""
        plan=R.prepare_bo2_preheat(self.root,self.version)
        folder=I.stage_path(self.root,plan)/'futures';folder.mkdir(parents=True)
        left=int(I.day(plan['download_timerange'].split('-')[0]).timestamp()*1000)
        for name in S.DATA_NAMES:
            rows=S.load(self.new_input/'futures'/name);step=8*3600000 if 'funding_rate'in name else 3600000
            prefix=[[t,*rows[0][1:]]for t in range(left,rows[0][0],step)]
            (folder/name).write_bytes(S.canonical(prefix+rows)+b'\n')
        receipt={'status':'EXITED','exit_code':0,'resource_stop':None,'engine_version':'2026.10',
                 'plan_id':plan['plan_id'],'execution_id':plan['execution_id'],'attempt':1,
                 'synthetic_fixture_not_execution':True}
        receipt['closed_snapshot']=I.freeze_closed_snapshot(self.root,plan)
        return plan,receipt,folder

    def test_BO2_preheat_declares_same_window_and_bounded_only_member(self):
        p=R.prepare_bo2_preheat(self.root,self.version)
        self.assertEqual(p,R.prepare_bo2_preheat(self.root,self.version))
        self.assertEqual(p['identity']['timerange'],'20261029-20261031')
        self.assertEqual(p['download_timerange'],'20261026-20261031')
        self.assertEqual(p['identity']['preheat_days'],3)
        self.assertEqual(p['identity']['preheat_completion']['only_legacy_param_id'],'BO2')
        self.assertEqual(p['identity']['preheat_completion']['original_startup_candle_count'],40)
        self.assertEqual(p['identity']['preheat_completion']['effective_startup_candle_count'],55)
        calendar=I.make_native_plan(self.root,Native.datetime(2026,11,2,tzinfo=Native.timezone.utc))
        self.assertEqual(calendar['identity']['preheat_days'],2)
        for change in ({'preheat_days':True},{'preheat_days':4}):
            bad=copy.deepcopy(p);bad['identity'].update(change)
            with self.assertRaisesRegex(ValueError,'native_preheat_scope'):I.native_preheat(bad)
        for count in (54,56,True):
            bad=copy.deepcopy(p);bad['identity']['preheat_completion']['effective_startup_candle_count']=count
            with self.assertRaisesRegex(ValueError,'native_preheat_scope'):I.native_preheat(bad)
        self.preserved()

    def test_BO2_preheat_publish_keeps_current_rules_and_every_old_row(self):
        plan,receipt,folder=self.bo2_stage();current=I.current(self.root)['input_version']
        rules=(self.new_input/'rules.json').read_bytes();version=I.publish(self.root,plan,receipt)
        self.assertNotEqual(version,self.version);self.assertEqual(I.current(self.root)['input_version'],current)
        ctx=R.local_context(self.root,version)
        self.assertEqual((ctx['config_path'].parent/'rules.json').read_bytes(),rules)
        oldcfg=S.load(self.new_input/'config.json');newcfg=dict(ctx['config']);oldcfg.pop('datadir');newcfg.pop('datadir')
        self.assertEqual(newcfg.pop('startup_candle_count'),55)
        self.assertEqual(oldcfg,newcfg)
        self.assertEqual(R.execution_config(ctx['config'],input_manifest=ctx['manifest'])['startup_candle_count'],55)
        with self.assertRaisesRegex(ValueError,'local_config_unknown_nonempty'):
            R.execution_config(ctx['config'])
        for count in (54,56,True):
            with self.assertRaisesRegex(ValueError,'local_config_startup_override'):
                R.execution_config(dict(ctx['config'],startup_candle_count=count),input_manifest=ctx['manifest'])
        for name in S.DATA_NAMES:
            old=S.load(self.new_input/'futures'/name);new=S.load(ctx['config_path'].parent/'futures'/name)
            self.assertEqual([row for row in new if row[0]>=old[0][0]],old)
        catalogue=R._fresh_catalogue(self.root,ctx);members=catalogue['identity']['members']
        self.assertEqual(len(members),1);self.assertEqual(members[0]['legacy_param_id'],'BO2')
        self.assertTrue(members[0]['eligible']);self.assertEqual(members[0]['available_preheat_hours'],72)
        self.assertEqual(members[0]['coordinate'],['breakout','BO2',55,20,'0.02','-0.04'])
        self.preserved()

    def test_BO2_real_node_config_interface_preserves_bound_startup55_and_cost2x(self):
        import node_runtime_v1 as Node
        plan,receipt,_=self.bo2_stage();version=I.publish(self.root,plan,receipt)
        context=R.local_context(self.root,version)
        for twice in (False,True):
            cfg=Node.local_backtest_config(context,cost2x=twice)
            self.assertEqual(cfg['startup_candle_count'],55)
            self.assertEqual(cfg['fee'],context['config']['fee']*(2 if twice else 1))
            self.assertEqual(cfg['datadir'],context['config']['datadir'])
        for count in (54,56,True):
            changed=dict(context,config=dict(context['config'],startup_candle_count=count))
            with self.assertRaisesRegex(ValueError,'local_config_startup_override'):
                Node.local_backtest_config(changed)
        for manifest in (None,{}):
            changed=dict(context,manifest=manifest)
            with self.assertRaisesRegex(ValueError,'local_config_unknown_nonempty'):
                Node.local_backtest_config(changed)
        changed=dict(context);changed.pop('manifest')
        with self.assertRaisesRegex(ValueError,'local_config_unknown_nonempty'):
            Node.local_backtest_config(changed)
        self.preserved()


    def test_BO2_preheat_refuses_revised_original_prices_mark_or_funding(self):
        plan,receipt,folder=self.bo2_stage()
        for name in S.DATA_NAMES:
            with self.subTest(name=name):
                path=folder/name;original=path.read_bytes();rows=json.loads(original)
                old_start=S.load(self.new_input/'futures'/name)[0][0]
                next(r for r in rows if r[0]==old_start)[1]+=.25
                path.write_bytes(S.canonical(rows)+b'\n')
                with self.assertRaisesRegex(ValueError,'native_preheat_original_rows_changed'):
                    I.publish(self.root,plan,receipt)
                path.write_bytes(original)
        self.assertEqual(I.current(self.root)['input_version'],self.version);self.preserved()

    def test_BO2_preheat_rejects_D24_and_reserves_only_one_original_queue_job(self):
        plan,receipt,_=self.bo2_stage();version=I.publish(self.root,plan,receipt)
        with self.assertRaisesRegex(ValueError,'native_preheat_BO2_fresh_only'):
            R.preregister_native(self.root,version)
        registered=R.preregister_fresh(self.root,version)
        self.assertEqual(registered['legacy_param_id'],'BO2')
        job=L._local_reserve(self.root,R);same=L._local_reserve(self.root,R)
        self.assertEqual(job,same);self.assertEqual(len(S.jobs(self.root)),98)
        self.assertEqual(job['input_version'],version);self.assertEqual(job['timerange'],'20261029-20261031')
        self.assertEqual(R.preregister_fresh(self.root,version)['plan_id'],registered['plan_id'])
        self.assertEqual(len(S.jobs(self.root)),98)
        self.assertEqual(I.current(self.root)['input_version'],self.version);self.preserved()

    def test_BO2_preheat_rejects_existing_or_uncertain_same_question(self):
        ctx=R.local_context(self.root,self.version);cat=R._fresh_catalogue(self.root,ctx)
        member=R._bo2_member(cat);state=S.state_locked(self.root)
        plan=R._fresh_candidate(self.root,ctx,cat,member,state,{})
        old=state['supply']['jobs'][-1]
        state['supply']['jobs'].append(dict(old,item='10035',candidate_hash=plan['history_queries'][0][0],
            data_sha256=ctx['data_sha256'],evaluation_sha256=plan['history_queries'][0][2],status='FAILED'))
        S.save_state(self.root,state)
        with self.assertRaisesRegex(ValueError,'native_preheat_BO2_already_tried_or_unresolved'):
            R.prepare_bo2_preheat(self.root,self.version)
        self.assertEqual(len(S.jobs(self.root)),98);self.preserved()

    def test_BO2_preheat_unknown_download_does_not_spawn_or_change_global_state(self):
        plan=R.prepare_bo2_preheat(self.root,self.version)
        path=self.root/'state/input_download'/(plan['execution_id']+'.receipt.json')
        S.atomic(path,{'status':'RUNNING','pid':123,'born':123})
        with patch.object(I,'child',side_effect=AssertionError('unknown download must be inspected')):
            result=I.complete_native_preheat(self.root,plan,sys.executable)
        self.assertEqual(result['state'],'DOWNLOAD_RECONCILE_REQUIRED')
        self.assertEqual(I.current(self.root)['input_version'],self.version);self.preserved()

    def test_BO2_preheat_existing_downloader_publishes_once_without_new_current(self):
        plan=R.prepare_bo2_preheat(self.root,self.version);calls=[]
        def download(root,p,python):
            calls.append(p['execution_id']);same,receipt,_=self.bo2_stage();self.assertEqual(same,p)
            S.atomic(root/'state/input_download'/(p['execution_id']+'.receipt.json'),receipt)
            return 0
        one=I.complete_native_preheat(self.root,plan,sys.executable,run=download)
        two=I.complete_native_preheat(self.root,plan,sys.executable,run=download)
        self.assertEqual(one,two);self.assertEqual(one['state'],'PREHEAT_PUBLISHED_NOT_GLOBAL_CURRENT')
        self.assertEqual(calls,[plan['execution_id']]);self.assertEqual(len(S.jobs(self.root)),97)
        self.assertEqual(I.current(self.root)['input_version'],self.version);self.preserved()

    def test_BO2_preheat_publish_crash_recovers_same_version_without_new_trials(self):
        plan,receipt,_=self.bo2_stage();adopt=I._adopt
        with patch.object(I,'_adopt',side_effect=OSError('SYNTHETIC_AFTER_RENAME_BEFORE_RETURN')):
            with self.assertRaises(OSError):I.publish(self.root,plan,receipt)
        once=I.publish(self.root,plan,receipt);again=I.publish(self.root,plan,receipt)
        self.assertEqual(once,again);self.assertEqual(I.current(self.root)['input_version'],self.version)
        self.assertEqual(len(S.jobs(self.root)),97);self.preserved()

    def test_BO2_preheat_changed_member_or_economic_config_cannot_enter_queue(self):
        plan,receipt,_=self.bo2_stage();version=I.publish(self.root,plan,receipt)
        base=I.version_path(self.root,version,native=True);cfg=base/'config.json';manifest=base/'MANIFEST.json'
        oldcfg,oldmanifest=cfg.read_bytes(),manifest.read_bytes()
        changed=json.loads(oldcfg);changed['fee']=.0001;S.atomic(cfg,changed)
        value=json.loads(oldmanifest);value['config_sha256']=S.file_hash(cfg);S.atomic(manifest,value)
        with self.assertRaisesRegex(ValueError,'native_preheat_economic_config_changed'):
            R.preregister_fresh(self.root,version)
        cfg.write_bytes(oldcfg);manifest.write_bytes(oldmanifest)
        # A syntactically valid source-member lie remains unusable even when
        # all downloaded rows match and publication itself has no current write.
        target=copy.deepcopy(plan['identity']['preheat_completion']);target['source_member_id']='f'*64
        import shutil
        value=S.load(manifest);value['identity']['preheat_completion']=target
        other_version=S.digest(value['identity']);other=I.version_path(self.root,other_version,native=True)
        shutil.copytree(base,other);value['version']=other_version
        changed=S.load(other/'config.json');changed['datadir']=str(other);S.atomic(other/'config.json',changed)
        value['config_sha256']=S.file_hash(other/'config.json');S.atomic(other/'MANIFEST.json',value)
        with self.assertRaisesRegex(ValueError,'native_preheat_BO2_source_changed'):
            R.preregister_fresh(self.root,other_version)
        self.assertEqual(len(S.jobs(self.root)),97);self.preserved()

if __name__=='__main__':unittest.main(verbosity=2)
