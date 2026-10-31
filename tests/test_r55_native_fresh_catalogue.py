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


class FreshCatalogue(Native.NativeFixture):
    def setUp(self):
        super().setUp()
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

if __name__=='__main__':unittest.main(verbosity=2)
