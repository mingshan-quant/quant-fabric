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

    def preexecution_case(self):
        # Inert same interface failure; original public1199B traceback, no engine.
        plan,receipt,_=self.bo2_stage();version=I.publish(self.root,plan,receipt)
        R.preregister_fresh(self.root,version);job=L._local_reserve(self.root,R)
        S.update_job(self.root,job['candidate_hash'],status='RECONCILE_REQUIRED',pid=4321,born=1.0,
            research_exit=1,reason='local_missing_result_no_recompute')
        job=copy.deepcopy(S.jobs(self.root)[-1]);base=self.root/'items'/job['item'];base.mkdir(parents=True,exist_ok=True)
        S.exclusive(base/'runner.stdout.txt',b'')
        stderr=b'Traceback (most recent call last):\n  File "/qf/runtime/producer/node_runtime_v1.py", line 1173, in <module>\n    if __name__==\'__main__\':raise SystemExit(main())\n                                             ~~~~^^\n  File "/qf/runtime/producer/node_runtime_v1.py", line 1163, in main\n    return _inside_cache(v.root)if v.inside_cache else _inside_worker(v.root,v.item)if v.inside_worker else _inside_local_once(v.root)\n                                                       ~~~~~~~~~~~~~~^^^^^^^^^^^^^^^\n  File "/qf/runtime/producer/node_runtime_v1.py", line 570, in _inside_worker\n    S.exclusive(directory/name,S.canonical(local_backtest_config(execution[\'context\'],cost2x=tag))+b\'\\n\')\n                                           ~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n  File "/qf/runtime/producer/node_runtime_v1.py", line 165, in local_backtest_config\n    cfg=R.execution_config(context["config"])\n  File "/qf/runtime/producer/runtime_context_v1.py", line 100, in execution_config\n    clean = checked(cfg,schema)\n  File "/qf/runtime/producer/runtime_context_v1.py", line 89, in checked\n    raise ValueError("local_config_unknown_nonempty")\nValueError: local_config_unknown_nonempty\n'
        S.exclusive(base/'runner.stderr.txt',stderr)
        # Field source/namespace binding is tested independently below; this inert
        # existing fixture does not pretend to be the physical7148 release.
        scope=patch.object(L,'_preexecution_guest_scope');scope.start();self.addCleanup(scope.stop)
        proof={'schema_version':1,'kind':'LOCAL_CONFIG_MANIFEST_PREEXECUTION','job':job,'pid_namespace':'pid:[1234]',
            'prior_loaded':{'source_commit':'71486e136bc47bcd1a7792f845b0d9ae5e44738e',
                'manifest_pin':{'bytes':8433,'sha256':'18d72372ab87a5dcb3fa247dc7b16fac8b4253acc4da32c596ec8b165db8a2a4'},
                'node_pin':{'bytes':83392,'sha256':'8dff80c08c043ab1123dbb05cd13af6f55aa52feee44e5f45475178c4cc89037'}},
            'logs':{name:{'bytes':(base/name).stat().st_size,'sha256':S.file_hash(base/name)}for name in('runner.stdout.txt','runner.stderr.txt')}}
        return job,base,proof

    def test_preexecution_same_guest_scope_requires_pause_namespace_and_source_bytes(self):
        source=self.root/'producer/node_runtime_v1.py';S.exclusive(source,b'INERT_OLD_NODE_NOT_A_RELEASE')
        manifest=self.root/'NODE_SOURCE_MANIFEST.json'
        prior={'node_pin':{'bytes':source.stat().st_size,'sha256':S.file_hash(source)},
            'manifest_pin':{'bytes':manifest.stat().st_size,'sha256':S.file_hash(manifest)}}
        S.atomic(self.root/'state/research_control.json',{'schema_version':1,'pause_new':True,'pause_upload':False})
        with patch.object(L.os,'readlink',return_value='pid:[1234]'):
            L._preexecution_guest_scope(self.root,prior,'pid:[1234]')
            with self.assertRaisesRegex(ValueError,'old_guest_scope'):
                L._preexecution_guest_scope(self.root,prior,'pid:[9999]')
            source.write_bytes(b'CHANGED')
            with self.assertRaisesRegex(ValueError,'old_source'):
                L._preexecution_guest_scope(self.root,prior,'pid:[1234]')
            S.atomic(self.root/'state/research_control.json',{'schema_version':1,'pause_new':False,'pause_upload':False})
            with self.assertRaisesRegex(ValueError,'old_guest_scope'):
                L._preexecution_guest_scope(self.root,prior,'pid:[1234]')

    def test_BO2_typed_preexecution_restore_keeps_identity_logs_and_trial_count(self):
        job,base,proof=self.preexecution_case();before=copy.deepcopy(S.jobs(self.root));trial=(self.root/'records/qfthin_research.jsonl').read_bytes()
        with patch.object(S,'process_alive',return_value=False):result=L.restore_local_preexecution(self.root,proof)
        after=S.jobs(self.root);self.assertEqual(after[:-1],before[:-1]);resumed=after[-1]
        self.assertEqual(resumed['status'],'RESERVED')
        for key in('item','candidate_hash','attempt_id','reserved_at','input_version'):
            self.assertEqual(resumed[key],job[key])
        self.assertNotIn('pid',resumed);self.assertEqual(list(base.iterdir()),[])
        archive=self.root/result['original_logs']
        self.assertEqual(S.file_hash(archive/'runner.stderr.txt'),proof['logs']['runner.stderr.txt']['sha256'])
        self.assertEqual((archive/'runner.stdout.txt').read_bytes(),b'')
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),trial)
        rows=[json.loads(line)for line in(self.root/'records/local_preexecution_failures.jsonl').read_bytes().splitlines()]
        self.assertEqual(len(rows),1);self.assertIs(rows[0]['counts_as_executed_research'],False)
        # An already-applied repair cannot reset a later execution, even on repeat.
        S.update_job(self.root,job['candidate_hash'],status='RESEARCHING',pid=5678,born=2.0)
        with patch.object(S,'process_alive',side_effect=AssertionError('must not reset after APPLIED')):
            self.assertEqual(L.restore_local_preexecution(self.root,proof),result)
        self.assertEqual(S.jobs(self.root)[-1]['status'],'RESEARCHING');self.preserved()

    def test_BO2_typed_preexecution_restore_refuses_live_unknown_or_extra_artifacts(self):
        job,base,proof=self.preexecution_case();before=copy.deepcopy(S.jobs(self.root))
        for alive in(True,None):
            with self.subTest(alive=alive),patch.object(S,'process_alive',return_value=alive):
                with self.assertRaisesRegex(ValueError,'child_not_known_gone'):L.restore_local_preexecution(self.root,proof)
        for name in('execution','result.json','unexpected.zip'):
            p=base/name;p.mkdir()if name=='execution'else p.write_bytes(b'SYNTHETIC_NONEXECUTION_REJECTION')
            with self.subTest(artifact=name),patch.object(S,'process_alive',return_value=False):
                with self.assertRaisesRegex(ValueError,'execution_artifact'):L.restore_local_preexecution(self.root,proof)
            p.rmdir()if p.is_dir()else p.unlink()
        changed=copy.deepcopy(proof);changed['prior_loaded']['node_pin']['sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'preexecution_proof'):L.restore_local_preexecution(self.root,changed)
        self.assertEqual(S.jobs(self.root),before);self.assertTrue((base/'runner.stderr.txt').is_file());self.preserved()

    def test_BO2_typed_preexecution_restore_refuses_changed_stderr_or_counted_trial(self):
        job,base,proof=self.preexecution_case();path=base/'runner.stderr.txt';raw=path.read_bytes()
        path.write_bytes(raw[:-1]+b' ')
        with patch.object(S,'process_alive',return_value=False):
            with self.assertRaisesRegex(ValueError,'log_changed'):L.restore_local_preexecution(self.root,proof)
        path.write_bytes(raw)
        S.append_once(self.root/'records/qfthin_research.jsonl',{'attempt_id':job['attempt_id'],
            'classification':'SYNTHETIC_ALREADY_COUNTED_REJECTION'},'attempt_id',job['attempt_id'])
        with patch.object(S,'process_alive',return_value=False):
            with self.assertRaisesRegex(ValueError,'already_counted_research'):L.restore_local_preexecution(self.root,proof)
        self.assertEqual(S.jobs(self.root)[-1]['status'],'RECONCILE_REQUIRED');self.assertEqual(path.read_bytes(),raw)

    def test_BO2_typed_preexecution_crash_after_partial_archive_resumes_without_new_attempt(self):
        job,base,proof=self.preexecution_case();replace=L.os.replace
        def interrupted(source,target):
            if Path(target).name=='runner.stderr.txt':raise OSError('SYNTHETIC_ARCHIVE_INTERRUPTED')
            return replace(source,target)
        with patch.object(S,'process_alive',return_value=False),patch.object(L.os,'replace',side_effect=interrupted):
            with self.assertRaisesRegex(OSError,'ARCHIVE_INTERRUPTED'):L.restore_local_preexecution(self.root,proof)
        self.assertEqual(S.jobs(self.root)[-1]['status'],'RECONCILE_REQUIRED')
        self.assertFalse((base/'runner.stdout.txt').exists());self.assertTrue((base/'runner.stderr.txt').exists())
        with patch.object(S,'process_alive',return_value=False):result=L.restore_local_preexecution(self.root,proof)
        self.assertEqual(S.jobs(self.root)[-1]['attempt_id'],job['attempt_id']);self.assertEqual(S.jobs(self.root)[-1]['status'],'RESERVED')
        self.assertTrue((self.root/result['original_logs']/'APPLIED.json').is_file());self.preserved()

    def test_BO2_typed_preexecution_crash_after_job_cas_only_finishes_receipt(self):
        job,base,proof=self.preexecution_case();exclusive=S.exclusive
        def interrupted(path,raw):
            if Path(path).name=='APPLIED.json':raise OSError('SYNTHETIC_RECEIPT_INTERRUPTED')
            return exclusive(path,raw)
        with patch.object(S,'process_alive',return_value=False),patch.object(S,'exclusive',side_effect=interrupted):
            with self.assertRaisesRegex(OSError,'RECEIPT_INTERRUPTED'):L.restore_local_preexecution(self.root,proof)
        before=copy.deepcopy(S.jobs(self.root));self.assertEqual(before[-1]['status'],'RESERVED')
        with patch.object(S,'process_alive',side_effect=AssertionError('same completed CAS must not rerun')):
            result=L.restore_local_preexecution(self.root,proof)
        self.assertEqual(S.jobs(self.root),before);self.assertEqual(result['attempt_id'],job['attempt_id'])
        self.assertEqual(len((self.root/'records/local_preexecution_failures.jsonl').read_bytes().splitlines()),1);self.preserved()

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
