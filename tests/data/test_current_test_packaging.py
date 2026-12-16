"""Current-day originals to real signing/intake; synthetic engine, no trading."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

from tests.research import test_native_h9_packaging as F


class CurrentTestPackaging(unittest.TestCase):
    def setUp(self):
        self.f = F.ConfiguredPackaging('runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.root
        self.f.market_context = lambda root,version: dict(self.f.base_context(root,version),
            public_market_metadata_sha256='b'*64)
        state = F.S.state_locked(self.root)
        state['native_test']['configured_candidate'] = {'state':'PACKAGED','package_id':'old',
            'package_sha256':'0'*64,'item':'0','attempt_id':'0'*64,'candidate_hash':'0'*64}
        F.S.save_state(self.root,state)
        F.S.atomic(self.root/'outbox/old.queued',{'status':'VERIFIED'})
        delivery = F.S.load(self.root/'freeze/result_delivery.json')
        self.f.trade_count = 20
        # Upgrade a real committed configured parent, instead of changing the
        # inherited fixture's unrelated D24 pointer to mimic a new installation.
        with self.f.scope():
            self.assertEqual(F.Node._inside_worker(self.root,self.f.job['item']),0)
            F.L.finish_research(self.root,self.f.job,0)
            value=copy.deepcopy(self.f.config)
            value.update(schema_version=2,training_clock='EXPANDING_CLOSED_UTC_DAY',
                training_interval='20250101-20260101',reserved_intervals=['20260102-20260116'])
            self.f.original.at=F.configured_fixture.I.datetime.now(F.configured_fixture.I.timezone.utc)
            version=self.publish(value);self.f.config=value;self.f.version=version
            self.reserve(version)
        with self.f.scope():
            self.assertEqual(F.Node._inside_worker(self.root,self.f.job['item']),0)
            F.L.finish_research(self.root,self.f.job,0)
        F.S.atomic(self.root/'freeze/result_delivery.json',dict(delivery,ranked_test_pool_enabled=True))
        self.path = self.f.item/'result.json'
        self.raw = self.path.read_bytes()
        self.assertNotIn('configured_test_profile',json.loads(self.raw))

    def reserve(self,version,pair='ETH/USDT:USDT'):
        for _ in range(3):
            F.R.preregister_fresh(self.root,version)
            job=F.L._local_reserve(self.root,F.R)
            if job['research_pair']==pair:break
            F.S.update_job(self.root,job['candidate_hash'],status='FAILED')
        self.assertEqual(job['research_pair'],pair)
        F.S.update_job(self.root,job['candidate_hash'],status='RESEARCHING')
        self.f.job=next(j for j in F.S.jobs(self.root)if j['item']==job['item'])
        self.f.plan=F.R.frozen_job_plan(self.root,F.S.state_locked(self.root),self.f.job)
        self.f.context=F.R.C.research_pair(self.f.market_context(self.root,version),pair)
        self.f.execution=dict(self.f.execution,context=self.f.context,plan=self.f.plan)
        self.f.item=self.root/'items'/self.f.job['item'];self.f.item.mkdir(exist_ok=True)

    def publish(self,config):
        I = F.configured_fixture.I
        F.S.atomic(self.root/'config/node_research.json',config)
        plan = I.make_native_plan(self.root,self.f.original.at)
        folder = I.stage_path(self.root,plan)/'futures';folder.mkdir(parents=True)
        left,right=[int(I.day(v).timestamp()*1000)for v in plan['download_timerange'].split('-')]
        for name in I.input_names(plan):
            step=8*3600000 if 'funding_rate'in name else 3600000
            rows=[[t,.0001]if 'funding_rate'in name else[t,100.,101.,99.,100.,1.]
                for t in range(left,right,step)]
            (folder/name).write_bytes(F.S.canonical(rows)+b'\n')
        receipt = dict(status='EXITED',exit_code=0,resource_stop=None,engine_version='2026.10',
            plan_id=plan['plan_id'],execution_id=plan['execution_id'],attempt=1,
            closed_snapshot=I.freeze_closed_snapshot(self.root,plan))
        return I.publish(self.root,plan,receipt)

    def test_reviewed_queue_cannot_select_an_unrelated_test_candidate(self):
        from tools import build_research_queue
        slot = self.root/'config/node_research.json'
        original = slot.read_bytes()
        profiles = Path(__file__).resolve().parents[1]/'producer/research_profiles'
        slot.write_bytes(build_research_queue.build(profiles))
        before = F.S.state_locked(self.root)['native_test']['configured_candidate']
        with self.f.scope():
            self.assertIsNone(F.Gate.select_pending_configured_test(self.root))
            self.assertEqual(F.S.state_locked(self.root)['native_test']['configured_candidate'], before)
            self.assertEqual(self.f.signer.calls, 0)
            slot.write_bytes(original)
            self.assertEqual(F.Gate.select_pending_configured_test(self.root)['item'], self.f.job['item'])

    def test_current_day_small_sample_reaches_unique_TEST_package_without_rewriting(self):
        with self.f.scope():
            selected = F.Gate.select_pending_configured_test(self.root)
            self.assertEqual(selected['item'],self.f.job['item'])
            row = F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer)
            self.assertEqual(F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],
                signer=self.f.signer),row)
            self.assertIsNone(F.Gate.select_pending_configured_test(self.root))
        self.assertEqual(self.f.signer.calls,1)
        self.assertEqual(self.path.read_bytes(),self.raw)
        with zipfile.ZipFile(row['zip'])as z:
            evidence=json.loads(z.read('evidence.json'));manifest=json.loads(z.read('manifest.json'))
        self.assertTrue(manifest['test']);self.assertEqual(evidence['decision'],'TEST')
        self.assertEqual(evidence['economic_evidence'],'INSUFFICIENT')
        self.assertEqual(evidence['formal_qualification'],'NOT_EVALUATED')
        self.assertEqual((evidence['lookahead'],evidence['recursive']),('UNKNOWN','UNKNOWN'))
        hub = F.Intake((self.root/'inert-current-day-intake').resolve())
        with hub.connect()as c:
            c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.f.pub,'inert'))
        raw=Path(row['zip']).read_bytes();first=hub.package(raw);again=hub.package(raw)
        self.assertEqual(first['receipt_id'],again['receipt_id']);self.assertTrue(again['duplicate'])
        with hub.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0],1)
        # Exercise the real upload reader too: direct Intake alone would miss
        # its legacy profile requirement on an unmarked schema2 original.
        import refresh_hub_status as IO
        from test_r55_feedback_native_mini import Response
        outer=self
        class Endpoint:
            def open(self,request,timeout=20):
                outer.assertEqual(request.data,raw)
                return Response(F.P.C.canonical_bytes(hub.package(request.data)))
        with self.f.scope():
            self.assertEqual(len(IO._native_package_rows(self.root)),1)
            delivery=F.S.load(self.root/'freeze/result_delivery.json')
            F.S.atomic(self.root/'freeze/result_delivery.json',dict(delivery,ranked_test_pool_enabled=False))
            self.assertEqual(len(IO._native_package_rows(self.root)),1)
            self.assertEqual(IO.native_upload_h9_package(self.root,opener_factory=Endpoint)['state'],'VERIFIED')
        self.assertEqual(self.path.read_bytes(),self.raw)

    def test_catalogue_expansion_reuses_an_original_economic_question(self):
        config=copy.deepcopy(self.f.config)
        config['coordinates'].append(['trend','P99',17,73,'0.019','-0.031'])
        with self.f.scope():
            self.publish(config)
            self.assertNotEqual(F.S.file_hash(self.root/'config/node_research.json'),
                self.f.job['research_config_sha256'])
            self.assertEqual(F.Gate.select_pending_configured_test(self.root)['item'],self.f.job['item'])
            F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer)
        self.assertEqual(self.path.read_bytes(),self.raw)

    def test_new_costs_cannot_adopt_the_old_study(self):
        config=copy.deepcopy(self.f.config);config['fee_per_side']*=2
        with self.f.scope():
            self.publish(config)
            self.assertIsNone(F.Gate.select_pending_configured_test(self.root))
        self.assertEqual(self.f.signer.calls,0);self.assertEqual(self.path.read_bytes(),self.raw)

    def test_unselected_original_rejects_before_signing(self):
        with self.f.scope(),self.assertRaisesRegex(ValueError,'original_job'):
            F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer)
        self.assertEqual(self.f.signer.calls,0);self.assertFalse((self.root/'packages').exists())

    def test_packaged_winner_does_not_emit_a_runner_up(self):
        with self.f.scope():
            F.Gate.select_pending_configured_test(self.root)
            F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer)
            self.reserve(self.f.version)
        self.f.trade_count=19
        with self.f.scope():
            self.assertEqual(F.Node._inside_worker(self.root,self.f.job['item']),0)
            F.L.finish_research(self.root,self.f.job,0)
            self.assertIsNone(F.Gate.select_pending_configured_test(self.root))
        self.assertEqual(self.f.signer.calls,1);self.assertEqual(self.path.read_bytes(),self.raw)

    def pool_policy(self):
        value=copy.deepcopy(self.f.policy);value.pop('pair')
        return dict(value,pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],selection=F.Gate.TEST_POOL_ORDER)

    def test_explicit_pool_advances_to_real_signed_SOL_subset_without_renewing_ETH(self):
        # Only the engine/data are synthetic: existing selector, signer, uploader
        # and Intake execute unchanged. This is not a Mini business-package receipt.
        import refresh_hub_status as IO
        from test_r55_feedback_native_mini import Response
        self.f.policy=self.pool_policy()
        hub=F.Intake((self.root/'inert-pool-intake').resolve())
        with hub.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.f.pub,'inert'))
        class Endpoint:
            def open(inner,request,timeout=20):
                return Response(F.P.C.canonical_bytes(hub.package(request.data)))
        def deliver():
            with self.f.scope():
                ready=IO.native_prepare_h9_package(self.root,signer=self.f.signer)
                self.assertEqual(ready['state'],'CONFIGURED_FULL_TEST_PACKAGE_QUEUED')
                self.assertEqual(IO.native_upload_h9_package(self.root,opener_factory=Endpoint)['state'],'VERIFIED')
            return F.S.load(self.root/'outbox'/(ready['package_id']+'.queued'))
        old=deliver();oldzip=Path(old['zip']).read_bytes()
        oldselection=self.path.with_name('configured_test_package_selection.json')
        oldselectionraw=oldselection.read_bytes()
        original_engine=self.f.engine
        def target_engine(argv,tag,item_dir,**kwargs):
            result=original_engine(argv,tag,item_dir,**kwargs)
            if tag not in ('lookahead','recursive'):
                cfg=F.S.load(Path(argv[argv.index('--config')+1]));pairs=cfg['exchange']['pair_whitelist']
                artifact=result['artifacts'][0];path=Path(artifact['path'])
                with zipfile.ZipFile(path)as z:files={name:z.read(name)for name in z.namelist()}
                report=json.loads(files['report.json'])
                for row in report['strategy'].values():
                    row['pairlist']=pairs
                    for trade in row['trades']:trade['pair']=pairs[0]
                files['report.json']=F.S.canonical(report)
                with zipfile.ZipFile(path,'w')as z:
                    for name,raw in files.items():z.writestr(name,raw)
                artifact.update(bytes=path.stat().st_size,sha256=F.S.file_hash(path))
                receipt=Path(item_dir)/(tag+'.execution.json');body=F.S.load(receipt)
                body['result']=result;F.S.atomic(receipt,body)
            return result
        self.f.engine=target_engine
        config=copy.deepcopy(self.f.config);config['pairs']=['ETH/USDT:USDT','SOL/USDT:USDT']
        with self.f.scope():
            self.f.version=self.publish(config);self.f.config=config
            self.reserve(self.f.version,'SOL/USDT:USDT')
        self.f.trade_count=19
        with self.f.scope():
            self.assertEqual(F.Node._inside_worker(self.root,self.f.job['item']),0)
            F.L.finish_research(self.root,self.f.job,0)
        newpath=self.f.item/'result.json';newraw=newpath.read_bytes();new=deliver()
        self.assertNotEqual(new['package_id'],old['package_id']);self.assertEqual(self.f.signer.calls,2)
        with zipfile.ZipFile(new['zip'])as z:
            self.assertEqual(json.loads(z.read('config_fragment.json'))['pairs'],['SOL/USDT:USDT'])
            F.verify(json.loads(z.read('manifest.json')),self.f.pub)
        received=hub.package(Path(new['zip']).read_bytes());again=hub.package(Path(new['zip']).read_bytes())
        self.assertEqual(received['status'],'VERIFIED');self.assertEqual(received['receipt_id'],again['receipt_id'])
        self.assertTrue(again['duplicate'])
        with self.f.scope():
            self.assertEqual(IO.native_prepare_h9_package(self.root,signer=self.f.signer)['state'],
                'CONFIGURED_FULL_TEST_PACKAGE_VERIFIED')
        self.assertEqual(self.f.signer.calls,2);self.assertEqual(Path(old['zip']).read_bytes(),oldzip)
        self.assertEqual(oldselection.read_bytes(),oldselectionraw)
        self.assertEqual(self.path.read_bytes(),self.raw);self.assertEqual(newpath.read_bytes(),newraw)

    def test_explicit_pool_waits_for_unknown_previous_package(self):
        self.f.policy=self.pool_policy();F.S.atomic(self.root/'outbox/old.queued',{'status':'UNKNOWN'})
        with self.f.scope():self.assertIsNone(F.Gate.select_pending_configured_test(self.root))
        self.assertEqual(self.f.signer.calls,0);self.assertEqual(self.path.read_bytes(),self.raw)

    def joint_original(self,*,recursive_unknown=False):
        # Inert engine boundary only; all nine original stage/ZIP parsers run.
        self.f.policy=self.pool_policy();self.f.recursive_unknown=recursive_unknown
        before=copy.deepcopy(F.S.jobs(self.root));original_engine=self.f.engine
        def engine(argv,tag,item_dir,**kwargs):
            result=original_engine(argv,tag,item_dir,**kwargs)
            if tag not in ('lookahead','recursive'):
                cfg=F.S.load(Path(argv[argv.index('--config')+1]));artifact=result['artifacts'][0];path=Path(artifact['path'])
                with zipfile.ZipFile(path)as z:files={n:z.read(n)for n in z.namelist()}
                report=json.loads(files['report.json']);pairs=cfg['exchange']['pair_whitelist']
                for row in report['strategy'].values():
                    row.update(pairlist=pairs,starting_balance=cfg['dry_run_wallet'],
                        final_balance=cfg['dry_run_wallet']+row['profit_total_abs'])
                    for i,trade in enumerate(row['trades']):
                        trade.update(pair=pairs[i%len(pairs)],stake_amount=cfg['stake_amount'])
                files['report.json']=F.S.canonical(report)
                with zipfile.ZipFile(path,'w')as z:
                    for name,raw in files.items():z.writestr(name,raw)
                artifact.update(bytes=path.stat().st_size,sha256=F.S.file_hash(path))
                receipt=Path(item_dir)/(tag+'.execution.json');body=F.S.load(receipt)
                body['result']=result;F.S.atomic(receipt,body)
            return result
        self.f.engine=engine
        config=copy.deepcopy(self.f.config);config.update(pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],
            execution_pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],coordinates=[config['coordinates'][0]],
            training_clock='FIXED_CLOSED_UTC_WINDOW')
        with self.f.scope():
            self.f.version=self.publish(config);self.f.config=config
            self.assertEqual(len(F.R._fresh_catalogue(self.root,self.f.market_context(self.root,self.f.version))['identity']['members']),1)
            self.reserve(self.f.version)
        with self.f.scope():
            self.assertEqual(F.Node._inside_worker(self.root,self.f.job['item']),0)
            F.L.finish_research(self.root,self.f.job,0)
            self.assertFalse(F.R.preregister_fresh(self.root,self.f.version)['reserved'])
        self.assertEqual(len(F.S.jobs(self.root)),len(before)+1)
        self.assertEqual(F.S.jobs(self.root)[:-1],before)
        return F.S.load(self.f.item/'result.json')

    def test_joint_one_attempt_nine_stages_real_signature_and_frozen_feedback(self):
        record=self.joint_original();pairs=['ETH/USDT:USDT','SOL/USDT:USDT']
        self.assertEqual(record['execution_pairs'],pairs)
        self.assertEqual(record['research_scope'],'JOINT_EXECUTION_DEVELOPMENT')
        self.assertEqual([r['tag']for r in record['runs']],['main','cost2x','wf1','wf2','wf3','wf4','wf5'])
        for tag in ('lookahead','recursive'):self.assertEqual(record[tag]['analysis_status'],'PASS')
        for row in record['runs']:
            spec=F.S.load(self.f.item/(row['tag']+'.local_intent.json'))
            self.assertEqual(spec['attempt_id'],record['attempt_id'])
            cfg=F.S.load(Path(spec['core_invocation']['argv'][4]))
            self.assertEqual(cfg['exchange']['pair_whitelist'],pairs)
            self.assertEqual([cfg[k]for k in ('dry_run_wallet','available_capital','stake_amount','max_open_trades')],[500,500,20,-1])
        import refresh_hub_status as IO
        import consume_feedback as Feedback
        with self.f.scope():
            self.f.policy['pairs']=['ETH/USDT:USDT']
            self.assertIsNone(F.Gate.select_pending_configured_test(self.root))
            self.f.policy['pairs']=pairs
            ready=IO.native_prepare_h9_package(self.root,signer=self.f.signer)
            self.assertEqual(ready['state'],'CONFIGURED_FULL_TEST_PACKAGE_QUEUED')
            row=F.S.load(self.root/'outbox'/(ready['package_id']+'.queued'))
            self.assertEqual(F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer),row)
        with zipfile.ZipFile(row['zip'])as z:
            fragment=json.loads(z.read('config_fragment.json'))
            self.assertEqual(fragment['pairs'],pairs)
            self.assertEqual(fragment['leverage_max'],'EXCHANGE')
            F.verify(json.loads(z.read('manifest.json')),self.f.pub)
        hub=F.Intake((self.root/'inert-joint-intake').resolve())
        with hub.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.f.pub,'inert'))
        raw=Path(row['zip']).read_bytes();first=hub.package(raw);again=hub.package(raw)
        self.assertEqual(first['status'],'VERIFIED');self.assertEqual(first['receipt_id'],again['receipt_id'])
        self.assertTrue(again['duplicate']);self.assertEqual(self.f.signer.calls,1)
        replay=Feedback._bar_replay_rule(self.root,row['manifest_sha256'])
        self.assertEqual(replay['execution_pairs'],pairs)
        self.assertEqual(replay['execution_config']['max_open_trades'],-1)
        self.assertEqual(replay['execution_config']['dry_run_wallet'],500)
        self.assertEqual(self.path.read_bytes(),self.raw)

    def test_joint_unknown_diagnostic_is_preserved_in_technical_TEST_package(self):
        record=self.joint_original(recursive_unknown=True)
        self.assertEqual(record['recursive']['analysis_status'],'UNKNOWN')
        path=self.f.item/'result.json';before=path.read_bytes()
        with self.f.scope():
            selected=F.Gate.select_pending_configured_test(self.root)
            self.assertIsNotNone(selected)
            self.assertEqual(selected['economic_qualification'],'NOT_GRANTED')
            row=F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],signer=self.f.signer)
            self.assertEqual(F.P.package(self.root,self.f.job['item'],self.f.job['param_id'],
                signer=self.f.signer),row)
        with zipfile.ZipFile(row['zip'])as z:
            manifest=json.loads(z.read('manifest.json'));evidence=json.loads(z.read('evidence.json'))
            F.verify(manifest,self.f.pub)
            self.assertEqual(json.loads(z.read('config_fragment.json'))['pairs'],record['execution_pairs'])
        self.assertTrue(manifest['test']);self.assertEqual(evidence['decision'],'TEST')
        self.assertEqual(evidence['recursive'],'UNKNOWN')
        self.assertEqual(evidence['formal_qualification'],'NOT_EVALUATED')
        self.assertEqual(evidence['qualification'],'NOT_FORMALLY_EVALUATED_DEVELOPMENT_TEST')
        hub=F.Intake((self.root/'inert-joint-unknown-intake').resolve())
        with hub.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.f.pub,'inert'))
        raw=Path(row['zip']).read_bytes();first=hub.package(raw);again=hub.package(raw)
        self.assertEqual(first['status'],'VERIFIED');self.assertEqual(first['receipt_id'],again['receipt_id'])
        self.assertTrue(again['duplicate']);self.assertEqual(self.f.signer.calls,1)
        self.assertEqual(path.read_bytes(),before);self.assertEqual(self.path.read_bytes(),self.raw)
        print(json.dumps(dict(case='JOINT_UNKNOWN_TECHNICAL_TEST',diagnostic=evidence['recursive'],
            test=manifest['test'],economic_qualification=selected['economic_qualification'],
            formal_qualification=evidence['formal_qualification'],receipt_id=first['receipt_id'],
            duplicate=again['duplicate'],original_unchanged=path.read_bytes()==before)))

    def test_legacy_ETH_entry_rejects_joint_job_without_touching_continuation(self):
        legacy=copy.deepcopy(self.f.policy)
        config=copy.deepcopy(self.f.config);config.update(pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],
            execution_pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],coordinates=[config['coordinates'][0]],
            training_clock='FIXED_CLOSED_UTC_WINDOW')
        with self.f.scope():
            self.f.version=self.publish(config);self.f.config=config
            self.reserve(self.f.version)
        self.assertEqual(self.f.job['research_pair'],'ETH/USDT:USDT')
        self.assertEqual(self.f.job['execution_pairs'],config['execution_pairs'])
        state=F.S.state_locked(self.root);state['native_test'].pop('configured_candidate',None)
        F.S.save_state(self.root,state);path=self.root/'state/continuation.json';before=path.read_bytes()
        selected=F.Gate.select_configured_test(self.root,self.f.job,config['coordinates'][0][0],legacy)
        after=path.read_bytes()
        print(json.dumps(dict(case='LEGACY_ETH_JOINT_ENTRY',selected=selected,
            continuation_unchanged=before==after,job_item=self.f.job['item'],
            execution_pairs=self.f.job['execution_pairs'],before_sha256=F.S.digest(before),after_sha256=F.S.digest(after))))
        self.assertEqual((selected,before==after),(False,True))


class ConfiguredPoolPolicy(unittest.TestCase):
    def test_declared_subsets_match_receiver_authority_and_legacy_is_unchanged(self):
        from producer.contract_v1 import AUTHORIZED_USDM_PAIRS
        self.assertEqual(F.Gate.CONFIGURED_AUTHORIZED_PAIRS,AUTHORIZED_USDM_PAIRS)
        legacy=dict(profile=F.Gate.CONFIGURED_TEST_PROFILE,pair='ETH/USDT:USDT',
            selection='FIRST_SAMPLE_SUFFICIENT_IN_FROZEN_ORDER',minimum_comparable_rounds=30,mode='TEST',live=False)
        before=copy.deepcopy(legacy);self.assertIs(F.Gate.configured_test_policy(legacy),legacy)
        self.assertEqual(legacy,before)
        pool={k:v for k,v in legacy.items()if k!='pair'};pool['selection']=F.Gate.TEST_POOL_ORDER
        for pairs in (['SOL/USDT:USDT'],['XAU/USDT:USDT','XAG/USDT:USDT'],
                ['BTC/USDT:USDT','ETH/USDT:USDT','SOL/USDT:USDT','BNB/USDT:USDT','XAU/USDT:USDT','XAG/USDT:USDT'],
                sorted(AUTHORIZED_USDM_PAIRS)):
            value=dict(pool,pairs=pairs);self.assertIs(F.Gate.configured_test_policy(value),value)
        for pairs in ([],['SOL/USDT:USDT']*2,['LTC/USDT:USDT'],[1],'SOL/USDT:USDT'):
            with self.subTest(pairs=pairs),self.assertRaisesRegex(ValueError,'configured_TEST_policy'):
                F.Gate.configured_test_policy(dict(pool,pairs=pairs))


if __name__=='__main__':unittest.main()
