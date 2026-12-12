"""Records-only integration: real F journal, fences and ZIP reader; no engine."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import fcntl
import json
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'core/producer'),str(ROOT/'core/runner'),str(ROOT/'producer'),str(ROOT)]
import continuing_plan as C
import historical_research_v1 as H
import input_versions as I
import research_item as Core
import supply_core as S
import throughput as T
from producer import freqai_research as F, node_runtime_v1 as Node
from producer import runtime_context_v1 as R, public_market_proxy_v1 as Public


class FiniteJoint(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.root = base/'runtime';self.study = base/'study'
        self.study.mkdir();(self.root/'state').mkdir(parents=True)
        for name in ('continuation.json','research_control.json','input-current.json'):
            S.exclusive(self.root/'state'/name,b'PROTECTED')
        for name in ('outbox/original','handoff/HANDOFF.json','config/node_research.json','freeze/original'):
            S.exclusive(self.root/name,b'PROTECTED')
        self.version = 'e'*64;self.data = self.root/'state/native_input_versions'/self.version
        self.pairs = ['ETH/USDT:USDT','SOL/USDT:USDT']
        self.cfg = dict(schema_version=2,purpose='DEVELOPMENT_ONLY',pairs=self.pairs,execution_pairs=self.pairs,
            training_interval='20251101-20261111',training_clock='FIXED_CLOSED_UTC_WINDOW',
            reserved_intervals=['20261110-20261124'],timeframe='1h',preheat_hours=240,concurrency=1,
            fee_per_side=.0007,coordinates=[['trend','CSM1',168,24,'0','-0.035']],
            cross_sectional_momentum=dict(lookback_hours=168,rebalance_utc_hour=0),
            criteria=dict(walk_forward_folds=5,cost_multiplier=2,minimum_trades=30,
                positive_doubled_cost_required=True,positive_folds_required=True,funding_required=True,
                lookahead_required=True,recursive_required=True))
        self.config = dict(datadir=str(self.data),dry_run=True,trading_mode='futures',margin_mode='isolated',
            timeframe='1h',stake_currency='USDT',stake_amount=20,dry_run_wallet=500,available_capital=500,
            max_open_trades=-1,fee=.0007,tradable_balance_ratio=1.0,
            entry_pricing=dict(price_side='same',use_order_book=True,order_book_top=1),
            exit_pricing=dict(price_side='same',use_order_book=True,order_book_top=1),
            exchange=dict(name='binance',pair_whitelist=self.pairs,skip_pair_validation=True),
            pairlists=[dict(method='StaticPairList')],unfilledtimeout=dict(entry=10,exit=10))
        self.files = []
        for pair in self.pairs:
            for kind in ('futures','mark','funding_rate'):
                path = self.data/'futures'/(pair.replace('/','_').replace(':','_')+'-1h-'+kind+'.json')
                S.exclusive(path,b'[]\n');self.files.append(dict(path=str(path),**self.pin(path)))
        self.data_pins = {Path(p['path']).name:p['sha256'] for p in self.files}
        self.engine = dict(executable=sys.executable,freqtrade='2026.10')
        self.context = dict(data_sha256=self.data_pins,manifest={'identity':dict(
            timerange=self.cfg['training_interval'],preheat_days=10)})
        self.cache_dir = self.root/'public-cache';refs = {}
        for path,key in ((self.root/'freeze/public_egress.json','/qf/runtime/freeze/public_egress.json'),
                (self.cache_dir/'ledger.json','/qf/runtime/public-cache/ledger.json'),
                (self.cache_dir/'exchangeInfo.json','/qf/runtime/public-cache/exchangeInfo.json')):
            S.exclusive(path,b'{}\n');refs[key] = self.pin(path)
        self.readback = dict(config=self.config,candidate_configuration=self.cfg,files=self.files,
            research_folds=C.research_folds(self.cfg),input_version=self.version,native_published=False,
            data_root=str(self.data),public_source=refs,public_cache_dir=str(self.cache_dir))
        self.strategy = C.research_strategy(dict(param_id='CSM1',ema_fast=168,ema_slow=24,
            minimal_roi='0',stoploss='-0.035'),'FiniteFixture',self.cfg).encode()
        S.exclusive(self.study/'STRATEGY.py',self.strategy)
        S.exclusive(self.study/'recipe.py',b'# Frozen caller, not executed by this test.\n')
        S.atomic(self.study/'INPUT_READBACK.json',self.readback)
        modules = (F,C,H,I,Core,S,T,Node,R,Public)
        self.economic = dict(execution_config=R.execution_config(self.config),timerange=self.cfg['training_interval'],
            data_sha256=self.data_pins,engine='2026.10',engine_manifest_digest=Node.LOCAL_EXECUTION_ID,
            public_market_metadata_sha256='d'*64)
        self.plan = dict(experiment_id='FINITE_FIXTURE',state='PREREGISTERED_NOT_EXECUTED',source_commit='c'*40,
            question='One synthetic frozen joint contract, no market result.',research_configuration=self.cfg,
            strategy_class='QFThinFiniteFixture',economic=self.economic,engine=self.engine,prescreen={'fixture':True},
            mechanism_semantic_sha256=H.mechanism_semantic_hash(self.strategy.decode()),
            recipe_files={name:self.pin(self.study/name) for name in ('STRATEGY.py','recipe.py')},
            source_files={str(Path(m.__file__).resolve().relative_to(ROOT)):self.pin(Path(m.__file__)) for m in modules},
            input_readback=self.pin(self.study/'INPUT_READBACK.json'),
            base_config_pin=self.rawpin(S.canonical(self.config)+b'\n'))
        self.plan['research_question_sha256'] = S.digest(dict(self.economic,pair=self.pairs[0],
            mechanism_semantic_sha256=self.plan['mechanism_semantic_sha256']))
        S.atomic(self.study/'PREREGISTER.json',self.plan)
        self.before = {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.calls = [];self.depth = 0;self.backup_points = 0;self.bad_zip = False
        self.exit_code = 0;self.unknown = False;self.trades = 0
        self.missing_observation = False;self.wrong_observation_window = False
        self.wrong_export_capital = False;self.wrong_starting_balance = False
        self.stack = ExitStack();self.addCleanup(self.stack.close)
        for obj,name,value in ((sys,'dont_write_bytecode',True),(R,'engine_metadata',lambda:self.engine),
                (I,'resolve',lambda root,job:self.context),(I,'validate_data_batch',lambda *a:None),
                (F,'_joint_once_loopback',lambda:None),
                (Public,'FrozenPublicCache',lambda *a,**k:SimpleNamespace(sha256='d'*64)),
                (Public,'Server',lambda *a:SimpleNamespace(serve_forever=lambda:None,shutdown=lambda:None,server_close=lambda:None)),
                (R,'execution_guard',lambda root:dict(ok=True)),
                (T,'child_environment',lambda *a,**k:{'OMP_NUM_THREADS':'1'}),
                (Core,'run_freqtrade',self.run_core)):
            self.stack.enter_context(patch.object(obj,name,value))
        self.original_fence = S.snapshot_writes
        @contextmanager
        def fence(root):
            with self.original_fence(root):
                self.depth += 1
                try:yield
                finally:self.depth -= 1
        self.stack.enter_context(patch.object(S,'snapshot_writes',fence))
        original_append = F.append_trial
        def append(*args,**kwargs):
            self.assertEqual(self.depth,0,'F append must not be inside an outer snapshot SH')
            # A backup can take EX at every journal/persistence boundary.
            with (self.root/'state/.core-snapshot.lock').open('rb') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);self.backup_points += 1
            return original_append(*args,**kwargs)
        self.stack.enter_context(patch.object(F,'append_trial',append))

    def rawpin(self,raw):return dict(bytes=len(raw),sha256=S.digest(raw))
    def pin(self,path):return self.rawpin(Path(path).read_bytes())
    def execute(self):return F.run_registered_joint_once(self.root,self.study,ROOT)
    def update(self):S.atomic(self.study/'PREREGISTER.json',self.plan)

    def run_core(self,args,tag,item_dir):
        self.calls.append(tag);self.assertEqual(self.depth,1)
        self.assertEqual(args[:3],['-m','freqtrade','backtesting'])
        self.assertEqual(Core.ROOT,item_dir);self.assertEqual(Core.PY,sys.executable)
        self.assertEqual(os.environ['OMP_NUM_THREADS'],'1')
        if self.unknown:raise RuntimeError('synthetic unknown spawn')
        cfg = S.load(Path(item_dir)/'config.json');output = Path(cfg['user_data_dir'])/'backtest_results'
        capital = cfg['dry_run_wallet'];final = capital-1
        report = dict(strategy_name=self.plan['strategy_class'],timerange=args[args.index('--timerange')+1],
            timeframe='1h',pairlist=self.pairs,total_trades=self.trades,trades=[{}]*self.trades,
            profit_total_abs=-1.,profit_factor=0.,max_drawdown_abs=1.,profit_total=-1/capital,
            starting_balance=capital+(1 if self.wrong_starting_balance else 0),final_balance=final)
        exported = dict(cfg,available_capital=capital+1) if self.wrong_export_capital else cfg
        archive = output/'synthetic.zip'
        with zipfile.ZipFile(archive,'w') as zipped:
            zipped.writestr('result.json',S.canonical({'strategy':{self.plan['strategy_class']:report}}))
            zipped.writestr('result_config.json',S.canonical(exported))
            zipped.writestr('result_'+self.plan['strategy_class']+'.py',b'bad' if self.bad_zip else self.strategy)
        artifact = dict(path=str(archive),**self.pin(archive))
        runner = dict(argv=' '.join(args),exit_code=self.exit_code,timed_out=False,resource_stop=None,artifacts=[artifact])
        if 'backtest_observation' in Core.INPUT_BINDING:
            from datetime import datetime,timezone
            import hashlib
            left,right = args[args.index('--timerange')+1].split('-')
            start,finish = [datetime.strptime(s,'%Y%m%d').replace(tzinfo=timezone.utc) for s in (left,right)]
            report.update(backtest_start_ts=int(start.timestamp()*1000)+(3600000 if self.wrong_observation_window else 0),
                backtest_end_ts=int(finish.timestamp()*1000))
            with zipfile.ZipFile(archive,'w') as zipped:
                zipped.writestr('result.json',S.canonical({'strategy':{self.plan['strategy_class']:report}}))
                zipped.writestr('result_config.json',S.canonical(exported))
                zipped.writestr('result_'+self.plan['strategy_class']+'.py',self.strategy)
            artifact.update(self.pin(archive))
            runner['execution_argv']=[sys.executable]+Core.observation_command(args,item_dir,Core.INPUT_BINDING)
            if not self.missing_observation:
                rows=[dict(kind='HEADER',schema_version=1,engine='2026.10',binding=Core.INPUT_BINDING,
                    start=start.isoformat(),end=finish.isoformat(),step_seconds=3600,
                    initial_capital_usdt=str(capital),capital_basis='ALL_COMMITTED_ACCOUNT_CAPITAL',
                    execution='SIMULATED_OFFICIAL_BACKTEST'),
                    dict(kind='POINT',at=start.isoformat(),phase='INITIAL',equity_usdt=str(capital),gaps=[]),
                    dict(kind='POINT',at=finish.isoformat(),phase='FINAL',equity_usdt=str(final),gaps=[])]
                raw=b''.join(S.canonical(r)+b'\n'for r in rows)
                raw+=S.canonical(dict(kind='END',records=len(rows),sha256=hashlib.sha256(raw).hexdigest(),final_balance=str(final)))+b'\n'
                from producer.backtest_observation import observation_name
                observed=output/observation_name(Core.INPUT_BINDING)
                if Core.INPUT_BINDING['backtest_observation'].get('codec') == 'gzip':
                    import gzip
                    raw=gzip.compress(raw,mtime=0)
                observed.write_bytes(raw)
                runner['artifacts'].append(dict(path=str(observed),**self.pin(observed)))
        S.atomic(Path(item_dir)/(tag+'.execution.json'),dict(status='EXITED',binding=S.digest(dict(
            argv=args,python=sys.executable,input_binding=Core.INPUT_BINDING)),result=runner))
        return runner

    def assert_isolated(self):
        for name,raw in self.before.items():self.assertEqual((self.root/name).read_bytes(),raw,name)
        for path in self.root.rglob('*'):
            if path.is_file() and str(path.relative_to(self.root)) not in self.before:
                relative = str(path.relative_to(self.root))
                self.assertTrue(relative.startswith('records/FINITE_FIXTURE/') or relative=='records/qfthin_research.jsonl'
                    or relative in ['state/.core-research.lock','state/.core-write.lock',
                        'state/.core-snapshot.lock','state/.core-snapshot-gate.lock'],relative)

    def test_zero_trade_negative_result_seven_stages_and_terminal_reuse(self):
        before = (Core.ROOT,Core.PY,getattr(Core,'INPUT_BINDING',None),os.environ.get('OMP_NUM_THREADS'))
        answer = self.execute();self.assertEqual(answer['state'],'RESULT_AND_DECISION_PERSISTED')
        self.assertEqual(self.calls,['main','cost2x','wf1','wf2','wf3','wf4','wf5'])
        record = S.load(self.root/'records/FINITE_FIXTURE/RESULT.json')
        self.assertFalse(record['candidate_sample_adequate']);self.assertEqual(record['backtests'],7)
        self.assertEqual(record['independent_successes'],0);self.assertGreater(self.backup_points,7)
        self.assertEqual(before,(Core.ROOT,Core.PY,getattr(Core,'INPUT_BINDING',None),os.environ.get('OMP_NUM_THREADS')))
        with patch.object(F,'_joint_once_inputs',side_effect=AssertionError('no new source validation on reuse')):
            again = self.execute()
        self.assertEqual(again['state'],'COMPLETED_REUSED_NO_EXECUTION')
        self.assertEqual(again['result_id'],answer['result_id']);self.assertEqual(len(self.calls),7)
        self.assert_isolated()

    def test_first_resource_refusal_registers_nothing(self):
        with patch.object(R,'execution_guard',return_value={'ok':False}):answer = self.execute()
        self.assertEqual(answer['state'],'WAIT_RESOURCE_NO_EXECUTION');self.assertFalse(self.calls)
        self.assertFalse((self.root/'records/FINITE_FIXTURE').exists());self.assert_isolated()

    def enable_observation(self):
        self.plan['observe_backtest']=True
        name='producer/backtest_observation.py'
        self.plan['source_files'][name]=self.pin(ROOT/name)
        self.update()

    def freeze_capital(self,capital,stake,available=None):
        self.config.update(dry_run_wallet=capital,available_capital=capital if available is None else available,
            stake_amount=stake)
        self.economic['execution_config']=R.execution_config(self.config)
        self.plan['research_question_sha256']=S.digest(dict(self.economic,pair=self.pairs[0],
            mechanism_semantic_sha256=self.plan['mechanism_semantic_sha256']))
        S.atomic(self.study/'INPUT_READBACK.json',self.readback)
        self.plan['input_readback']=self.pin(self.study/'INPUT_READBACK.json')
        self.plan['base_config_pin']=self.rawpin(S.canonical(self.config)+b'\n')
        self.update()

    def test_explicit_frozen_evaluation_capital_reaches_seven_stages_and_reuse(self):
        self.enable_observation();self.plan['evaluation_capital']='ALL_COMMITTED_BACKTEST_CONFIG'
        self.freeze_capital(2500,100)
        self.assertEqual(self.execute()['state'],'RESULT_AND_DECISION_PERSISTED')
        folder=self.root/'records/FINITE_FIXTURE'
        for tag in self.calls:
            cfg=S.load(folder/'stages'/tag/'config.json')
            self.assertEqual((cfg['dry_run_wallet'],cfg['available_capital'],cfg['stake_amount']),(2500,2500,100))
            self.assertEqual(cfg['fee'],.0014 if tag=='cost2x' else .0007)
        result=S.load(folder/'RESULT.json')
        self.assertTrue(all(run['metrics']['Starting balance']==2500 for run in result['runs']))
        self.assertEqual(self.execute()['state'],'COMPLETED_REUSED_NO_EXECUTION')
        self.assertEqual(len(self.calls),7);self.assert_isolated()

    def test_observation_alone_does_not_relax_legacy_research_capital(self):
        self.enable_observation();self.freeze_capital(2500,100)
        with self.assertRaisesRegex(ValueError,'joint_once_economic_input'):self.execute()
        self.assertFalse(self.calls);self.assert_isolated()

    def test_evaluation_capital_requires_observer_and_equal_committed_capital(self):
        self.plan['evaluation_capital']='ALL_COMMITTED_BACKTEST_CONFIG';self.update()
        with self.assertRaisesRegex(ValueError,'joint_once_evaluation_capital_scope'):self.execute()
        self.enable_observation()
        for capital,stake,available in ((2500,100,2400),(2500,2501,2500)):
            with self.subTest(capital=capital,stake=stake,available=available):
                self.freeze_capital(capital,stake,available)
                with self.assertRaisesRegex(ValueError,'joint_once_evaluation_capital_binding'):self.execute()
                self.assertFalse(self.calls);self.assert_isolated()

    def test_opt_in_observation_all_stages_and_terminal_reuse_verify_original(self):
        self.enable_observation()
        answer=self.execute();self.assertEqual(answer['state'],'RESULT_AND_DECISION_PERSISTED')
        folder=self.root/'records/FINITE_FIXTURE'
        self.assertEqual((folder/'frozen/backtest_observation.py').read_bytes(),(ROOT/'producer/backtest_observation.py').read_bytes())
        result=S.load(folder/'RESULT.json')
        for run in result['runs']:
            view=run['evidence']['observation']
            self.assertGreater(view['unknown_points'],0,'synthetic endpoints are not a complete path')
            self.assertFalse(view['ranking_allowed']);self.assertNotIn('equity_path',view)
        self.assertEqual(self.execute()['state'],'COMPLETED_REUSED_NO_EXECUTION')
        path=folder/'stages/main/user_data/backtest_results/observations.jsonl'
        path.write_bytes(path.read_bytes()+b'changed\n')
        self.assertEqual(self.execute()['state'],'INSPECT_EXISTING_NO_EXECUTION')
        self.assertEqual(len(self.calls),7);self.assert_isolated()

    def test_gzip_selector_reaches_each_stage_and_reuse_requires_the_same_original(self):
        self.enable_observation();self.plan['observation_codec']='gzip';self.update()
        self.assertEqual(self.execute()['state'],'RESULT_AND_DECISION_PERSISTED')
        folder=self.root/'records/FINITE_FIXTURE'
        for run in S.load(folder/'RESULT.json')['runs']:
            self.assertTrue(run['evidence']['observation']['artifact']['path'].endswith('observations.jsonl.gz'))
            self.assertEqual(run['evidence']['input_binding']['backtest_observation']['codec'],'gzip')
        self.assertEqual(self.execute()['state'],'COMPLETED_REUSED_NO_EXECUTION')
        original=folder/'stages/main/user_data/backtest_results/observations.jsonl.gz'
        original.write_bytes(original.read_bytes()+b'tail')
        self.assertEqual(self.execute()['state'],'INSPECT_EXISTING_NO_EXECUTION')
        self.assertEqual(len(self.calls),7);self.assert_isolated()

    def test_gzip_without_observer_is_rejected_before_registering_a_trial(self):
        self.plan['observation_codec']='gzip';self.update()
        with self.assertRaisesRegex(ValueError,'joint_once_observation_codec'):
            self.execute()
        self.assertFalse(self.calls)
        self.assertFalse((self.root/'records/FINITE_FIXTURE').exists())

    def test_observed_zip_without_trace_is_failure_not_silent_old_contract(self):
        self.enable_observation();self.missing_observation=True
        self.assertEqual(self.execute()['state'],'FAILED_AND_DECIDED')
        failure=S.load(self.root/'records/FINITE_FIXTURE/FAILURE.json')
        self.assertEqual(failure['error'],'metrics_observation_original_required')
        self.assertEqual(self.calls,['main'])

    def test_observation_interval_must_match_sdk_report_not_just_balance(self):
        self.enable_observation();self.wrong_observation_window=True
        self.assertEqual(self.execute()['state'],'FAILED_AND_DECIDED')
        failure=S.load(self.root/'records/FINITE_FIXTURE/FAILURE.json')
        self.assertEqual(failure['error'],'metrics_observation_engine_window')

    def test_observation_cannot_accept_a_different_exported_capital(self):
        self.enable_observation();self.wrong_export_capital=True
        self.assertEqual(self.execute()['state'],'FAILED_AND_DECIDED')
        failure=S.load(self.root/'records/FINITE_FIXTURE/FAILURE.json')
        self.assertEqual(failure['error'],'metrics_observation_capital_binding')
        self.assertEqual(self.calls,['main'])

    def test_observation_cannot_accept_a_different_report_starting_balance(self):
        self.enable_observation();self.wrong_starting_balance=True
        self.assertEqual(self.execute()['state'],'FAILED_AND_DECIDED')
        failure=S.load(self.root/'records/FINITE_FIXTURE/FAILURE.json')
        self.assertEqual(failure['error'],'metrics_observation_capital_binding')
        self.assertEqual(self.calls,['main'])

    def test_mid_stage_refusal_is_inspect_on_reentry_not_automatic_resume(self):
        with patch.object(R,'execution_guard',side_effect=[{'ok':True},{'ok':True},{'ok':False}]):
            answer = self.execute()
        self.assertEqual(answer['new_backtests'],1);self.assertEqual(self.calls,['main'])
        self.assertEqual(self.execute()['state'],'INSPECT_EXISTING_NO_EXECUTION')
        self.assertEqual(self.calls,['main']);self.assert_isolated()

    def test_unknown_core_never_replayed(self):
        self.unknown = True
        self.assertEqual(self.execute()['state'],'INSPECT_UNKNOWN_NO_REPLAY')
        self.assertEqual(self.execute()['state'],'INSPECT_EXISTING_NO_EXECUTION')
        self.assertEqual(self.calls,['main']);self.assert_isolated()

    def test_known_engine_failure_is_retained_and_decided_without_green_reuse(self):
        self.exit_code = 1
        self.assertEqual(self.execute()['state'],'FAILED_AND_DECIDED')
        self.assertEqual(self.execute()['state'],'INSPECT_EXISTING_NO_EXECUTION')
        self.assertEqual(self.calls,['main']);self.assert_isolated()

    def test_wrong_strategy_zip_is_failure_not_completed(self):
        self.bad_zip = True
        self.assertEqual(self.execute()['state'],'FAILED_AND_DECIDED')
        self.assertEqual(self.execute()['state'],'INSPECT_EXISTING_NO_EXECUTION')
        self.assertEqual(self.calls,['main'])

    def test_terminal_reuse_requires_each_original_frozen_file_and_zip(self):
        self.execute();folder=self.root/'records/FINITE_FIXTURE'
        paths=[folder/'frozen'/n for n in ('PREREGISTER.json','INPUT_READBACK.json','STRATEGY.py','recipe.py')]
        paths += [next((folder/'stages/main/user_data/backtest_results').glob('*.zip'))]
        for path in paths:
            with self.subTest(path=path.name):
                raw=path.read_bytes();path.write_bytes(b'broken')
                self.assertEqual(self.execute()['state'],'INSPECT_EXISTING_NO_EXECUTION')
                path.write_bytes(raw)
                self.assertEqual(len(self.calls),7)

    def test_all_pins_economics_and_original_geometry_precede_ready(self):
        mutations = ('source','data','fee','geometry','cache')
        for kind in mutations:
            with self.subTest(kind=kind):
                if kind=='source':
                    key=next(iter(self.plan['source_files']));old=self.plan['source_files'][key]['sha256']
                    self.plan['source_files'][key]['sha256']='0'*64;self.update()
                elif kind=='data':
                    path=Path(self.files[0]['path']);old=path.read_bytes();path.write_bytes(b'changed')
                elif kind=='fee':
                    old=self.plan['economic']['execution_config']['fee'];self.plan['economic']['execution_config']['fee']=.001;self.update()
                elif kind=='geometry':
                    old=self.context['manifest']['identity']['timerange'];self.context['manifest']['identity']['timerange']='20250101-20260101'
                else:
                    path=self.cache_dir/'ledger.json';old=path.read_bytes();path.write_bytes(b'changed')
                with self.assertRaises(ValueError):self.execute()
                self.assertFalse((self.root/'records/FINITE_FIXTURE').exists());self.assertFalse(self.calls)
                if kind=='source':self.plan['source_files'][key]['sha256']=old;self.update()
                elif kind in ('data','cache'):path.write_bytes(old)
                elif kind=='fee':self.plan['economic']['execution_config']['fee']=old;self.update()
                else:self.context['manifest']['identity']['timerange']=old
        self.assert_isolated()

    def test_alias_same_question_never_reexecutes(self):
        self.execute();self.plan['experiment_id']='RENAMED';self.update()
        self.assertEqual(self.execute()['state'],'INSPECT_SAME_QUESTION_NO_EXECUTION')
        self.assertEqual(len(self.calls),7);self.assertFalse((self.root/'records/RENAMED').exists())


if __name__=='__main__':unittest.main()
