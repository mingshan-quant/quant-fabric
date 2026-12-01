"""Synthetic original Native receipts to real signing/intake; no FT/production."""
from contextlib import ExitStack
import copy,json,sys,unittest
from pathlib import Path
from unittest.mock import patch
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_r55_native_h9_node_analysis as fixture
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from producer.contract_v1 import verify
from executor.intake_v1 import Intake
import pack_new as P
import supply_core as S
import result_delivery as D
from producer import runtime_context_v1 as R
import test_r55_node_research_config as configured_fixture
import node_runtime_v1 as Node
import analysis_gate_v1 as Gate
import loop as L
import research_item as Core
import public_market_proxy_v1 as Public
import os
import resource


class CountedKey(Ed25519PrivateKey):
    def __init__(self):self.key=Ed25519PrivateKey.generate();self.calls=0
    def sign(self,data):self.calls+=1;return self.key.sign(data)
    def public_key(self):return self.key.public_key()
    def private_bytes(self,*a,**k):raise AssertionError('no private export')
    def private_bytes_raw(self):raise AssertionError('no private export')
    def __copy__(self):return self
    def __deepcopy__(self,memo):return self


class NativePackaging(unittest.TestCase):
    scope=fixture.NativeH9Originals.scope
    config_for=fixture.NativeH9Originals.config_for
    fake_core=fixture.NativeH9Originals.fake_core
    run_worker=fixture.NativeH9Originals.run_worker
    sync_result=fixture.NativeH9Originals.sync_result

    def setUp(self):
        fixture.NativeH9Originals.setUp(self)
        self.trade_count=31
        self.rules['costs']={'funding_rate':'UNKNOWN'}
        self.job['evaluation_sha256']=S.digest(self.rules)
        self.context['input_version']=self.job['input_version']
        S.atomic(self.root/'state/continuation.json',{'supply':{'version':S.VERSION,'jobs':[self.job],'last_batch':None}})
        self.signer=CountedKey()
        self.pub=self.signer.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
        S.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':'local-01-qfthin','public_key':self.pub})
        S.atomic(self.root/'freeze/result_delivery.json',{'schema_version':1,'enabled':True,
            'path':'/api/research/result','compatible_reader_commit':'a'*40,
            'authority_ref':'synthetic only','full_package_candidates':{}})

    def prepare(self):
        rc,result=self.run_worker();self.assertEqual(rc,0)
        raw=(self.item/'result.json').read_bytes()
        trial={'classification':'RESEARCH_ITEM','package_id':'local-'+self.job['attempt_id'],
               'research_status':result['research_status'],'result_sha256':S.digest(raw),
               **{k:result[k]for k in('attempt_id','candidate_hash','item')}}
        S.exclusive(self.root/'records/qfthin_research.jsonl',S.canonical(trial)+b'\n')
        return result,raw

    def pack_scope(self):
        s=self.scope()
        s.enter_context(patch.object(R,'native_policy',return_value={'producer_id':'research-01'}))
        return s

    def package(self):
        with self.pack_scope():return P.package(self.root,'1','P1',signer=self.signer)

    def test_same_original_real_signed_full_package_and_unique_receiver(self):
        result,raw=self.prepare();row=self.package()
        self.assertEqual(row['kind'],'NATIVE_H9_FULL_TEST_PACKAGE')
        self.assertEqual(row['producer_id'],'research-01')
        self.assertEqual(row['native_h9_result_sha256'],S.digest(raw))
        self.assertEqual(row['attempt_id'],result['attempt_id'])
        self.assertEqual((self.item/'result.json').read_bytes(),raw)
        self.assertTrue(D.use_light(self.root,result['candidate_hash']))
        with zipfile.ZipFile(row['zip'])as z:
            manifest=json.loads(z.read('manifest.json'));evidence=json.loads(z.read('evidence.json'))
            self.assertEqual(z.read('strategy.py'),self.strategy.encode())
        verify(manifest,self.pub)
        self.assertEqual(manifest['producer_id'],'research-01');self.assertIs(manifest['test'],True)
        self.assertEqual(evidence['decision'],'TEST');self.assertEqual(evidence['data_sha256'],result['input_binding']['data_sha256'])
        self.assertEqual(evidence['lookahead'],evidence['recursive']);self.assertEqual(evidence['recursive'],'PASS')
        self.assertEqual(evidence['trade_count'],31);self.assertEqual(len(evidence['walk_forward']),5)
        hub=Intake((self.root/'private-hub').resolve())
        with hub.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.pub,'synthetic-only'))
        archive=Path(row['zip']).read_bytes();a=hub.package(archive);b=hub.package(archive)
        self.assertEqual(a['status'],'VERIFIED');self.assertEqual(a['receipt_id'],b['receipt_id']);self.assertIs(b['duplicate'],True)
        with hub.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0],1)

    def test_repeat_and_outbox_recovery_never_resign_or_add_trial(self):
        result,raw=self.prepare();a=self.package();archive=Path(a['zip']).read_bytes()
        before=(self.root/'records/qfthin_research.jsonl').read_bytes();self.assertEqual(self.signer.calls,1)
        self.assertEqual(self.package(),a);self.assertEqual(self.signer.calls,1)
        out=self.root/'outbox'/(a['package_id']+'.queued');out.unlink()
        b=self.package();self.assertEqual(a['manifest_sha256'],b['manifest_sha256']);self.assertEqual(self.signer.calls,1)
        self.assertEqual(Path(b['zip']).read_bytes(),archive);self.assertEqual((self.item/'result.json').read_bytes(),raw)
        self.assertEqual((self.root/'records/qfthin_research.jsonl').read_bytes(),before)
        rows=[json.loads(line)for line in before.splitlines()]
        self.assertEqual(sum(r['classification']=='RESEARCH_ITEM'for r in rows),1)
        self.assertEqual(sum(r['classification']=='RESEARCH_PACKAGE'for r in rows),1)
        self.assertFalse(any(r.get('verdict')=='KEEP'for r in rows))

    def test_lost_comparison_of_old_package_cannot_be_redeclared_after_transport(self):
        import consume_feedback as F
        self.prepare();row=self.package()
        F._bar_rule_path(self.root,row['manifest_sha256']).unlink()
        (self.root/'outbox'/(row['package_id']+'.queued')).unlink()
        with self.assertRaisesRegex(ValueError,'prior_package_requires_original'):self.package()
        self.assertEqual(self.signer.calls,1)

    def test_no_guest_key_fallback_or_wrong_registered_signer(self):
        self.prepare()
        with self.pack_scope():
            for key in (None,CountedKey()):
                with self.assertRaisesRegex(ValueError,'RAM_registered_signer'):
                    P.package(self.root,'1','P1',signer=key)
        self.assertFalse((self.root/'packages').exists());self.assertEqual(self.signer.calls,0)

    def test_missing_result_refuses_before_signing_or_package_creation(self):
        with self.assertRaisesRegex(ValueError,'research_result_document_required'):
            P.package(self.root,'99','P1',signer=self.signer)
        self.assertEqual(self.signer.calls,0);self.assertFalse((self.root/'packages').exists())

    def test_frozen_arm_cannot_relabel_an_original_before_signing(self):
        self.prepare()
        self.plan['param_id']='BO1'
        self.plan['identity'].update(native_h9_arm='breakout_none',
            analysis_config_policy='FT10_DIAGNOSTIC_NO_AVAILABLE_CAPITAL_V1',
            param_id='BO1',strategy_class='QFThinBO1')
        with self.assertRaisesRegex(ValueError,'native_h9_frozen_parameter_identity'):
            self.package()
        self.assertEqual(self.signer.calls,0)

    def test_bo1_caller_cannot_reuse_a_p1_original(self):
        self.prepare()
        with self.pack_scope(),self.assertRaises(ValueError):
            P.package(self.root,'1','BO1',signer=self.signer)
        self.assertEqual(self.signer.calls,0)

    def test_insufficient_sample_or_unknown_analysis_never_signs(self):
        self.trade_count=29;self.prepare()
        with self.assertRaisesRegex(ValueError,'sample_insufficient'):
            self.package()
        self.assertEqual(self.signer.calls,0);self.assertFalse((self.root/'packages').exists())

    def test_unknown_analysis_with_large_sample_never_signs(self):
        self.no_csv=True;self.prepare()
        with self.assertRaisesRegex(ValueError,'analysis_not_passed'):
            self.package()
        self.assertEqual(self.signer.calls,0);self.assertFalse((self.root/'packages').exists())

    def test_package_view_cannot_replace_actual_metrics(self):
        result,raw=self.prepare()
        with self.pack_scope():view=P._native_h9_view(self.root,result,'1','P1')
        view['main']['metrics']['Absolute profit']=99999
        with self.pack_scope(),self.assertRaisesRegex(ValueError,'package_view_changed'):
            P.build_files(self.root,view,'P1')
        self.assertEqual((self.item/'result.json').read_bytes(),raw)

    def test_global_old_p1_never_used_and_existing_package_tamper_refused(self):
        self.prepare();S.exclusive(self.root/'strategies/qfthin_p1.py',b'old unrelated original')
        row=self.package();directory=Path(row['zip']).with_suffix('')
        (directory/'evidence.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'existing_package_changed'):
            self.package()
        self.assertEqual(self.signer.calls,1)

    def test_duplicate_or_changed_original_trial_blocks_full_package(self):
        self.prepare();path=self.root/'records/qfthin_research.jsonl'
        with path.open('ab')as f:f.write(path.read_bytes())
        with self.assertRaisesRegex(ValueError,'original_trial_inspect'):
            self.package()
        self.assertEqual(self.signer.calls,0)


class ConfiguredPackaging(unittest.TestCase):
    """Real queue/receipt/parser/signing/intake; explicitly inert engine/runtime."""
    def setUp(self):
        original=configured_fixture.configuration
        def eth_first():
            value=original();value['pairs']=['ETH/USDT:USDT','BTC/USDT:USDT']
            if getattr(self,'second_declared_window',False):
                value.update(training_interval='20220101-20240101',
                    training_intervals=['20220101-20240101','20200301-20220101'])
            return value
        image, profile = R.configured_engine()
        self.engine_version = profile['version']
        with patch.object(configured_fixture,'configuration',side_effect=eth_first),ExitStack() as setup:
            if self.engine_version == '2026.11':
                publish = configured_fixture.I.publish

                def fixture_publish(root, plan, receipt):
                    engine = plan['identity']['native_profile']['engine']
                    return publish(root,plan,dict(receipt,engine_version=engine))

                setup.enter_context(patch.object(configured_fixture.I,'publish',side_effect=fixture_publish))
                old_setup = configured_fixture.FreshCatalogue.setUp

                def old_baseline(old):
                    with patch.dict(os.environ,{'QF_NATIVE_ENGINE_IMAGE':Node.LOCAL_IMAGE}):
                        old_setup(old)
                        env = {name:os.environ[name] for name in ('QF_LOCAL_RESEARCH_ONLY',
                            'QF_RESEARCH_CONCURRENCY','QF_NATIVE_TEST_RESIDENT','QF_NODE_SOURCE_MANIFEST_SHA256')}
                    policy_path = old.root/'freeze/native_test_adoption.json'
                    S.atomic(policy_path,dict(S.load(policy_path),engine_manifest_digest=profile['manifest_digest']))
                    os.environ.update(env,QF_NATIVE_TEST_POLICY_SHA256=S.file_hash(policy_path))

                setup.enter_context(patch.object(configured_fixture.FreshCatalogue,'setUp',old_baseline))
            if getattr(self,'second_declared_window',False):
                # Choose the second frozen input arm in this inert fixture;
                # exercise the real queue, runner, selector and signer below.
                setup.enter_context(patch.object(configured_fixture.C,'next_node_research',
                    side_effect=lambda root,previous:configured_fixture.C.node_research(
                        root,interval='20200301-20220101')))
            configured_fixture.ConfiguredQueue.setUp(self)
        self.base_context=R.local_context
        with patch.object(R,'local_context',side_effect=self.market_context):
            R.preregister_fresh(self.root,self.version);self.job=L._local_reserve(self.root,R)
        S.update_job(self.root,self.job['candidate_hash'],status='RESEARCHING')
        self.job=next(j for j in S.jobs(self.root)if j['item']==self.job['item'])
        with patch.object(R,'local_context',side_effect=self.market_context):
            self.plan=R.frozen_job_plan(self.root,S.state_locked(self.root),self.job)
        self.context=R.C.research_pair(self.market_context(self.root,self.version),'ETH/USDT:USDT')
        self.item=self.root/'items'/self.job['item'];self.item.mkdir(exist_ok=True)
        self.signer=CountedKey();self.pub=self.signer.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
        S.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':'research-01','public_key':self.pub})
        S.atomic(self.root/'freeze/result_delivery.json',{'schema_version':1,'enabled':True,
            'path':'/api/research/result','compatible_reader_commit':'a'*40,
            'authority_ref':'inert configured integration only','full_package_candidates':{}})
        self.policy={'profile':Gate.CONFIGURED_TEST_PROFILE,'pair':'ETH/USDT:USDT',
            'selection':'FIRST_SAMPLE_SUFFICIENT_IN_FROZEN_ORDER','minimum_comparable_rounds':30,'mode':'TEST','live':False}
        pin=lambda path,git_path:{'git_path':git_path,'bytes':Path(path).stat().st_size,
            'sha256':S.file_hash(Path(path)),'mode':'100644'}
        self.loaded={'source_commit':'c'*40,'source_tag':'r55-mini-configured-fixture-old',
            'manifest_sha256':'d'*64,'engine_image':image,
            'contextlib_source_sha256':'e'*64,'pyc_policy':'PINNED_CACHED_FILE_ABSENT_REQUIRED',
            'loaded_files':{'runner/research_item.py':pin(Core.__file__,'core/runner/research_item.py'),
                'producer/analysis_gate_v1.py':pin(Gate.__file__,'core/producer/analysis_gate_v1.py')}}
        self.public={'sha256':'b'*64,'bytes':6,'freeze_sha256':'e'*64,'ledger_sha256':'f'*64}
        self.cache=fixture.SimpleNamespace(**self.public,raw=b'public')
        engine = R.engine_metadata() if self.engine_version == '2026.11' else {'freqtrade':self.engine_version}
        self.execution={'context':self.context,'plan':self.plan,'loaded':self.loaded,
            'engine':engine,'public_cache':self.public}

    def market_context(self,root,version):
        value=self.base_context(root,version)
        return dict(value,public_market_metadata_sha256='b'*64)if version==self.version else value

    def engine(self,argv,tag,item_dir,*,on_running,auxiliary_limits=None):
        # Synthetic output only. Unlike a field receipt, this never invokes FT.
        item=Path(item_dir);inv={'argv':argv,'python':Core.PY,'input_binding':copy.deepcopy(Core.INPUT_BINDING)}
        analysis=tag in('lookahead','recursive')
        if analysis:inv.update(auxiliary_limits=auxiliary_limits,attempt_id=self.job['attempt_id'])
        receipt={'status':'RUNNING','binding':S.digest(inv),'pid':123,'born':1.0}
        if analysis:receipt['invocation']=inv
        if tag=='lookahead':receipt['artifact_preimage']={'path':str(item/'lookahead.csv'),'exists':False}
        path=item/(tag+'.execution.json');S.atomic(path,receipt);on_running(path,receipt)
        artifacts=[];strategy='QFThin'+self.job['param_id']
        if not analysis:
            cfg=S.load(Path(argv[argv.index('--config')+1]));interval=argv[argv.index('--timerange')+1]
            count=getattr(self,'trade_count',31)
            trade={'pair':'ETH/USDT:USDT','funding_fees':0.,'fee_open':cfg['fee'],
                'fee_close':cfg['fee'],'profit_abs':1.,'stake_amount':200.}
            report={'strategy':{strategy:{'strategy_name':strategy,'timerange':interval,'timeframe':'1h',
                'pairlist':['ETH/USDT:USDT'],'total_trades':count,'trades':[trade]*count,
                'profit_total_abs':float(count),'profit_factor':2.,'max_drawdown_abs':1.,'profit_total':count/1000,
                'starting_balance':1000.,'final_balance':1000.+count}}}
            dest=Path(argv[argv.index('--backtest-directory')+1])/'inert.zip'
            with zipfile.ZipFile(dest,'w')as z:
                z.writestr('report.json',S.canonical(report));z.writestr('report_config.json',S.canonical(cfg))
                z.writestr('report_'+strategy+'.py',self.plan['strategy_source'])
            artifacts=[{'path':str(dest),'bytes':dest.stat().st_size,'sha256':S.file_hash(dest)}]
        if tag=='lookahead':
            csv=item/'lookahead.csv';csv.write_text('strategy,has_bias,total_signals,biased_entry_signals,biased_exit_signals,biased_indicators\n'+strategy+',False,21,0,0,\n')
            artifacts=[{'path':str(csv),'bytes':csv.stat().st_size,'sha256':S.file_hash(csv)}]
        for stream in('stdout','stderr'):
            text=('No variance on indicator(s) found due to recursive formula.\nNo lookahead bias on indicators found.\n'
                if tag=='recursive'and stream=='stdout'else'')
            if tag=='recursive'and stream=='stdout'and getattr(self,'recursive_unknown',False):
                text='Recursive Analysis\n| rsi | -0.000% |\nNo lookahead bias on indicators found.\n'
            (item/(tag+'.'+stream+'.txt')).write_text(text)
        result={'tag':tag,'exit_code':0,'timed_out':False,'resource_stop':None,'wall_seconds':1.,'cpu_seconds':.5,
            'artifacts':artifacts,'metrics':{},'stdout_path':str(item/(tag+'.stdout.txt')),
            'stderr_path':str(item/(tag+'.stderr.txt'))}
        if analysis:result.update(attempt_id=self.job['attempt_id'],invocation_binding=S.digest(inv),
            cpu_seconds_budget_charge=2.,stdout_sha256=S.file_hash(item/(tag+'.stdout.txt')),
            stderr_sha256=S.file_hash(item/(tag+'.stderr.txt')))
        receipt.update(status='EXITED',result=result);S.atomic(path,receipt);return result

    def scope(self):
        s=ExitStack()
        for target,name,value in((Node,'_inside_local_check',None),(R,'native_mode',True),(R,'loaded_execution',self.loaded),
                (R,'engine_metadata',self.execution['engine']),(R,'runner_context',self.execution),
                (R,'native_policy',{'producer_id':'research-01','configured_test':self.policy}),
                (Public,'FrozenPublicCache',self.cache)):
            s.enter_context(patch.object(target,name,return_value=value))
        s.enter_context(patch.object(Core,'ROOT',str(self.root)))
        s.enter_context(patch.object(R,'local_context',side_effect=self.market_context))
        s.enter_context(patch.object(Core,'run_freqtrade',side_effect=self.engine))
        s.enter_context(patch.object(resource,'setrlimit'))
        s.enter_context(patch.dict(os.environ,{'QF_JOB_ATTEMPT':self.job['attempt_id'],
            'QF_PUBLIC_CACHE_DIR':'/inert/public','QF_PUBLIC_CACHE_LEDGER_SHA256':self.public['ledger_sha256'],
            'QF_PUBLIC_FREEZE_SHA256':self.public['freeze_sha256']}))
        return s

    def test_configured_real_queue_to_signed_package_and_unique_intake(self):
        # The journal is an append-only trial store, not one control document
        # or one 12KB HTTP result. Exercise the real reader/writer interfaces.
        ledger_path=self.root/'records/qfthin_research.jsonl'
        with ledger_path.open('ab')as stream:
            for i in range(4000):stream.write(S.canonical({'classification':'INERT_JOURNAL_PADDING',
                'row':i,'padding':'x'*100})+b'\n')
            stream.write(S.canonical({'classification':'RESEARCH_PACKAGE','package_id':'inert-other-package',
                'manifest_idempotency_hash':'0'*64,'padding':'x'*20000})+b'\n')
        self.assertGreater(ledger_path.stat().st_size,S.MAX_STATE)
        with self.scope():
            self.assertEqual(Node._inside_worker(self.root,self.job['item']),0)
            L.finish_research(self.root,self.job,0)
            original=(self.item/'result.json').read_bytes()
            row=P.package(self.root,self.job['item'],self.job['param_id'],signer=self.signer)
            # The shared input config declares two assets; this frozen task
            # and its prospective feedback comparison must remain ETH only.
            self.assertEqual(len(S.load(self.context['config_path'])['exchange']['pair_whitelist']),2)
            import consume_feedback as Feedback
            self.assertEqual(Feedback._bar_replay_rule(self.root,row['manifest_sha256'])['pair'],'ETH/USDT:USDT')
            self.assertEqual(row['kind'],'NATIVE_CONFIGURED_FULL_TEST_PACKAGE')
            self.assertEqual(P.package(self.root,self.job['item'],self.job['param_id'],signer=self.signer),row)
            self.assertEqual(self.signer.calls,1)
            committed=next(j for j in S.jobs(self.root)if j['item']==self.job['item'])
            self.assertTrue(D._original_trial(self.root,self.job['item'],json.loads(original),committed['result_sha256']))
            R.preregister_fresh(self.root,self.version)
            self.assertNotEqual(L._local_reserve(self.root,R)['item'],self.job['item'])
        self.assertEqual((self.item/'result.json').read_bytes(),original)
        hub=Intake((self.root/'inert-hub').resolve())
        with hub.connect()as conn:conn.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.pub,'inert-only'))
        archive=Path(row['zip']).read_bytes();first=hub.package(archive);again=hub.package(archive)
        self.assertEqual(first['status'],'VERIFIED');self.assertEqual(first['receipt_id'],again['receipt_id'])
        self.assertTrue(again['duplicate'])
        import refresh_hub_status as IO
        rows=IO._native_package_rows(self.root)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0][1]['manifest_sha256'],row['manifest_sha256'])
        if self.engine_version == '2026.11':
            self.reject_wrong_evidence_engine(IO, rows[0])
        from test_r55_feedback_native_mini import Response
        calls=[]
        outer=self
        class LostResponse:
            def open(self,request,timeout=20):
                calls.append(request.get_method())
                if request.get_method()=='POST':
                    hub.package(request.data)
                    raise OSError('inert response lost after durable receiver commit')
                auth=json.loads(next(v for k,v in request.header_items()if k.lower()=='x-qf-read-envelope'))
                unsigned={k:v for k,v in auth.items()if k!='signature'}
                outer.signer.public_key().verify(bytes.fromhex(auth['signature']),P.C.canonical_bytes(unsigned))
                outer.assertTrue(request.full_url.endswith('/package_receipt/research-01/'+row['manifest_sha256']))
                return Response(P.C.canonical_bytes(dict(first,duplicate=True)))
        opener=LostResponse()
        IO.native_upload_h9_package(self.root,opener_factory=lambda:opener)
        IO.native_upload_h9_package(self.root,opener_factory=lambda:opener)
        self.assertEqual(calls,['POST'])
        import time
        future=time.time()+7200
        with patch.object(time,'time',return_value=future):
            recovered=IO.native_reconcile_packages(self.root,signer=self.signer,opener_factory=lambda:opener)
        self.assertTrue(recovered['complete']);self.assertEqual(calls,['POST','GET'])
        self.assertEqual(Path(row['zip']).read_bytes(),archive)
        self.assertEqual(S.load(self.root/'outbox'/(row['package_id']+'.queued'))['status'],'VERIFIED')
        self.assertEqual(IO.native_prepare_h9_package(self.root,signer=self.signer)['state'],
                         'CONFIGURED_FULL_TEST_PACKAGE_VERIFIED')
        ledger=(self.root/'records/qfthin_research.jsonl').read_bytes()
        self.assertTrue(ledger.startswith(self.original.trial2))
        self.assertEqual(S.jobs(self.root)[:97],self.original.original97)
        self.assertEqual(S.state_locked(self.root)['local_development'],self.original.old_pointer)
        self.assertEqual({str(p.relative_to(self.original.fixture.base)):p.read_bytes()
            for p in self.original.fixture.base.rglob('*')if p.is_file()},self.original.old_input)

    def reject_wrong_evidence_engine(self, reader, entry):
        path, row, archive, manifest = entry
        original_row, original_archive = path.read_bytes(), archive.read_bytes()
        with zipfile.ZipFile(archive) as z:
            files = {name:z.read(name) for name in P.FILES}
        evidence = json.loads(files['evidence.json'])
        self.assertEqual(evidence['freqtrade_version'],'2026.11')
        locked = json.loads((self.item/'result.json').read_bytes())
        self.assertEqual(locked['engine_version'],self.plan['identity']['engine'])
        evidence['freqtrade_version'] = '2026.10'
        files['evidence.json'] = S.canonical(evidence)
        unsigned = {k:v for k,v in manifest.items() if k!='signature'}
        unsigned['files'] = {name:dict(bytes=len(raw),sha256=S.digest(raw)) for name,raw in files.items()}
        signed = dict(unsigned,signature=self.signer.sign(P.C.canonical_bytes(unsigned)).hex())
        try:
            with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
                for name,raw in dict(files,**{'manifest.json':S.canonical(signed)}).items():
                    z.writestr(name,raw)
            S.atomic(path,dict(row,manifest_sha256=S.digest(P.C.canonical_bytes(unsigned)),
                               archive_sha256=S.file_hash(archive)))
            with self.assertRaisesRegex(ValueError,'native_h9_package_evidence_changed'):
                reader._native_package_rows(self.root)
            refusal = reader.native_upload_h9_package(self.root,
                opener_factory=lambda:self.fail('wrong version reached the receiver'))
            self.assertEqual(refusal['state'],'PACKAGE_UPLOAD_REPAIR_REQUIRED')
        finally:
            archive.write_bytes(original_archive)
            path.write_bytes(original_row)

    def test_ranked_small_sample_original_signs_only_TEST_without_rewriting_trial(self):
        self.trade_count=20
        state=S.state_locked(self.root)
        state['native_test']['configured_candidate']={'state':'PACKAGED','package_id':'inert-prior',
            'package_sha256':'0'*64,'item':'0','attempt_id':'0'*64,'candidate_hash':'0'*64}
        S.save_state(self.root,state)
        S.atomic(self.root/'outbox/inert-prior.queued',{'status':'VERIFIED'})
        with self.scope():
            self.assertEqual(Node._inside_worker(self.root,self.job['item']),0)
            L.finish_research(self.root,self.job,0)
            raw=(self.item/'result.json').read_bytes();original=json.loads(raw)
            self.assertFalse(original['configured_test_selected'])
            self.assertFalse(original['counts_as_effective_research'])
            self.assertFalse(original['economic_candidate_criteria_passed'])
            self.assertFalse((self.item/'stages/lookahead').exists())
            self.assertIsNone(Gate.select_pending_configured_test(self.root))
            delivery=S.load(self.root/'freeze/result_delivery.json')
            S.atomic(self.root/'freeze/result_delivery.json',dict(delivery,ranked_test_pool_enabled=True))
            selected=Gate.select_pending_configured_test(self.root)
            self.assertEqual(selected['item'],self.job['item'])
            self.assertEqual(selected['selection'],Gate.TEST_POOL_ORDER)
            row=P.package(self.root,self.job['item'],self.job['param_id'],signer=self.signer)
            again=P.package(self.root,self.job['item'],self.job['param_id'],signer=self.signer)
            self.assertEqual(row,again);self.assertEqual(self.signer.calls,1)
            self.assertEqual((self.item/'result.json').read_bytes(),raw)
            self.assertFalse((self.item/'stages/lookahead').exists())
            with zipfile.ZipFile(row['zip'])as archive:
                evidence=json.loads(archive.read('evidence.json'));manifest=json.loads(archive.read('manifest.json'))
            self.assertEqual(evidence['lookahead'],'UNKNOWN');self.assertEqual(evidence['recursive'],'UNKNOWN')
            self.assertEqual(evidence['decision'],'TEST');self.assertTrue(manifest['test'])
            self.assertEqual(evidence['economic_evidence'],'INSUFFICIENT')
            self.assertEqual(evidence['formal_qualification'],'NOT_EVALUATED')
            hub=Intake((self.root/'inert-ranked-hub').resolve())
            with hub.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.pub,'inert-only'))
            first=hub.package(Path(row['zip']).read_bytes());again=hub.package(Path(row['zip']).read_bytes())
            self.assertEqual(first['receipt_id'],again['receipt_id']);self.assertTrue(again['duplicate'])
            import refresh_hub_status as IO
            self.assertEqual(len(IO._native_package_rows(self.root)),1)
            S.atomic(self.root/'freeze/result_delivery.json',dict(delivery,ranked_test_pool_enabled=False))
            self.assertIsNone(Gate.select_pending_configured_test(self.root))
            self.assertEqual(len(IO._native_package_rows(self.root)),1)
            self.assertEqual((self.item/'result.json').read_bytes(),raw)
            selection=self.item/'configured_test_package_selection.json';raw_selection=selection.read_bytes()
            changed=json.loads(raw_selection);changed['candidate_hash']='f'*64;S.atomic(selection,changed)
            with self.assertRaisesRegex(ValueError,'selection_changed'):
                P.package(self.root,self.job['item'],self.job['param_id'],signer=self.signer)
            self.assertEqual(self.signer.calls,1)
            selection.write_bytes(raw_selection)

    def test_second_predeclared_window_reaches_real_signing_and_unique_intake(self):
        other=ConfiguredPackaging('test_ranked_small_sample_original_signs_only_TEST_without_rewriting_trial')
        other.second_declared_window=True;other.setUp();self.addCleanup(other.doCleanups)
        other.trade_count=20
        state=S.state_locked(other.root)
        state['native_test']['configured_candidate']={'state':'PACKAGED','package_id':'inert-prior',
            'package_sha256':'0'*64,'item':'0','attempt_id':'0'*64,'candidate_hash':'0'*64}
        S.save_state(other.root,state);S.atomic(other.root/'outbox/inert-prior.queued',{'status':'VERIFIED'})
        with other.scope():
            self.assertEqual(Node._inside_worker(other.root,other.job['item']),0)
            L.finish_research(other.root,other.job,0)
            raw=(other.item/'result.json').read_bytes()
            self.assertNotEqual(S.file_hash(other.root/'config/node_research.json'),
                                other.job['research_config_sha256'])
            delivery=S.load(other.root/'freeze/result_delivery.json')
            S.atomic(other.root/'freeze/result_delivery.json',dict(delivery,ranked_test_pool_enabled=True))
            declared=copy.deepcopy(other.config)
            unrelated=dict(declared,training_interval='20180101-20200101')
            unrelated.pop('training_intervals')
            S.atomic(other.root/'config/node_research.json',unrelated)
            self.assertIsNone(Gate.select_pending_configured_test(other.root))
            S.atomic(other.root/'config/node_research.json',declared)
            chosen=Gate.select_pending_configured_test(other.root)
            self.assertEqual(chosen['item'],other.job['item'])
            row=P.package(other.root,other.job['item'],other.job['param_id'],signer=other.signer)
            self.assertEqual(P.package(other.root,other.job['item'],other.job['param_id'],signer=other.signer),row)
            self.assertEqual(other.signer.calls,1)
        self.assertEqual((other.item/'result.json').read_bytes(),raw)
        self.assertFalse(json.loads(raw)['economic_candidate_criteria_passed'])
        hub=Intake((other.root/'inert-second-window-hub').resolve())
        with hub.connect()as conn:conn.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',other.pub,'inert-only'))
        archive=Path(row['zip']).read_bytes();first=hub.package(archive);again=hub.package(archive)
        self.assertEqual(first['status'],'VERIFIED');self.assertEqual(first['receipt_id'],again['receipt_id'])
        self.assertTrue(again['duplicate'])
        with hub.connect()as conn:self.assertEqual(conn.execute('SELECT COUNT(*) FROM packages').fetchone()[0],1)

    def test_TEST_order_prioritizes_cost_sign_then_fold_count_without_economic_claim(self):
        def outcome(item,cost,folds,trades=20):
            profits=[1,cost,*folds]
            return {'item':str(item),'runs':[{'tag':tag,'metrics':{'Absolute profit':p,'trades':trades},
                'core_result':{'exit_code':0,'timed_out':False,'resource_stop':None}}
                for tag,p in zip(('main','cost2x','wf1','wf2','wf3','wf4','wf5'),profits)]}
        self.assertGreater(Gate.configured_pool_rank(outcome(2,1,[-1]*5)),
                           Gate.configured_pool_rank(outcome(1,-1,[1]*5)))
        self.assertGreater(Gate.configured_pool_rank(outcome(2,1,[1]*5)),
                           Gate.configured_pool_rank(outcome(1,999,[1,1,1,1,-1])))
        self.assertGreater(Gate.configured_pool_rank(outcome(1,1,[1]*5)),
                           Gate.configured_pool_rank(outcome(2,999,[1]*5)))
        self.assertIsNone(Gate.configured_pool_rank(outcome(1,1,[1]*5,trades=0)))
        qualified=outcome(3,1,[1]*5,trades=40);qualified['economic_candidate_criteria_passed']=True
        self.assertGreater(Gate.configured_pool_rank(qualified),Gate.configured_pool_rank(outcome(1,1,[1]*5)))
        with self.assertRaisesRegex(ValueError,'metrics'):
            Gate.configured_pool_rank(outcome(1,float('nan'),[1]*5))

    def test_completed_unknown_is_retained_but_does_not_block_an_untried_candidate(self):
        self.recursive_unknown=True
        with self.scope():
            self.assertEqual(Node._inside_worker(self.root,self.job['item']),0)
            L.finish_research(self.root,self.job,0)
        path=self.item/'result.json';original=path.read_bytes()
        self.assertEqual(json.loads(original)['recursive']['analysis_status'],'UNKNOWN')
        state=S.state_locked(self.root);prior=copy.deepcopy(state['native_test']['configured_candidate'])
        self.assertEqual(prior['state'],'ANALYSIS_UNKNOWN')
        following=dict(self.job,item=str(int(self.job['item'])+1),attempt_id='e'*64,candidate_hash='f'*64)
        state['native_test']['configured_candidate']['state']='DECLARED';S.save_state(self.root,state)
        self.assertFalse(Gate.select_configured_test(self.root,following,'breakout',self.policy))
        state=S.state_locked(self.root);state['native_test']['configured_candidate']=prior;S.save_state(self.root,state)
        self.assertTrue(Gate.select_configured_test(self.root,following,'breakout',self.policy))
        self.assertEqual(path.read_bytes(),original)
        self.assertEqual(json.loads(original)['recursive']['analysis_status'],'UNKNOWN')
        self.assertFalse(list((self.root/'packages').glob('*/manifest.json')))

    def test_journal_still_rejects_one_oversized_or_non_object_record(self):
        path=self.root/'inert-journal.jsonl'
        path.write_bytes(S.canonical({'padding':'x'*S.MAX_STATE})+b'\n')
        with self.assertRaisesRegex(ValueError,'journal_record_bound'):list(S.journal_rows(path))
        path.write_bytes(b'[]\n')
        with self.assertRaisesRegex(ValueError,'journal_record_object'):list(S.journal_rows(path))

    def test_comparison_failure_recovers_existing_archive_without_resigning(self):
        import consume_feedback as Feedback
        with self.scope():
            self.assertEqual(Node._inside_worker(self.root,self.job['item']),0)
            current=copy.deepcopy(self.loaded)
            current.update(source_commit='f'*40,source_tag='r55-mini-configured-fixture-reader',manifest_sha256='1'*64)
            current['loaded_files']['producer/analysis_gate_v1.py']['sha256']='2'*64
            # A reader update cannot adopt an uncommitted old execution.
            with patch.object(R,'loaded_execution',return_value=current),self.assertRaisesRegex(ValueError,'local_result_identity'):
                Node.validate_local_result(self.root,self.job)
            L.finish_research(self.root,self.job,0)
            original=(self.item/'result.json').read_bytes()
            with patch.object(Feedback,'freeze_package_replay',side_effect=ValueError('feedback_replay_pair')):
                with self.assertRaisesRegex(ValueError,'feedback_replay_pair'):
                    P.package(self.root,self.job['item'],self.job['param_id'],signer=self.signer)
            self.assertEqual(self.signer.calls,1)
            archive=next((self.root/'packages').glob('*.zip'))
            signed=archive.read_bytes()
            with patch.object(R,'loaded_execution',return_value=current):
                row=P.package(self.root,self.job['item'],self.job['param_id'],signer=self.signer)
            self.assertEqual(self.signer.calls,1)
            self.assertEqual(archive.read_bytes(),signed)
            self.assertEqual((self.item/'result.json').read_bytes(),original)
            self.assertEqual(Feedback._bar_replay_rule(self.root,row['manifest_sha256'])['pair'],'ETH/USDT:USDT')
            committed=next(j for j in S.jobs(self.root)if j['item']==self.job['item'])
            changed_runner=copy.deepcopy(current)
            changed_runner['loaded_files']['runner/research_item.py']['sha256']='3'*64
            with patch.object(R,'loaded_execution',return_value=changed_runner),self.assertRaisesRegex(ValueError,'retained_runtime_engine_or_runner'):
                Node.validate_local_result(self.root,committed)
            tampered=json.loads(original);tampered['runtime']['source_commit']='4'*40
            S.atomic(self.item/'result.json',tampered)
            with patch.object(R,'loaded_execution',return_value=current),self.assertRaisesRegex(ValueError,'retained_runtime_binding'):
                Node.validate_local_result(self.root,committed)


if __name__=='__main__':unittest.main()
